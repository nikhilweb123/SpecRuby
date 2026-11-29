"""Quality (inspection) plan generation: one row per critical, toleranced or specified characteristic.

The gauge for each row is the same one the gauge requirements list (resources.gauge_for), so the plan and the
procurement list never disagree. Sampling rules are defaults the engineer is expected to adjust.
"""

from dataclasses import dataclass

from engines.engineering.common import Char, band
from engines.engineering.resources import gauge_for

INSPECTED_TYPES = frozenset({"surface_finish", "material", "hardness", "heat_treatment", "coating", "thread"})


@dataclass
class QualityRow:
    characteristic_id: str
    characteristic: str
    specification: str
    method: str
    gauge: str
    sample_size: str
    frequency: str
    stage: str  # incoming | in_process | final
    is_critical: bool
    source: str  # provenance of the drawing value


def _spec(c: Char) -> str:
    nominal = c.nominal_value or ""
    if c.fit_code:
        limits = (
            f" ({_signed(c.upper_tol)} / {_signed(c.lower_tol)})" if band(c) is not None else " (limits per ISO 286)"
        )
        return f"Ø{nominal} {c.fit_code}{limits}"
    if c.characteristic_type == "surface_finish":
        return f"Ra ≤ {nominal} µm"
    if band(c) is not None:
        prefix = "Ø" if c.characteristic_type == "diameter" else ""
        unit = f" {c.unit}" if c.unit and c.unit != "mm" else " mm"
        return f"{prefix}{nominal}{unit} ({_signed(c.upper_tol)} / {_signed(c.lower_tol)})"
    return (c.text_value or f"{nominal} {c.unit or ''}").strip()


def _signed(v: str | None) -> str:
    if v is None:
        return "?"
    v = v.strip()
    return v if v.startswith(("-", "+")) or v in ("0", "0.0") else f"+{v}"


def generate(chars: list[Char], family: str) -> tuple[list[QualityRow], list[str]]:
    rows: list[QualityRow] = []
    for c in chars:
        t = c.characteristic_type
        toleranced = band(c) is not None
        if not (c.is_critical or toleranced or c.fit_code or t in INSPECTED_TYPES):
            continue
        gauge = gauge_for(c, family)
        method = "Measurement"
        if c.fit_code or t == "thread":
            method = "Attribute gauging (GO/NO-GO)"
        elif t == "material":
            method = "Document review (mill test certificate)"
        elif t == "hardness":
            method = "Hardness test"
        elif t == "heat_treatment":
            method = "Case depth: microhardness traverse on a sectioned sample"
        stage = (
            "incoming"
            if t == "material"
            else "final"
            if t in ("hardness", "heat_treatment", "coating")
            else ("in_process")
        )
        critical = c.is_critical or bool(c.fit_code)
        if t == "material":
            sample, frequency = "Each heat", "Per lot"
        elif t in ("hardness", "heat_treatment", "coating"):
            sample, frequency = "3", "Per vendor batch"
        elif critical:
            sample, frequency = "5", "Every hour"
        else:
            sample, frequency = "1", "First piece + 1 per shift"
        rows.append(
            QualityRow(
                characteristic_id=c.id,
                characteristic=c.label,
                specification=_spec(c),
                method=method,
                gauge=gauge.name if gauge else "—",
                sample_size=sample,
                frequency=frequency,
                stage=stage,
                is_critical=critical,
                source=c.provenance,
            )
        )
    assumptions = [
        "Rows come from engineer-confirmed or entered drawing values only",
        "Fit-coded features are treated as critical and gauged GO/NO-GO",
        "Measuring instruments follow the 10:1 rule (resolution at most a tenth of the tolerance band)",
        "Sample sizes and frequencies are default rules; align them with the customer's control plan",
    ]
    return rows, assumptions
