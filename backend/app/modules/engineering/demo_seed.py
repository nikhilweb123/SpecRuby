"""Demo gauges, plus engineer-reviewed plans, feasibility, quality plans and VA/VE built through the real services.

The story: an engineer reviewed the drawings of the RFQs that are already costed (1, 2, 4), confirming the clear
readings and leaving low-confidence ones pending. Everything else is computed by the engines from those values.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.analysis.models import PartCharacteristic
from app.modules.costing.demo_seed import MACHINE, PROCESS, TOOL
from app.modules.costing.models import Gauge
from app.modules.engineering import service
from app.modules.engineering.schemas import OperationIn, PlanUpdate, ToolRef
from app.modules.identity.deps import AuthContext
from app.modules.rfqs.models import Rfq


def GAUGE(n: int) -> uuid.UUID:  # noqa: N802 - mirrors MACHINE/TOOL helpers
    return uuid.UUID(f"75000000-0000-4000-8000-{n:012d}")


# (n, name, type, size, in stock)
GAUGES = [
    (1, "Ø40 H7 plug gauge (GO/NO-GO)", "plug", "Ø40 H7", True),
    (2, "Ø35 k6 snap gauge", "snap", "Ø35 k6", True),
    (3, "Ø35 H7 plug gauge (GO/NO-GO)", "plug", "Ø35 H7", True),
    (4, "Ø45 r6 snap gauge", "snap", "Ø45 r6", False),
    (5, "Micrometer 25–50 mm", "micrometer", "", True),
    (6, "Vernier caliper 0–150 mm", "caliper", "", True),
    (7, "Surface roughness tester", "roughness_tester", "", True),
    (8, "Hardness tester (HRC)", "hardness_tester", "", True),
    (9, "Coating thickness gauge", "coating_gauge", "", True),
]


def _op(seq, kind, desc, machine=None, setup=None, cycle=None, tools=(), process=None, outsourced=False):
    return OperationIn(
        sequence=seq,
        operation_type=kind,
        description=desc,
        machine_id=MACHINE(machine) if machine else None,
        process_id=PROCESS(process) if process else None,
        setup_minutes=setup,
        cycle_minutes=cycle,
        is_outsourced=outsourced,
        tools=[ToolRef(tool_id=TOOL(t), name=n) if isinstance(t, int) else ToolRef(name=t) for t, n in tools],
        reason="Demo plan entered by engineer",
    )


PLANS = {
    1: [
        _op(10, "sawing", "Saw Ø118 EN8 bar to 33.2 mm", 5, "10", "1.5", [("Bimetal bandsaw blade 27 mm", "")]),
        _op(20, "turning", "Op 1: face, turn OD Ø114, rough bore", 1, "45", "7.5", [(1, "CNMG 120408 insert")]),
        _op(
            30,
            "boring",
            "Op 2: face to 28 ±0.05, finish bore Ø40 H7 Ra 1.6",
            1,
            "30",
            "5.5",
            [(2, "VBMT 160404 finishing insert")],
        ),
        _op(40, "drilling", "Drill 4 × Ø11 on PCD Ø90", 3, "5", "2.5", [(3, "Ø11 HSS-Co drill")]),
        _op(50, "deburring", "Deburr, break edges 0.5 × 45°", None, "0", "1", [("Deburring tool", "")]),
        _op(60, "plating", "Zinc plating 8–12 µm + yellow passivation (vendor)", process=1, outsourced=True),
        _op(70, "inspection", "Final inspection and packing"),
    ],
    2: [
        _op(10, "turning", "Rough and semi-finish turn forged preform", 1, "60", "14", [(1, "CNMG 120408 insert")]),
        _op(20, "milling", "Mill keyway 10 × 5", 3, "30", "4", [(6, "Ø10 carbide end mill")]),
        _op(30, "heat_treatment", "Case carburise, harden & temper (vendor)", process=2, outsourced=True),
        _op(
            40,
            "cylindrical_grinding",
            "Grind bearing journals Ø35 k6, Ra 0.4",
            4,
            "30",
            "9",
            [(4, "Grinding wheel A60")],
        ),
        _op(50, "inspection", "Final inspection, PPAP sample"),
    ],
    4: [
        _op(10, "turning", "Turn OD Ø45 r6, face to length", 2, "40", "4", [(5, "DCMT 11T304 insert")]),
        _op(20, "boring", "Bore Ø35 H7, chamfers", 2, "20", "3.2", [("Boring bar S12M", "")]),
        _op(30, "inspection", "Final inspection"),
    ],
}


def seed_gauges(db: Session, org_id: uuid.UUID) -> None:
    for n, name, kind, size, stock in GAUGES:
        db.add(Gauge(id=GAUGE(n), organization_id=org_id, name=name, gauge_type=kind, size=size, in_stock=stock))
    db.flush()


def _review(db: Session, org_id: uuid.UUID, rfq_id: uuid.UUID, engineer_id: uuid.UUID) -> None:
    """The engineer confirms the clear readings; low-confidence ones stay pending (never confirmed blindly)."""
    for c in db.scalars(
        select(PartCharacteristic).where(
            PartCharacteristic.organization_id == org_id,
            PartCharacteristic.rfq_id == rfq_id,
            PartCharacteristic.review_status == "pending",
        )
    ):
        if c.confidence >= 0.8 and c.provenance == "extracted":
            c.review_status, c.reviewed_by, c.reviewed_at = "confirmed", engineer_id, datetime.now(UTC)
    db.flush()


def seed_engineering(db: Session, org_id: uuid.UUID, engineer, rfq_id) -> dict[int, str]:
    ctx = AuthContext(user=engineer, organization_id=org_id, role="engineer", ip=None, request_id=None)
    verdicts = {}
    for n, ops in PLANS.items():
        rfq = db.get(Rfq, rfq_id(n))
        final_status = rfq.status
        rfq.status = "approved" if final_status in ("won", "lost", "cancelled") else final_status
        _review(db, org_id, rfq.id, engineer.id)
        plan = service.generate_plan(db, ctx, rfq.id)
        service.update_plan(db, ctx, plan.id, PlanUpdate(operations=ops, notes="Demo plan"))
        service.approve_plan(db, ctx, plan.id, "Demo approval")
        report = service.run_feasibility(db, ctx, rfq.id)
        note = "Demo: agreed with the customer" if report.verdict == "not_feasible" else ""
        service.approve_feasibility(db, ctx, report.id, note)
        verdicts[n] = report.verdict
        quality = service.generate_quality(db, ctx, rfq.id)
        service.approve_quality(db, ctx, quality.id, "")
        if n == 2:
            service.generate_vave(db, ctx, rfq.id)
        rfq.status = final_status
    db.flush()
    return verdicts
