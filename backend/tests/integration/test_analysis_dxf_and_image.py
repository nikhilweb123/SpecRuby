"""The analysis workflow on DXF and raster drawings, which don't need the PDF library: real parsing, real OCR."""

import cv2
import numpy as np
import pytest

from app.modules.documents.demo_files import synthetic_dxf_with_text
from tests.integration.commercial_helpers import API, ok
from tests.integration.conftest import make_customer, make_rfq

pytestmark = pytest.mark.integration

LINES = ["MATL: EN8", "Bore %%c40 H7 Ra 1.6", "Thickness 28 +/-0.05"]
LINES = [line.replace("%%c", "Ø").replace("+/-", "±") for line in LINES]


def drawing_png(lines: list[str]) -> bytes:
    """Black text on white, in plain ASCII (OpenCV's built-in font has no Ø or ±)."""
    image = np.full((600, 1400, 3), 255, np.uint8)
    for i, line in enumerate(lines):
        cv2.putText(image, line, (60, 120 + i * 140), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (0, 0, 0), 4, cv2.LINE_AA)
    return cv2.imencode(".png", image)[1].tobytes()


def upload(s, rfq_id, kind, name, data):
    return ok(
        s.post(
            f"{API}/rfqs/{rfq_id}/documents",
            data={"kind": kind},
            files={"file": (name, data, "application/octet-stream")},
        )
    )


def analyse(s, rfq_id):
    ok(s.post(f"{API}/rfqs/{rfq_id}/analysis", json={}), 202)
    result = ok(s.get(f"{API}/rfqs/{rfq_id}/analysis"))
    assert result["run"]["status"] == "succeeded", result["run"]
    return result


@pytest.fixture
def rfq(register):
    s = register()
    return s, make_rfq(s, make_customer(s)["id"])


def test_dxf_values_review_rerun_and_isolation(rfq, register):
    s, r = rfq
    upload(s, r["id"], "dxf", "part.dxf", synthetic_dxf_with_text(LINES))
    before = ok(s.get(f"{API}/subscription"))["balance"]
    result = analyse(s, r["id"])
    assert ok(s.get(f"{API}/subscription"))["balance"] == before - 10
    values = result["characteristics"]
    assert values and all(v["review_status"] == "pending" and v["method"] == "dxf" for v in values)
    assert all(v["raw_text"] and v["source_document_id"] and 0 < v["confidence"] <= 1 for v in values)
    material = next(v for v in values if v["characteristic_type"] == "material")
    assert "EN8" in material["text_value"]
    bore = next(v for v in values if v["characteristic_type"] == "diameter")
    assert (bore["nominal_value"], bore["fit_code"]) == ("40", "H7")
    assert bore["upper_tol"] is None  # fit limits are never computed or invented

    assert ok(s.post(f"{API}/characteristics/{material['id']}/confirm"))["provenance"] == "user_confirmed"
    corrected = ok(
        s.patch(
            f"{API}/characteristics/{bore['id']}",
            json={"characteristic_type": "diameter", "label": "Bore", "nominal_value": "40.5", "unit": "mm"},
        )
    )
    assert corrected["supersedes_id"] == bore["id"]
    again = {v["id"]: v for v in analyse(s, r["id"])["characteristics"]}
    assert again[material["id"]]["review_status"] == "confirmed" and corrected["id"] in again
    assert again[bore["id"]]["nominal_value"] == "40"  # the original reading is kept

    other = register(company="Other")
    assert other.get(f"{API}/rfqs/{r['id']}/analysis").status_code == 404
    assert other.post(f"{API}/characteristics/{corrected['id']}/confirm").status_code == 404


def test_real_ocr_reads_a_raster_drawing(rfq):
    s, r = rfq
    document = upload(s, r["id"], "drawing_image", "scan.png", drawing_png(["MATL: EN8", "DIA 40 H7", "THK 28"]))
    result = analyse(s, r["id"])
    assert "OCR (image)" in result["run"]["methods"]
    text = " ".join(v["raw_text"] for v in result["characteristics"])
    assert "EN8" in text, result["characteristics"]
    assert all(v["method"] == "ocr" and v["review_status"] == "pending" for v in result["characteristics"])
    preview = s.get(f"{API}/documents/{document['id']}/pages/1/image")
    assert preview.status_code == 200 and preview.content.startswith(b"\x89PNG")
    assert s.get(f"{API}/documents/{document['id']}/pages/2/image").status_code == 404


def test_oversized_image_is_refused_by_the_job_and_refunded(rfq):
    from tests.unit.test_security_hardening import png_header_only

    s, r = rfq
    document = upload(s, r["id"], "drawing_image", "bomb.png", png_header_only(60_000, 60_000))
    before = ok(s.get(f"{API}/subscription"))["balance"]
    ok(s.post(f"{API}/rfqs/{r['id']}/analysis", json={}), 202)
    run = ok(s.get(f"{API}/rfqs/{r['id']}/analysis"))["run"]
    assert run["status"] == "failed" and run["error_code"] == "UNREADABLE_DOCUMENT"
    assert ok(s.get(f"{API}/subscription"))["balance"] == before
    assert s.get(f"{API}/documents/{document['id']}/pages/1/image").status_code == 404
