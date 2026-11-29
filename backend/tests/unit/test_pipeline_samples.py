"""End-to-end extraction on synthetic sample drawings: vector PDF, scanned PDF (OCR), PNG (OCR), DXF."""

import pytest

from ai.pipeline import analyse_document
from app.modules.documents.demo_files import (
    synthetic_dxf_with_text,
    synthetic_pdf,
    synthetic_png,
    synthetic_scanned_pdf,
)

FLANGE = [
    "Coupling flange FL-2290 Rev C",
    "MATL: EN8 (080M40)",
    "OD Ø114 ±0.1",
    "Bore Ø40 H7  Ra 1.6",
    "Thickness 28 ±0.05",
    "ISO 2768-m",
]


def by_type(result, ctype):
    return [v for v in result.values if v.characteristic_type == ctype]


def test_vector_pdf_reads_exact_values_with_positions():
    r = analyse_document("pdf", synthetic_pdf("FL-2290", FLANGE))
    assert r.methods == ["PDF text layer"]
    assert {v.text_value for v in by_type(r, "material")} == {"EN8 (080M40)"}
    dias = {(v.label, v.nominal_value, v.upper_tol, v.fit_code) for v in by_type(r, "diameter")}
    assert ("Outside diameter", "114", "0.1", None) in dias and ("Bore", "40", None, "H7") in dias
    assert by_type(r, "linear_dim")[0].nominal_value == "28"
    for v in r.values:
        x0, y0, x1, y1 = v.span.bbox
        assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1 and v.span.page == 1
        assert v.raw_text in v.span.text or v.raw_text == v.span.text


@pytest.mark.parametrize("make", [synthetic_scanned_pdf, synthetic_png], ids=["scanned-pdf", "png"])
def test_ocr_reads_scans_with_honest_confidence(make):
    kind = "pdf" if make is synthetic_scanned_pdf else "png"
    r = analyse_document(kind, make("FL-2290", FLANGE))
    assert any("OCR" in m for m in r.methods)
    assert all(0 < s.confidence <= 1 and s.method == "ocr" for s in r.spans)
    assert {v.text_value for v in by_type(r, "material")} == {"EN8 (080M40)"}
    assert by_type(r, "general_tolerance") and by_type(r, "surface_finish")
    assert all(v.confidence < 1.0 for v in r.values)  # OCR is never treated as certain
    # Ø is commonly lost by OCR: such sizes may only appear as inferred, low-confidence values
    for v in by_type(r, "diameter"):
        assert v.inferred or any(sym in v.raw_text for sym in ("Ø", "⌀", "∅"))


def test_dxf_text_and_dimension_entities():
    r = analyse_document("dxf", synthetic_dxf_with_text(["MATL: EN8", "Ø40 H7 Ra 1.6"], dimension=114))
    assert {v.text_value for v in by_type(r, "material")} == {"EN8 (080M40)"}
    assert ("114", "Dimension (CAD)") in {(v.nominal_value, v.label) for v in by_type(r, "linear_dim")}


def test_blank_page_yields_no_values():
    r = analyse_document("pdf", synthetic_pdf("", []))
    assert not [v for v in r.values if v.characteristic_type != "note"]


def test_unsupported_and_corrupt_inputs_raise_clear_errors():
    with pytest.raises(ValueError):
        analyse_document("step", b"ISO-10303-21;")
    with pytest.raises(Exception):  # noqa: B017 - pymupdf raises its own error type for broken files
        analyse_document("pdf", b"%PDF-1.4 truncated garbage")
