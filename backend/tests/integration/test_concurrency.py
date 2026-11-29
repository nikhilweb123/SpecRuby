"""Audit: limits, balances and numbering must hold when requests arrive at the same moment."""

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select, update

from app.modules.documents.demo_files import synthetic_dxf_with_text
from app.modules.subscriptions.models import CreditEntry, Plan, Subscription
from app.modules.subscriptions.service import credit_balance
from tests.integration.commercial_helpers import API, ok, quotable
from tests.integration.conftest import Session, make_customer, make_rfq

pytestmark = pytest.mark.integration


def together(new_client, session: Session, calls: list) -> list:
    """Fire every call at once, each on its own client (its own connection), and return the responses."""
    clients = [Session(new_client(), session.token) for _ in calls]
    gate = threading.Barrier(len(calls))

    def run(pair):
        client, call = pair
        gate.wait(timeout=60)
        return call(client)

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, zip(clients, calls, strict=True)))


@pytest.fixture
def slow_totals(monkeypatch):
    """Widen the window between "read the total" and "write", so a missing lock fails every time."""
    import time

    def slowed(function):
        def wrapper(*args, **kwargs):
            result = function(*args, **kwargs)
            time.sleep(0.4)
            return result

        return wrapper

    def apply(module, name):
        monkeypatch.setattr(module, name, slowed(getattr(module, name)))

    return apply


def test_credits_cannot_be_spent_twice(register, new_client, db, slow_totals, monkeypatch):
    from app.modules.analysis import service as analysis
    from app.modules.analysis.tasks import run_drawing_analysis

    s = register()
    customer = make_customer(s)
    rfqs = [make_rfq(s, customer["id"]) for _ in range(4)]
    for rfq in rfqs:
        ok(
            s.post(
                f"{API}/rfqs/{rfq['id']}/documents",
                data={"kind": "dxf"},
                files={"file": ("a.dxf", synthetic_dxf_with_text(["MATL: EN8"]), "image/vnd.dxf")},
            )
        )
    org_id = ok(s.get(f"{API}/auth/me"))["organization"]["id"]
    db.add(CreditEntry(organization_id=org_id, delta=-190, reason="admin_adjust", note="leave 10"))
    db.commit()
    monkeypatch.setattr(run_drawing_analysis, "delay", lambda *_: None)
    slow_totals(analysis, "credit_balance")
    calls = [lambda c, r=r: c.post(f"{API}/rfqs/{r['id']}/analysis", json={}) for r in rfqs]
    codes = sorted(r.status_code for r in together(new_client, s, calls))
    db.expire_all()
    assert credit_balance(db, org_id) >= 0, codes
    assert codes.count(202) == 1, codes


def test_monthly_rfq_limit_holds(register, new_client, db):
    s = register()
    customer = make_customer(s)
    plan = db.scalar(select(Plan).join(Subscription, Subscription.plan_id == Plan.id))
    original = plan.max_rfqs_per_month
    try:
        db.execute(update(Plan).where(Plan.id == plan.id).values(max_rfqs_per_month=2))
        db.commit()
        body = {
            "customer_id": customer["id"],
            "part_name": "Race part",
            "part_number": "R-1",
            "quantities": [1],
            "due_date": "2026-12-31",
        }
        responses = together(new_client, s, [lambda c: c.post(f"{API}/rfqs", json=body)] * 6)
        assert sum(r.status_code == 201 for r in responses) == 2, [r.status_code for r in responses]
        numbers = [r.json()["rfq_number"] for r in responses if r.status_code == 201]
        assert len(set(numbers)) == len(numbers)
    finally:  # plans are reference data kept between tests
        db.execute(update(Plan).where(Plan.id == plan.id).values(max_rfqs_per_month=original))
        db.commit()


def test_seat_limit_holds_for_simultaneous_invitations(register, new_client, slow_totals):
    from app.modules.subscriptions import service as subscriptions

    s = register()  # starter: 3 seats, 1 used by the owner
    slow_totals(subscriptions, "seats_in_use")
    calls = [
        lambda c, n=n: c.post(
            f"{API}/invitations", json={"email": f"p{n}@x.example.com", "full_name": f"P {n}", "role": "viewer"}
        )
        for n in range(6)
    ]
    responses = together(new_client, s, calls)
    assert sum(r.status_code == 201 for r in responses) == 2, [r.status_code for r in responses]


def test_one_quotation_can_only_be_issued_once_and_numbers_stay_unique(register, new_client):
    s = register()
    rfq, estimate, _, _ = quotable(s)
    body = {"estimate_id": estimate["id"]}
    create = [lambda c: c.post(f"{API}/rfqs/{rfq['id']}/quotations", json=body)] * 5
    created = together(new_client, s, create)
    assert [r.status_code for r in created] == [201] * 5, [r.text for r in created]
    assert len({r.json()["quote_number"] for r in created}) == 5
    quote = created[0].json()
    sent = together(new_client, s, [lambda c: c.post(f"{API}/quotations/{quote['id']}/send")] * 4)
    assert sorted(r.status_code for r in sent) == [200, 409, 409, 409], [r.text for r in sent]
    revised = together(new_client, s, [lambda c: c.post(f"{API}/quotations/{quote['id']}/revise")] * 4)
    assert sorted(r.status_code for r in revised) == [201, 409, 409, 409], [r.text for r in revised]


def test_a_refresh_token_works_only_once_even_in_parallel(register, new_client):
    s = register()
    cookie = s.client.cookies.get("specruby_refresh")

    def refresh(session):
        session.client.cookies.set("specruby_refresh", cookie, path="/api/v1/auth")
        return session.client.post(f"{API}/auth/refresh")

    responses = together(new_client, s, [refresh] * 5)
    assert sum(r.status_code == 200 for r in responses) == 1, [r.status_code for r in responses]
