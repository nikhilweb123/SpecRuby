"""Audit: the three money engines against an independent implementation using exact fractions.

The oracle shares no code with the engines (no Decimal arithmetic, its own rounding), and runs on thousands of
seeded random inputs, so a rounding-order or formula mistake shows up as a one-paisa difference.
"""

# ruff: noqa: B023  (the nested helper is only used inside the iteration that defines it)
import random
from decimal import Decimal
from fractions import Fraction
from math import floor

from engines.bom.assembly_cost import AssemblyIn, AssemblyOp, BomItem, OtherCost, calculate_assembly
from engines.costing.estimate import (
    EstimateIn,
    MaterialIn,
    OneTimeIn,
    OperationIn,
    SecondaryIn,
    ToolingIn,
    calculate_estimate,
)
from engines.quotation.totals import ChargeIn, OptionIn, calculate_quote_totals


def paise(x: Fraction) -> int:
    """Round half away from zero to whole paise."""
    sign = -1 if x < 0 else 1
    return sign * floor(abs(x) * 100 + Fraction(1, 2))


def as_paise(d: Decimal) -> int:
    scaled = d * 100
    assert scaled == int(scaled), d
    return int(scaled)


def dec(rng, low, high, places=2) -> Decimal:
    return Decimal(rng.randint(low * 10**places, high * 10**places)).scaleb(-places)


F = Fraction


def pct(amount_paise: int, percent: Decimal) -> int:
    return paise(F(amount_paise, 100) * F(percent) / 100)


def test_piece_cost_matches_the_oracle():
    rng = random.Random(20261130)  # noqa: S311 (seeded test data, not security)
    for case in range(1500):
        gross = dec(rng, 1, 50, 3)
        scrap = rng.random() < 0.5
        net = (gross * dec(rng, 0, 1, 2)).quantize(Decimal("0.001")) if scrap else None
        material = MaterialIn("m", dec(rng, 0, 900), gross, dec(rng, 0, 15), net, dec(rng, 0, 80) if scrap else None)
        ops = [
            OperationIn(
                f"op{i}", dec(rng, 0, 3000), dec(rng, 0, 600), dec(rng, 0, 240), dec(rng, 0, 90, 3), dec(rng, 1, 3, 1)
            )
            for i in range(rng.randint(1, 5))
        ]
        tools = [ToolingIn("t", dec(rng, 0, 5000), Decimal(rng.randint(1, 500))) for _ in range(rng.randint(0, 2))]
        once = [OneTimeIn("o", dec(rng, 0, 90000), rng.randint(1, 10000)) for _ in range(rng.randint(0, 1))]
        secondary = [
            SecondaryIn(
                "s",
                basis,
                dec(rng, 0, 400),
                dec(rng, 0, 20, 3) if basis == "per_kg" else None,
                dec(rng, 0, 5000) if rng.random() < 0.5 else None,
            )
            for basis in rng.sample(["per_piece", "per_kg", "per_batch"], rng.randint(0, 3))
        ]
        reject, overhead, profit = dec(rng, 0, 12), dec(rng, 0, 60), dec(rng, 0, 60)
        qty = rng.choice([1, 2, 3, 7, 50, 333, 1000, 99999])
        data = EstimateIn(material, ops, tools, once, secondary, reject, overhead, profit)
        got = calculate_estimate(data, [qty]).results[0]

        lines = [paise(F(gross) * (1 + F(material.wastage_pct) / 100) * F(material.rate_per_kg))]
        if scrap:
            lines.append(-paise((F(gross) - F(net)) * F(material.scrap_rate_per_kg)))
        for o in ops:
            hours = F(o.cycle_minutes) / 60
            lines.append(paise(hours * F(o.machine_rate_per_hour)))
            lines.append(paise(hours * F(o.labour_rate_per_hour) * F(o.operators)))
            if o.setup_minutes:
                crew = F(o.machine_rate_per_hour) + F(o.labour_rate_per_hour) * F(o.operators)
                lines.append(paise(F(o.setup_minutes) / 60 * crew / qty))
        lines += [paise(F(t.tool_cost) / F(t.parts_per_tool)) for t in tools]
        lines += [paise(F(o.amount) / o.amortise_over_qty) for o in once]
        for s in secondary:
            each = {"per_piece": F(s.rate), "per_batch": F(s.rate) / qty}.get(s.basis)
            if each is None:
                each = F(s.rate) * F(s.weight_kg)
            if s.minimum_charge is not None and each * qty < F(s.minimum_charge):
                each = F(s.minimum_charge) / qty
            lines.append(paise(each))
        direct = sum(lines)
        rejection = pct(direct, reject)
        oh = pct(direct + rejection, overhead)
        cost = direct + rejection + oh
        price = cost + pct(cost, profit)
        assert [as_paise(x.amount) for x in got.lines] == lines, case
        assert (as_paise(got.cost_per_piece), as_paise(got.price_per_piece)) == (cost, price), case
        assert as_paise(got.batch_price) == price * qty, case


def test_quotation_totals_match_the_oracle():
    rng = random.Random(7)  # noqa: S311 (seeded test data, not security)
    for case in range(3000):
        quantities = rng.sample(range(1, 100_000), rng.randint(1, 4))
        options = [OptionIn(q, dec(rng, 0, 20000)) for q in quantities]
        charges = [ChargeIn(f"c{i}", dec(rng, 0, 100000)) for i in range(rng.randint(0, 3))]
        discount, tax, freight = dec(rng, 0, 100), dec(rng, 0, 100), dec(rng, 0, 50000)
        got = calculate_quote_totals(options, tax_pct=tax, discount_pct=discount, freight=freight, charges=charges)
        for expected_option, o in zip(sorted(options, key=lambda x: x.quantity), got.options, strict=True):
            goods = paise(F(expected_option.unit_price) * expected_option.quantity)
            taxable = goods - pct(goods, discount) + sum(paise(F(c.amount)) for c in charges) + paise(F(freight))
            assert as_paise(o.total) == taxable + pct(taxable, tax), case


def test_random_nested_assemblies_match_the_oracle():
    rng = random.Random(99)  # noqa: S311 (seeded test data, not security)
    for case in range(1500):
        size = rng.randint(1, 50)
        parents: list[int | None] = []
        depth: list[int] = []
        for i in range(size):
            candidates = [j for j in range(i) if depth[j] < 5]
            parent = rng.choice(candidates) if candidates and rng.random() < 0.4 else None
            parents.append(parent)
            depth.append(1 if parent is None else depth[parent] + 1)
        has_children = {p for p in parents if p is not None}
        quantity = [rng.randint(1, 20) for _ in range(size)]
        cost = [None if i in has_children else dec(rng, 0, 5000) for i in range(size)]
        items = [
            BomItem(str(i), f"p{i}", quantity[i], cost[i], None if parents[i] is None else str(parents[i]))
            for i in range(size)
        ]
        rng.shuffle(items)
        operations = [AssemblyOp("a", dec(rng, 0, 200), dec(rng, 0, 900)) for _ in range(rng.randint(0, 3))]
        others = [OtherCost("o", dec(rng, 0, 900)) for _ in range(rng.randint(0, 2))]
        overhead, profit = dec(rng, 0, 60), dec(rng, 0, 60)
        got = calculate_assembly(AssemblyIn(items, overhead, profit, operations, others))

        def leaf_total(i: int, multiplier: int) -> int:
            total = multiplier * quantity[i]
            if i not in has_children:
                return paise(F(cost[i])) * total
            return sum(leaf_total(j, total) for j in range(size) if parents[j] == i)

        parts = sum(leaf_total(i, 1) for i in range(size) if parents[i] is None)
        direct = parts + sum(paise(F(o.minutes) / 60 * F(o.rate_per_hour)) for o in operations)
        direct += sum(paise(F(o.amount)) for o in others)
        total = direct + pct(direct, overhead)
        assert as_paise(got.parts_cost) == parts, case
        assert as_paise(got.price_per_assembly) == total + pct(total, profit), case
