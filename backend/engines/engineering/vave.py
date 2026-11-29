"""VA/VE (value analysis / value engineering) rule checks.

Each proposal says what to ask the customer or change, why, what it assumes and what could go wrong. When a costed
snapshot exists, the saving is the difference between two runs of the cost engine: the unchanged snapshot and a
copy with the proposal applied. Nothing is priced by rule of thumb; a proposal that can't be priced says so.
"""

import copy
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from engines.costing.estimate import calculate_estimate, from_snapshot
from engines.engineering.common import VENDOR_OPS, Char, MachineCap, PlanOp, fmt, part_requirements, unresolved_fits


@dataclass(frozen=True)
class MaterialOption:
    id: str
    grade: str
    category: str
    density_kg_m3: Decimal | None
    rate_per_kg: Decimal | None
    scrap_rate_per_kg: Decimal | None


@dataclass
class Proposal:
    rule: str  # grinding_not_needed | relax_for_grinding | alternative_material | insource
    title: str
    rationale: str
    change: dict
    assumptions: list[str]
    risks: list[str]
    savings: list[dict] = field(default_factory=list)  # [{quantity, base_price, new_price, saving, saving_pct}]
    quantified: bool = False


def price(snapshot: dict) -> dict[int, Decimal]:
    result = calculate_estimate(from_snapshot(snapshot), snapshot["quantities"])
    return {r.quantity: r.price_per_piece for r in result.results}


def _savings(snapshot: dict, changed: dict) -> list[dict]:
    base, new = price(snapshot), price(changed)  # two engine runs
    rows = []
    for qty, b in base.items():
        saving = b - new[qty]
        pct = (saving / b * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP) if b else Decimal(0)
        rows.append(
            {
                "quantity": qty,
                "base_price": str(b),
                "new_price": str(new[qty]),
                "saving": str(saving),
                "saving_pct": str(pct),
            }
        )
    return rows


def _without_machines(snapshot: dict, machine_ids: set[str]) -> dict:
    changed = copy.deepcopy(snapshot)
    changed["operations"] = [o for o in changed["operations"] if o.get("machine_id") not in machine_ids]
    return changed


def analyse(
    chars: list[Char],
    ops: list[PlanOp],
    machines: list[MachineCap],
    snapshot: dict | None,
    materials: list[MaterialOption],
) -> list[Proposal]:
    req = part_requirements(chars)
    proposals: list[Proposal] = []
    no_cost = "No estimate is saved yet, so the saving isn't calculated"

    # 1. Grinding: needed, avoidable by relaxing the spec, or not needed at all
    grind_ops = [o for o in ops if o.operation_type == "cylindrical_grinding" and not o.is_outsourced]
    turners = [m for m in machines if m.is_available and {"turning", "boring"} & set(m.operations)]
    if grind_ops and turners:
        best_tol = min(m.achievable_tolerance_mm for m in turners)
        best_ra = min(m.achievable_ra_um for m in turners)
        band_ok = req.tightest_band is None or req.tightest_band.value / 2 >= best_tol
        ra_ok = req.finest_ra is None or req.finest_ra.value >= best_ra
        grinder_ids = {o.machine_id for o in grind_ops if o.machine_id}
        grinder_ids |= {m.id for m in machines if "cylindrical_grinding" in m.operations}
        removed = [o.label for o in grind_ops]
        if band_ok and ra_ok:
            p = Proposal(
                "grinding_not_needed",
                "Turn to size instead of grinding",
                "The confirmed tolerances and finishes are within what the turning machines hold "
                f"(best {fmt(best_tol)} mm, Ra {fmt(best_ra)} µm), so the grinding operation adds cost without "
                "being required by the drawing.",
                {"remove_operations": removed},
                [
                    "Turning capability is taken from the machine master",
                    "Cycle times of other operations stay the same",
                ],
                ["Turning to the limit of capability raises scrap risk; confirm with a capability study"],
            )
        else:
            targets = []
            if not band_ok:
                targets.append(f"{req.tightest_band.source_label} to a band of {fmt(best_tol * 2)} mm")
            if not ra_ok:
                targets.append(f"{req.finest_ra.source_label} to Ra {fmt(best_ra)} µm")
            lead = "Grinding is needed only because of"
            if unresolved_fits(chars):
                lead = "Of the values that could be checked, grinding is needed only for"
            p = Proposal(
                "relax_for_grinding",
                "Ask the customer to relax the ground features",
                f"{lead} {' and '.join(t.split(' to ')[0] for t in targets)}. "
                f"If the customer accepts {', '.join(targets)}, the part can be finished on the lathe.",
                {"remove_operations": removed, "relax": targets},
                [
                    "Relaxed values are twice the best turning capability (the feasibility rule), not a design "
                    "calculation",
                    "Cycle times of other operations stay the same",
                ],
                [
                    "Fit and bearing life may change: the customer's design authority must approve",
                    "A drawing revision and PPAP resubmission are likely",
                ],
            )
        if fits := unresolved_fits(chars):
            p.assumptions.append(f"Limits aren't written for {', '.join(fits)}, so they weren't evaluated")
            p.risks.insert(0, f"{', '.join(fits)} may still need grinding once its limits are known")
        if snapshot and any(o.get("machine_id") in grinder_ids for o in snapshot.get("operations", [])):
            p.savings = _savings(snapshot, _without_machines(snapshot, grinder_ids))
            p.quantified = True
        else:
            p.assumptions.append(no_cost if not snapshot else "The estimate has no grinding line to remove")
        proposals.append(p)

    # 2. Alternative material in the same category with a lower rate (weight scaled by density)
    if snapshot and snapshot.get("material", {}).get("material_id"):
        base = next((m for m in materials if m.id == snapshot["material"]["material_id"]), None)
        base_rate = Decimal(snapshot["material"]["rate_per_kg"]) if snapshot["material"].get("rate_per_kg") else None
        if base and base_rate is not None:
            for alt in materials:
                if alt.id == base.id or alt.category != base.category or alt.rate_per_kg is None:
                    continue
                if alt.rate_per_kg >= base_rate:
                    continue
                changed = copy.deepcopy(snapshot)
                mat = changed["material"]
                notes = [f"{alt.grade} at its current master rate ₹{fmt(alt.rate_per_kg)}/kg"]
                if base.density_kg_m3 and alt.density_kg_m3 and base.density_kg_m3 != alt.density_kg_m3:
                    ratio = alt.density_kg_m3 / base.density_kg_m3
                    for key in ("gross_weight_kg", "net_weight_kg"):
                        if mat.get(key):
                            mat[key] = str((Decimal(mat[key]) * ratio).quantize(Decimal("0.001"), ROUND_HALF_UP))
                    notes.append(f"Weights scaled by density {fmt(alt.density_kg_m3)}/{fmt(base.density_kg_m3)}")
                mat["material_id"], mat["description"] = alt.id, alt.grade
                mat["rate_per_kg"] = str(alt.rate_per_kg)
                mat["scrap_rate_per_kg"] = str(alt.scrap_rate_per_kg) if alt.scrap_rate_per_kg is not None else None
                if mat["scrap_rate_per_kg"] is None:
                    mat["net_weight_kg"] = None  # no scrap credit without a scrap rate
                    notes.append("No scrap rate for the alternative, so no scrap credit")
                p = Proposal(
                    "alternative_material",
                    f"Use {alt.grade} instead of {base.grade}",
                    f"{alt.grade} is in the same category ({alt.category}) and costs less per kg than {base.grade}.",
                    {"material_id": alt.id, "material": alt.grade, "replaces": base.grade},
                    [*notes, "Machining times stay the same"],
                    [
                        "Strength, hardenability, machinability and weldability must be checked by engineering",
                        "The customer must approve a material change; certification and PPAP may be needed",
                    ],
                )
                p.savings = _savings(snapshot, changed)
                p.quantified = True
                if any(Decimal(s["saving"]) > 0 for s in p.savings):
                    proposals.append(p)

    # 3. Outsourced operations an available in-house machine supports
    for o in ops:
        if not (o.is_outsourced or o.operation_type in VENDOR_OPS):
            continue
        inhouse = [m.name for m in machines if m.is_available and o.operation_type in m.operations]
        if inhouse:
            proposals.append(
                Proposal(
                    "insource",
                    f"Bring {o.label} in-house",
                    f"{', '.join(inhouse)} support{'s' if len(inhouse) == 1 else ''} "
                    f"{o.operation_type.replace('_', ' ')}.",
                    {"operation": o.label, "machines": inhouse},
                    ["Saving needs in-house setup and cycle times; enter them in the plan and re-estimate"],
                    ["In-house capacity and quality approval for this process must be confirmed"],
                )
            )
    return proposals
