"""Liveness and readiness probes."""

import logging
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from redis import Redis
from sqlalchemy import text

from app.core.config import get_settings
from app.core.storage import get_storage
from app.db.session import get_engine

router = APIRouter(tags=["system"])
logger = logging.getLogger(__name__)

_ALEMBIC_INI = Path(__file__).resolve().parents[3] / "alembic.ini"


def _expected_migration_head() -> str | None:
    config = Config(str(_ALEMBIC_INI))
    config.set_main_option("script_location", str(_ALEMBIC_INI.parent / "alembic"))
    return ScriptDirectory.from_config(config).get_current_head()


def _check_database() -> dict:
    with get_engine().connect() as conn:
        conn.execute(text("SELECT 1"))
        current = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
    head = _expected_migration_head()
    if current != head:
        return {"ok": False, "detail": f"migrations not applied (db={current}, code={head})"}
    return {"ok": True, "detail": f"migration {current}"}


def _check_redis() -> dict:
    client = Redis.from_url(get_settings().redis_url, socket_connect_timeout=2, socket_timeout=2)
    try:
        client.ping()
    finally:
        client.close()
    return {"ok": True, "detail": "ping ok"}


def _check_storage() -> dict:
    get_storage().check()
    return {"ok": True, "detail": "read/write ok"}


@router.get("/health")
def health() -> dict:
    """Liveness: the process is up. Does not touch dependencies."""
    return {"status": "ok", "service": get_settings().app_name}


@router.get("/health/ready")
def ready() -> JSONResponse:
    """Readiness: database (with migrations at head), Redis and file storage all reachable."""
    checks: dict[str, dict] = {}
    for name, check in (("database", _check_database), ("redis", _check_redis), ("storage", _check_storage)):
        try:
            checks[name] = check()
        except Exception as exc:  # report every failing dependency, not just the first
            logger.warning("readiness check failed", extra={"path": name}, exc_info=exc)
            checks[name] = {"ok": False, "detail": type(exc).__name__}
    ok = all(c["ok"] for c in checks.values())
    return JSONResponse({"status": "ready" if ok else "not_ready", "checks": checks}, status_code=200 if ok else 503)
