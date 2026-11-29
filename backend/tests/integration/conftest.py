"""Fixtures for API tests against a real PostgreSQL test database (+ Redis for rate limits).

Run natively:  DATABASE_URL=postgresql+psycopg://specruby:<pw>@127.0.0.1:5433/specruby_test \
               REDIS_URL=redis://127.0.0.1:6379/15 pytest -m integration
"""

import os
import subprocess
import sys
import uuid
from pathlib import Path

os.environ.setdefault("AUTH_RATE_LIMIT_PER_MINUTE", "100000")  # individual tests lower it explicitly
os.environ.setdefault("CELERY_TASK_ALWAYS_EAGER", "true")  # analysis jobs run inline in API tests

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db.session import get_engine, get_sessionmaker  # noqa: E402

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "correct-horse-9"
KEEP = {"plans", "alembic_version"}  # reference data seeded by migrations


@pytest.fixture(scope="session", autouse=True)
def migrated():
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, check=True)  # noqa: S603


@pytest.fixture(autouse=True)
def clean_db(migrated):
    with get_engine().begin() as conn:
        tables = [r[0] for r in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'"))]
        wipe = [t for t in tables if t not in KEEP]
        if wipe:
            conn.execute(text(f"TRUNCATE {', '.join(wipe)} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
def db():
    session = get_sessionmaker()()
    yield session
    session.close()


@pytest.fixture
def new_client():
    """Each call returns an independent client (its own cookie jar = its own browser)."""
    from app.main import create_app

    app = create_app()
    clients = []

    def make() -> TestClient:
        c = TestClient(app, raise_server_exceptions=True)
        clients.append(c)
        return c

    yield make
    for c in clients:
        c.close()


class Session:
    """A signed-in user: a client plus helpers that send the bearer token."""

    def __init__(self, client: TestClient, token: str):
        self.client = client
        self.token = token

    @property
    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}

    def get(self, url, **kw):
        return self.client.get(url, headers=self.headers, **kw)

    def post(self, url, **kw):
        return self.client.post(url, headers=self.headers, **kw)

    def patch(self, url, **kw):
        return self.client.patch(url, headers=self.headers, **kw)

    def put(self, url, **kw):
        return self.client.put(url, headers=self.headers, **kw)

    def delete(self, url, **kw):
        return self.client.delete(url, headers=self.headers, **kw)


@pytest.fixture
def register(new_client):
    def _register(company: str = "Acme Turning", email: str | None = None, **extra) -> Session:
        client = new_client()
        email = email or f"owner-{uuid.uuid4().hex[:8]}@example.com"
        r = client.post(
            "/api/v1/auth/register",
            json={
                "company": company,
                "city": "Pune",
                "full_name": "Owner Person",
                "email": email,
                "password": PASSWORD,
                **extra,
            },
        )
        assert r.status_code == 201, r.text
        return Session(client, r.json()["access_token"])

    return _register


@pytest.fixture
def login(new_client):
    def _login(email: str, password: str = PASSWORD, **extra) -> Session:
        client = new_client()
        r = client.post("/api/v1/auth/login", json={"email": email, "password": password, **extra})
        assert r.status_code == 200, r.text
        return Session(client, r.json()["access_token"])

    return _login


@pytest.fixture
def invite_member(new_client):
    """Owner/admin session invites `email` with `role`; the invitee accepts. Returns the invitee's session."""

    def _invite(admin: Session, role: str, email: str | None = None) -> Session:
        email = email or f"{role}-{uuid.uuid4().hex[:6]}@example.com"
        r = admin.post(
            "/api/v1/invitations", json={"email": email, "full_name": f"{role.title()} Person", "role": role}
        )
        assert r.status_code == 201, r.text
        token = r.json()["invite_url"].split("token=")[1]
        client = new_client()
        r = client.post("/api/v1/auth/invitations/accept", json={"token": token, "password": PASSWORD})
        assert r.status_code == 200, r.text
        return Session(client, r.json()["access_token"])

    return _invite


def make_customer(s: Session, code: str = "KDS", name: str = "Kaveri Drivetrain") -> dict:
    r = s.post("/api/v1/customers", json={"name": name, "code": code, "city": "Chennai"})
    assert r.status_code == 201, r.text
    return r.json()


def make_rfq(s: Session, customer_id: str, **overrides) -> dict:
    body = {
        "customer_id": customer_id,
        "part_name": "Coupling flange",
        "part_number": "FL-2290",
        "part_revision": "C",
        "part_family": "flange",
        "quantities": [500],
        "due_date": "2026-12-31",
        **overrides,
    }
    r = s.post("/api/v1/rfqs", json=body)
    assert r.status_code == 201, r.text
    return r.json()
