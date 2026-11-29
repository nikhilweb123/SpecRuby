import pytest

from app.core.config import get_settings
from app.modules.documents.demo_files import synthetic_pdf, synthetic_scanned_pdf
from tests.integration.conftest import make_customer, make_rfq

pytestmark = pytest.mark.integration
API = "/api/v1"
FLANGE = [
    "Coupling flange FL-2290 Rev C",
    "MATL: EN8 (080M40)",
    "OD Ø114 ±0.1",
    "Bore Ø40 H7  Ra 1.6",
    "Thickness 28 ±0.05",
]
CONFLICT = ["Manifold HM-118", "AL 6061-T6", "NOTE 3: MATERIAL EN AW-6082", "Ø20 H8"]


def upload(s, rfq_id, data, name="drawing.pdf", kind="drawing_pdf"):
    r = s.post(f"{API}/rfqs/{rfq_id}/documents", data={"kind": kind}, files={"file": (name, data, "application/pdf")})
    assert r.status_code == 201, r.text
    return r.json()


def analyse(s, rfq_id, **body):
    r = s.post(f"{API}/rfqs/{rfq_id}/analysis", json=body)
    assert r.status_code == 202, r.text
    return s.get(f"{API}/rfqs/{rfq_id}/analysis").json()


@pytest.fixture
def rfq(register):
    s = register()
    return s, make_rfq(s, make_customer(s)["id"])


def test_analysis_extracts_values_with_sources_and_confidence(rfq):
    s, r = rfq
    doc = upload(s, r["id"], synthetic_pdf("FL-2290", FLANGE))
    result = analyse(s, r["id"])
    assert result["run"]["status"] == "succeeded" and result["run"]["methods"] == ["PDF text layer"]
    chars = {c["label"]: c for c in result["characteristics"]}
    bore = chars["Bore"]
    assert (bore["nominal_value"], bore["fit_code"], bore["upper_tol"], bore["lower_tol"]) == ("40", "H7", None, None)
    od = chars["Outside diameter"]
    assert (od["nominal_value"], od["upper_tol"], od["lower_tol"]) == ("114", "0.1", "-0.1")
    for c in result["characteristics"]:
        assert c["provenance"] == "extracted" and c["review_status"] == "pending"
        assert c["source_document_id"] == doc["id"] and c["page"] == 1 and len(c["bbox"]) == 4
        assert c["raw_text"] and 0 < c["confidence"] <= 1
    fields = {f["field"] for f in result["findings"]}
    assert "general_tolerance" in fields and "material" not in fields  # material present, no conflict
    sub = s.get(f"{API}/subscription").json()
    assert sub["balance"] == 190 and sub["ledger"][0]["reason"] == "analysis"


def test_scanned_drawing_uses_ocr_and_flags_conflict(rfq):
    s, r = rfq
    upload(s, r["id"], synthetic_scanned_pdf("HM-118", CONFLICT), "HM-118_scan.pdf")
    result = analyse(s, r["id"])
    assert result["run"]["methods"] == ["OCR (scanned page)"]
    assert all(c["method"] == "ocr" and c["confidence"] < 1 for c in result["characteristics"])
    conflict = [f for f in result["findings"] if f["finding_type"] == "conflict"]
    assert conflict and conflict[0]["field"] == "material" and conflict[0]["severity"] == "critical"


def test_failed_analysis_refunds_credits(rfq):
    s, r = rfq
    upload(s, r["id"], b"%PDF-1.4\nthis is not really a pdf", "broken.pdf")  # passes the header sniff only
    result = analyse(s, r["id"])
    assert result["run"]["status"] == "failed" and result["run"]["error_message"]
    sub = s.get(f"{API}/subscription").json()
    assert sub["balance"] == 200 and [e["reason"] for e in sub["ledger"][:2]] == ["refund", "analysis"]


def test_preconditions(rfq, monkeypatch):
    s, r = rfq
    no_docs = s.post(f"{API}/rfqs/{r['id']}/analysis", json={})
    assert no_docs.status_code == 422 and no_docs.json()["error"]["code"] == "NO_DRAWINGS"
    upload(s, r["id"], synthetic_pdf("x", FLANGE))
    monkeypatch.setattr(get_settings(), "analysis_credits_per_document", 10_000)
    poor = s.post(f"{API}/rfqs/{r['id']}/analysis", json={})
    assert poor.status_code == 402 and poor.json()["error"]["code"] == "INSUFFICIENT_CREDITS"


def test_review_confirm_reject_correct_and_manual(rfq):
    s, r = rfq
    upload(s, r["id"], synthetic_pdf("FL-2290", FLANGE))
    chars = {c["label"]: c for c in analyse(s, r["id"])["characteristics"]}
    bore, od, thick = chars["Bore"], chars["Outside diameter"], chars["Thickness"]

    confirmed = s.post(f"{API}/characteristics/{bore['id']}/confirm").json()
    assert confirmed["provenance"] == "user_confirmed" and confirmed["reviewed_by"] == "Owner Person"
    assert s.post(f"{API}/characteristics/{bore['id']}/confirm").status_code == 409
    assert s.post(f"{API}/characteristics/{thick['id']}/reject").json()["review_status"] == "rejected"

    corrected = s.patch(
        f"{API}/characteristics/{od['id']}",
        json={
            "characteristic_type": "diameter",
            "label": "Outside diameter",
            "nominal_value": "114",
            "unit": "mm",
            "upper_tol": "0.05",
            "lower_tol": "-0.05",
            "is_critical": True,
        },
    )
    assert corrected.status_code == 200
    new = corrected.json()
    assert (
        new["supersedes_id"] == od["id"] and new["provenance"] == "user_confirmed" and new["raw_text"] == od["raw_text"]
    )
    after = {c["id"]: c for c in s.get(f"{API}/rfqs/{r['id']}/analysis").json()["characteristics"]}
    assert after[od["id"]]["review_status"] == "corrected" and after[od["id"]]["upper_tol"] == "0.1"  # original kept

    bad = s.post(
        f"{API}/rfqs/{r['id']}/characteristics",
        json={"characteristic_type": "linear_dim", "label": "Length", "nominal_value": "50", "upper_tol": "0.1"},
    )
    assert bad.status_code == 422
    manual = s.post(
        f"{API}/rfqs/{r['id']}/characteristics",
        json={"characteristic_type": "general_tolerance", "label": "General tolerance", "text_value": "ISO 2768-m"},
    ).json()
    assert (
        manual["provenance"] == "user_entered" and manual["method"] == "manual" and manual["source_document_id"] is None
    )
    actions = [a["action"] for a in s.get(f"{API}/audit").json()]
    assert {"confirm", "reject", "correct", "create"} <= set(actions)


def test_rerun_keeps_reviewed_work(rfq):
    s, r = rfq
    upload(s, r["id"], synthetic_pdf("FL-2290", FLANGE))
    first = analyse(s, r["id"])
    bore = next(c for c in first["characteristics"] if c["label"] == "Bore")
    s.post(f"{API}/characteristics/{bore['id']}/confirm")
    s.post(
        f"{API}/rfqs/{r['id']}/characteristics",
        json={"characteristic_type": "general_tolerance", "label": "General tolerance", "text_value": "ISO 2768-m"},
    )
    second = analyse(s, r["id"])
    bores = [c for c in second["characteristics"] if c["label"] == "Bore"]
    assert len(bores) == 1 and bores[0]["id"] == bore["id"]  # not duplicated, still confirmed
    assert "general_tolerance" not in {f["field"] for f in second["findings"]}  # satisfied by the engineer's entry
    assert s.post(f"{API}/rfqs/{r['id']}/analysis", json={}).status_code == 202


def test_findings_and_permissions(rfq, invite_member):
    s, r = rfq
    upload(s, r["id"], synthetic_pdf("HM", CONFLICT))
    finding = next(f for f in analyse(s, r["id"])["findings"] if f["finding_type"] == "conflict")
    estimator = invite_member(s, "estimator")
    assert (
        estimator.patch(f"{API}/findings/{finding['id']}", json={"status": "resolved", "note": "x"}).status_code == 403
    )
    char = s.get(f"{API}/rfqs/{r['id']}/analysis").json()["characteristics"][0]
    assert estimator.post(f"{API}/characteristics/{char['id']}/confirm").status_code == 403
    assert s.patch(f"{API}/findings/{finding['id']}", json={"status": "resolved", "note": ""}).status_code == 422
    done = s.patch(
        f"{API}/findings/{finding['id']}",
        json={"status": "resolved", "note": "Customer confirmed EN AW-6082-T6 by email"},
    )
    assert done.json()["status"] == "resolved"
    assert s.patch(f"{API}/findings/{finding['id']}", json={"status": "waived", "note": "again"}).status_code == 409


def test_page_preview(rfq):
    s, r = rfq
    doc = upload(s, r["id"], synthetic_pdf("FL-2290", FLANGE))
    png = s.get(f"{API}/documents/{doc['id']}/pages/1/image")
    assert (
        png.status_code == 200
        and png.headers["content-type"] == "image/png"
        and png.content[:8] == b"\x89PNG\r\n\x1a\n"
    )
    assert s.get(f"{API}/documents/{doc['id']}/pages/9/image").status_code == 404
