"""Parser rules: exact readings, tolerances only when written, nothing invented."""

import pytest

from ai.gaps import find_gaps
from ai.parse import parse_span
from ai.types import TextSpan


def span(text: str, method: str = "pdf_text", confidence: float = 1.0, kind: str = "text") -> TextSpan:
    return TextSpan(text, 1, (0.1, 0.1, 0.5, 0.12), confidence, method, kind)


def only(text: str, **kw):
    values = parse_span(span(text, **kw))
    assert len(values) == 1, values
    return values[0]


@pytest.mark.parametrize(
    ("text", "nominal", "upper", "lower", "fit"),
    [
        ("Ø40 H7", "40", None, None, "H7"),  # fit limits are NOT computed (never invented)
        ("Ø114 ±0.1", "114", "0.1", "-0.1", None),
        ("⌀35 k6", "35", None, None, "k6"),
        ("Ø25 +0.02/-0.01", "25", "0.02", "-0.01", None),
        ("DIA 12,5 ±0,05", "12.5", "0.05", "-0.05", None),
    ],
)
def test_diameters(text, nominal, upper, lower, fit):
    v = only(text)
    assert (v.characteristic_type, v.nominal_value, v.upper_tol, v.lower_tol, v.fit_code) == (
        "diameter",
        nominal,
        upper,
        lower,
        fit,
    )
    assert v.raw_text and v.confidence >= 0.9 and not v.inferred


def test_context_label_and_criticality():
    v = parse_span(span("Bore Ø40 H7  Ra 1.6"))
    bore = next(x for x in v if x.characteristic_type == "diameter")
    assert bore.label == "Bore" and bore.is_critical
    assert next(x for x in v if x.characteristic_type == "surface_finish").nominal_value == "1.6"


def test_linear_tolerance_only_when_written():
    v = only("28 ±0.05")
    assert (v.characteristic_type, v.nominal_value, v.upper_tol, v.lower_tol) == ("linear_dim", "28", "0.05", "-0.05")
    assert parse_span(span("28")) == []  # a bare number in text is never a dimension
    assert parse_span(span("HM-118 Rev A")) == []


@pytest.mark.parametrize(
    ("text", "ctype", "value"),
    [
        ("MATL: EN8 (080M40)", "material", "EN8 (080M40)"),
        ("20MnCr5 CASE CARB.", "material", "20MnCr5"),
        ("NOTE 3: MATERIAL EN AW-6082", "material", "EN AW-6082"),
        ("MATERIAL: UNOBTAINIUM 9000", "material", "UNOBTAINIUM 9000"),  # unknown grade: kept as written
        ("4X M18x1.5", "thread", "4X M18 x 1.5"),
        ("58-62 HRC", "hardness", "58–62 HRC"),
        ("ISO 2768-m", "general_tolerance", "ISO 2768-m"),
    ],
)
def test_specifications(text, ctype, value):
    v = [x for x in parse_span(span(text)) if x.characteristic_type == ctype][0]
    assert v.text_value == value and v.raw_text == text


def test_unknown_material_gets_low_certainty():
    v = only("MATERIAL: UNOBTAINIUM 9000")
    assert v.confidence < 0.7


def test_mass_and_envelope():
    assert only("NOTE 5: FORGED PREFORM WT 4.2 KG").nominal_value == "4.2"
    assert only("120 x 80 x 60").nominal_value == "120 × 80 × 60"


def test_ocr_confidence_carries_through():
    v = only("Ø40 H7", method="ocr", confidence=0.8)
    assert v.confidence == pytest.approx(0.76)


def test_ocr_missing_diameter_symbol_is_inferred_not_extracted():
    v = only("Bore 40 H7", method="ocr", confidence=0.97)
    assert v.inferred and v.characteristic_type == "diameter" and v.fit_code == "H7" and v.confidence < 0.7
    assert parse_span(span("Bore 40 H7")) == [] or not any(x.inferred for x in parse_span(span("Bore 40 H7")))


def test_ocr_lost_plus_minus_is_not_guessed():
    assert parse_span(span("28-0.05", method="ocr", confidence=0.99)) == []


def test_cad_dimension_entities():
    v = only("114", method="dxf", kind="dimension")
    assert (v.characteristic_type, v.nominal_value) == ("linear_dim", "114")


def _values(*texts):
    out = []
    for t in texts:
        out.extend(parse_span(span(t)))
    return out


def test_gaps_material_conflict_and_missing():
    findings = find_gaps(_values("AL 6061-T6", "NOTE 3: MATERIAL EN AW-6082", "Ø20 H8"), True, 1)
    fields = {(f.finding_type, f.field) for f in findings}
    assert ("conflict", "material") in fields
    assert ("missing", "general_tolerance") in fields and ("missing", "surface_finish") in fields
    assert ("info", "fit_limits") in fields


def test_gaps_complete_drawing_has_no_missing():
    findings = find_gaps(_values("MATL: EN8", "Ø40 H7 Ra 1.6", "ISO 2768-m"), True, 1)
    assert not [f for f in findings if f.finding_type in ("missing", "conflict")]


def test_gaps_unreadable_drawing():
    findings = find_gaps([], False, 1)
    assert len(findings) == 1 and findings[0].severity == "critical"


def test_gaps_respect_engineer_confirmed_values():
    findings = find_gaps([], True, 1, frozenset({"material", "general_tolerance", "surface_finish", "diameter"}))
    assert findings == []


@pytest.mark.parametrize(
    "text",
    [
        "MATL: EN8 (080M40)",  # was also read as a diameter 80 with fit "M40"
        "MATL: EN8(080M40)",
        "080M40",
        "MATERIAL: 070M20",  # grade not in the known list
        "MATL: 080M15",  # "M15" looks like a valid fit grade: the material label must claim it
        "EN19 (709M40)",
        "(817M40)",
        "EN24 817M40",
    ],
)
def test_material_designations_are_never_read_as_dimensions(text):
    values = parse_span(span(text, method="ocr", confidence=0.97))
    assert not [v for v in values if v.characteristic_type == "diameter"], values


@pytest.mark.parametrize(
    ("text", "nominal", "fit"),
    [
        ("Bore 40 H7", "40", "H7"),
        ("040 H7", "40", "H7"),  # Ø read as a zero
        ("O35 k6", "35", "k6"),
        ("120H11", "120", "H11"),
        ("25 H18", "25", "H18"),  # the coarsest ISO 286 tolerance grade
        ("MATL: EN8  Bore 40 H7", "40", "H7"),  # a material on the same line doesn't hide a real size
    ],
)
def test_real_fits_are_still_proposed_when_ocr_loses_the_diameter_symbol(text, nominal, fit):
    found = [v for v in parse_span(span(text, method="ocr", confidence=0.97)) if v.characteristic_type == "diameter"]
    assert [(v.nominal_value, v.fit_code, v.inferred) for v in found] == [(nominal, fit, True)], found


def test_material_is_still_read_alongside_the_fix():
    v = only("MATL: EN8 (080M40)", method="ocr", confidence=0.97)
    assert (v.characteristic_type, v.text_value) == ("material", "EN8 (080M40)")


@pytest.mark.parametrize(
    ("text", "grade"),
    [
        ("St 52-3", "St 52-3"),
        ("St52-3", "St 52-3"),
        ("USt 37-2", "USt 37-2"),
        ("RSt 37-2", "RSt 37-2"),
        ("St 37-2", "St 37-2"),
        ("DOMEX 355", "DOMEX 355"),
    ],
)
def test_older_structural_steels_are_kept_as_written(text, grade):
    v = only(text)
    assert (v.characteristic_type, v.text_value) == ("material", grade)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ISO 2768-mK", "ISO 2768-mK"),
        ("PER ISO 2768-fH", "ISO 2768-fH"),
        ("ISO 2768-m", "ISO 2768-m"),
        ("ISO2768 mk", "ISO 2768-mK"),
    ],
)
def test_general_tolerance_keeps_the_geometry_class(text, expected):
    assert only(text).text_value == expected


@pytest.mark.parametrize(("text", "written"), [("2x45\u00b0", "2 x 45\u00b0"), ("12 X 30\u00b0", "12 x 30\u00b0")])
def test_chamfer_keeps_its_length(text, written):
    v = only(text)
    assert (v.characteristic_type, v.text_value) == ("angle", f"Chamfer {written}")


def test_a_plain_angle_is_not_called_a_chamfer():
    v = only("45\u00b0")
    assert (v.label, v.text_value) == ("Angle", None)


@pytest.mark.parametrize(("text", "radius"), [("4xR5", "5"), ("2XR10,5", "10.5"), ("R15", "15")])
def test_radius_with_a_count(text, radius):
    v = only(text)
    assert (v.characteristic_type, v.nominal_value) == ("radius", radius)


@pytest.mark.parametrize("text", ["BR15", "2xBR15"])
def test_letters_before_r_still_do_not_make_a_radius(text):
    assert not [v for v in parse_span(span(text)) if v.characteristic_type == "radius"]


def test_a_cell_holding_only_a_weight_is_read_with_lower_certainty():
    v = only("7,25 kg")
    assert (v.characteristic_type, v.nominal_value, v.unit) == ("mass", "7.25", "kg") and v.confidence < 0.8
    assert not parse_span(span("Max load 500 kg"))
