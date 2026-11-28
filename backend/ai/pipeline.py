"""Analyse one stored document: read text with positions, then parse values. Pure (no DB, no web)."""

from ai.extract import extract
from ai.parse import parse_spans
from ai.types import DocumentAnalysis

ANALYSABLE_TYPES = frozenset({"pdf", "png", "jpeg", "tiff", "dxf"})


def analyse_document(detected_type: str, data: bytes) -> DocumentAnalysis:
    spans, page_count, methods, warnings = extract(detected_type, data)
    values = parse_spans(spans)
    return DocumentAnalysis(spans=spans, values=values, page_count=page_count, methods=methods, warnings=warnings)
