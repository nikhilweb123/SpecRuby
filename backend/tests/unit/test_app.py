import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_liveness(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "SpecRuby"}


def test_request_id_generated_and_echoed(client):
    assert len(client.get("/api/v1/health").headers["x-request-id"]) == 32
    assert client.get("/api/v1/health", headers={"X-Request-ID": "abc-123"}).headers["x-request-id"] == "abc-123"


def test_unsafe_request_id_replaced(client):
    assert client.get("/api/v1/health", headers={"X-Request-ID": "bad id\n"}).headers["x-request-id"] != "bad id\n"


def test_unknown_route_uses_error_shape(client):
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    body = response.json()["error"]
    assert body["code"] == "NOT_FOUND"
    assert body["request_id"] == response.headers["x-request-id"]


def test_readiness_reports_each_failure_without_leaking_details(client, monkeypatch, tmp_path):
    from app.modules.system import router as system

    def broken():
        raise ConnectionError("password=secret host=db")

    monkeypatch.setattr(system, "_check_database", broken)
    monkeypatch.setattr(system, "_check_redis", broken)
    monkeypatch.setattr(system, "_check_storage", lambda: {"ok": True, "detail": "read/write ok"})
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["database"] == {"ok": False, "detail": "ConnectionError"}
    assert body["checks"]["redis"]["ok"] is False
    assert body["checks"]["storage"]["ok"] is True
    assert "secret" not in response.text


def test_settings_require_strong_secret(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "short")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_cors_origins_accept_comma_list(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test, http://b.test")
    assert Settings(_env_file=None).cors_origins == ["http://a.test", "http://b.test"]


def test_docs_disabled_in_production(monkeypatch):
    from app.core.config import get_settings
    from app.main import create_app

    for name, value in {
        "ENVIRONMENT": "production",
        "SECRET_KEY": "k3J9-vQ2mZ8xW5tR7yU1iO4pA6sD0fGhLcXbNnMq",
        "PUBLIC_APP_URL": "https://app.example.com",
        "CORS_ORIGINS": "https://app.example.com",
        "CELERY_TASK_ALWAYS_EAGER": "false",
    }.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    try:
        from fastapi.testclient import TestClient

        assert TestClient(create_app()).get("/api/v1/docs").status_code == 404
    finally:
        get_settings.cache_clear()
