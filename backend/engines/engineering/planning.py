"""Rule-based process plan generation by part family, and the checks a plan must pass before approval.

Setup and cycle times are never generated: they stay blank until an engineer enters them.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from engines.engineering.common import (
    MANUAL_OPS,
    VENDOR_OPS,
    Char,
    MachineCap,
    PartRequirements,
    fmt,
    part_requirements,
)
from engines.engineering.feasibility import envelope_problem

TEMPLATES: dict[str, list[tuple[str, str]]] = {
    "shaft": [
        ("sawing", "Cut bar to length"),
        ("turning", "Rough turn"),
        ("turning", "Finish turn"),
        ("milling", "Mill keyways / flats"),
        ("cylindrical_grinding", "Grind bearing journals"),
        ("deburring", "Deburr"),
        ("inspection", "Final inspection"),
    ],
    "flange": [
        ("sawing", "Cut bar to length"),
        ("turning", "Op 1: face, turn OD, rough bore"),
        ("boring", "Op 2: face, finish bore"),
        ("drilling", "Drill bolt holes"),
        ("deburring", "Deburr"),
        ("inspection", "Final inspection"),
    ],
    "housing": [
        ("milling", "Square block, mill faces"),
        ("boring", "Bore main features"),
        ("drilling", "Drill ports and holes"),
        ("tapping", "Tap threads"),
        ("deburring", "Deburr"),
        ("inspection", "Final inspection"),
    ],
    "bracket": [
        ("sawing", "Cut plate blank"),
        ("milling", "Mill profile and faces"),
        ("drilling", "Drill holes"),
        ("deburring", "Deburr"),
        ("inspection", "Final inspection"),
    ],
    "bush": [("turning", "Turn OD and face"), ("boring", "Bore ID, chamfers"), ("inspection", "Final inspection")],
    "other": [("turning", "Primary machining"), ("deburring", "Deburr"), ("inspection", "Final inspection")],
}
TURNED = frozenset({"shaft", "flange", "bush", "other"})


@dataclass
class GeneratedOp:
    sequence: int
    operation_type: str
    description: str
    machine_id: str | None
    is_outsourced: bool
    reason: str  # why this op is here and why this machine


@dataclass
class GeneratedPlan:
    operations: list[GeneratedOp]
    assumptions: list[str]
    risks: list[str] = field(default_factory=list)


def _pick_machine(op_type: str, machines: list[MachineCap], req: PartRequirements, finishing: bool) -> tuple:
    notes: set[str] = set()
    candidates = [
        m
        for m in machines
        if m.is_available and op_type in m.operations and envelope_problem(m, op_type, req, notes) is None
    ]
    if not candidates:
        return None, "no available machine supports it within the part envelope"
    if finishing and req.tightest_band is not None:
        holding = [m for m in candidates if m.achievable_tolerance_mm <= req.tightest_band.value / 2]
        if holding:
            best = min(holding, key=lambda m: (m.achievable_tolerance_mm, m.name))
            return best, f"{best.name}: holds the {fmt(req.tightest_band.value)} mm band"
    best = sorted(candidates, key=lambda m: m.name)[0]
    return best, f"{best.name}: first available capable machine"


def generate(family: str, machines: list[MachineCap], chars: list[Char]) -> GeneratedPlan:
    req = part_requirements(chars)
    steps = list(TEMPLATES.get(family, TEMPLATES["other"]))
    reasons = {i: f"{family.capitalize()} template" for i in range(len(steps))}
    types = {t for t, _ in steps}

    def insert_before(kinds: set[str], step: tuple[str, str], reason: str) -> None:
        at = next((i for i, (t, _) in enumerate(steps) if t in kinds), len(steps))
        steps.insert(at, step)
        for i in sorted(reasons, reverse=True):
            if i >= at:
                reasons[i + 1] = reasons.pop(i)
        reasons[at] = reason

    if "thread" in req.needs and not types & {"threading", "tapping"}:
        kind = "threading" if family in TURNED else "tapping"
        insert_before({"deburring", "inspection"}, (kind, "Cut threads"), f"Drawing: {', '.join(req.needs['thread'])}")
    if "heat_treatment" in req.needs and "heat_treatment" not in types:
        insert_before(
            {"cylindrical_grinding", "deburring", "inspection"},
            ("heat_treatment", "Heat treatment (vendor)"),
            f"Drawing: {', '.join(req.needs['heat_treatment'])}",
        )
    if "plating" in req.needs and not types & {"plating", "painting", "anodising"}:
        insert_before({"inspection"}, ("plating", "Coating (vendor)"), f"Drawing: {', '.join(req.needs['plating'])}")
    if "cylindrical_grinding" in types and req.tightest_band is None and req.finest_ra is None:
        reasons[next(i for i, (t, _) in enumerate(steps) if t == "cylindrical_grinding")] += (
            " (no confirmed tolerance or finish yet shows grinding is needed)"
        )

    finishing_index = max(
        (i for i, (t, _) in enumerate(steps) if t not in MANUAL_OPS and t not in VENDOR_OPS), default=-1
    )
    ops: list[GeneratedOp] = []
    risks: list[str] = []
    for i, (op_type, description) in enumerate(steps):
        machine, why = None, ""
        if op_type not in MANUAL_OPS and op_type not in VENDOR_OPS:
            machine, why = _pick_machine(op_type, machines, req, finishing=i == finishing_index)
            if machine is None:
                risks.append(f"{(i + 1) * 10} {op_type.replace('_', ' ')}: {why}")
        ops.append(
            GeneratedOp(
                sequence=(i + 1) * 10,
                operation_type=op_type,
                description=description,
                machine_id=machine.id if machine else None,
                is_outsourced=op_type in VENDOR_OPS,
                reason="; ".join(x for x in (reasons[i], why) if x),
            )
        )
    return GeneratedPlan(
        operations=ops,
        assumptions=[
            f"Operation sequence from the {family} template, extended for confirmed threads, heat treatment "
            "and coatings",
            "Setup and cycle times are left blank for the engineer; they are never estimated by the system",
            "Machines are picked from available machines whose capability and envelope fit; the finishing "
            "operation prefers a machine that holds the tightest band",
        ],
        risks=risks,
    )


@dataclass(frozen=True)
class OpForApproval:
    sequence: int
    operation_type: str
    machine_id: str | None
    is_outsourced: bool
    setup_minutes: Decimal | None
    cycle_minutes: Decimal | None


def approval_problems(ops: list[OpForApproval], machine_ids: set[str]) -> list[str]:
    """Everything that blocks approval. Manual and vendor operations don't need machine times."""
    problems: list[str] = []
    if not ops:
        return ["The plan has no operations"]
    seen: set[int] = set()
    for op in ops:
        if op.sequence in seen:
            problems.append(f"Sequence {op.sequence} is used twice")
        seen.add(op.sequence)
        if op.is_outsourced or op.operation_type in VENDOR_OPS or op.operation_type in MANUAL_OPS:
            continue
        if not op.machine_id:
            problems.append(f"{op.sequence}: assign a machine")
        elif op.machine_id not in machine_ids:
            problems.append(f"{op.sequence}: the assigned machine no longer exists")
        if op.setup_minutes is None:
            problems.append(f"{op.sequence}: enter the setup time")
        if op.cycle_minutes is None or op.cycle_minutes <= 0:
            problems.append(f"{op.sequence}: enter a cycle time above 0")
    return problems
