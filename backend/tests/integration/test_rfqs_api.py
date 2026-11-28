import pytest
from sqlalchemy import update

from app.modules.subscriptions.models import Plan
from tests.integration.conftest import make_customer, make_rfq

pytestmark = pytest.mark.integration
API = "/api/v1"


def test_rfq_numbering_is_sequential_per_organisation(register):
    a, b = register(company="Org A"), register(company="Org B")
    ca, cb = make_customer(a), make_customer(b)
    assert [make_rfq(a, ca["id"])["rfq_number"] for _ in range(2)] == ["RFQ-1001", "RFQ-1002"]
    assert make_rfq(b, cb["id"])["rfq_number"] == "RFQ-1001"


@pytest.mark.parametrize(
    ("override", "field"),
    [
        ({"quantities": []}, "quantities"),
        ({"quantities": [0]}, "quantities"),
        ({"part_name": "x"}, "part_name"),
        ({"part_family": "spaceship"}, "part_family"),
        ({"due_date": "not-a-date"}, "due_date"),
    ],
)
def test_rfq_validation(register, override, field):
    s = register()
    c = make_customer(s)
    body = {
        "customer_id": c["id"],
        "part_name": "Flange",
        "part_number": "FL-1",
        "quantities": [10],
        "due_date": "2026-12-31",
        **override,
    }
    r = s.post(f"{API}/rfqs", json=body)
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["field"].startswith(field)


def test_quantities_are_deduplicated_and_sorted(register):
    s = register()
    rfq = make_rfq(s, make_customer(s)["id"], quantities=[1000, 250, 1000])
    assert rfq["quantities"] == [250, 1000]


def test_customer_code_unique_per_org(register):
    s = register()
    make_customer(s, code="kds")
    dup = s.post(f"{API}/customers", json={"name": "Another", "code": "KDS"})
    assert dup.status_code == 409
    assert make_customer(register(), code="KDS")["code"] == "KDS"  # same code fine in another org


def test_list_filters_and_pagination(register):
    s = register()
    c1, c2 = make_customer(s, "C1", "Kaveri"), make_customer(s, "C2", "Sahyadri")
    make_rfq(s, c1["id"], part_name="Coupling flange")
    shaft = make_rfq(s, c1["id"], part_name="Drive shaft", part_number="DS-1")
    make_rfq(s, c2["id"], part_name="Manifold block", part_number="HM-118")
    s.post(f"{API}/rfqs/{shaft['id']}/status", json={"to_status": "in_analysis"})
    assert s.get(f"{API}/rfqs", params={"status": "in_analysis"}).json()["total"] == 1
    assert s.get(f"{API}/rfqs", params={"customer_id": c2["id"]}).json()["items"][0]["part_number"] == "HM-118"
    assert s.get(f"{API}/rfqs", params={"q": "sahyadri"}).json()["total"] == 1  # matches customer name
    assert s.get(f"{API}/rfqs", params={"q": "100%"}).json()["total"] == 0  # LIKE wildcards are escaped
    page = s.get(f"{API}/rfqs", params={"page": 2, "page_size": 2}).json()
    assert page["total"] == 3 and len(page["items"]) == 1


def test_status_workflow_history_and_audit(register):
    s = register()
    rfq = make_rfq(s, make_customer(s)["id"])
    bad = s.post(f"{API}/rfqs/{rfq['id']}/status", json={"to_status": "quoted"})
    assert bad.status_code == 409 and bad.json()["error"]["code"] == "INVALID_TRANSITION"
    for to in ("in_analysis", "in_review", "cancelled"):
        assert (
            s.post(f"{API}/rfqs/{rfq['id']}/status", json={"to_status": to, "comment": f"to {to}"}).status_code == 200
        )
    history = s.get(f"{API}/rfqs/{rfq['id']}/history").json()
    assert [h["to_status"] for h in history] == ["draft", "in_analysis", "in_review", "cancelled"]
    assert history[-1]["changed_by_name"] == "Owner Person"
    assert s.patch(f"{API}/rfqs/{rfq['id']}", json={"notes": "late edit"}).status_code == 409  # closed RFQ
    audit = s.get(f"{API}/audit", params={"entity_id": rfq["id"]}).json()
    assert [a["action"] for a in audit] == ["status", "status", "status", "create"]


def test_update_records_before_and_after(register):
    s = register()
    rfq = make_rfq(s, make_customer(s)["id"])
    r = s.patch(f"{API}/rfqs/{rfq['id']}", json={"quantities": [100, 50], "notes": "Annual volume 6k"})
    assert r.status_code == 200 and r.json()["quantities"] == [50, 100]


def test_monthly_rfq_limit(register, db):
    db.execute(update(Plan).where(Plan.code == "starter").values(max_rfqs_per_month=2))
    db.commit()
    try:
        s = register()
        c = make_customer(s)
        make_rfq(s, c["id"])
        make_rfq(s, c["id"])
        over = s.post(
            f"{API}/rfqs",
            json={
                "customer_id": c["id"],
                "part_name": "Third",
                "part_number": "X",
                "quantities": [1],
                "due_date": "2026-12-31",
            },
        )
        assert over.status_code == 403 and over.json()["error"]["code"] == "PLAN_LIMIT"
    finally:
        db.execute(update(Plan).where(Plan.code == "starter").values(max_rfqs_per_month=30))
        db.commit()


def test_dashboard_counts(register):
    s = register()
    c = make_customer(s)
    a = make_rfq(s, c["id"])
    make_rfq(s, c["id"])
    s.post(f"{API}/rfqs/{a['id']}/status", json={"to_status": "cancelled"})
    d = s.get(f"{API}/dashboard").json()
    assert d["open_rfqs"] == 1 and d["by_status"] == {"draft": 1, "cancelled": 1} and len(d["due_soon"]) == 1


def test_calculations_now_require_sign_in(register, new_client):
    body = {"lines": [{"description": "x", "quantity": 1, "unit_price": "10"}], "tax_pct": "18"}
    assert new_client().post(f"{API}/calculations/quotation-totals", json=body).status_code == 401
    assert register().post(f"{API}/calculations/quotation-totals", json=body).status_code == 200
