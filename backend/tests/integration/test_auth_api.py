import logging
import re

import pytest

from app.core.config import get_settings
from tests.integration.conftest import PASSWORD

pytestmark = pytest.mark.integration
API = "/api/v1"


def test_register_creates_org_owner_subscription_and_cookie(new_client):
    client = new_client()
    r = client.post(
        f"{API}/auth/register",
        json={
            "company": "Acme Turning",
            "city": "Pune",
            "full_name": "Asha Menon",
            "email": "Asha@Example.com",
            "password": PASSWORD,
        },
    )
    assert r.status_code == 201
    cookie = r.headers["set-cookie"]
    assert "specruby_refresh=" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert "Path=/api/v1/auth" in cookie
    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).json()
    assert me["user"]["email"] == "Asha@example.com"  # domain normalised, local part kept
    assert me["role"] == "org_owner"
    assert me["organization"]["name"] == "Acme Turning"
    assert "users:manage" in me["permissions"]
    sub = client.get(f"{API}/subscription", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).json()
    assert sub["plan"]["code"] == "starter" and sub["balance"] == 200 and sub["seats_used"] == 1


def test_register_rejects_duplicates_and_bad_input(register, new_client):
    register(email="taken@example.com")
    c = new_client()
    base = {"company": "Other", "city": "Pune", "full_name": "Someone", "password": PASSWORD}
    dup = c.post(f"{API}/auth/register", json={**base, "email": "TAKEN@example.com"})  # case-insensitive
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "EMAIL_TAKEN"
    weak = c.post(f"{API}/auth/register", json={**base, "email": "new@example.com", "password": "short"})
    assert weak.status_code == 422
    assert weak.json()["error"]["details"][0]["field"] == "password"
    assert c.post(f"{API}/auth/register", json={**base, "email": "not-an-email"}).status_code == 422


def test_login_errors_do_not_reveal_which_part_is_wrong(register, new_client):
    register(email="real@example.com")
    c = new_client()
    wrong_pw = c.post(f"{API}/auth/login", json={"email": "real@example.com", "password": "nope-nope-nope"})
    no_user = c.post(f"{API}/auth/login", json={"email": "ghost@example.com", "password": "nope-nope-nope"})
    assert wrong_pw.status_code == no_user.status_code == 401
    assert wrong_pw.json()["error"]["message"] == no_user.json()["error"]["message"] == "Incorrect email or password"


def test_lockout_after_repeated_failures(register, new_client):
    register(email="victim@example.com")
    c = new_client()
    for _ in range(get_settings().login_max_failures):
        assert (
            c.post(f"{API}/auth/login", json={"email": "victim@example.com", "password": "wrong-pass-1"}).status_code
            == 401
        )
    locked = c.post(f"{API}/auth/login", json={"email": "victim@example.com", "password": PASSWORD})
    assert locked.status_code == 401 and locked.json()["error"]["code"] == "ACCOUNT_LOCKED"


def test_refresh_rotates_and_reuse_revokes_the_family(register):
    s = register()
    old_cookie = s.client.cookies.get("specruby_refresh")
    first = s.client.post(f"{API}/auth/refresh")
    assert first.status_code == 200
    new_cookie = s.client.cookies.get("specruby_refresh")
    assert new_cookie and new_cookie != old_cookie
    # Replaying the rotated (old) token = theft signal: every token in the family dies.
    s.client.cookies.set("specruby_refresh", old_cookie, path="/api/v1/auth")
    replay = s.client.post(f"{API}/auth/refresh")
    assert replay.status_code == 401
    s.client.cookies.set("specruby_refresh", new_cookie, path="/api/v1/auth")
    assert s.client.post(f"{API}/auth/refresh").status_code == 401


def test_logout_ends_the_session(register):
    s = register()
    cookie = s.client.cookies.get("specruby_refresh")
    assert s.client.post(f"{API}/auth/logout").status_code == 204
    s.client.cookies.set("specruby_refresh", cookie, path="/api/v1/auth")
    assert s.client.post(f"{API}/auth/refresh").status_code == 401


@pytest.mark.parametrize("header", [None, "Bearer", "Bearer not-a-jwt", "Basic abc"])
def test_protected_endpoints_require_a_valid_token(new_client, header):
    c = new_client()
    r = c.get(f"{API}/rfqs", headers={"Authorization": header} if header else {})
    assert r.status_code == 401


def test_password_reset_flow(register, login, new_client, caplog):
    s = register(email="forgetful@example.com")
    c = new_client()
    unknown = c.post(f"{API}/auth/password/forgot", json={"email": "nobody@example.com"})
    with caplog.at_level(logging.INFO):
        known = c.post(f"{API}/auth/password/forgot", json={"email": "forgetful@example.com"})
    assert unknown.status_code == known.status_code == 202
    assert unknown.json() == known.json()  # identical answer: no account enumeration
    assert "token=" not in known.text
    token = re.search(r"reset-password\?token=(\S+)", caplog.text).group(1)

    assert (
        c.post(f"{API}/auth/password/reset", json={"token": token, "password": "brand-new-pass-7"}).status_code == 204
    )
    assert c.post(f"{API}/auth/password/reset", json={"token": token, "password": "another-pass-8"}).status_code == 400
    assert s.client.post(f"{API}/auth/refresh").status_code == 401  # old sessions ended
    assert c.post(f"{API}/auth/login", json={"email": "forgetful@example.com", "password": PASSWORD}).status_code == 401
    login("forgetful@example.com", "brand-new-pass-7")


def test_login_rate_limit(new_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_rate_limit_per_minute", 3)
    import redis

    r = redis.Redis.from_url(get_settings().redis_url)
    for key in r.scan_iter("rl:login:*"):  # only this limiter's keys; never flush a shared Redis
        r.delete(key)
    c = new_client()
    codes = [
        c.post(f"{API}/auth/login", json={"email": "x@example.com", "password": "whatever-1"}).status_code
        for _ in range(4)
    ]
    assert codes == [401, 401, 401, 429]
