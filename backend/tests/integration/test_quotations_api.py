"""Quotation workflow, templates, immutability, permissions and audit history through the API."""

import io
from datetime import date, timedelta
from decimal import Decimal

import pymupdf
import pytest
from openpyxl import load_workbook
from sqlalchemy import update

from app.modules.quotations.models import Quotation
from tests.integration.commercial_helpers import API, approved_estimate, ok, quotable
from tests.integration.conftest import make_customer, make_rfq

pytestmark = pytest.mark.integration
D = Decimal


@pytest.fixture
def shop(register):
    s = register()
    rfq, estimate, customer, m = quotable(s)
    return s, rfq, estimate, customer, m


def status_of(s, rfq_id):
    return ok(s.get(f"{API}/rfqs/{rfq_id}"))["status"]


def create(s, rfq_id, estimate_id, **body):
    return ok(s.post(f"{API}/rfqs/{rfq_id}/quotations", json={"estimate_id": estimate_id, **body}), 201)


def pdf_text(content):
    with pymupdf.open(stream=content, filetype="pdf") as pdf:
        return " ".join(" ".join(p.get_text() for p in pdf).split())


def test_prices_come_from_the_approved_estimate_and_totals_add_up(shop):
    s, rfq, estimate, _, _ = shop
    preview = ok(s.post(f"{API}/rfqs/{rfq['id']}/quotations/preview", json={"estimate_id": estimate["id"]}))
    assert ok(s.get(f"{API}/quotations")) == []  # preview saves nothing
    q = create(s, rfq["id"], estimate["id"])
    assert q["totals"] == preview["totals"]
    priced = {r["quantity"]: r["price_per_piece"] for r in estimate["result"]["results"]}
    # By hand for 500 pcs: material 2 kg × 80 = 160.00; machine 6 min × 600/h = 60.00; labour 15.00;
    # setup 60 min × 750/h ÷ 500 = 1.50 → direct 236.50; overhead 10% = 23.65; profit 20% of 260.15 = 52.03
    assert priced[500] == "312.18"
    first, second = q["totals"]["options"]
    assert (first["quantity"], first["unit_price"], first["goods"]) == (500, "312.18", "156090.00")
    assert (first["tax"], first["total"]) == ("28096.20", "184186.20")
    assert second["quantity"] == 1000 and second["unit_price"] == priced[1000]
    assert q["headline_total"] == "184186.20"  # not the sum of both price breaks
    assert q["status"] == "draft" and q["revision"] == 0 and q["quote_number"].endswith("-0001")
    assert q["valid_until"] == str(date.today() + timedelta(days=30))


def test_overrides_need_a_reason_and_client_prices_are_not_accepted(shop):
    s, rfq, estimate, _, _ = shop
    url = f"{API}/rfqs/{rfq['id']}/quotations"
    assert s.post(url, json={"estimate_id": estimate["id"], "totals": {}}).status_code == 422
    no_reason = {"estimate_id": estimate["id"], "price_overrides": [{"quantity": 500, "unit_price": "1"}]}
    assert s.post(url, json=no_reason).status_code == 422
    unknown = {
        "estimate_id": estimate["id"],
        "price_overrides": [{"quantity": 7, "unit_price": "1", "reason": "why not"}],
    }
    assert s.post(url, json=unknown).json()["error"]["code"] == "INVALID_INPUTS"
    assert s.post(url, json={"estimate_id": estimate["id"], "quantities": [7]}).status_code == 422
    past = {"estimate_id": estimate["id"], "valid_until": str(date.today() - timedelta(days=1))}
    assert s.post(url, json=past).status_code == 422
    q = create(
        s,
        rfq["id"],
        estimate["id"],
        quantities=[500],
        price_overrides=[{"quantity": 500, "unit_price": "300.00", "reason": "Annual contract"}],
        discount_pct="5",
        freight="1000",
        charges=[{"description": "Fixture", "amount": "5000"}],
    )
    option = q["pricing"]["options"][0]
    assert option == {
        "quantity": 500,
        "unit_price": "300.00",
        "estimate_price": "312.18",
        "override_reason": "Annual contract",
    }
    # 150000 − 7500 + 5000 + 1000 = 148500; GST 18% = 26730
    assert q["totals"]["options"][0]["total"] == "175230.00"


def test_draft_estimates_and_other_rfqs_estimates_cannot_be_quoted(shop):
    s, rfq, estimate, customer, m = shop
    draft = ok(s.post(f"{API}/rfqs/{rfq['id']}/estimates", json={"quantities": [500], **_minimal(m)}))
    r = s.post(f"{API}/rfqs/{rfq['id']}/quotations", json={"estimate_id": draft["id"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "PRECONDITION"
    other = make_rfq(s, customer["id"])
    r = s.post(f"{API}/rfqs/{other['id']}/quotations", json={"estimate_id": estimate["id"]})
    assert r.status_code == 404


def _minimal(m):
    return {
        "material": {"description": "x", "rate_per_kg": "1", "gross_weight_kg": "1", "wastage_pct": "0"},
        "operations": [{"description": "Turn", "machine_id": m["id"], "setup_minutes": "1", "cycle_minutes": "1"}],
        "rejection_pct": "0",
        "overhead_pct": "0",
        "profit_pct": "0",
    }


def test_send_locks_the_quotation_and_freezes_the_issued_files(shop):
    s, rfq, estimate, customer, _ = shop
    blocked = s.post(f"{API}/rfqs/{rfq['id']}/status", json={"to_status": "quoted"})
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "PRECONDITION"

    q = create(s, rfq["id"], estimate["id"])
    draft_pdf = s.get(f"{API}/quotations/{q['id']}/document")
    assert "DRAFT" in pdf_text(draft_pdf.content) and "DRAFT" in draft_pdf.headers["content-disposition"]

    sent = ok(s.post(f"{API}/quotations/{q['id']}/send"))
    assert sent["status"] == "sent" and sent["sent_by_name"] == "Owner Person"
    assert status_of(s, rfq["id"]) == "quoted"
    pdf = s.get(f"{API}/quotations/{q['id']}/document").content
    xlsx = s.get(f"{API}/quotations/{q['id']}/document", params={"format": "xlsx"}).content
    assert "DRAFT" not in pdf_text(pdf) and "1,84,186.20" in pdf_text(pdf)
    total = next(r for r in load_workbook(io.BytesIO(xlsx)).active.iter_rows(values_only=True) if r[0] == "Total")
    assert D(str(total[1])) == D("184186.20")

    # Later changes to the customer and company must not alter what was issued.
    ok(s.patch(f"{API}/customers/{customer['id']}", json={"name": "Renamed Customer"}))
    ok(s.patch(f"{API}/organization", json={"legal_name": "New Legal Name Ltd"}))
    after = ok(s.get(f"{API}/quotations/{q['id']}"))
    assert after["document"] == sent["document"] and after["document"]["customer"]["name"] == "Kaveri Drivetrain"
    assert s.get(f"{API}/quotations/{q['id']}/document").content == pdf

    locked = s.put(f"{API}/quotations/{q['id']}", json={"estimate_id": estimate["id"], "discount_pct": "50"})
    assert locked.status_code == 409 and locked.json()["error"]["code"] == "NOT_DRAFT"
    assert s.post(f"{API}/quotations/{q['id']}/send").status_code == 409


def test_revisions_supersede_and_keep_history(shop):
    s, rfq, estimate, _, _ = shop
    r0 = create(s, rfq["id"], estimate["id"])
    ok(s.post(f"{API}/quotations/{r0['id']}/send"))
    r1 = ok(s.post(f"{API}/quotations/{r0['id']}/revise"), 201)
    assert (r1["quote_number"], r1["revision"], r1["status"]) == (r0["quote_number"], 1, "draft")
    assert s.post(f"{API}/quotations/{r0['id']}/revise").json()["error"]["code"] == "DRAFT_EXISTS"
    assert ok(s.get(f"{API}/quotations/{r0['id']}"))["status"] == "sent"  # still the live offer
    ok(s.put(f"{API}/quotations/{r1['id']}", json={"estimate_id": estimate["id"], "discount_pct": "3"}))
    ok(s.post(f"{API}/quotations/{r1['id']}/send"))
    history = {x["revision"]: x for x in ok(s.get(f"{API}/quotations", params={"rfq_id": rfq["id"]}))}
    assert (history[0]["status"], history[1]["status"]) == ("superseded", "sent")
    assert history[0]["totals"]["options"][0]["total"] == "184186.20"  # R0 unchanged
    assert history[1]["totals"]["options"][0]["total"] != "184186.20"
    assert s.post(f"{API}/quotations/{r0['id']}/outcome", json={"outcome": "accepted"}).status_code == 409


def test_a_superseded_estimate_makes_the_draft_stale_until_updated(shop):
    s, rfq, estimate, _, m = shop
    q = create(s, rfq["id"], estimate["id"])
    newer = approved_estimate(s, rfq["id"], m, [500, 1000], profit_pct="25")
    stale = s.post(f"{API}/quotations/{q['id']}/send")
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "STALE"
    assert ok(s.get(f"{API}/quotations/{q['id']}"))["estimate_is_current"] is False
    updated = ok(s.put(f"{API}/quotations/{q['id']}", json={"estimate_id": newer["id"]}))
    assert updated["estimate_version"] == 2 and updated["totals"] != q["totals"]
    ok(s.post(f"{API}/quotations/{q['id']}/send"))


def test_accepting_a_price_break_wins_the_rfq(shop):
    s, rfq, estimate, _, _ = shop
    q = create(s, rfq["id"], estimate["id"])
    assert s.post(f"{API}/quotations/{q['id']}/outcome", json={"outcome": "accepted"}).status_code == 409
    sent = ok(s.post(f"{API}/quotations/{q['id']}/send"))
    assert s.post(f"{API}/rfqs/{rfq['id']}/status", json={"to_status": "won"}).status_code == 409
    url = f"{API}/quotations/{q['id']}/outcome"
    assert s.post(url, json={"outcome": "accepted"}).json()["error"]["code"] == "MISSING_INPUTS"
    assert s.post(url, json={"outcome": "accepted", "accepted_quantity": 7}).status_code == 422
    assert s.post(url, json={"outcome": "expired"}).json()["error"]["code"] == "NOT_EXPIRED"
    won = ok(s.post(url, json={"outcome": "accepted", "accepted_quantity": 1000, "note": "PO 778"}))
    assert won["status"] == "accepted" and won["headline_total"] == sent["totals"]["options"][1]["total"]
    assert status_of(s, rfq["id"]) == "won"
    assert s.post(f"{API}/quotations/{q['id']}/revise").status_code == 409  # RFQ closed
    dashboard = ok(s.get(f"{API}/dashboard"))["quotations"]
    assert dashboard == {"quoted": 1, "won": 1, "lost": 0, "open": 0, "win_rate_pct": "100.00"}


def test_rejection_loses_the_rfq_and_a_new_revision_reopens_it(shop):
    s, rfq, estimate, _, _ = shop
    q = create(s, rfq["id"], estimate["id"])
    ok(s.post(f"{API}/quotations/{q['id']}/send"))
    ok(s.post(f"{API}/quotations/{q['id']}/outcome", json={"outcome": "rejected", "note": "price"}))
    assert status_of(s, rfq["id"]) == "lost"
    r1 = ok(s.post(f"{API}/quotations/{q['id']}/revise"), 201)
    ok(s.post(f"{API}/quotations/{r1['id']}/send"))
    assert status_of(s, rfq["id"]) == "quoted"


def test_expiry(shop, db):
    s, rfq, estimate, _, _ = shop
    q = create(s, rfq["id"], estimate["id"])
    ok(s.post(f"{API}/quotations/{q['id']}/send"))
    db.execute(update(Quotation).values(valid_until=date.today() - timedelta(days=1)))
    db.commit()
    accept = {"outcome": "accepted", "accepted_quantity": 500}
    assert s.post(f"{API}/quotations/{q['id']}/outcome", json=accept).json()["error"]["code"] == "QUOTE_EXPIRED"
    assert ok(s.post(f"{API}/quotations/{q['id']}/outcome", json={"outcome": "expired"}))["status"] == "expired"


def test_sending_needs_an_approved_rfq(register):
    s = register()
    rfq, estimate, _, _ = quotable(s)
    q = create(s, rfq["id"], estimate["id"])
    ok(s.post(f"{API}/rfqs/{rfq['id']}/status", json={"to_status": "costed"}))
    r = s.post(f"{API}/quotations/{q['id']}/send")
    assert r.status_code == 409 and r.json()["error"]["code"] == "PRECONDITION"


# ── Templates ───────────────────────────────────────────────────────────────
def template(s, name, customer_id=None, is_default=True, **content):
    body = {"name": name, "customer_id": customer_id, "is_default": is_default, "content": content}
    return ok(s.post(f"{API}/quotation-templates", json=body), 201)


def test_template_resolution_prefers_the_customers_own_template(shop):
    s, rfq, estimate, customer, _ = shop
    assert create(s, rfq["id"], estimate["id"])["template_name"] == "Standard (built-in)"
    template(s, "Company", intro="Company intro for {{customer_name}}", terms="Company terms")
    assert create(s, rfq["id"], estimate["id"])["template_name"] == "Company"
    theirs = template(
        s,
        "Kaveri format",
        customer["id"],
        heading="OFFER {{quote_number}}",
        intro="Ref {{part_number}} for {{customer_name}}",
        terms="Net 45",
        validity_days=7,
        tax_label="IGST",
    )
    q = create(s, rfq["id"], estimate["id"])
    assert q["template_name"] == "Kaveri format" and q["terms"] == "Net 45"
    assert q["valid_until"] == str(date.today() + timedelta(days=7))
    assert q["document"]["heading"] == f"OFFER {q['quote_number']}"
    assert q["document"]["intro"] == "Ref FL-2290 for Kaveri Drivetrain"
    assert "IGST 18" in pdf_text(s.get(f"{API}/quotations/{q['id']}/document").content)

    # Editing the template later doesn't change a quotation that already copied it.
    body = {"name": "Kaveri format", "customer_id": customer["id"], "is_default": True, "content": {"terms": "Changed"}}
    assert ok(s.put(f"{API}/quotation-templates/{theirs['id']}", json=body))["version"] == 2
    kept = ok(s.put(f"{API}/quotations/{q['id']}", json={"estimate_id": estimate["id"], "template_id": theirs["id"]}))
    assert kept["document"]["tax_label"] == "IGST"
    ok(s.delete(f"{API}/quotation-templates/{theirs['id']}"))
    assert ok(s.get(f"{API}/quotations/{q['id']}"))["document"]["tax_label"] == "IGST"
    assert create(s, rfq["id"], estimate["id"])["template_name"] == "Company"


def test_template_rules(shop):
    s, rfq, estimate, customer, _ = shop
    other = make_customer(s, "OTH", "Other Customer")
    theirs = template(s, "Other only", other["id"])
    r = s.post(f"{API}/rfqs/{rfq['id']}/quotations", json={"estimate_id": estimate["id"], "template_id": theirs["id"]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "WRONG_CUSTOMER"
    first, second = template(s, "A"), template(s, "B")
    defaults = {t["id"]: t["is_default"] for t in ok(s.get(f"{API}/quotation-templates"))}
    assert defaults[first["id"]] is False and defaults[second["id"]] is True and defaults[theirs["id"]] is True
    for content in ({"intro": "{{secret_key}}"}, {"accent_color": "red; x"}, {"html": "<script>"}):
        assert s.post(f"{API}/quotation-templates", json={"name": "bad", "content": content}).status_code == 422


# ── Permissions and audit ───────────────────────────────────────────────────
def test_role_permissions(shop, invite_member):
    s, rfq, estimate, _, _ = shop
    estimator, viewer = invite_member(s, "estimator"), invite_member(s, "viewer")
    q = create(estimator, rfq["id"], estimate["id"])
    assert estimator.post(f"{API}/quotations/{q['id']}/send").status_code == 403  # drafting ≠ issuing
    assert estimator.post(f"{API}/quotation-templates", json={"name": "x"}).status_code == 403
    assert viewer.get(f"{API}/quotations/{q['id']}").status_code == 200
    assert viewer.get(f"{API}/quotations/{q['id']}/document").status_code == 200
    for method, url, body in (
        ("post", f"/rfqs/{rfq['id']}/quotations", {"estimate_id": estimate["id"]}),
        ("put", f"/quotations/{q['id']}", {"estimate_id": estimate["id"]}),
        ("post", f"/quotations/{q['id']}/send", None),
        ("post", f"/quotations/{q['id']}/revise", None),
        ("post", f"/quotations/{q['id']}/outcome", {"outcome": "rejected"}),
        ("post", "/quotation-templates", {"name": "x"}),
    ):
        r = getattr(viewer, method)(f"{API}{url}", **({"json": body} if body else {}))
        assert r.status_code == 403, (url, r.text)
    ok(s.post(f"{API}/quotations/{q['id']}/send"))


def test_every_change_is_audited_with_before_and_after(shop, db):
    from sqlalchemy import select

    from app.modules.audit.models import AuditLog

    s, rfq, estimate, _, _ = shop
    q = create(s, rfq["id"], estimate["id"])
    ok(s.put(f"{API}/quotations/{q['id']}", json={"estimate_id": estimate["id"], "discount_pct": "2"}))
    ok(s.post(f"{API}/quotations/{q['id']}/send"))
    s.get(f"{API}/quotations/{q['id']}/document")
    ok(s.post(f"{API}/quotations/{q['id']}/outcome", json={"outcome": "accepted", "accepted_quantity": 500}))
    entries = ok(s.get(f"{API}/audit", params={"entity_type": "quotation", "entity_id": q["id"]}))
    assert [e["action"] for e in reversed(entries)] == ["create", "update", "send", "export", "status"]
    rows = {r.action: r for r in db.scalars(select(AuditLog).where(AuditLog.entity_type == "quotation"))}
    assert rows["update"].before["pricing"]["discount_pct"] == "0"
    assert rows["update"].after["pricing"]["discount_pct"] == "2"
    assert len(rows["send"].after["pdf_sha256"]) == 64
    history = ok(s.get(f"{API}/rfqs/{rfq['id']}/history"))
    assert [h["to_status"] for h in history][-2:] == ["quoted", "won"]
