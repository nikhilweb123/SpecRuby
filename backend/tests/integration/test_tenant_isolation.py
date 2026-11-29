"""Cross-organisation isolation: a member of organisation B must not be able to read, change, link to or
even detect organisation A's data, through any endpoint, with any role, or with a tampered token."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import get_settings
from tests.integration.conftest import make_customer, make_rfq

pytestmark = pytest.mark.integration
API = "/api/v1"


@pytest.fixture
def two_orgs(register, invite_member):
    a_owner = register(company="Org A")
    a_customer = make_customer(a_owner, "AAA", "A's Customer")
    a_rfq = make_rfq(a_owner, a_customer["id"], part_name="Secret A part")
    a_invitation = a_owner.post(
        f"{API}/invitations", json={"email": "pending-a@example.com", "full_name": "Pending A", "role": "viewer"}
    ).json()
    a_user_id = a_owner.get(f"{API}/auth/me").json()["user"]["id"]
    a_org_id = a_owner.get(f"{API}/auth/me").json()["organization"]["id"]

    b_owner = register(company="Org B")
    b_customer = make_customer(b_owner, "BBB", "B's Customer")
    b_rfq = make_rfq(b_owner, b_customer["id"])
    b_viewer = invite_member(b_owner, "viewer")
    return {
        "a_owner": a_owner,
        "a_customer": a_customer,
        "a_rfq": a_rfq,
        "a_invitation": a_invitation,
        "a_user_id": a_user_id,
        "a_org_id": a_org_id,
        "b_owner": b_owner,
        "b_viewer": b_viewer,
        "b_rfq": b_rfq,
        "b_customer": b_customer,
    }


@pytest.mark.parametrize("who", ["b_owner", "b_viewer"])
def test_other_org_rfq_and_customer_are_not_found(two_orgs, who):
    s, a_rfq, a_cust = two_orgs[who], two_orgs["a_rfq"], two_orgs["a_customer"]
    for method, url, body in [
        ("get", f"/rfqs/{a_rfq['id']}", None),
        ("get", f"/rfqs/{a_rfq['id']}/history", None),
        ("patch", f"/rfqs/{a_rfq['id']}", {"notes": "hijack"}),
        ("post", f"/rfqs/{a_rfq['id']}/status", {"to_status": "cancelled"}),
        ("get", f"/customers/{a_cust['id']}", None),
        ("patch", f"/customers/{a_cust['id']}", {"name": "Hijacked"}),
    ]:
        r = getattr(s, method)(f"{API}{url}", **({"json": body} if body else {}))
        # 404, not 403: B can't even learn that A's ids exist. (A viewer's writes are refused by role first.)
        expected = 403 if who == "b_viewer" and method != "get" else 404
        assert r.status_code == expected, (method, url, r.text)
    a = two_orgs["a_owner"]
    assert a.get(f"{API}/rfqs/{a_rfq['id']}").json()["notes"] == ""  # untouched
    assert a.get(f"{API}/rfqs/{a_rfq['id']}").json()["status"] == "draft"
    assert a.get(f"{API}/customers/{a_cust['id']}").json()["name"] == "A's Customer"


def test_lists_search_and_dashboard_only_show_own_data(two_orgs):
    b = two_orgs["b_owner"]
    rfqs = b.get(f"{API}/rfqs", params={"page_size": 100}).json()
    assert rfqs["total"] == 1 and rfqs["items"][0]["id"] == two_orgs["b_rfq"]["id"]
    assert b.get(f"{API}/rfqs", params={"q": "Secret A"}).json()["total"] == 0
    assert b.get(f"{API}/rfqs", params={"customer_id": two_orgs["a_customer"]["id"]}).json()["total"] == 0
    assert [c["code"] for c in b.get(f"{API}/customers").json()] == ["BBB"]
    assert b.get(f"{API}/dashboard").json()["open_rfqs"] == 1
    emails = {u["email"] for u in b.get(f"{API}/users").json()}
    assert all("pending-a" not in e for e in emails) and len(emails) == 2
    assert two_orgs["a_invitation"]["id"] not in {i["id"] for i in b.get(f"{API}/invitations").json()}
    audit = b.get(f"{API}/audit").json()
    assert audit  # B has its own entries...
    labels = {a["entity_label"] for a in audit}
    assert labels.isdisjoint({"Org A", "A's Customer", "pending-a@example.com"})  # ...and none of A's
    assert two_orgs["a_rfq"]["id"] not in {str(a["entity_id"]) for a in audit}
    assert b.get(f"{API}/subscription").json()["balance"] == 200


def test_cannot_link_or_manage_across_orgs(two_orgs):
    b = two_orgs["b_owner"]
    linked = b.post(
        f"{API}/rfqs",
        json={
            "customer_id": two_orgs["a_customer"]["id"],
            "part_name": "Sneaky",
            "part_number": "X",
            "quantities": [1],
            "due_date": "2026-12-31",
        },
    )
    assert linked.status_code == 404 and linked.json()["error"]["code"] == "CUSTOMER_NOT_FOUND"
    assign = b.patch(f"{API}/rfqs/{two_orgs['b_rfq']['id']}", json={"assigned_to": two_orgs["a_user_id"]})
    assert assign.status_code == 422 and assign.json()["error"]["code"] == "INVALID_ASSIGNEE"
    assert b.patch(f"{API}/users/{two_orgs['a_user_id']}", json={"role": "viewer"}).status_code == 404
    assert b.delete(f"{API}/invitations/{two_orgs['a_invitation']['id']}").status_code == 404
    assert two_orgs["a_owner"].get(f"{API}/invitations").json()[0]["id"] == two_orgs["a_invitation"]["id"]


def test_cannot_enter_another_org(two_orgs, new_client):
    b = two_orgs["b_owner"]
    assert b.post(f"{API}/auth/switch-organization", json={"organization_id": two_orgs["a_org_id"]}).status_code == 403
    me = b.get(f"{API}/auth/me").json()
    c = new_client()
    r = c.post(
        f"{API}/auth/login",
        json={"email": me["user"]["email"], "password": "correct-horse-9", "organization_id": two_orgs["a_org_id"]},
    )
    assert r.status_code == 403


def test_tampered_tokens_are_rejected(two_orgs, new_client):
    b_me = two_orgs["b_owner"].get(f"{API}/auth/me").json()
    now = datetime.now(UTC)
    claims = {
        "sub": b_me["user"]["id"],
        "org": two_orgs["a_org_id"],
        "iat": now,
        "exp": now + timedelta(minutes=5),
        "typ": "access",
    }
    c = new_client()
    # 1. Signed with the wrong key.
    forged = jwt.encode(claims, "x" * 40, algorithm="HS256")
    assert c.get(f"{API}/rfqs", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    # 2. Correctly signed (e.g. leaked key) but B's user has no membership in A: membership is re-checked in the DB.
    valid_sig = jwt.encode(claims, get_settings().secret_key, algorithm="HS256")
    r = c.get(f"{API}/rfqs", headers={"Authorization": f"Bearer {valid_sig}"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "MEMBERSHIP_REVOKED"
    # 3. Unsigned ("alg: none") token.
    unsigned = jwt.encode(claims, None, algorithm="none")
    assert c.get(f"{API}/rfqs", headers={"Authorization": f"Bearer {unsigned}"}).status_code == 401
    # 4. Expired token.
    expired = jwt.encode(
        {**claims, "org": None, "exp": now - timedelta(seconds=1)}, get_settings().secret_key, algorithm="HS256"
    )
    assert c.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_random_ids_are_not_found(two_orgs):
    b = two_orgs["b_owner"]
    assert b.get(f"{API}/rfqs/{uuid.uuid4()}").status_code == 404
    assert b.get(f"{API}/rfqs/not-a-uuid").status_code == 422


def test_documents_are_isolated(two_orgs):
    from app.modules.documents.demo_files import synthetic_pdf

    a, b = two_orgs["a_owner"], two_orgs["b_owner"]
    rfq_id = two_orgs["a_rfq"]["id"]
    doc = a.post(
        f"{API}/rfqs/{rfq_id}/documents",
        data={"kind": "drawing_pdf"},
        files={"file": ("a.pdf", synthetic_pdf("A only", []), "application/pdf")},
    ).json()
    for who in ("b_owner", "b_viewer"):
        s = two_orgs[who]
        assert s.get(f"{API}/rfqs/{rfq_id}/documents").status_code == 404
        assert s.get(f"{API}/documents/{doc['id']}").status_code == 404
        assert s.get(f"{API}/documents/{doc['id']}/download").status_code == 404
    assert b.delete(f"{API}/documents/{doc['id']}").status_code == 404
    up = b.post(
        f"{API}/rfqs/{rfq_id}/documents",
        data={"kind": "drawing_pdf"},
        files={"file": ("b.pdf", synthetic_pdf("B", []), "application/pdf")},
    )
    assert up.status_code == 404
    assert len(a.get(f"{API}/rfqs/{rfq_id}/documents").json()) == 1


def test_analysis_is_isolated(two_orgs):
    from app.modules.documents.demo_files import synthetic_pdf

    a, b = two_orgs["a_owner"], two_orgs["b_owner"]
    rfq_id = two_orgs["a_rfq"]["id"]
    doc = a.post(
        f"{API}/rfqs/{rfq_id}/documents",
        data={"kind": "drawing_pdf"},
        files={"file": ("a.pdf", synthetic_pdf("A", ["MATL: EN8", "Bore Ø40 H7"]), "application/pdf")},
    ).json()
    assert a.post(f"{API}/rfqs/{rfq_id}/analysis", json={}).status_code == 202
    result = a.get(f"{API}/rfqs/{rfq_id}/analysis").json()
    char, finding, job = result["characteristics"][0], result["findings"][0], result["run"]
    for s in (b, two_orgs["b_viewer"]):
        assert s.get(f"{API}/rfqs/{rfq_id}/analysis").status_code == 404
        assert s.get(f"{API}/analysis-jobs/{job['id']}").status_code == 404
        assert s.get(f"{API}/documents/{doc['id']}/pages/1/image").status_code == 404
    assert b.post(f"{API}/rfqs/{rfq_id}/analysis", json={}).status_code == 404
    assert b.post(f"{API}/characteristics/{char['id']}/confirm").status_code == 404
    assert b.post(f"{API}/characteristics/{char['id']}/reject").status_code == 404
    body = {"characteristic_type": "diameter", "label": "x", "nominal_value": "1"}
    assert b.patch(f"{API}/characteristics/{char['id']}", json=body).status_code == 404
    assert b.post(f"{API}/rfqs/{rfq_id}/characteristics", json=body).status_code == 404
    assert b.patch(f"{API}/findings/{finding['id']}", json={"status": "waived", "note": "hijack"}).status_code == 404
    # B's own analysis request with A's document id is refused too
    b_rfq = two_orgs["b_rfq"]["id"]
    assert b.post(f"{API}/rfqs/{b_rfq}/analysis", json={"document_ids": [doc["id"]]}).status_code == 404
    still = a.get(f"{API}/rfqs/{rfq_id}/analysis").json()
    assert still["characteristics"][0]["review_status"] == "pending" and still["findings"][0]["status"] == "open"


def test_costing_is_isolated(two_orgs):
    from datetime import date

    a, b = two_orgs["a_owner"], two_orgs["b_owner"]
    machine = a.post(
        f"{API}/machines",
        json={
            "name": "A lathe",
            "machine_type": "Lathe",
            "achievable_tolerance_mm": "0.01",
            "achievable_ra_um": "0.8",
            "operations": ["turning"],
        },
    ).json()
    a.post(
        f"{API}/machines/{machine['id']}/rates",
        json={"hourly_rate": "650", "labour_rate_per_hour": "150", "effective_from": str(date.today())},
    )
    material = a.post(f"{API}/materials", json={"grade": "A steel", "form": "bar", "density_kg_m3": "7850"}).json()
    a.post(
        f"{API}/materials/{material['id']}/rates",
        json={"rate_per_kg": "78", "scrap_rate_per_kg": "28", "effective_from": str(date.today())},
    )
    body = {
        "quantities": [10],
        "material": {"material_id": material["id"], "gross_weight_kg": "1", "wastage_pct": "0"},
        "operations": [
            {"description": "Turn", "machine_id": machine["id"], "setup_minutes": "10", "cycle_minutes": "5"}
        ],
        "rejection_pct": "0",
        "overhead_pct": "0",
        "profit_pct": "0",
    }
    estimate = a.post(f"{API}/rfqs/{two_orgs['a_rfq']['id']}/estimates", json=body).json()

    for s in (b, two_orgs["b_viewer"]):
        assert s.get(f"{API}/machines").json() == [] and s.get(f"{API}/materials").json() == []
        assert s.get(f"{API}/machines/{machine['id']}/rates").status_code == 404
        assert s.get(f"{API}/estimates/{estimate['id']}").status_code == 404
        assert s.get(f"{API}/rfqs/{two_orgs['a_rfq']['id']}/estimates").status_code == 404
        assert s.get(f"{API}/estimates/compare", params={"a": estimate["id"], "b": estimate["id"]}).status_code == 404
    assert (
        b.put(
            f"{API}/machines/{machine['id']}",
            json={
                "name": "Hijack",
                "machine_type": "x",
                "achievable_tolerance_mm": "1",
                "achievable_ra_um": "1",
                "operations": ["turning"],
            },
        ).status_code
        == 404
    )
    assert b.delete(f"{API}/materials/{material['id']}").status_code == 404
    assert (
        b.post(
            f"{API}/machines/{machine['id']}/rates",
            json={"hourly_rate": "1", "labour_rate_per_hour": "1", "effective_from": "2030-01-01"},
        ).status_code
        == 404
    )
    assert b.post(f"{API}/estimates/{estimate['id']}/approve").status_code == 404
    # B can't price its own RFQ with A's masters (they don't exist for B)
    r = b.post(f"{API}/rfqs/{two_orgs['b_rfq']['id']}/estimates/preview", json=body)
    assert r.status_code == 404
    assert a.get(f"{API}/estimates/{estimate['id']}").json()["status"] == "draft"


def test_engineering_is_isolated(two_orgs):
    a, b = two_orgs["a_owner"], two_orgs["b_owner"]
    rfq = two_orgs["a_rfq"]["id"]
    a.post(
        f"{API}/machines",
        json={
            "name": "A lathe",
            "machine_type": "Lathe",
            "achievable_tolerance_mm": "0.01",
            "achievable_ra_um": "0.8",
            "operations": ["turning", "boring", "drilling", "sawing"],
        },
    )
    a.post(
        f"{API}/rfqs/{rfq}/characteristics",
        json={"characteristic_type": "surface_finish", "label": "Finish", "nominal_value": "1.6"},
    )
    gauge = a.post(f"{API}/gauges", json={"name": "A gauge", "gauge_type": "caliper"}).json()
    plan = a.post(f"{API}/rfqs/{rfq}/process-plans/generate").json()
    report = a.post(f"{API}/rfqs/{rfq}/feasibility").json()
    quality = a.post(f"{API}/rfqs/{rfq}/quality-plans/generate").json()
    a.post(f"{API}/rfqs/{rfq}/vave/generate")

    for s in (b, two_orgs["b_viewer"]):
        assert s.get(f"{API}/gauges").json() == []
        for path in ("process-plans", "feasibility", "quality-plans", "vave"):
            assert s.get(f"{API}/rfqs/{rfq}/{path}").status_code == 404
        assert s.get(f"{API}/process-plans/{plan['id']}").status_code == 404
        assert s.get(f"{API}/process-plans/{plan['id']}/resources").status_code == 404
    for path, body in (
        (f"/rfqs/{rfq}/process-plans/generate", None),
        (f"/process-plans/{plan['id']}/approve", {}),
        (f"/process-plans/{plan['id']}/revise", None),
        (f"/rfqs/{rfq}/feasibility", None),
        (f"/feasibility/{report['id']}/approve", {}),
        (f"/rfqs/{rfq}/quality-plans/generate", None),
        (f"/quality-plans/{quality['id']}/approve", {}),
        (f"/quality-plans/{quality['id']}/revise", None),
        (f"/rfqs/{rfq}/vave/generate", None),
    ):
        assert b.post(f"{API}{path}", json=body).status_code == 404, path
    assert b.put(f"{API}/process-plans/{plan['id']}", json={"operations": []}).status_code == 404
    assert b.put(f"{API}/quality-plans/{quality['id']}", json={"items": []}).status_code == 404
    assert b.put(f"{API}/gauges/{gauge['id']}", json={"name": "x", "gauge_type": "caliper"}).status_code == 404
    assert b.delete(f"{API}/gauges/{gauge['id']}").status_code == 404
    # B's own machines/ids can't be planted into A's plan either
    b_machine = b.post(
        f"{API}/machines",
        json={
            "name": "B lathe",
            "machine_type": "Lathe",
            "achievable_tolerance_mm": "0.01",
            "achievable_ra_um": "0.8",
            "operations": ["turning"],
        },
    ).json()
    ops = [{**plan["operations"][0], "machine_id": b_machine["id"]}]
    assert a.put(f"{API}/process-plans/{plan['id']}", json={"operations": ops}).status_code == 422


def test_quotations_assemblies_benchmarks_and_reports_are_isolated(two_orgs, invite_member):
    from tests.integration.commercial_helpers import ok, quotable

    a, b = two_orgs["a_owner"], two_orgs["b_owner"]
    rfq, estimate, customer, _ = quotable(a, quantities=[10], customer=two_orgs["a_customer"], part_number="A-SECRET")
    template = ok(a.post(f"{API}/quotation-templates", json={"name": "A format", "customer_id": customer["id"]}), 201)
    quote = ok(a.post(f"{API}/rfqs/{rfq['id']}/quotations", json={"estimate_id": estimate["id"]}), 201)
    ok(a.post(f"{API}/quotations/{quote['id']}/send"))
    row = {
        "key": "1",
        "part_name": "A child",
        "quantity": 1,
        "cost_source": "estimate",
        "estimate_id": estimate["id"],
    }
    asm_body = {"assembly_number": "A-1", "name": "A unit", "items": [row], "overhead_pct": "0", "profit_pct": "0"}
    assembly = ok(a.post(f"{API}/assemblies", json=asm_body), 201)
    asm_estimate = ok(a.post(f"{API}/assemblies/{assembly['id']}/estimates", json={}), 201)

    for s in (b, two_orgs["b_viewer"]):
        for path in ("quotations", "quotation-templates", "assemblies", "assemblies/linkable-estimates"):
            assert ok(s.get(f"{API}/{path}")) == [], path
        for path in (
            f"quotations/{quote['id']}",
            f"quotations/{quote['id']}/document",
            f"assemblies/{assembly['id']}",
            f"assemblies/{assembly['id']}/estimates",
        ):
            assert s.get(f"{API}/{path}").status_code == 404, path
        assert s.get(f"{API}/quotations", params={"rfq_id": rfq["id"]}).status_code == 404
        assert ok(s.get(f"{API}/quotations", params={"customer_id": customer["id"]})) == []
        assert s.get(f"{API}/estimates/{estimate['id']}/benchmark", params={"city": "Pune"}).status_code == 404
        assert ok(s.get(f"{API}/reports/win-loss"))["summary"]["quoted"] == 0
        assert ok(s.get(f"{API}/reports/quoted-value"))["rows"] == []
        assert ok(s.get(f"{API}/reports/turnaround"))["rows"] == []
        assert ok(s.get(f"{API}/reports/part-history", params={"part_number": "A-SECRET"}))["rows"] == []
        assert ok(s.get(f"{API}/reports/part-numbers")) == []

    body = {"estimate_id": estimate["id"]}
    for method, path, payload in (
        ("post", f"/rfqs/{rfq['id']}/quotations", body),
        ("post", f"/rfqs/{rfq['id']}/quotations/preview", body),
        ("put", f"/quotations/{quote['id']}", body),
        ("post", f"/quotations/{quote['id']}/send", None),
        ("post", f"/quotations/{quote['id']}/revise", None),
        ("post", f"/quotations/{quote['id']}/outcome", {"outcome": "rejected"}),
        ("put", f"/quotation-templates/{template['id']}", {"name": "hijack"}),
        ("delete", f"/quotation-templates/{template['id']}", None),
        ("post", "/quotation-templates", {"name": "x", "customer_id": customer["id"]}),
        ("put", f"/assemblies/{assembly['id']}", {**asm_body, "items": [], "edit_version": 1}),
        ("delete", f"/assemblies/{assembly['id']}", None),
        ("post", f"/assemblies/{assembly['id']}/estimates", {}),
        ("post", f"/assemblies/{assembly['id']}/estimates/preview", {}),
        ("post", f"/assembly-estimates/{asm_estimate['id']}/approve", None),
        # B can't link A's estimate or RFQ into B's own BOM
        ("post", "/assemblies", asm_body),
        ("post", "/assemblies", {**asm_body, "items": [], "rfq_id": rfq["id"]}),
        # B can't quote its own RFQ from A's estimate or template
        ("post", f"/rfqs/{two_orgs['b_rfq']['id']}/quotations", body),
    ):
        r = getattr(b, method)(f"{API}{path}", **({"json": payload} if payload is not None else {}))
        assert r.status_code == 404, (method, path, r.text)
    upload = {"file": ("x.xlsx", b"x", "application/octet-stream")}
    assert b.post(f"{API}/assemblies/{assembly['id']}/import", files=upload).status_code == 404

    request = ok(a.post(f"{API}/subscription/change-requests", json={"plan_code": "growth"}), 201)
    assert b.delete(f"{API}/subscription/change-requests/{request['id']}").status_code == 404
    assert ok(b.get(f"{API}/subscription"))["pending_request"] is None
    for path in ("plan-requests", "benchmark-datasets", "analytics"):
        assert b.get(f"{API}/admin/{path}").status_code == 403
    assert ok(a.get(f"{API}/quotations/{quote['id']}"))["status"] == "sent"
