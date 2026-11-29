"""Quotation totals, template placeholders and the PDF/XLSX renderers. Expected figures are worked by hand."""

import io
from decimal import Decimal

import pymupdf
import pytest
from openpyxl import load_workbook

from app.modules.quotations import render
from app.modules.quotations.schemas import TemplateContent
from engines.quotation.template import fill, unknown_placeholders
from engines.quotation.totals import ChargeIn, OptionIn, calculate_quote_totals

D = Decimal


def test_single_option_with_discount_charges_freight_and_tax():
    result = calculate_quote_totals(
        [OptionIn(500, "412.37")],
        tax_pct="18",
        discount_pct="2.5",
        freight="1500",
        charges=[ChargeIn("Fixture", "12000.00")],
    )
    o = result.options[0]
    assert o.goods == D("206185.00")  # 412.37 × 500
    assert o.discount == D("5154.63")  # 2.5% = 5154.625 → half-up
    assert o.taxable == D("214530.37")  # 206185.00 − 5154.63 + 12000 + 1500
    assert o.tax == D("38615.47")  # 18% = 38615.4666
    assert o.total == D("253145.84")


def test_price_breaks_are_alternatives_not_summed():
    result = calculate_quote_totals([OptionIn(1000, "90"), OptionIn(500, "100")], tax_pct="18")
    assert [o.quantity for o in result.options] == [500, 1000]
    assert [o.total for o in result.options] == [D("59000.00"), D("106200.00")]
    assert not hasattr(result, "grand_total")


def test_one_time_charge_applies_to_every_option_and_is_not_discounted():
    result = calculate_quote_totals(
        [OptionIn(10, "100"), OptionIn(20, "100")], tax_pct="0", discount_pct="10", charges=[ChargeIn("Tool", "50")]
    )
    assert [o.total for o in result.options] == [D("950.00"), D("1850.00")]


@pytest.mark.parametrize(
    ("options", "kwargs", "message"),
    [
        ([], {"tax_pct": "18"}, "at least one"),
        ([OptionIn(0, "1")], {"tax_pct": "18"}, "quantity"),
        ([OptionIn(5, "1"), OptionIn(5, "2")], {"tax_pct": "18"}, "different"),
        ([OptionIn(5, "-1")], {"tax_pct": "18"}, "negative"),
        ([OptionIn(5, "1.005")], {"tax_pct": "18"}, "2 decimal"),
        ([OptionIn(5, "1")], {"tax_pct": "101"}, "between 0 and 100"),
        ([OptionIn(5, "1")], {"tax_pct": "18", "discount_pct": "-1"}, "between 0 and 100"),
        ([OptionIn(5, "1")], {"tax_pct": "18", "freight": "-1"}, "negative"),
        ([OptionIn(i, "1") for i in range(1, 12)], {"tax_pct": "18"}, "at most 10"),
    ],
)
def test_invalid_inputs_are_rejected(options, kwargs, message):
    with pytest.raises(ValueError, match=message):
        calculate_quote_totals(options, **kwargs)


def test_floats_are_rejected():
    with pytest.raises(TypeError):
        calculate_quote_totals([OptionIn(1, 1.5)], tax_pct="18")


def test_placeholders_are_substituted_once_and_unknown_ones_rejected():
    assert fill("Dear {{ contact_name }} of {{customer_name}}", {"contact_name": "A", "customer_name": "B"}) == (
        "Dear A of B"
    )
    # a substituted value is not scanned again
    assert fill("{{customer_name}}", {"customer_name": "{{part_name}}", "part_name": "x"}) == "{{part_name}}"
    assert unknown_placeholders("{{ config.secret_key }} {{__class__}}") == ["__class__", "config.secret_key"]
    with pytest.raises(ValueError):
        fill("{{secret_key}}", {})
    with pytest.raises(ValueError, match="Unknown placeholder"):
        TemplateContent(intro="{{password}}")


def document(**over):
    totals = calculate_quote_totals(
        [OptionIn(500, "412.37"), OptionIn(1000, "398.10")],
        tax_pct="18",
        discount_pct="2.5",
        charges=[ChargeIn("Fixture <b>", "12000")],
    )
    doc = {
        "is_draft": False,
        "quote_number": "Q-2026-0001",
        "revision": 1,
        "quote_date": "2026-11-29",
        "valid_until": "2026-12-29",
        "rfq_number": "RFQ-1001",
        "company": {"name": "Acme", "legal_name": "Acme Pvt Ltd", "gstin": "", "address": "Plot 1", "city": "Pune"},
        "customer": {"name": "Kaveri <script>", "contact_name": '=HYPERLINK("http://x")', "city": "Chennai"},
        "part": {"name": "Coupling flange", "number": "FL-2290", "revision": "C"},
        "heading": "QUOTATION",
        "intro": "=1+1",
        "terms": "Payment 30 days",
        "footer": "",
        "signature_label": "Authorised signatory",
        "tax_label": "GST",
        "accent_color": "#1f3a66",
        "show_rfq_reference": True,
        "discount_pct": "2.5",
        "tax_pct": "18",
        "totals": {
            "options": [{k: (v if k == "quantity" else str(v)) for k, v in vars(o).items()} for o in totals.options],
            "charges": [{"description": d, "amount": str(a)} for d, a in totals.charges],
        },
    }
    return {**doc, **over}


def pdf_text(content: bytes) -> str:
    with pymupdf.open(stream=content, filetype="pdf") as pdf:
        return " ".join(" ".join(page.get_text() for page in pdf).split())


def test_pdf_contains_the_calculated_figures_and_escapes_markup():
    doc = document()
    text = pdf_text(render.render_pdf(doc))
    for expected in ("Q-2026-0001", "Revision 1", "Acme Pvt Ltd", "FL-2290", "Payment 30 days", "RFQ-1001"):
        assert expected in text
    assert "Kaveri <script>" in text and "Fixture <b>" in text  # shown literally, not interpreted
    for option in doc["totals"]["options"]:
        assert render._inr(option["total"]) in text
    assert "not added together" in text and "DRAFT" not in text
    assert "DRAFT" in pdf_text(render.render_pdf(document(is_draft=True)))


def test_long_pdf_runs_onto_more_pages():
    content = render.render_pdf(document(terms="\n".join(f"Clause {i}" for i in range(200))))
    with pymupdf.open(stream=content, filetype="pdf") as pdf:
        assert pdf.page_count > 1
    assert "Clause 199" in pdf_text(content)


@pytest.mark.parametrize(
    ("value", "shown"),
    [("0.00", "0.00"), ("999.50", "999.50"), ("1000.00", "1,000.00"), ("12345678.90", "1,23,45,678.90")],
)
def test_indian_digit_grouping(value, shown):
    assert render._inr(value) == shown


def test_xlsx_has_numbers_for_amounts_and_never_formulas():
    doc = document()
    sheet = load_workbook(io.BytesIO(render.render_xlsx(doc))).active
    cells = [c for row in sheet.iter_rows() for c in row if c.value is not None]
    assert not [c for c in cells if c.data_type == "f"]
    assert any(c.value == "=1+1" for c in cells)  # kept as text
    total_row = next(r for r in sheet.iter_rows(values_only=True) if r[0] == "Total")
    assert [D(str(v)) for v in total_row[1:3]] == [D(o["total"]) for o in doc["totals"]["options"]]
