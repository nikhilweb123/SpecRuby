"""Manufacturing feasibility: each planned operation against machine capability, envelope and availability.

Rules (also returned as assumptions so the report explains itself):
- A machine can hold a tolerance band when its achievable tolerance is ≤ half the band.
- Margin is "thin" (a risk, not a failure) when the achievable tolerance is more than a third of the band.
- Rotational operations check part diameter against swing; prismatic ones check the overall size against XYZ travel
  (both sorted largest first). A capability the machine master doesn't record is not checked, and that is said.
"""

from dataclasses import dataclass, field

from engines.engineering.common import (
    ENGINE_VERSION,
    MANUAL_OPS,
    PRISMATIC_OPS,
    ROTATIONAL_OPS,
    VENDOR_OPS,
    Char,
    MachineCap,
    PartRequirements,
    PlanOp,
    fmt,
    part_requirements,
    unresolved_fits,
)

BLOCKING = frozenset({"no_machine", "envelope", "tolerance", "finish"})
NEEDED_OPS = {
    "thread": ({"threading", "tapping"}, "a threading or tapping operation"),
    "heat_treatment": ({"heat_treatment"}, "a heat-treatment operation"),
    "plating": ({"plating", "painting", "anodising"}, "a plating or coating operation"),
}


@dataclass
class Item:
    check: str
    result: str  # ok | outsourced | no_machine | envelope | tolerance | finish
    machines: list[str]
    reason: str
    recommendation: str  # none | outsource | invest | change_design


@dataclass
class Risk:
    severity: str  # high | medium | low
    message: str


@dataclass
class FeasibilityResult:
    verdict: str
    items: list[Item]
    risks: list[Risk]
    assumptions: list[str]
    requirements: dict
    engine_version: str = ENGINE_VERSION
    machines_used: list[str] = field(default_factory=list)


def envelope_problem(m: MachineCap, op_type: str, req: PartRequirements, notes: set[str]) -> str | None:
    if op_type in ROTATIONAL_OPS and req.max_diameter is not None:
        if m.max_diameter_mm is None:
            notes.add(f"{m.name}: maximum diameter isn't recorded in the machine master, so it wasn't checked")
        elif req.max_diameter.value > m.max_diameter_mm:
            return f"Ø{fmt(req.max_diameter.value)} exceeds {m.name}'s {fmt(m.max_diameter_mm)} mm capacity"
    if op_type in PRISMATIC_OPS and req.envelope is not None:
        travels = (m.travel_x_mm, m.travel_y_mm, m.travel_z_mm)
        if any(t is None for t in travels):
            notes.add(f"{m.name}: XYZ travel isn't fully recorded in the machine master, so it wasn't checked")
        else:
            limits = sorted(travels, reverse=True)  # type: ignore[arg-type]
            if any(p > t for p, t in zip(req.envelope, limits, strict=True)):
                size = " × ".join(fmt(d) for d in req.envelope)
                return f"{size} mm exceeds {m.name}'s travel"
    return None


def evaluate(ops: list[PlanOp], machines: list[MachineCap], chars: list[Char]) -> FeasibilityResult:
    req = part_requirements(chars)
    by_id = {m.id: m for m in machines}
    items: list[Item] = []
    risks: list[Risk] = []
    notes: set[str] = set()
    planned: list[MachineCap] = []  # machines that will actually run in-house operations

    for op in sorted(ops, key=lambda o: o.sequence):
        if op.operation_type in MANUAL_OPS:
            continue
        if op.is_outsourced or op.operation_type in VENDOR_OPS:
            items.append(Item(op.label, "outsourced", [], "Planned with an external vendor", "outsource"))
            continue
        capable = [m for m in machines if op.operation_type in m.operations]
        what = op.operation_type.replace("_", " ")
        if not capable:
            items.append(Item(op.label, "no_machine", [], f"No machine in the master supports {what}", "outsource"))
            continue
        available = [m for m in capable if m.is_available]
        if not available:
            names = ", ".join(m.name for m in capable)
            items.append(Item(op.label, "no_machine", [], f"Capable machine(s) unavailable: {names}", "outsource"))
            continue
        problems = {m.id: envelope_problem(m, op.operation_type, req, notes) for m in available}
        fitting = [m for m in available if problems[m.id] is None]
        if not fitting:
            reason = "; ".join(p for p in problems.values() if p)
            items.append(Item(op.label, "envelope", [], reason, "invest"))
            continue
        assigned = by_id.get(op.machine_id or "")
        if assigned is not None and assigned in fitting:
            planned.append(assigned)
            items.append(Item(op.label, "ok", [assigned.name], f"Planned on {assigned.name}; within envelope", "none"))
        else:
            planned.extend(fitting)
            names = [m.name for m in fitting]
            if op.machine_id and assigned is None:
                why = "The planned machine is no longer in the master"
            elif assigned is not None and not assigned.is_available:
                why = f"Planned machine {assigned.name} is unavailable"
            elif assigned is not None:
                why = problems.get(assigned.id) or f"{assigned.name} doesn't support {what}"
            else:
                why = "No machine assigned yet"
            items.append(Item(op.label, "ok", names, f"{why}; capable alternatives: {', '.join(names)}", "none"))
            if op.machine_id:
                risks.append(Risk("medium", f"{op.label}: {why}. Reassign the operation before approval"))

    unique = list(dict.fromkeys(m.name for m in planned))
    if req.tightest_band is not None:
        b = req.tightest_band
        needed = b.value / 2
        holding = [m for m in dict.fromkeys(planned) if m.achievable_tolerance_mm <= needed]
        src = f"{b.source_label} (band {fmt(b.value)} mm)"
        if holding:
            items.append(
                Item(
                    "Tightest tolerance",
                    "ok",
                    [m.name for m in holding],
                    f"{src} needs capability ≤ {fmt(needed)} mm",
                    "none",
                )
            )
            best = min(m.achievable_tolerance_mm for m in holding)
            if best > b.value / 3:
                risks.append(
                    Risk(
                        "medium",
                        f"{src}: best planned capability {fmt(best)} mm leaves a thin margin; "
                        "expect a capability study (Cpk) on first-off parts",
                    )
                )
        else:
            capable_anywhere = [m.name for m in machines if m.is_available and m.achievable_tolerance_mm <= needed]
            hint = f" ({', '.join(capable_anywhere)} could, if added to the plan)" if capable_anywhere else ""
            items.append(
                Item(
                    "Tightest tolerance",
                    "tolerance",
                    [],
                    f"{src} needs capability ≤ {fmt(needed)} mm; no planned machine achieves it{hint}",
                    "change_design" if not capable_anywhere else "outsource",
                )
            )
    if req.finest_ra is not None:
        ra = req.finest_ra
        holding = [m for m in dict.fromkeys(planned) if m.achievable_ra_um <= ra.value]
        src = f"{ra.source_label} (Ra {fmt(ra.value)} µm)"
        if holding:
            items.append(Item("Finest surface finish", "ok", [m.name for m in holding], f"{src} achievable", "none"))
        else:
            items.append(
                Item(
                    "Finest surface finish",
                    "finish",
                    [],
                    f"{src} is finer than any planned machine achieves",
                    "change_design",
                )
            )

    planned_types = {o.operation_type for o in ops}
    for family, labels in req.needs.items():
        types, wording = NEEDED_OPS[family]
        if not planned_types & types:
            risks.append(Risk("high", f"The drawing calls for {', '.join(labels)} but the plan has no {wording}"))

    if fits := unresolved_fits(chars):
        risks.append(
            Risk(
                "medium",
                f"Limits aren't written for {', '.join(fits)}; fit limits aren't computed, so their tolerance "
                "capability wasn't checked. Enter the limits on the drawing analysis tab to include them",
            )
        )
    assumptions = [
        "Only engineer-confirmed or entered drawing values were used",
        "A machine holds a tolerance band when its achievable tolerance is ≤ half the band",
        "Capabilities come from the machine master; they aren't measured process capability",
        "Part length isn't compared with lathe length capacity: overall length isn't a reviewed drawing value yet",
        *sorted(notes),
    ]
    if req.max_diameter is None:
        assumptions.append("No confirmed diameter: swing capacity wasn't checked")
    if req.envelope is None:
        assumptions.append("No confirmed overall size: machining-centre travel wasn't checked")
    if req.tightest_band is None:
        assumptions.append("No confirmed toleranced dimension: tolerance capability wasn't checked")
    if req.finest_ra is None:
        assumptions.append("No confirmed surface finish: finish capability wasn't checked")

    blocking = any(i.result in BLOCKING for i in items)
    outsourced = any(i.result == "outsourced" for i in items)
    verdict = "not_feasible" if blocking else "feasible_with_outsourcing" if outsourced else "feasible"
    return FeasibilityResult(
        verdict=verdict,
        items=items,
        risks=risks,
        assumptions=assumptions,
        requirements=_requirements_dict(req),
        machines_used=unique,
    )


def _requirements_dict(req: PartRequirements) -> dict:
    def one(r):
        return None if r is None else {"value": fmt(r.value), "source_id": r.source_id, "source": r.source_label}

    return {
        "tightest_band_mm": one(req.tightest_band),
        "finest_ra_um": one(req.finest_ra),
        "max_diameter_mm": one(req.max_diameter),
        "envelope_mm": [fmt(d) for d in req.envelope] if req.envelope else None,
        "needs": req.needs,
    }
