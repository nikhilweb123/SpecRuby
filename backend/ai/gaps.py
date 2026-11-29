"""Missing / conflicting / unclear information checks (REQUIREMENTS FR-06). Deterministic rules only."""

from ai.types import ExtractedValue, Finding

LOW_CONFIDENCE = 0.7


def find_gaps(
    values: list[ExtractedValue], text_found: bool, page_count: int, known_types: frozenset[str] = frozenset()
) -> list[Finding]:
    """known_types: characteristic types an engineer already confirmed or entered (they satisfy the missing checks)."""
    findings: list[Finding] = []
    if not text_found:
        return [
            Finding(
                "unclear",
                "critical",
                "drawing",
                "No readable text was found in the drawing (blank, image too poor for OCR, or unsupported).",
                "Please send a clearer copy of the drawing, ideally a PDF exported from CAD.",
                {"pages": page_count},
            )
        ]

    by_type: dict[str, list[ExtractedValue]] = {}
    for v in values:
        by_type.setdefault(v.characteristic_type, []).append(v)

    materials = by_type.get("material", [])
    distinct = sorted({v.text_value for v in materials if v.text_value})
    if not materials and "material" not in known_types:
        findings.append(
            Finding(
                "missing",
                "critical",
                "material",
                "No material specification was found on the drawing.",
                "Which material grade (and condition) is required for this part?",
            )
        )
    elif len(distinct) > 1:
        where = "; ".join(f"“{v.raw_text}” (p.{v.span.page})" for v in materials)
        findings.append(
            Finding(
                "conflict",
                "critical",
                "material",
                f"The drawing names more than one material: {', '.join(distinct)}.",
                f"Please confirm the material grade: {' or '.join(distinct)}?",
                {"readings": where},
            )
        )

    dims = by_type.get("diameter", []) + by_type.get("linear_dim", [])
    general = by_type.get("general_tolerance", [])
    if not general and "general_tolerance" not in known_types:
        findings.append(
            Finding(
                "missing",
                "major",
                "general_tolerance",
                "No general tolerance standard is stated for untoleranced dimensions.",
                "Which general tolerance applies to untoleranced dimensions (e.g. ISO 2768-m)?",
            )
        )
    if not by_type.get("surface_finish") and "surface_finish" not in known_types:
        findings.append(
            Finding(
                "missing",
                "major",
                "surface_finish",
                "No surface finish requirement was found.",
                "What surface finish (Ra) is required on functional and sealing surfaces?",
            )
        )
    if not dims and not known_types & {"diameter", "linear_dim"}:
        findings.append(
            Finding(
                "missing",
                "major",
                "dimensions",
                "No dimensions could be read from the drawing text.",
                "Please send a drawing with readable dimensions (vector PDF preferred).",
            )
        )
    fits = [v for v in dims if v.fit_code]
    if fits:
        codes = ", ".join(sorted({f"Ø{v.nominal_value} {v.fit_code}" for v in fits}))
        findings.append(
            Finding(
                "info",
                "minor",
                "fit_limits",
                f"Fit codes {codes} are recorded as codes. Their numeric limits are not calculated here.",
                "No question for the customer. The engineer confirms the limits against ISO 286.",
                {},
            )
        )

    for v in values:
        if v.confidence < LOW_CONFIDENCE:
            findings.append(
                Finding(
                    "unclear",
                    "minor",
                    v.characteristic_type,
                    f"Low-confidence reading of “{v.raw_text}” on page {v.span.page} ({round(v.confidence * 100)}%).",
                    f"Engineer: check “{v.raw_text}” against the drawing; confirm, correct or reject it.",
                    {"page": v.span.page},
                )
            )
    return findings
