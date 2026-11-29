"""Compare one rate against a benchmark range. Pure Python + Decimal."""

from dataclasses import dataclass
from decimal import Decimal

from engines.money import round_money, to_decimal


@dataclass(frozen=True)
class Comparison:
    position: str  # below | within | above (the range limits count as within)
    difference: Decimal  # value − typical
    difference_pct: Decimal | None  # relative to typical; None when typical is 0


def validate_range(low, typical, high) -> tuple[Decimal, Decimal, Decimal]:
    lo, mid, hi = to_decimal(low, "low"), to_decimal(typical, "typical"), to_decimal(high, "high")
    if lo < 0:
        raise ValueError("low must not be negative")
    if not lo <= mid <= hi:
        raise ValueError("a benchmark range needs low ≤ typical ≤ high")
    return lo, mid, hi


def compare_rate(value, low, typical, high) -> Comparison:
    v = to_decimal(value, "value")
    lo, mid, hi = validate_range(low, typical, high)
    position = "below" if v < lo else "above" if v > hi else "within"
    difference = v - mid
    return Comparison(
        position=position,
        difference=round_money(difference),
        difference_pct=None if mid == 0 else round_money(difference / mid * 100),
    )
