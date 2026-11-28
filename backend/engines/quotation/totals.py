"""Quotation totals: line totals, subtotal, tax and grand total (Phase 11 adds discounts and freight terms)."""

from dataclasses import dataclass
from decimal import Decimal

from engines.money import round_money, to_decimal


@dataclass(frozen=True)
class QuoteLineIn:
    description: str
    quantity: int
    unit_price: Decimal | int | str


@dataclass(frozen=True)
class QuoteTotals:
    line_totals: list[Decimal]
    subtotal: Decimal
    tax_amount: Decimal
    grand_total: Decimal


def calculate_quote_totals(lines: list[QuoteLineIn], tax_pct: Decimal | int | str) -> QuoteTotals:
    if not lines:
        raise ValueError("A quotation needs at least one line")
    tax = to_decimal(tax_pct, "tax_pct")
    if tax < 0 or tax > 100:
        raise ValueError("tax_pct must be between 0 and 100")
    line_totals = []
    for line in lines:
        if line.quantity < 1:
            raise ValueError(f"{line.description}: quantity must be ≥ 1")
        price = to_decimal(line.unit_price, f"{line.description}.unit_price")
        if price < 0:
            raise ValueError(f"{line.description}: unit price must not be negative")
        line_totals.append(round_money(price * line.quantity))
    subtotal = sum(line_totals, Decimal(0))
    tax_amount = round_money(subtotal * tax / 100)
    return QuoteTotals(
        line_totals=line_totals, subtotal=subtotal, tax_amount=tax_amount, grand_total=subtotal + tax_amount
    )
