"""Audit sweep over every route the application exposes, so a new endpoint can't ship without protection."""

import re
import uuid

import pytest

from app.main import create_app

pytestmark = pytest.mark.integration

PUBLIC = {
    ("GET", "/api/v1/health"),
    ("GET", "/api/v1/health/ready"),
    ("POST", "/api/v1/auth/register"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),  # authenticated by the httpOnly refresh cookie
    ("POST", "/api/v1/auth/logout"),
    ("POST", "/api/v1/auth/password/forgot"),
    ("POST", "/api/v1/auth/password/reset"),
    ("GET", "/api/v1/auth/invitations/{token}"),
    ("POST", "/api/v1/auth/invitations/accept"),
}
# Writes a viewer may make: none besides managing their own session.
SESSION_ONLY = {("POST", "/api/v1/auth/switch-organization")}


def routes() -> list[tuple[str, str]]:
    paths = create_app().openapi()["paths"]
    return sorted((method.upper(), path) for path, item in paths.items() for method in item)


def concrete(path: str) -> str:
    path = path.replace("{token}", "not-a-real-token-value").replace("{page}", "1")
    return re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)


def test_the_route_list_is_the_one_audited():
    found = routes()
    assert len(found) >= 100, len(found)
    assert set(found) >= PUBLIC


@pytest.mark.parametrize(("method", "path"), [r for r in routes() if r not in PUBLIC])
def test_every_private_route_rejects_anonymous_and_forged_callers(method, path, new_client):
    client = new_client()
    for headers in ({}, {"Authorization": "Bearer not.a.jwt"}, {"Authorization": "Basic dXNlcjpwdw=="}):
        r = client.request(method, concrete(path), headers=headers)
        assert r.status_code == 401, (method, path, headers, r.status_code, r.text[:200])
        assert set(r.json()["error"]) == {"code", "message", "details", "request_id"}


def test_a_viewer_cannot_write_anything_and_no_route_crashes(register, invite_member):
    owner = register()
    viewer = invite_member(owner, "viewer")
    problems = []
    for method, path in routes():
        if (method, path) in PUBLIC or (method, path) in SESSION_ONLY:
            continue
        kwargs = {} if method in ("GET", "DELETE") else {"json": {}}
        r = viewer.client.request(method, concrete(path), headers=viewer.headers, **kwargs)
        if r.status_code >= 500:
            problems.append((method, path, r.status_code, "server error"))
        # 403 = role refused. 422 = body validation ran first (FastAPI order): nothing is written either way.
        elif method != "GET" and r.status_code not in (403, 422):
            problems.append((method, path, r.status_code, "write not refused"))
    assert not problems, problems


def test_validation_errors_never_return_500_on_hostile_input(register):
    s = register()
    hostile = [
        {"json": {"name": "x" * 100_000}},
        {"json": []},
        {"content": b"\x00\xff{{{", "headers": {"Content-Type": "application/json"}},
        {"json": {"quantities": [10**30], "valid_until": "9999-99-99"}},
        {"json": {"name": "nul\u0000byte", "code": "NB", "city": "'; DROP TABLE rfqs; --"}},
    ]
    problems = []
    for method, path in routes():
        if method == "GET" or (method, path) in PUBLIC:
            continue
        for kwargs in hostile:
            headers = {**s.headers, **kwargs.get("headers", {})}
            body = {k: v for k, v in kwargs.items() if k != "headers"}
            r = s.client.request(method, concrete(path), headers=headers, **body)
            if r.status_code >= 500:
                problems.append((method, path, r.status_code, list(kwargs)[0]))
    assert not problems, problems
    assert s.get("/api/v1/rfqs").status_code == 200


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("post", "/api/v1/customers", {"name": "Nul\u0000 Name", "code": "NUL"}),
        ("get", "/api/v1/rfqs?q=%00", None),
        ("get", "/api/v1/rfqs?page=99999999999999999999", None),
    ],
)
def test_nul_bytes_and_absurd_numbers_are_client_errors(register, method, path, body):
    s = register()
    r = getattr(s, method)(path, **({"json": body} if body else {}))
    assert r.status_code < 500, r.text
