"""Quotation totals. Pure Python + Decimal; no I/O.

A quotation offers one or more *options* (price breaks: the same part at different quantities). Options are
alternatives, so they are never added together: each has its own total. One-time charges and freight apply
to whichever option the customer picks.

Per option (every amount is rounded half-up to 0.01, totals are sums of rounded amounts):

    goods    = unit price × quantity
    discount = goods × discount %            (on goods only, not on charges or freight)
    taxable  = goods − discount + Σ one-time charges + freight
    tax      = taxable × tax %
    total    = taxable + tax
"""

from dataclasses import dataclass
from decimal import Decimal

from engines.money import CENT, round_money, to_decimal

ENGINE_VERSION = "quotation/1.0"
MAX_OPTIONS = 10
MAX_CHARGES = 20


@dataclass(frozen=True)
class OptionIn:
    quantity: int
    unit_price: Decimal | int | str


@dataclass(frozen=True)
class ChargeIn:
    description: str
    amount: Decimal | int | str


@dataclass(frozen=True)
class OptionTotals:
    quantity: int
    unit_price: Decimal
    goods: Decimal
    discount: Decimal
    charges: Decimal
    freight: Decimal
    taxable: Decimal
    tax: Decimal
    total: Decimal


@dataclass(frozen=True)
class QuoteTotals:
    options: list[OptionTotals]
    charges: list[tuple[str, Decimal]]


def _amount(value, field: str) -> Decimal:
    amount = to_decimal(value, field)
    if amount < 0:
        raise ValueError(f"{field} must not be negative")
    if amount != amount.quantize(CENT):
        raise ValueError(f"{field} can have at most 2 decimal places")
    return amount.quantize(CENT)


def _pct(value, field: str) -> Decimal:
    pct = to_decimal(value, field)
    if pct < 0 or pct > 100:
        raise ValueError(f"{field} must be between 0 and 100")
    return pct


def calculate_quote_totals(
    options: list[OptionIn],
    *,
    tax_pct: Decimal | int | str,
    discount_pct: Decimal | int | str = 0,
    freight: Decimal | int | str = 0,
    charges: list[ChargeIn] | None = None,
) -> QuoteTotals:
    charges = charges or []
    if not options:
        raise ValueError("A quotation needs at least one quantity option")
    if len(options) > MAX_OPTIONS:
        raise ValueError(f"A quotation can have at most {MAX_OPTIONS} quantity options")
    if len(charges) > MAX_CHARGES:
        raise ValueError(f"A quotation can have at most {MAX_CHARGES} one-time charges")
    if any(not isinstance(o.quantity, int) or o.quantity < 1 for o in options):
        raise ValueError("quantity must be a whole number ≥ 1")
    if len({o.quantity for o in options}) != len(options):
        raise ValueError("Each quantity option must be a different quantity")

    tax_rate, discount_rate = _pct(tax_pct, "tax_pct"), _pct(discount_pct, "discount_pct")
    freight_amount = _amount(freight, "freight")
    charge_lines = [(c.description, _amount(c.amount, f"charge '{c.description}'")) for c in charges]
    charge_total = sum((a for _, a in charge_lines), Decimal("0.00"))

    out = []
    for option in sorted(options, key=lambda o: o.quantity):
        price = _amount(option.unit_price, f"unit price at {option.quantity}")
        goods = round_money(price * option.quantity)
        discount = round_money(goods * discount_rate / 100)
        taxable = goods - discount + charge_total + freight_amount
        tax = round_money(taxable * tax_rate / 100)
        out.append(
            OptionTotals(
                quantity=option.quantity,
                unit_price=price,
                goods=goods,
                discount=discount,
                charges=charge_total,
                freight=freight_amount,
                taxable=taxable,
                tax=tax,
                total=taxable + tax,
            )
        )
    return QuoteTotals(options=out, charges=charge_lines)
