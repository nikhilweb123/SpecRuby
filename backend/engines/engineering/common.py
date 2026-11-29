"""Shared inputs for the engineering engines and the part requirements derived from validated drawing data."""

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

ENGINE_VERSION = "engineering/1.0"

# Operations that need no machine, and operations normally bought from vendors.
MANUAL_OPS = frozenset({"deburring", "inspection", "packing", "assembly"})
VENDOR_OPS = frozenset({"heat_treatment", "plating", "painting", "anodising"})
MACHINE_OPS = (
    "sawing",
    "turning",
    "facing",
    "boring",
    "drilling",
    "tapping",
    "milling",
    "grooving",
    "threading",
    "cylindrical_grinding",
)
OPERATION_TYPES = (*MACHINE_OPS, *sorted(VENDOR_OPS), *sorted(MANUAL_OPS))
# Envelope rules: rotational operations use swing/length, prismatic ones use XYZ travel.
ROTATIONAL_OPS = frozenset({"sawing", "turning", "facing", "boring", "grooving", "threading", "cylindrical_grinding"})
PRISMATIC_OPS = frozenset({"milling", "drilling", "tapping"})


@dataclass(frozen=True)
class Char:
    """A drawing characteristic an engineer confirmed or entered (callers filter out anything unreviewed)."""

    id: str
    characteristic_type: str
    label: str
    nominal_value: str | None = None
    unit: str | None = None
    upper_tol: str | None = None
    lower_tol: str | None = None
    fit_code: str | None = None
    text_value: str | None = None
    is_critical: bool = False
    provenance: str = "user_confirmed"


@dataclass(frozen=True)
class MachineCap:
    id: str
    name: str
    operations: tuple[str, ...]
    is_available: bool
    achievable_tolerance_mm: Decimal
    achievable_ra_um: Decimal
    max_diameter_mm: Decimal | None = None
    max_length_mm: Decimal | None = None
    travel_x_mm: Decimal | None = None
    travel_y_mm: Decimal | None = None
    travel_z_mm: Decimal | None = None


@dataclass(frozen=True)
class PlanOp:
    sequence: int
    operation_type: str
    description: str
    machine_id: str | None = None
    is_outsourced: bool = False

    @property
    def label(self) -> str:
        return f"{self.sequence} {self.operation_type.replace('_', ' ').capitalize()}"


@dataclass(frozen=True)
class Requirement:
    """One derived requirement and the characteristic it came from (so every check can be traced)."""

    value: Decimal
    source_id: str
    source_label: str


@dataclass
class PartRequirements:
    tightest_band: Requirement | None = None
    finest_ra: Requirement | None = None
    max_diameter: Requirement | None = None
    envelope: tuple[Decimal, ...] | None = None  # sorted largest first
    envelope_source: str | None = None
    needs: dict[str, list[str]] = field(default_factory=dict)  # operation family → characteristic labels


def dec(value: str | None) -> Decimal | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        d = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def band(c: Char) -> Decimal | None:
    upper, lower = dec(c.upper_tol), dec(c.lower_tol)
    if upper is None or lower is None:
        return None
    b = abs(upper - lower)
    return b if b > 0 else None


def unresolved_fits(chars: list[Char]) -> list[str]:
    """Fit-coded features whose limits aren't written (ISO 286 limits are never computed): "Journal Ø35 k6"."""
    return [f"{c.label} Ø{c.nominal_value} {c.fit_code}" for c in chars if c.fit_code and band(c) is None]


def fmt(d: Decimal) -> str:
    """Plain decimal text without exponent or trailing zeros (0.0250 → 0.025, 1E+1 → 10)."""
    text = format(d.normalize(), "f")
    return text


_ENVELOPE = re.compile(r"(\d+(?:\.\d+)?)")


def part_requirements(chars: list[Char]) -> PartRequirements:
    req = PartRequirements()

    def keep(current: Requirement | None, value: Decimal, c: Char, smaller: bool) -> Requirement:
        if current is None or (value < current.value if smaller else value > current.value):
            return Requirement(value, c.id, c.label)
        return current

    for c in chars:
        b = band(c)
        if b is not None:
            req.tightest_band = keep(req.tightest_band, b, c, smaller=True)
        t = c.characteristic_type
        if t == "surface_finish" and (ra := dec(c.nominal_value)) is not None:
            req.finest_ra = keep(req.finest_ra, ra, c, smaller=True)
        if t == "diameter" and (d := dec(c.nominal_value)) is not None:
            req.max_diameter = keep(req.max_diameter, d, c, smaller=False)
        if t == "envelope" and c.nominal_value:
            dims = tuple(sorted((Decimal(x) for x in _ENVELOPE.findall(c.nominal_value)), reverse=True))
            if len(dims) == 3:
                req.envelope, req.envelope_source = dims, c.label
        family = {"thread": "thread", "hardness": "heat_treatment", "heat_treatment": "heat_treatment"}.get(t)
        if t == "coating":
            family = "plating"
        if family:
            req.needs.setdefault(family, []).append(c.label)
    return req
