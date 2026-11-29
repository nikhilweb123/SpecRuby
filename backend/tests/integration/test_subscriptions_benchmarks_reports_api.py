"""Subscriptions, benchmarking and report workflows through the API."""

import csv
import io
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.modules.quotations.models import Quotation
from app.modules.rfqs.models import Rfq
from app.modules.subscriptions.models import Subscription
from tests.integration.commercial_helpers import API, approved_estimate, machine, ok, platform_admin, quotable
from tests.integration.conftest import make_customer, make_rfq

pytestmark = pytest.mark.integration


def org_id(s):
    return ok(s.get(f"{API}/auth/me"))["organization"]["id"]


def sub(s):
    return ok(s.get(f"{API}/subscription"))


# ── Subscriptions ───────────────────────────────────────────────────────────
def expire(db, organization_id, days):
    db.execute(
        update(Subscription)
        .where(Subscription.organization_id == organization_id)
        .values(period_end=datetime.now(UTC) - timedelta(days=days))
    )
    db.commit()


def test_expiry_blocks_new_work_after_the_grace_period_and_renewal_restores_it(register, db):
    owner = register(company="Tenant")
    staff = platform_admin(register, db)
    customer = make_customer(owner)
    rfq = make_rfq(owner, customer["id"])
    oid = org_id(owner)
    expire(db, oid, 3)  # inside the 7-day grace
    make_rfq(owner, customer["id"])
    expire(db, oid, 8)
    assert sub(owner)["effective_status"] == "expired"
    new_rfq = {
        "customer_id": customer["id"],
        "part_name": "Blocked part",
        "part_number": "y",
        "quantities": [1],
        "due_date": "2026-12-31",
    }
    for response in (
        owner.post(f"{API}/rfqs", json=new_rfq),
        owner.post(f"{API}/rfqs/{rfq['id']}/analysis", json={}),
        owner.post(f"{API}/invitations", json={"email": "a@x.example.com", "full_name": "Ab", "role": "viewer"}),
    ):
        assert response.status_code == 403 and response.json()["error"]["code"] == "SUBSCRIPTION_INACTIVE"
    ok(owner.get(f"{API}/rfqs/{rfq['id']}"))  # existing work stays readable and editable
    ok(owner.patch(f"{API}/rfqs/{rfq['id']}", json={"notes": "still works"}))

    renewal = {"expected_period_end": sub(owner)["period_end"], "payment_reference": "NEFT 1234"}
    assert owner.post(f"{API}/admin/organizations/{oid}/renew", json=renewal).status_code == 403
    before = sub(owner)["balance"]
    ok(staff.post(f"{API}/admin/organizations/{oid}/renew", json=renewal), 204)
    again = staff.post(f"{API}/admin/organizations/{oid}/renew", json=renewal)
    assert again.status_code == 409 and again.json()["error"]["code"] == "ALREADY_RENEWED"
    after = sub(owner)
    assert after["balance"] == before + 200 and after["effective_status"] == "active"  # credits granted once
    make_rfq(owner, customer["id"])
    assert any(a["action"] == "renew" and "NEFT 1234" in a["detail"] for a in ok(owner.get(f"{API}/audit")))

    cancel = {"status": "cancelled", "note": "Customer asked"}
    ok(staff.post(f"{API}/admin/organizations/{oid}/subscription-status", json=cancel), 204)
    assert owner.post(f"{API}/rfqs", json=new_rfq).json()["error"]["code"] == "SUBSCRIPTION_INACTIVE"


def test_upgrade_and_downgrade_requests(register, invite_member, db):
    owner = register(company="Tenant")
    staff = platform_admin(register, db)
    admin = invite_member(owner, "org_admin")
    url = f"{API}/subscription/change-requests"
    assert admin.post(url, json={"plan_code": "growth"}).status_code == 403  # billing is the owner's
    assert owner.post(url, json={"plan_code": "starter"}).json()["error"]["code"] == "SAME_PLAN"
    request = ok(owner.post(url, json={"plan_code": "growth", "note": "More users"}), 201)
    assert owner.post(url, json={"plan_code": "enterprise"}).json()["error"]["code"] == "REQUEST_PENDING"
    assert sub(owner)["plan"]["code"] == "starter"  # nothing changes until approved
    assert sub(owner)["pending_request"]["to_plan"] == "growth"
    assert [r["id"] for r in ok(staff.get(f"{API}/admin/plan-requests"))] == [request["id"]]
    decide = f"{API}/admin/plan-requests/{request['id']}/decide"
    assert owner.post(decide, json={"approve": True}).status_code == 403
    assert ok(staff.post(decide, json={"approve": True}))["status"] == "approved"
    assert sub(owner)["plan"]["code"] == "growth" and sub(owner)["pending_request"] is None
    assert staff.post(decide, json={"approve": False}).json()["error"]["code"] == "NOT_PENDING"

    # Downgrading below the seats in use is refused and the request stays pending.
    for n in range(3):
        invite_member(owner, "viewer", f"v{n}@tenant.example.com")
    down = ok(owner.post(url, json={"plan_code": "starter"}), 201)
    r = staff.post(f"{API}/admin/plan-requests/{down['id']}/decide", json={"approve": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "TOO_MANY_USERS"
    assert sub(owner)["pending_request"]["id"] == down["id"] and sub(owner)["plan"]["code"] == "growth"
    ok(owner.delete(f"{url}/{down['id']}"), 204)
    assert sub(owner)["pending_request"] is None


def test_referrals_summary(register):
    a = register(company="Referrer")
    code = ok(a.get(f"{API}/auth/me"))["organization"]["referral_code"]
    register(company="Referred", referral_code=code)
    assert sub(a)["referrals"] == {"referred_organizations": 1, "credits_earned": 50}


# ── Benchmarks ──────────────────────────────────────────────────────────────
CSV = """category,city,item,route,unit,low,typical,high
machine,Pune,CNC turning centre,series,per_hour,500,650,800
machine,Pune,CNC turning centre,prototype,per_hour,900,1000,1100
material,Pune,EN8,,per_kg,60,70,75
machine,Chennai,CNC turning centre,series,per_hour,100,110,120
"""


def dataset(staff, name="Demo 2026", publish=True, text=CSV, **over):
    body = {"name": name, "source": "Synthetic test data", "collected_on": "2026-10-01", "is_demo": True, **over}
    d = ok(staff.post(f"{API}/admin/benchmark-datasets", json=body), 201)
    ok(staff.post(f"{API}/admin/benchmark-datasets/{d['id']}/import", files={"file": ("b.csv", text, "text/csv")}))
    if publish:
        ok(staff.post(f"{API}/admin/benchmark-datasets/{d['id']}/publish"))
    return d


def test_dataset_lifecycle_and_access(register, db):
    owner = register(company="Tenant")
    staff = platform_admin(register, db)
    assert owner.get(f"{API}/admin/benchmark-datasets").status_code == 403
    assert owner.post(f"{API}/admin/benchmark-datasets", json={}).status_code == 403
    draft = dataset(staff, publish=False)
    assert ok(owner.get(f"{API}/benchmarks/datasets")) == []  # drafts are invisible to tenants
    assert owner.get(f"{API}/benchmarks/datasets/{draft['id']}/rates").status_code == 404
    base = f"{API}/admin/benchmark-datasets/{draft['id']}"
    ok(staff.post(f"{base}/publish"))
    listed = ok(owner.get(f"{API}/benchmarks/datasets"))
    assert listed[0]["is_demo"] is True and listed[0]["row_count"] == 4
    assert ok(owner.get(f"{API}/benchmarks/datasets/{draft['id']}/cities")) == ["Chennai", "Pune"]
    rows = ok(owner.get(f"{API}/benchmarks/datasets/{draft['id']}/rates", params={"city": "pune", "q": "turning"}))
    assert len(rows) == 2
    frozen = staff.post(f"{base}/import", files={"file": ("b.csv", CSV, "text/csv")})
    assert frozen.status_code == 409 and staff.delete(base).status_code == 409
    ok(staff.post(f"{base}/retire"))
    assert ok(owner.get(f"{API}/benchmarks/datasets")) == []
    empty = ok(
        staff.post(
            f"{API}/admin/benchmark-datasets", json={"name": "Empty", "source": "none", "collected_on": "2026-01-01"}
        ),
        201,
    )
    assert staff.post(f"{API}/admin/benchmark-datasets/{empty['id']}/publish").status_code == 409


def test_estimate_comparison_matches_exactly_and_reports_gaps(register, db):
    owner = register(company="Tenant")
    staff = platform_admin(register, db)
    rfq = make_rfq(owner, make_customer(owner)["id"])
    estimate = approved_estimate(owner, rfq["id"], machine(owner, rate="850"), [500])
    url = f"{API}/estimates/{estimate['id']}/benchmark"
    assert owner.get(url, params={"city": "Pune"}).json()["error"]["code"] == "NO_BENCHMARK_DATA"
    dataset(staff)
    result = ok(owner.get(url, params={"city": " pune ", "route": "series"}))
    lines = {x["category"]: x for x in result["lines"]}
    turning = lines["machine"]
    assert (turning["value"], turning["position"], turning["typical"]) == ("850.00", "above", "650.00")
    assert (turning["difference"], turning["difference_pct"]) == ("200.00", "30.77")
    # The material was typed in (no master), so there is no grade to match: not guessed from the description.
    assert lines["material"]["position"] == "no_benchmark" and result["matched"] == 1
    assert result["dataset"]["is_demo"] is True
    assert ok(owner.get(url, params={"city": "Pune", "route": "prototype"}))["lines"][1]["position"] == "below"
    assert ok(owner.get(url, params={"city": "Delhi"}))["matched"] == 0


# ── Reports ─────────────────────────────────────────────────────────────────
def test_reports_match_hand_checked_fixtures(register, db):
    s = register(company="Tenant")
    kaveri = make_customer(s, "KDS", "Kaveri")
    other = make_customer(s, "OTH", '=HYPERLINK("x")')
    quotes = []
    for customer, outcome, created_days_ago in ((kaveri, "accepted", 4), (kaveri, "rejected", 2), (other, None, 10)):
        rfq, estimate, _, _ = quotable(s, quantities=[500], customer=customer, part_number="FL-2290")
        q = ok(s.post(f"{API}/rfqs/{rfq['id']}/quotations", json={"estimate_id": estimate["id"]}), 201)
        ok(s.post(f"{API}/quotations/{q['id']}/send"))
        if outcome:
            ok(s.post(f"{API}/quotations/{q['id']}/outcome", json={"outcome": outcome}))
        db.execute(
            update(Rfq)
            .where(Rfq.id == rfq["id"])
            .values(created_at=datetime.now(UTC) - timedelta(days=created_days_ago))
        )
        db.commit()
        quotes.append(q)
    # a draft revision must not appear anywhere
    ok(s.post(f"{API}/quotations/{quotes[2]['id']}/revise"), 201)
    assert db.scalar(select(Quotation.id).where(Quotation.status == "draft"))

    unit = "184186.20"  # 500 × 312.18 + 18% GST, as in the quotation tests
    wl = ok(s.get(f"{API}/reports/win-loss"))
    assert wl["summary"] == {
        "quoted": 3,
        "won": 1,
        "lost": 1,
        "open": 1,
        "expired": 0,
        "win_rate_pct": "50.00",
        "quoted_value": "552558.60",
        "won_value": unit,
    }
    kaveri_row = next(r for r in wl["rows"] if r["customer"] == "Kaveri")
    assert (kaveri_row["quoted"], kaveri_row["quoted_value"]) == (2, "368372.40")

    value = ok(s.get(f"{API}/reports/quoted-value"))
    assert value["rows"] == [{"month": datetime.now(UTC).strftime("%Y-%m"), **wl["summary"]}]
    tomorrow = str(date.today() + timedelta(days=2))
    assert ok(s.get(f"{API}/reports/quoted-value", params={"from": tomorrow}))["rows"] == []
    assert s.get(f"{API}/reports/win-loss", params={"from": tomorrow, "to": "2020-01-01"}).status_code == 422

    turnaround = ok(s.get(f"{API}/reports/turnaround"))
    summary = turnaround["summary"]
    assert (summary["count"], summary["median"], summary["minimum"], summary["maximum"]) == (3, "4.00", "2.00", "10.00")
    assert summary["average"] == "5.33" and summary["on_time"] == 3

    history = ok(s.get(f"{API}/reports/part-history", params={"part_number": " fl-2290 "}))
    assert history["summary"]["entries"] == 3 and sum(r["accepted"] for r in history["rows"]) == 1
    assert ok(s.get(f"{API}/reports/part-numbers")) == ["FL-2290"]

    export = s.get(f"{API}/reports/win-loss", params={"format": "csv"})
    assert export.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(export.content.decode("utf-8-sig"))))
    assert {r["customer"] for r in rows} == {"Kaveri", '\'=HYPERLINK("x")'}
    assert any(a["entity_type"] == "report" and a["action"] == "export" for a in ok(s.get(f"{API}/audit")))


def test_platform_analytics_is_for_operators_only(register, db):
    owner = register(company="Tenant")
    staff = platform_admin(register, db)
    assert owner.get(f"{API}/admin/analytics").status_code == 403
    data = ok(staff.get(f"{API}/admin/analytics"))
    assert data["organizations_by_status"] == {"active": 2} and data["subscriptions_by_plan"] == {"starter": 2}
    assert data["credits_used_last_30_days"] == 0 and data["quotations_sent_last_30_days"] == 0
