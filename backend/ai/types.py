"""Typed results of the analysis pipeline. No database or web imports here."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class TextSpan:
    """A run of text read from a document page.

    bbox is normalised to the page (x0, y0, x1, y1 in 0..1, origin top-left) so the UI can highlight it on a
    preview of any size. confidence is the reader's own confidence (1.0 for a PDF text layer).
    """

    text: str
    page: int
    bbox: tuple[float, float, float, float]
    confidence: float
    method: str  # pdf_text | ocr | dxf
    # text | dimension (a CAD dimension entity: the text is the measured value)
    # | stacked_tolerance, joined_symbol (pieces joined because of their position on the page)
    kind: str = "text"


@dataclass(frozen=True)
class ExtractedValue:
    """One characteristic read from the drawing. Values are exactly what was written; nothing is inferred."""

    characteristic_type: str
    label: str
    raw_text: str
    span: TextSpan
    parse_certainty: float  # how unambiguous the pattern match was (0..1)
    nominal_value: str | None = None
    unit: str | None = None
    upper_tol: str | None = None
    lower_tol: str | None = None
    fit_code: str | None = None
    text_value: str | None = None
    is_critical: bool = False
    # True when the reading involved interpretation beyond the literal characters (e.g. an OCR "0" taken as "Ø").
    # Stored with provenance "inferred" so it can never pass for a value read verbatim.
    inferred: bool = False

    @property
    def confidence(self) -> float:
        return round(min(1.0, self.span.confidence * self.parse_certainty), 3)


@dataclass(frozen=True)
class Finding:
    finding_type: str  # missing | conflict | unclear
    severity: str  # critical | major | minor
    field: str
    message: str
    suggested_clarification: str
    evidence: dict = field(default_factory=dict)


@dataclass
class DocumentAnalysis:
    spans: list[TextSpan]
    values: list[ExtractedValue]
    page_count: int
    methods: list[str]
    warnings: list[str] = field(default_factory=list)
