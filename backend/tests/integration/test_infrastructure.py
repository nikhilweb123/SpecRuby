"""Run inside docker compose: `docker compose run --rm api pytest -m integration`."""

import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from app.core.config import get_settings

pytestmark = pytest.mark.integration
BACKEND = Path(__file__).resolve().parents[2]


def alembic(*args: str) -> None:
    subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, check=True)  # noqa: S603


def current_revision() -> str | None:
    engine = create_engine(get_settings().database_url)
    try:
        with engine.connect() as conn:
            exists = conn.execute(text("SELECT to_regclass('alembic_version')")).scalar()
            return conn.execute(text("SELECT version_num FROM alembic_version")).scalar() if exists else None
    finally:
        engine.dispose()


def test_migrations_downgrade_and_upgrade_cleanly():
    alembic("upgrade", "head")
    head = current_revision()
    assert head is not None
    alembic("downgrade", "base")
    assert current_revision() is None
    alembic("upgrade", "head")
    assert current_revision() == head


def test_readiness_all_dependencies_up(client):
    alembic("upgrade", "head")
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200, response.text
    assert all(check["ok"] for check in response.json()["checks"].values())


def test_celery_round_trip():
    """Requires the worker service to be running."""
    from worker.tasks import ping

    assert ping.delay().get(timeout=20) == "pong"
