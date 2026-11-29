"""Demo masters + estimates for `seed-demo`. All rates are illustrative demo values, not market prices.

Ids are fixed so the browser demo modules (process plans) refer to the same machines.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal as D

from sqlalchemy.orm import Session

from app.modules.costing import service
from app.modules.costing.models import (
    CuttingTool,
    Machine,
    MachineRate,
    Material,
    MaterialRate,
    ProcessRate,
    SecondaryProcess,
)
from app.modules.costing.schemas import EstimateRequest
from app.modules.identity.deps import AuthContext


def _id(prefix: int, n: int) -> uuid.UUID:
    return uuid.UUID(f"{prefix:08d}-0000-4000-8000-{n:012d}")


def MACHINE(n: int) -> uuid.UUID:  # noqa: N802
    return _id(70000000, n)


def MATERIAL(n: int) -> uuid.UUID:  # noqa: N802
    return _id(71000000, n)


def PROCESS(n: int) -> uuid.UUID:  # noqa: N802
    return _id(72000000, n)


def TOOL(n: int) -> uuid.UUID:  # noqa: N802
    return _id(73000000, n)


# (n, name, type, make, model, max_dia, max_len, travel xyz, tol, ra, operations, rate, labour, available)
MACHINES = [
    (
        1,
        "LT-1 CNC Lathe",
        "CNC turning centre",
        "Demo Machine Tools",
        "TC-300",
        300,
        500,
        None,
        "0.01",
        "0.8",
        ["turning", "facing", "boring", "drilling", "grooving", "threading"],
        "650",
        "150",
        True,
    ),
    (
        2,
        "LT-2 CNC Bar Lathe",
        "CNC turning centre",
        "Demo Machine Tools",
        "TC-65B",
        65,
        300,
        None,
        "0.01",
        "1.6",
        ["turning", "facing", "boring", "drilling", "grooving", "threading"],
        "550",
        "150",
        True,
    ),
    (
        3,
        "VMC-1 Vertical Machining Centre",
        "Vertical machining centre",
        "Demo Machine Tools",
        "VM-850",
        None,
        None,
        (850, 500, 500),
        "0.01",
        "1.6",
        ["milling", "drilling", "tapping", "boring"],
        "900",
        "180",
        True,
    ),
    (
        4,
        "CG-1 Cylindrical Grinder",
        "Cylindrical grinder",
        "Demo Grinding Co",
        "CG-600",
        200,
        600,
        None,
        "0.003",
        "0.2",
        ["cylindrical_grinding"],
        "800",
        "180",
        True,
    ),
    (5, "BS-1 Bandsaw", "Bandsaw", "Demo Saws", "BS-330", 330, None, None, "0.5", "25", ["sawing"], "250", "120", True),
    (
        6,
        "HMC-1 Horizontal Machining Centre",
        "Horizontal machining centre",
        "Demo Machine Tools",
        "HM-630",
        None,
        None,
        (630, 630, 600),
        "0.008",
        "1.6",
        ["milling", "drilling", "tapping", "boring"],
        "1200",
        "200",
        False,
    ),
]
# (n, grade, standard, category, form, density, rate, scrap)
MATERIALS = [
    (1, "EN8 (080M40)", "BS 970", "Carbon steel", "bar", "7850", "78", "28"),
    (2, "20MnCr5", "EN 10084", "Case-hardening steel", "forging", "7850", "96", "28"),
    (3, "CuSn12", "EN 1982", "Bronze", "tube", "8800", "760", "480"),
    (4, "AL 6061-T6", "ASTM B221", "Aluminium", "plate", "2700", "310", "140"),
    (5, "EN AW-6082-T6", "EN 573", "Aluminium", "plate", "2700", "295", "140"),
    (6, "SS 304", "ASTM A276", "Stainless steel", "bar", "8000", "245", "90"),
]
# (n, name, category, basis, vendor, rate, minimum)
PROCESSES = [
    (1, "Zinc plating + yellow passivation", "plating", "per_kg", "Demo Platers", "18", "2500"),
    (2, "Case carburising, harden & temper", "heat_treatment", "per_kg", "Demo Heat Treaters", "45", "6000"),
    (3, "Packing (VCI bag + carton)", "packing", "per_piece", "", "4", None),
]
# (n, name, type, cost, parts per tool)
TOOLS = [
    (1, "CNMG 120408 insert", "Turning insert", "450", 60),
    (2, "VBMT 160404 finishing insert", "Turning insert", "380", 80),
    (3, "Ø11 HSS-Co drill", "Drill", "650", 400),
    (4, "Grinding wheel A60", "Grinding wheel", "4200", 3000),
    (5, "DCMT 11T304 insert", "Turning insert", "350", 90),
    (6, "Ø10 carbide end mill", "End mill", "1800", 500),
]


def seed_masters(db: Session, org_id: uuid.UUID, user_id: uuid.UUID) -> None:
    since = date.today() - timedelta(days=40)
    for n, name, mtype, make, model, dia, length, travel, tol, ra, ops, rate, labour, available in MACHINES:
        x, y, z = travel or (None, None, None)
        db.add(
            Machine(
                id=MACHINE(n),
                organization_id=org_id,
                name=name,
                machine_type=mtype,
                make=make,
                model=model,
                max_diameter_mm=dia,
                max_length_mm=length,
                travel_x_mm=x,
                travel_y_mm=y,
                travel_z_mm=z,
                achievable_tolerance_mm=D(tol),
                achievable_ra_um=D(ra),
                operations=ops,
                is_available=available,
            )
        )
        db.flush()
        db.add(
            MachineRate(
                organization_id=org_id,
                machine_id=MACHINE(n),
                hourly_rate=D(rate),
                labour_rate_per_hour=D(labour),
                effective_from=since,
                note="Demo rate",
                created_by=user_id,
            )
        )
    for n, grade, std, cat, form, density, rate, scrap in MATERIALS:
        db.add(
            Material(
                id=MATERIAL(n),
                organization_id=org_id,
                grade=grade,
                standard=std,
                category=cat,
                form=form,
                density_kg_m3=D(density),
            )
        )
        db.flush()
        db.add(
            MaterialRate(
                organization_id=org_id,
                material_id=MATERIAL(n),
                rate_per_kg=D(rate),
                scrap_rate_per_kg=D(scrap),
                effective_from=since,
                note="Demo rate",
                created_by=user_id,
            )
        )
    for n, name, cat, basis, vendor, rate, minimum in PROCESSES:
        db.add(
            SecondaryProcess(
                id=PROCESS(n), organization_id=org_id, name=name, category=cat, rate_basis=basis, vendor=vendor
            )
        )
        db.flush()
        db.add(
            ProcessRate(
                organization_id=org_id,
                process_id=PROCESS(n),
                rate=D(rate),
                minimum_charge=D(minimum) if minimum else None,
                effective_from=since,
                note="Demo rate",
                created_by=user_id,
            )
        )
    for n, name, ttype, cost, parts in TOOLS:
        db.add(
            CuttingTool(
                id=TOOL(n), organization_id=org_id, name=name, tool_type=ttype, unit_cost=D(cost), parts_per_tool=parts
            )
        )
    db.flush()


def _op(desc, machine, setup, cycle):
    return {"description": desc, "machine_id": str(MACHINE(machine)), "setup_minutes": setup, "cycle_minutes": cycle}


def _manual(desc, cycle):
    return {
        "description": desc,
        "machine_rate_per_hour": "0",
        "labour_rate_per_hour": "150",
        "setup_minutes": "0",
        "cycle_minutes": cycle,
    }


ESTIMATES = {
    1: {  # Coupling flange FL-2290 (process plan v1)
        "quantities": [500],
        "material": {
            "material_id": str(MATERIAL(1)),
            "gross_weight_kg": "2.85",
            "net_weight_kg": "1.10",
            "wastage_pct": "2",
        },
        "operations": [
            _op("10 Saw bar", 5, "10", "1.5"),
            _op("20 Turn op 1", 1, "45", "7.5"),
            _op("30 Bore op 2", 1, "30", "5.5"),
            _op("40 Drill 4×Ø11", 3, "5", "2.5"),
            _manual("50 Deburr", "1"),
        ],
        "tooling": [{"tool_id": str(TOOL(1))}, {"tool_id": str(TOOL(2))}, {"tool_id": str(TOOL(3))}],
        "secondary": [{"process_id": str(PROCESS(1)), "weight_kg": "1.10"}, {"process_id": str(PROCESS(3))}],
        "notes": "Demo estimate from process plan v1",
    },
    2: {  # Output drive shaft DS-4410
        "quantities": [1000, 2500],
        "material": {
            "material_id": str(MATERIAL(2)),
            "description": "20MnCr5 forged preform",
            "gross_weight_kg": "4.2",
            "net_weight_kg": "2.9",
            "wastage_pct": "0",
        },
        "operations": [
            _op("10 Turn preform", 1, "60", "14"),
            _op("20 Mill keyway", 3, "30", "4"),
            _op("40 Grind journals", 4, "30", "9"),
        ],
        "tooling": [{"tool_id": str(TOOL(1))}, {"tool_id": str(TOOL(6))}, {"tool_id": str(TOOL(4))}],
        "secondary": [{"process_id": str(PROCESS(2)), "weight_kg": "2.9"}, {"process_id": str(PROCESS(3))}],
        "notes": "Demo estimate from process plan v1",
    },
    4: {  # Pivot bush BU-77
        "quantities": [2000],
        "material": {
            "material_id": str(MATERIAL(3)),
            "gross_weight_kg": "0.42",
            "net_weight_kg": "0.21",
            "wastage_pct": "0",
        },
        "operations": [_op("10 Turn OD", 2, "40", "4"), _op("20 Bore ID", 2, "20", "3.2")],
        "tooling": [{"tool_id": str(TOOL(5))}],
        "secondary": [{"process_id": str(PROCESS(3))}],
        "notes": "Demo estimate from process plan v1",
    },
}


def seed_estimates(db: Session, org_id: uuid.UUID, engineer, rfq_id) -> dict[int, dict]:
    """Saves and approves the demo estimates through the real service (engine + snapshot + audit)."""
    ctx = AuthContext(user=engineer, organization_id=org_id, role="engineer", ip=None, request_id=None)
    prices = {}
    from app.modules.rfqs.models import Rfq

    for n, body in ESTIMATES.items():
        rfq = db.get(Rfq, rfq_id(n))
        final_status = rfq.status
        # In the demo's story the estimate was approved before the RFQ was won/closed: price it as it was then.
        rfq.status = "approved" if final_status in ("won", "lost", "cancelled") else final_status
        estimate = service.save_estimate(db, ctx, rfq_id(n), EstimateRequest(**body))
        service.approve(db, ctx, estimate.id)
        rfq.status = final_status
        prices[n] = estimate.result["results"][0]
    return prices
