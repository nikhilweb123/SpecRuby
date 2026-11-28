import pytest
from sqlalchemy import select, update

from app.modules.identity.models import User
from tests.integration.conftest import PASSWORD

pytestmark = pytest.mark.integration
API = "/api/v1"


def _me(s):
    return s.get(f"{API}/auth/me").json()


def test_invite_accept_and_role_permissions(register, invite_member, new_client):
    owner = register()
    preview_needed = owner.post(
        f"{API}/invitations", json={"email": "eng@example.com", "full_name": "Priya Nair", "role": "engineer"}
    ).json()
    token = preview_needed["invite_url"].split("token=")[1]
    c = new_client()
    preview = c.get(f"{API}/auth/invitations/{token}").json()
    assert preview == {
        "organization_name": "Acme Turning",
        "email": "eng@example.com",
        "full_name": "Priya Nair",
        "role": "engineer",
        "existing_user": False,
    }
    engineer = c.post(f"{API}/auth/invitations/accept", json={"token": token, "password": PASSWORD})
    assert engineer.status_code == 200
    assert c.post(f"{API}/auth/invitations/accept", json={"token": token, "password": PASSWORD}).status_code == 400

    estimator = invite_member(owner, "estimator")
    assert estimator.get(f"{API}/users").status_code == 403  # estimators can't manage users
    assert estimator.patch(f"{API}/organization", json={"name": "X Corp"}).status_code == 403
    users = owner.get(f"{API}/users").json()
    assert sorted(u["role"] for u in users) == ["engineer", "estimator", "org_owner"]


def test_plan_seat_limit_counts_pending_invitations(register):
    owner = register()  # starter plan: 3 users
    for i in range(2):
        assert (
            owner.post(
                f"{API}/invitations",
                json={"email": f"p{i}@example.com", "full_name": "Pending Person", "role": "viewer"},
            ).status_code
            == 201
        )
    over = owner.post(
        f"{API}/invitations", json={"email": "p9@example.com", "full_name": "One Too Many", "role": "viewer"}
    )
    assert over.status_code == 403 and over.json()["error"]["code"] == "PLAN_LIMIT"
    # revoking a pending invitation frees the seat
    pending = owner.get(f"{API}/invitations").json()
    assert owner.delete(f"{API}/invitations/{pending[0]['id']}").status_code == 204
    assert (
        owner.post(
            f"{API}/invitations", json={"email": "p9@example.com", "full_name": "Now Fits", "role": "viewer"}
        ).status_code
        == 201
    )


def test_viewer_is_read_only(register, invite_member):
    owner = register()
    viewer = invite_member(owner, "viewer")
    assert viewer.get(f"{API}/rfqs").status_code == 200
    assert viewer.get(f"{API}/customers").status_code == 200
    assert viewer.post(f"{API}/customers", json={"name": "New Co", "code": "NEW"}).status_code == 403
    assert viewer.get(f"{API}/audit").status_code == 403
    assert viewer.get(f"{API}/subscription").status_code == 403


def test_owner_rules(register, invite_member):
    owner = register()
    admin = invite_member(owner, "org_admin")
    owner_id = _me(owner)["user"]["id"]
    admin_id = _me(admin)["user"]["id"]
    assert owner.patch(f"{API}/users/{owner_id}", json={"role": "viewer"}).json()["error"]["code"] == "SELF_CHANGE"
    assert (
        admin.patch(f"{API}/users/{owner_id}", json={"status": "disabled"}).status_code == 403
    )  # admins can't touch owners
    assert (
        admin.post(
            f"{API}/invitations", json={"email": "o2@example.com", "full_name": "Owner Two", "role": "org_owner"}
        ).status_code
        == 403
    )
    assert owner.patch(f"{API}/users/{admin_id}", json={"role": "engineer"}).json()["role"] == "engineer"


def test_disabling_a_member_takes_effect_immediately(register, invite_member):
    owner = register()
    est = invite_member(owner, "estimator")
    est_id = _me(est)["user"]["id"]
    assert est.get(f"{API}/rfqs").status_code == 200
    assert owner.patch(f"{API}/users/{est_id}", json={"status": "disabled"}).status_code == 200
    r = est.get(f"{API}/rfqs")  # same, still-unexpired access token
    assert r.status_code == 401 and r.json()["error"]["code"] == "MEMBERSHIP_REVOKED"
    assert est.client.post(f"{API}/auth/refresh").status_code == 401  # and the session is gone


def test_role_change_takes_effect_on_next_request(register, invite_member):
    owner = register()
    est = invite_member(owner, "estimator")
    assert est.post(f"{API}/customers", json={"name": "Customer A", "code": "CA"}).status_code == 201
    owner.patch(f"{API}/users/{_me(est)['user']['id']}", json={"role": "viewer"})
    assert est.post(f"{API}/customers", json={"name": "Customer B", "code": "CB"}).status_code == 403


def test_organization_settings_validation_and_audit(register):
    owner = register()
    bad = owner.patch(f"{API}/organization", json={"gstin": "short"})
    assert bad.status_code == 422
    bad_pct = owner.patch(f"{API}/organization", json={"settings": {"gst_pct": "150"}})
    assert bad_pct.status_code == 422
    ok = owner.patch(
        f"{API}/organization",
        json={
            "legal_name": "Acme Turning Pvt Ltd",
            "gstin": "27AAACA0000A1Z5",
            "settings": {
                "gst_pct": "18",
                "default_overhead_pct": "12",
                "default_margin_pct": "15",
                "quote_validity_days": 30,
            },
        },
    )
    assert ok.status_code == 200 and ok.json()["settings"]["default_margin_pct"] == "15"
    audit = owner.get(f"{API}/audit").json()
    assert audit[0]["entity_type"] == "organization" and audit[0]["detail"] == "Organisation settings updated"


def test_referral_credits_go_to_the_referrer(register):
    a = register(company="Referrer Co")
    code = _me(a)["organization"]["referral_code"]
    register(company="New Co", referral_code=code)
    sub = a.get(f"{API}/subscription").json()
    assert sub["balance"] == 250  # 200 starter grant + 50 referral
    assert sub["ledger"][0]["reason"] == "referral"


def test_platform_admin(register, login, db):
    owner = register(company="Tenant One")
    org_id = _me(owner)["organization"]["id"]
    assert owner.get(f"{API}/admin/organizations").status_code == 403
    staff = register(company="SpecRuby Ops", email="staff@ops.example.com")
    db.execute(update(User).where(User.email == "staff@ops.example.com").values(is_platform_admin=True))
    db.commit()
    assert db.scalar(select(User.is_platform_admin).where(User.email == "staff@ops.example.com"))
    orgs = staff.get(f"{API}/admin/organizations").json()
    assert {o["name"] for o in orgs} == {"Tenant One", "SpecRuby Ops"}
    assert staff.post(f"{API}/admin/organizations/{org_id}/plan", json={"plan_code": "growth"}).status_code == 200
    assert (
        staff.post(f"{API}/admin/organizations/{org_id}/credits", json={"delta": 0, "note": "nothing"}).status_code
        == 422
    )
    assert (
        staff.post(f"{API}/admin/organizations/{org_id}/credits", json={"delta": -30, "note": "Correction"}).status_code
        == 204
    )
    sub = owner.get(f"{API}/subscription").json()
    assert sub["plan"]["code"] == "growth" and sub["balance"] == 170
    assert any(a["entity_type"] == "credits" for a in owner.get(f"{API}/audit").json())
