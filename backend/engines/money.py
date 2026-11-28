"""Decimal helpers shared by all calculation engines. Floats are rejected on purpose."""

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def to_decimal(value: Decimal | int | str, field: str) -> Decimal:
    if isinstance(value, float):
        raise TypeError(f"{field}: pass Decimal, int or str, not float (floats lose precision)")
    result = Decimal(value)
    if not result.is_finite():
        raise ValueError(f"{field}: must be a finite number")
    return result


def round_money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)
