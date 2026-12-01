"""Deterministic extraction of dimensions and specifications from drawing text.

Rules (REQUIREMENTS FR-05, master rule "never invent engineering values"):
* a value is produced only when its text is literally present in a span;
* tolerance limits are filled only when written (ISO fit codes such as H7 are recorded as the code; their numeric
  limits are NOT computed here);
* every value keeps the exact source text, the span (page + bbox) and a parse certainty. Ambiguous readings get a
  lower certainty so they are flagged for engineering review rather than silently trusted.
"""

import re
import string
import unicodedata
from dataclasses import replace

from ai.types import ExtractedValue, TextSpan

NUM = r"\d+(?:[.,]\d+)?"
DIA = r"(?:Ø|ø|⌀|∅|DIA\.?\s*|Dia\.?\s*)"
PM = r"(?:±|\+/-|\+-)"
FIT = r"(?P<fit>[A-HJKMNPR-Za-hjkmnpr-z]{1,2}\d{1,2})"

# Normalise common OCR/typography variants before matching
_REPLACEMENTS = {"−": "-", "–": "-", "—": "-", "×": "x", "µ": "µ", "μ": "µ", "''": '"'}


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    for a, b in _REPLACEMENTS.items():
        text = text.replace(a, b)
    return re.sub(r"\s+", " ", text).strip()


def _num(value: str) -> str:
    return value.replace(",", ".")


# Known material grades (pattern → canonical name). Unknown grades after a MATERIAL label are still captured.
MATERIAL_GRADES = [
    (r"\bEN\s?8\b(?:\s*\(080M40\))?", "EN8 (080M40)"),
    (r"\b080M40\b", "EN8 (080M40)"),
    (r"\bEN\s?19\b", "EN19 (709M40)"),
    (r"\bEN\s?24\b", "EN24 (817M40)"),
    (r"\b20MnCr5\b", "20MnCr5"),
    (r"\b16MnCr5\b", "16MnCr5"),
    (r"\b42CrMo4\b", "42CrMo4"),
    (r"\bC45\b", "C45"),
    (r"\bS355(?:J2)?\b", "S355"),
    (r"\bUSt\s?37-2\b", "USt 37-2"),
    (r"\bRSt\s?37-2\b", "RSt 37-2"),
    (r"\bSt\s?37-2\b", "St 37-2"),
    (r"\bSt\s?52-3\b", "St 52-3"),
    (r"\bDOMEX\s?\d{3}\b", None),
    (r"\b(?:AL|AA)\s?6061(?:-T6)?\b", "AL 6061-T6"),
    (r"\bEN\s?AW-?6082(?:-T6)?\b", "EN AW-6082"),
    (r"\bEN\s?AW-?6061(?:-T6)?\b", "EN AW-6061"),
    (r"\bCuSn12\b", "CuSn12"),
    (r"\bCuZn39Pb3\b", "CuZn39Pb3"),
    (r"\b(?:SS|AISI)\s?304L?\b", "SS 304"),
    (r"\b(?:SS|AISI)\s?316L?\b", "SS 316"),
    (r"\bEN-GJL-\d{3}\b", None),  # cast iron: keep text as written
    (r"\bEN-GJS-\d{3}-\d{1,2}\b", None),
]
_MATERIAL_LABEL = re.compile(r"\b(?:MATL|MATERIAL|MAT'L)\s*[:.]?\s*(?P<value>[^,;]{2,40})", re.I)


def _material(span: TextSpan, text: str) -> list[ExtractedValue]:
    found: list[ExtractedValue] = []
    for pattern, canonical in MATERIAL_GRADES:
        m = re.search(pattern, text, re.I)
        if m:
            name = canonical or m.group(0).upper()
            labelled = bool(_MATERIAL_LABEL.search(text))
            label = "Material (notes)" if re.search(r"\bNOTE\b", text, re.I) else "Material"
            found.append(
                ExtractedValue(
                    "material", label, text, span, 0.95 if labelled else 0.85, text_value=name, is_critical=True
                )
            )
            return found
    m = _MATERIAL_LABEL.search(text)
    if m:  # a labelled but unrecognised grade: capture as written, lower certainty
        value = m.group("value").strip()
        found.append(ExtractedValue("material", "Material", text, span, 0.6, text_value=value, is_critical=True))
    return found


_DIAMETER = re.compile(
    DIA + r"\s*(?P<nom>" + NUM + r")\s*(?:" + FIT + r"\b)?\s*"
    r"(?:(?:"
    + PM
    + r")\s*(?P<pm>"
    + NUM
    + r")|(?:\(?\s*\+\s*(?P<up>"
    + NUM
    + r")\s*/?\s*(?P<lo>[-+]\s*"
    + NUM
    + r")\s*\)?))?"
)
_LINEAR_TOL = re.compile(
    r"(?<![\dØø⌀∅.,R])(?P<nom>" + NUM + r")\s*(?:(?:" + PM + r")\s*(?P<pm>" + NUM + r")"
    r"|\(?\s*\+\s*(?P<up>" + NUM + r")\s*/?\s*(?P<lo>-\s*" + NUM + r")\s*\)?)"
)
_RADIUS = re.compile(r"(?:(?<![A-Za-z])|(?<=\d[xX]))R\s?(?P<nom>" + NUM + r")\b(?!\s*a)")
_THREAD = re.compile(
    r"\b(?P<count>\d+\s*[xX]\s*)?M\s?(?P<d>\d{1,3}(?:[.,]\d+)?)(?:\s*[xX]\s*(?P<p>\d(?:[.,]\d+)?))?(?:\s*-\s*(?P<cls>\d[gGhH]))?\b"
)
_RA = re.compile(r"\bRa\s*[:=]?\s*(?P<v>" + NUM + r")\s*(?:µm|um)?", re.I)
_HARDNESS = re.compile(r"(?P<lo>\d{2})\s*-\s*(?P<hi>\d{2})\s*HRC\b", re.I)
_CASE_DEPTH = re.compile(r"\b(?:ECD|CHD|CASE\s+DEPTH)\s*[:=]?\s*(?P<lo>" + NUM + r")\s*-\s*(?P<hi>" + NUM + r")", re.I)
_GENERAL_TOL = re.compile(r"\bISO\s?2768\s*-?\s*(?P<cls>[fmcvFMCV])(?:\s*(?P<geo>[HKLhkl]))?\b")
_COATING = re.compile(
    r"\b(?:Zn|ZINC|ZINC\s+PLAT(?:E|ING)D?)\b.*?(?P<lo>\d+)\s*-\s*(?P<hi>\d+)\s*(?:µm|um|MICRON)", re.I
)
_CHAMFER = re.compile(r"(?<![\d.,A-Za-z])(?P<len>" + NUM + r")\s*[xX]\s*(?P<ang>15|30|45|60)\s*\u00b0")
_WEIGHT_ONLY = re.compile(r"(?P<v>" + NUM + r")\s*(?P<u>kg|KG)")  # a title-block cell holding just the weight
_ANGLE = re.compile(r"(?<![\d.])(?P<nom>\d{1,3}(?:[.,]\d+)?)\s*°(?:\s*(?:" + PM + r")\s*(?P<pm>\d+(?:[.,]\d+)?)\s*°?)?")
_OCR_DIA = re.compile(r"(?<![\d.,\w])[0O]?(?P<nom>\d{1,3}(?:[.,]\d+)?)\s*" + FIT + r"\b")
_MASS = re.compile(r"\b(?:WT|WEIGHT|MASS)\b\s*[:.]?\s*(?P<v>" + NUM + r")\s*(?P<u>KG|kg|g)\b", re.I)
_BLOCK = re.compile(r"\b(?P<a>\d{2,4})\s*[xX]\s*(?P<b>\d{2,4})\s*[xX]\s*(?P<c>\d{2,4})\b")
_HOLES = re.compile(r"\b(?P<n>\d+)\s*[xX]\s*" + DIA + r"\s*(?P<d>" + NUM + r")", re.I)


MAX_IT_GRADE = 18  # ISO 286 tolerance grades end at IT18, so "M40" (as in the steel 080M40) is not a fit


def _material_text(text: str) -> list[tuple[int, int]]:
    """Character ranges that name a material. They are claimed first, so no dimension rule can re-read the digits
    of a grade such as 080M40."""
    ranges = [m.span() for pattern, _ in MATERIAL_GRADES for m in re.finditer(pattern, text, re.I)]
    for m in _MATERIAL_LABEL.finditer(text):
        grade = re.match(r"\S+", m.group("value"))  # an unlisted grade: the word right after the label
        if grade:
            ranges.append((m.start("value"), m.start("value") + grade.end()))
    return ranges


# Only for lines the PDF reader joined by position: "35 0.0 / -0.5"
_STACKED = re.compile(r"(?P<nom>" + NUM + r")\s+(?P<up>\+\s?" + NUM + r"|0(?:[.,]0+)?)\s*/\s*(?P<lo>-\s?" + NUM + r")")


def _stacked(span: TextSpan, text: str) -> list[ExtractedValue]:
    m = _STACKED.fullmatch(text)
    if not m:
        return []
    upper = _num(m.group("up").replace(" ", "").lstrip("+"))
    lower = _num(m.group("lo").replace(" ", ""))
    return [
        ExtractedValue(
            "linear_dim",
            "Dimension with stacked tolerance",
            text,
            span,
            0.8,
            nominal_value=_num(m.group("nom")),
            unit="mm",
            upper_tol=upper,
            lower_tol=lower,
            is_critical=abs(float(upper) - float(lower)) <= 0.05,
            inferred=True,  # the two limits were paired by their position, so an engineer must check them
        )
    ]


def _tol(pm: str | None, up: str | None, lo: str | None) -> tuple[str | None, str | None]:
    if pm:
        return _num(pm), f"-{_num(pm)}"
    if up and lo:
        return _num(up), _num(lo.replace(" ", ""))
    return None, None


def parse_span(span: TextSpan) -> list[ExtractedValue]:
    """All values found in one span (order of appearance). Each match consumes its text so it isn't re-read."""
    text = normalise(span.text)
    if not text:
        return []
    out: list[ExtractedValue] = []
    taken: list[tuple[int, int]] = []

    def free(m: re.Match) -> bool:
        return all(m.end() <= a or m.start() >= b for a, b in taken)

    def add(m: re.Match, value: ExtractedValue) -> None:
        taken.append((m.start(), m.end()))
        out.append(value)

    # A CAD dimension entity: the number IS a dimension (measured by the CAD system), not free text.
    if span.kind == "dimension" and re.fullmatch(NUM, text):
        return [ExtractedValue("linear_dim", "Dimension (CAD)", text, span, 0.95, nominal_value=_num(text), unit="mm")]
    if span.kind == "stacked_tolerance":
        return _stacked(span, text)
    if span.kind == "joined_symbol":
        # The sign and number were paired by position: read them as usual, but make an engineer check them.
        return [
            replace(v, inferred=True, parse_certainty=min(v.parse_certainty, 0.85))
            for v in parse_span(replace(span, kind="text"))
        ]
    out.extend(_material(span, text))
    taken.extend(_material_text(text))
    for m in _GENERAL_TOL.finditer(text):
        add(
            m,
            ExtractedValue(
                "general_tolerance",
                "General tolerance",
                m.group(0),
                span,
                0.95,
                text_value=f"ISO 2768-{m.group('cls').lower()}{(m.group('geo') or '').upper()}",
            ),
        )
    for m in _CHAMFER.finditer(text):
        if not free(m):
            continue
        written = f"{m.group('len')} x {m.group('ang')}\u00b0"
        add(
            m,
            ExtractedValue(
                "angle",
                f"Chamfer {written}",
                m.group(0),
                span,
                0.9,
                nominal_value=_num(m.group("ang")),
                unit="\u00b0",
                text_value=f"Chamfer {written}",
            ),
        )
    for m in _HOLES.finditer(text):
        add(m, ExtractedValue("note", "Hole pattern", text, span, 0.9, text_value=text))
    for m in _THREAD.finditer(text):
        if not free(m):
            continue
        pitch = f" x {_num(m.group('p'))}" if m.group("p") else ""
        count = f"{m.group('count').strip().upper().replace(' ', '')} " if m.group("count") else ""
        cls = f"-{m.group('cls')}" if m.group("cls") else ""
        # A bare "M18" without pitch is common shorthand for coarse pitch, but the pitch isn't written: lower certainty.
        add(
            m,
            ExtractedValue(
                "thread",
                "Thread",
                m.group(0),
                span,
                0.9 if m.group("p") else 0.75,
                text_value=f"{count}M{_num(m.group('d'))}{pitch}{cls}",
            ),
        )
    for m in _DIAMETER.finditer(text):
        if not free(m):
            continue
        upper, lower = _tol(m.group("pm"), m.group("up"), m.group("lo"))
        fit = m.group("fit")
        critical = bool(fit) or (upper is not None and abs(float(upper) - float(lower or 0)) <= 0.05)
        add(
            m,
            ExtractedValue(
                "diameter",
                "Diameter",
                m.group(0).strip(),
                span,
                0.95,
                nominal_value=_num(m.group("nom")),
                unit="mm",
                upper_tol=upper,
                lower_tol=lower,
                fit_code=fit,
                is_critical=critical,
            ),
        )
    if span.method == "ocr":
        # OCR often drops "Ø" or reads it as "0"/"O". Only when an ISO fit code follows ("40 H7") do we propose a
        # diameter: marked inferred, low certainty, raw text kept, for the engineer to confirm. Without a fit code a
        # bare number is never turned into a dimension. A lost "±" ("28-0.05") is left unparsed (it is ambiguous).
        for m in _OCR_DIA.finditer(text):
            if free(m) and int(m.group("fit").lstrip(string.ascii_letters)) <= MAX_IT_GRADE:
                add(
                    m,
                    ExtractedValue(
                        "diameter",
                        "Size with fit (Ø not read by OCR)",
                        m.group(0).strip(),
                        span,
                        0.6,
                        nominal_value=_num(m.group("nom")),
                        unit="mm",
                        fit_code=m.group("fit"),
                        is_critical=True,
                        inferred=True,
                    ),
                )
    for m in _RA.finditer(text):
        add(
            m,
            ExtractedValue(
                "surface_finish",
                "Surface finish",
                m.group(0),
                span,
                0.95,
                nominal_value=_num(m.group("v")),
                unit="µm Ra",
            ),
        )
    for m in _HARDNESS.finditer(text):
        add(
            m,
            ExtractedValue(
                "hardness",
                "Hardness",
                m.group(0),
                span,
                0.95,
                text_value=f"{m.group('lo')}–{m.group('hi')} HRC",
                is_critical=True,
            ),
        )
    for m in _CASE_DEPTH.finditer(text):
        add(
            m,
            ExtractedValue(
                "heat_treatment",
                "Case depth",
                m.group(0),
                span,
                0.9,
                text_value=f"Case depth {_num(m.group('lo'))}–{_num(m.group('hi'))} mm",
                is_critical=True,
            ),
        )
    for m in _COATING.finditer(text):
        add(m, ExtractedValue("coating", "Coating", text, span, 0.85, text_value=text))
    for m in _MASS.finditer(text):
        unit = "kg" if m.group("u").lower() == "kg" else "g"
        add(
            m,
            ExtractedValue(
                "mass", "Weight (as written)", m.group(0), span, 0.9, nominal_value=_num(m.group("v")), unit=unit
            ),
        )
    for m in _BLOCK.finditer(text):
        if free(m):
            add(
                m,
                ExtractedValue(
                    "envelope",
                    "Overall size",
                    m.group(0),
                    span,
                    0.8,
                    nominal_value=f"{m.group('a')} × {m.group('b')} × {m.group('c')}",
                    unit="mm",
                ),
            )
    alone = _WEIGHT_ONLY.fullmatch(text)
    if alone and free(alone):
        add(
            alone,
            ExtractedValue(
                "mass", "Weight (as written)", text, span, 0.75, nominal_value=_num(alone.group("v")), unit="kg"
            ),
        )
    for m in _ANGLE.finditer(text):
        if free(m):
            upper, lower = _tol(m.group("pm"), None, None)
            add(
                m,
                ExtractedValue(
                    "angle",
                    "Angle",
                    m.group(0),
                    span,
                    0.85,
                    nominal_value=_num(m.group("nom")),
                    unit="°",
                    upper_tol=upper,
                    lower_tol=lower,
                ),
            )
    for m in _RADIUS.finditer(text):
        if free(m):
            add(
                m,
                ExtractedValue(
                    "radius", "Radius", m.group(0), span, 0.8, nominal_value=_num(m.group("nom")), unit="mm"
                ),
            )
    for m in _LINEAR_TOL.finditer(text):
        if free(m):
            upper, lower = _tol(m.group("pm"), m.group("up"), m.group("lo"))
            add(
                m,
                ExtractedValue(
                    "linear_dim",
                    "Dimension",
                    m.group(0).strip(),
                    span,
                    0.9,
                    nominal_value=_num(m.group("nom")),
                    unit="mm",
                    upper_tol=upper,
                    lower_tol=lower,
                    is_critical=upper is not None and abs(float(upper) - float(lower or 0)) <= 0.05,
                ),
            )
    return _label_from_context(out, text)


_CONTEXT_LABELS = [
    (r"\bBORE\b", "Bore"),
    (r"\bJOURNAL\b", "Journal"),
    (r"\bOD\b|\bOUTSIDE\b", "Outside diameter"),
    (r"\bID\b|\bINSIDE\b", "Inside diameter"),
    (r"\bTHICK(?:NESS)?\b", "Thickness"),
    (r"\bLENGTH\b", "Length"),
    (r"\bWIDTH\b", "Width"),
    (r"\bPCD\b", "Pitch circle diameter"),
    (r"\bPORT", "Port"),
]


def _label_from_context(values: list[ExtractedValue], text: str) -> list[ExtractedValue]:
    """Use a nearby word on the same line (e.g. 'Bore Ø40 H7') as the label; otherwise keep the generic one."""
    if len([v for v in values if v.characteristic_type in ("diameter", "linear_dim")]) != 1:
        return values
    for pattern, label in _CONTEXT_LABELS:
        if re.search(pattern, text, re.I):
            return [
                ExtractedValue(**{**v.__dict__, "label": label})
                if v.characteristic_type in ("diameter", "linear_dim")
                else v
                for v in values
            ]
    return values


def parse_spans(spans: list[TextSpan]) -> list[ExtractedValue]:
    values: list[ExtractedValue] = []
    for span in spans:
        values.extend(parse_span(span))
    return values
