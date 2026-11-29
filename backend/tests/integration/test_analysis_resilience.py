"""Audit regressions: an analysis job can never stay stuck, and a charge is never left behind."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.modules.analysis.models import AnalysisJob
from app.modules.documents.demo_files import synthetic_dxf_with_text
from tests.integration.commercial_helpers import API, ok
from tests.integration.conftest import make_customer, make_rfq

pytestmark = pytest.mark.integration


@pytest.fixture
def drawing(register):
    s = register()
    rfq = make_rfq(s, make_customer(s)["id"])
    ok(
        s.post(
            f"{API}/rfqs/{rfq['id']}/documents",
            data={"kind": "dxf"},
            files={"file": ("a.dxf", synthetic_dxf_with_text(["MATL: EN8", "BORE DIA 40 H7"]), "image/vnd.dxf")},
        )
    )
    return s, rfq


def balance(s):
    return ok(s.get(f"{API}/subscription"))["balance"]


def test_queue_failure_fails_the_job_and_refunds(drawing, monkeypatch):
    from app.modules.analysis.tasks import run_drawing_analysis

    s, rfq = drawing

    def broker_down(*_a, **_k):
        raise ConnectionError("redis is down")

    monkeypatch.setattr(run_drawing_analysis, "delay", broker_down)
    before = balance(s)
    r = s.post(f"{API}/rfqs/{rfq['id']}/analysis", json={})
    assert r.status_code == 503 and r.json()["error"]["code"] == "QUEUE_UNAVAILABLE"
    assert balance(s) == before
    run = ok(s.get(f"{API}/rfqs/{rfq['id']}/analysis"))["run"]
    assert run["status"] == "failed" and run["error_code"] == "QUEUE_UNAVAILABLE"


def test_a_job_lost_by_a_dead_worker_times_out_and_can_be_rerun(drawing, db, monkeypatch):
    from app.modules.analysis.tasks import run_drawing_analysis

    s, rfq = drawing
    before = balance(s)
    with monkeypatch.context() as patched:
        patched.setattr(run_drawing_analysis, "delay", lambda *_: None)  # queued, never executed
        ok(s.post(f"{API}/rfqs/{rfq['id']}/analysis", json={}))
    db.execute(update(AnalysisJob).values(status="running", started_at=datetime.now(UTC)))
    db.commit()
    blocked = s.post(f"{API}/rfqs/{rfq['id']}/analysis", json={})
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "ANALYSIS_RUNNING"

    db.execute(update(AnalysisJob).values(started_at=datetime.now(UTC) - timedelta(hours=2)))
    db.commit()
    ok(s.post(f"{API}/rfqs/{rfq['id']}/analysis", json={}), 202)
    statuses = sorted(db.scalars(select(AnalysisJob.status)))
    assert statuses == ["failed", "succeeded"]
    assert balance(s) == before - 10  # the lost job was refunded; only the successful one is charged


def test_unreadable_drawing_fails_cleanly_with_a_refund_and_no_preview(register):
    s = register()
    rfq = make_rfq(s, make_customer(s)["id"])
    document = ok(
        s.post(
            f"{API}/rfqs/{rfq['id']}/documents",
            data={"kind": "drawing_pdf"},
            files={"file": ("bad.pdf", b"%PDF-1.7\n garbage", "application/pdf")},
        )
    )
    before = balance(s)
    ok(s.post(f"{API}/rfqs/{rfq['id']}/analysis", json={}))
    run = ok(s.get(f"{API}/rfqs/{rfq['id']}/analysis"))["run"]
    assert run["status"] == "failed" and balance(s) == before
    assert s.get(f"{API}/documents/{document['id']}/pages/1/image").status_code == 404
