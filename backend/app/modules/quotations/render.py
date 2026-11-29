"""PDF and XLSX rendering of a quotation "document" (a plain dict of already-calculated strings).

No arithmetic happens here: every amount comes from the quotation engine. All text is HTML-escaped for the
PDF, and every text cell in the workbook is forced to a string so that user text starting with "=" can never
become a spreadsheet formula. The PDF writes "INR" because the built-in PDF fonts have no rupee glyph.
"""

import io
from decimal import Decimal
from html import escape

import pymupdf
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

PAGE = pymupdf.paper_rect("a4")
MARGIN = 42


def _inr(value: str) -> str:
    """Indian digit grouping for a decimal string: 1234567.50 → 12,34,567.50."""
    sign = "-" if value.startswith("-") else ""
    whole, _, fraction = value.lstrip("-").partition(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return f"{sign}{','.join([*groups, tail])}.{(fraction + '00')[:2]}"


def _para(text: str) -> str:
    return escape(text).replace("\n", "<br/>")


def _rows(doc: dict) -> list[tuple[str, list[str]]]:
    """Summary rows below the price table: (label, one value per option)."""
    options = doc["totals"]["options"]
    rows = [("Goods value", [o["goods"] for o in options])]
    if Decimal(doc["discount_pct"]):
        rows.append((f"Discount {doc['discount_pct']}%", [f"-{o['discount']}" for o in options]))
    rows += [(c["description"], [c["amount"]] * len(options)) for c in doc["totals"]["charges"]]
    if Decimal(options[0]["freight"]):
        rows.append(("Freight", [o["freight"] for o in options]))
    rows.append(("Taxable value", [o["taxable"] for o in options]))
    rows.append((f"{doc['tax_label']} {doc['tax_pct']}%", [o["tax"] for o in options]))
    rows.append(("Total", [o["total"] for o in options]))
    return rows


def _html(doc: dict) -> str:
    company, customer, part = doc["company"], doc["customer"], doc["part"]
    options = doc["totals"]["options"]
    draft = '<p class="draft">DRAFT - not issued</p>' if doc["is_draft"] else ""
    company_lines = [company["address"], company["city"], f"GSTIN {company['gstin']}" if company["gstin"] else ""]
    to_lines = [f"Attn: {customer['contact_name']}" if customer["contact_name"] else "", customer["city"]]
    reference = f"Your enquiry: {escape(doc['rfq_number'])}<br/>" if doc["show_rfq_reference"] else ""
    prices = "".join(
        f"<tr><td>{o['quantity']:,} pcs</td><td class='r'>{_inr(o['unit_price'])}</td></tr>" for o in options
    )
    head = "".join(f"<th class='r'>{o['quantity']:,} pcs</th>" for o in options)
    summary = "".join(
        f"<tr class='{'total' if label == 'Total' else ''}'><td>{escape(label)}</td>"
        + "".join(f"<td class='r'>{_inr(v) if not v.startswith('-') else '-' + _inr(v[1:])}</td>" for v in values)
        + "</tr>"
        for label, values in _rows(doc)
    )
    alternatives = (
        "<p class='small'>Each quantity column is a separate price option; they are not added together.</p>"
        if len(options) > 1
        else ""
    )
    return f"""
<p class="company">{escape(company["legal_name"] or company["name"])}</p>
<p class="small">{"<br/>".join(escape(x) for x in company_lines if x)}</p>
<h1>{escape(doc["heading"])}</h1>
{draft}
<p>{escape(doc["quote_number"])} - Revision {doc["revision"]}<br/>
Date: {escape(doc["quote_date"])}<br/>Valid until: {escape(doc["valid_until"])}<br/>{reference}</p>
<p><b>To: {escape(customer["name"])}</b><br/>{"<br/>".join(escape(x) for x in to_lines if x)}</p>
<p>{_para(doc["intro"])}</p>
<p><b>{escape(part["name"])}</b> - Part no. {escape(part["number"])}, Rev {escape(part["revision"])}</p>
<table><tr><th>Quantity</th><th class="r">Unit price (INR)</th></tr>{prices}</table>
<h2>Price summary (INR)</h2>
<table><tr><th></th>{head}</tr>{summary}</table>
{alternatives}
<h2>Terms</h2><p>{_para(doc["terms"] or "-")}</p>
<p class="sign">{escape(doc["signature_label"])}</p>
<p class="small">{_para(doc["footer"])}</p>
"""


def render_pdf(doc: dict) -> bytes:
    accent = doc["accent_color"]  # validated as #rrggbb by the template schema
    css = f"""
      body {{ font-family: sans-serif; font-size: 10px; }}
      h1 {{ font-size: 18px; color: {accent}; margin-bottom: 4px; }}
      h2 {{ font-size: 11px; color: {accent}; margin-top: 14px; }}
      .company {{ font-size: 14px; font-weight: bold; color: {accent}; margin-bottom: 2px; }}
      .small {{ font-size: 8px; color: #555555; }}
      .draft {{ color: #b00020; font-weight: bold; font-size: 12px; }}
      table {{ width: 100%; border-collapse: collapse; }}
      th, td {{ text-align: left; padding: 3px 6px; border-bottom: 1px solid #cccccc; }}
      .r {{ text-align: right; }}
      .total td {{ font-weight: bold; }}
      .sign {{ margin-top: 30px; }}
    """
    story = pymupdf.Story(_html(doc), user_css=css)
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    more = True
    while more:
        device = writer.begin_page(PAGE)
        more, _ = story.place(PAGE + (MARGIN, MARGIN, -MARGIN, -MARGIN))
        story.draw(device)
        writer.end_page()
    writer.close()
    return buffer.getvalue()


def render_xlsx(doc: dict) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "Quotation"
    row = 0

    def write(values: list, bold: bool = False) -> None:
        nonlocal row
        row += 1
        for column, value in enumerate(values, start=1):
            cell = sheet.cell(row=row, column=column)
            if isinstance(value, Decimal):
                cell.value = value
                cell.number_format = "#,##0.00"
            elif isinstance(value, int):
                cell.value = value
            else:
                cell.value = _clean(str(value))
                cell.data_type = "s"  # never a formula, whatever the text starts with
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            if bold:
                cell.font = Font(bold=True)

    company, customer, part = doc["company"], doc["customer"], doc["part"]
    write([company["legal_name"] or company["name"]], bold=True)
    write([", ".join(x for x in (company["address"], company["city"]) if x)])
    if company["gstin"]:
        write(["GSTIN", company["gstin"]])
    write([doc["heading"] + (" (DRAFT - not issued)" if doc["is_draft"] else "")], bold=True)
    write(["Quotation", doc["quote_number"]])
    write(["Revision", doc["revision"]])
    write(["Date", doc["quote_date"]])
    write(["Valid until", doc["valid_until"]])
    if doc["show_rfq_reference"]:
        write(["Your enquiry", doc["rfq_number"]])
    write(["To", customer["name"]])
    if doc["intro"]:
        write([doc["intro"]])
    write(["Part", f"{part['name']} - {part['number']} Rev {part['revision']}"])
    write([])
    options = doc["totals"]["options"]
    write(["", *[f"{o['quantity']} pcs" for o in options]], bold=True)
    write(["Unit price (INR)", *[Decimal(o["unit_price"]) for o in options]])
    for label, values in _rows(doc):
        write([label, *[Decimal(v) for v in values]], bold=label == "Total")
    if len(options) > 1:
        write(["Each quantity column is a separate price option; they are not added together."])
    write([])
    write(["Terms", doc["terms"]])
    if doc["footer"]:
        write([doc["footer"]])
    sheet.column_dimensions["A"].width = 34
    for letter in "BCDEFGHIJK":
        sheet.column_dimensions[letter].width = 18
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _clean(value: str) -> str:
    """Drop control characters that the XLSX format cannot store."""
    return "".join(c for c in value if c in "\n\t" or ord(c) >= 32)
