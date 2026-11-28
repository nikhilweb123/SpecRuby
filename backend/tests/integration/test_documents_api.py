import hashlib
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.modules.documents.demo_files import synthetic_pdf, synthetic_step
from tests.integration.conftest import make_customer, make_rfq

pytestmark = pytest.mark.integration
API = "/api/v1"
PDF = synthetic_pdf("Test drawing", ["Bore 40 H7"])


def upload(s, rfq_id, name="drawing.pdf", data=PDF, kind="drawing_pdf"):
    return s.post(
        f"{API}/rfqs/{rfq_id}/documents", data={"kind": kind}, files={"file": (name, data, "application/pdf")}
    )


@pytest.fixture
def owner_rfq(register):
    s = register()
    return s, make_rfq(s, make_customer(s)["id"])


def test_upload_list_download_round_trip(owner_rfq):
    s, rfq = owner_rfq
    r = upload(s, rfq["id"], "FL-2290 RevC.pdf")
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["detected_type"] == "pdf" and doc["revision"] == 1 and doc["size_bytes"] == len(PDF)
    assert doc["sha256"] == hashlib.sha256(PDF).hexdigest()
    assert [d["id"] for d in s.get(f"{API}/rfqs/{rfq['id']}/documents").json()] == [doc["id"]]
    dl = s.get(f"{API}/documents/{doc['id']}/download")
    assert dl.status_code == 200 and dl.content == PDF
    assert dl.headers["content-type"] == "application/pdf"
    assert dl.headers["content-disposition"].startswith("attachment;")
    assert dl.headers["x-content-type-options"] == "nosniff"
    actions = [a["action"] for a in s.get(f"{API}/audit", params={"entity_id": doc["id"]}).json()]
    assert actions == ["download", "upload"]


def test_stored_bytes_are_encrypted(owner_rfq):
    s, rfq = owner_rfq
    doc = upload(s, rfq["id"]).json()
    me = s.get(f"{API}/auth/me").json()
    path = Path(get_settings().storage_local_path) / "org" / me["organization"]["id"] / "rfq" / rfq["id"] / doc["id"]
    on_disk = path.read_bytes()
    assert b"%PDF" not in on_disk and b"Bore 40 H7" not in on_disk


def test_same_name_creates_revisions(owner_rfq):
    s, rfq = owner_rfq
    first = upload(s, rfq["id"], "drawing.pdf").json()
    second = upload(s, rfq["id"], "DRAWING.pdf", synthetic_pdf("Rev B", [])).json()
    assert second["revision"] == 2
    assert len(s.get(f"{API}/rfqs/{rfq['id']}/documents").json()) == 2
    assert first["id"] != second["id"]


@pytest.mark.parametrize(
    ("name", "data", "kind", "status", "code"),
    [
        ("evil.pdf", b"MZ\x90\x00 executable", "drawing_pdf", 415, "UNSUPPORTED_FILE"),
        ("page.pdf", b"<html><script>alert(1)</script></html>", "drawing_pdf", 415, "UNSUPPORTED_FILE"),
        ("drawing.png", PDF, "drawing_pdf", 415, "UNSUPPORTED_FILE"),  # content/extension mismatch
        ("model.step", synthetic_step("m.step"), "drawing_pdf", 415, "UNSUPPORTED_FILE"),  # wrong kind for content
        ("empty.pdf", b"", "drawing_pdf", 415, "UNSUPPORTED_FILE"),
        ("drawing.pdf", PDF, "spaceship", 422, "INVALID_KIND"),
    ],
)
def test_rejected_uploads(owner_rfq, name, data, kind, status, code):
    s, rfq = owner_rfq
    r = upload(s, rfq["id"], name, data, kind)
    assert r.status_code == status and r.json()["error"]["code"] == code
    assert s.get(f"{API}/rfqs/{rfq['id']}/documents").json() == []


def test_oversize_rejected(owner_rfq, monkeypatch):
    s, rfq = owner_rfq
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    big = PDF + b"\0" * (1024 * 1024)
    r = upload(s, rfq["id"], "big.pdf", big)
    assert r.status_code == 413 and r.json()["error"]["code"] == "FILE_TOO_LARGE"


def test_document_limit(owner_rfq, monkeypatch):
    s, rfq = owner_rfq
    monkeypatch.setattr(get_settings(), "max_documents_per_rfq", 2)
    assert upload(s, rfq["id"], "a.pdf").status_code == 201
    assert upload(s, rfq["id"], "b.pdf").status_code == 201
    assert upload(s, rfq["id"], "c.pdf").json()["error"]["code"] == "DOCUMENT_LIMIT"


def test_path_like_filenames_are_neutralised(owner_rfq):
    s, rfq = owner_rfq
    doc = upload(s, rfq["id"], "../../../etc/passwd.pdf").json()
    assert doc["filename"] == "passwd.pdf"


def test_closed_rfq_rejects_uploads(owner_rfq):
    s, rfq = owner_rfq
    s.post(f"{API}/rfqs/{rfq['id']}/status", json={"to_status": "cancelled"})
    assert upload(s, rfq["id"]).json()["error"]["code"] == "RFQ_CLOSED"


def test_permissions(owner_rfq, invite_member):
    s, rfq = owner_rfq
    doc = upload(s, rfq["id"]).json()
    viewer = invite_member(s, "viewer")
    estimator = invite_member(s, "estimator")
    assert upload(viewer, rfq["id"]).status_code == 403
    assert viewer.get(f"{API}/documents/{doc['id']}/download").status_code == 200  # read access
    assert upload(estimator, rfq["id"], "est.pdf").status_code == 201
    assert estimator.delete(f"{API}/documents/{doc['id']}").status_code == 403  # owners/admins delete
    assert s.delete(f"{API}/documents/{doc['id']}").status_code == 204
    assert s.get(f"{API}/documents/{doc['id']}").status_code == 404  # soft-deleted = gone from the API
    assert s.get(f"{API}/documents/{doc['id']}/download").status_code == 404
    assert any(a["action"] == "delete" for a in s.get(f"{API}/audit", params={"entity_id": doc["id"]}).json())


def test_other_organisation_cannot_touch_documents(owner_rfq, register):
    a, rfq = owner_rfq
    doc = upload(a, rfq["id"]).json()
    b = register(company="Org B")
    assert b.get(f"{API}/rfqs/{rfq['id']}/documents").status_code == 404
    assert b.get(f"{API}/documents/{doc['id']}").status_code == 404
    assert b.get(f"{API}/documents/{doc['id']}/download").status_code == 404
    assert b.delete(f"{API}/documents/{doc['id']}").status_code == 404
    assert upload(b, rfq["id"]).status_code == 404
    assert a.get(f"{API}/documents/{doc['id']}/download").content == PDF  # untouched
