"""Take an RFQ to `approved` through the real workflow (estimate, process plan, feasibility)."""

from datetime import date, timedelta

from sqlalchemy import select

from app.modules.identity.models import User
from tests.integration.conftest import make_customer, make_rfq

API = "/api/v1"


def ok(response, status: int | None = None):
    expected = (status,) if status else (200, 201, 202, 204)
    assert response.status_code in expected, (response.status_code, response.text)
    return None if response.status_code == 204 else response.json()


def machine(s, name="LT-1", machine_type="CNC turning centre", rate="600"):
    m = ok(
        s.post(
            f"{API}/machines",
            json={
                "name": name,
                "machine_type": machine_type,
                "operations": ["sawing", "turning", "facing", "boring", "drilling", "milling", "cylindrical_grinding"],
                "achievable_tolerance_mm": "0.003",
                "achievable_ra_um": "0.2",
                "max_diameter_mm": "300",
                "travel_x_mm": "500",
                "travel_y_mm": "400",
                "travel_z_mm": "400",
            },
        )
    )
    ok(
        s.post(
            f"{API}/machines/{m['id']}/rates",
            json={
                "hourly_rate": rate,
                "labour_rate_per_hour": "150",
                "effective_from": str(date.today() - timedelta(days=30)),
            },
        )
    )
    return m


def estimate_body(m, quantities, **over):
    body = {
        "quantities": quantities,
        "material": {"description": "EN8 bar", "rate_per_kg": "80", "gross_weight_kg": "2", "wastage_pct": "0"},
        "operations": [{"description": "Turn", "machine_id": m["id"], "setup_minutes": "60", "cycle_minutes": "6"}],
        "rejection_pct": "0",
        "overhead_pct": "10",
        "profit_pct": "20",
    }
    return {**body, **over}


def approved_estimate(s, rfq_id, m, quantities, **over):
    estimate = ok(s.post(f"{API}/rfqs/{rfq_id}/estimates", json=estimate_body(m, quantities, **over)))
    return ok(s.post(f"{API}/estimates/{estimate['id']}/approve"))


def approve_rfq(s, rfq_id, m):
    """Plan + feasibility approval, then walk the status workflow to `approved`."""
    plan = ok(s.post(f"{API}/rfqs/{rfq_id}/process-plans/generate"))
    operations = [
        {**o, "setup_minutes": "30", "cycle_minutes": "5", "machine_id": m["id"]}
        if o["operation_type"] not in ("deburring", "inspection")
        else o
        for o in plan["operations"]
    ]
    ok(s.put(f"{API}/process-plans/{plan['id']}", json={"operations": operations, "notes": ""}))
    ok(s.post(f"{API}/process-plans/{plan['id']}/approve", json={}))
    report = ok(s.post(f"{API}/rfqs/{rfq_id}/feasibility"))
    ok(s.post(f"{API}/feasibility/{report['id']}/approve", json={"note": "reviewed"}))
    for status in ("in_analysis", "in_review", "costed", "approved"):
        ok(s.post(f"{API}/rfqs/{rfq_id}/status", json={"to_status": status}))


def quotable(s, *, quantities=(500, 1000), customer=None, **rfq_fields):
    """An approved RFQ with an approved estimate. Returns (rfq, estimate, customer, machine)."""
    customer = customer or make_customer(s)
    rfq = make_rfq(s, customer["id"], part_family="shaft", quantities=list(quantities), **rfq_fields)
    ok(
        s.post(
            f"{API}/rfqs/{rfq['id']}/characteristics",
            json={
                "characteristic_type": "diameter",
                "label": "Journal",
                "nominal_value": "35",
                "unit": "mm",
                "upper_tol": "0.05",
                "lower_tol": "-0.05",
            },
        )
    )
    machines = ok(s.get(f"{API}/machines"))
    m = machines[0] if machines else machine(s)
    estimate = approved_estimate(s, rfq["id"], m, list(quantities))
    approve_rfq(s, rfq["id"], m)
    ok(s.patch(f"{API}/organization", json={"settings": {"gst_pct": "18", "quote_validity_days": 30}}))
    return rfq, estimate, customer, m


def platform_admin(register, db, email="staff@ops.example.com"):
    staff = register(company="SpecRuby Ops", email=email)
    user = db.scalar(select(User).where(User.email == email))
    user.is_platform_admin = True
    db.commit()
    return staff
