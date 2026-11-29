"""Hand-calculated cases for the estimate engine (every expected number is worked out in the comments)."""

from decimal import Decimal as D

import pytest

from engines.costing.estimate import (
    EstimateIn,
    InvalidInputsError,
    MaterialIn,
    MissingInputsError,
    OneTimeIn,
    OperationIn,
    SecondaryIn,
    ToolingIn,
    calculate_estimate,
)


def flange(**over) -> EstimateIn:
    base = dict(
        material=MaterialIn(
            "EN8 bar Ø118",
            rate_per_kg=D("78"),
            gross_weight_kg=D("2.85"),
            wastage_pct=D("2"),
            net_weight_kg=D("1.10"),
            scrap_rate_per_kg=D("28"),
        ),
        operations=[
            OperationIn("Turning op 1", D("650"), D("150"), setup_minutes=D("45"), cycle_minutes=D("7.5")),
            OperationIn("Drilling", D("900"), D("150"), setup_minutes=D("5"), cycle_minutes=D("2.5")),
        ],
        tooling=[ToolingIn("CNMG 120408 insert edge", tool_cost=D("450"), parts_per_tool=D("60"))],
        one_time=[OneTimeIn("Drilling fixture", amount=D("15000"), amortise_over_qty=6000)],
        secondary=[SecondaryIn("Zinc plating", "per_kg", D("18"), weight_kg=D("1.10"), minimum_charge=D("2500"))],
        rejection_pct=D("2"),
        overhead_pct=D("12"),
        profit_pct=D("15"),
    )
    base.update(over)
    return EstimateIn(**base)


def test_full_breakdown_for_500_pieces():
    r = calculate_estimate(flange(), [500]).results[0]
    amounts = {line.description: line.amount for line in r.lines}
    # material: 2.85 × 1.02 × 78 = 226.746 → 226.75
    assert amounts["Raw material: EN8 bar Ø118"] == D("226.75")
    # scrap: (2.85 − 1.10) × 28 = 49.00 credit
    assert amounts["Scrap credit (chips/offcuts sold)"] == D("-49.00")
    # turning machine 7.5/60 × 650 = 81.25; labour 7.5/60 × 150 = 18.75; setup 45/60 × 800 / 500 = 1.20
    assert amounts["Turning op 1: machine"] == D("81.25")
    assert amounts["Turning op 1: labour"] == D("18.75")
    assert amounts["Turning op 1: setup"] == D("1.20")
    # drilling 2.5/60 × 900 = 37.50; labour 6.25; setup 5/60 × 1050 / 500 = 0.175 → 0.18
    assert amounts["Drilling: machine"] == D("37.50")
    assert amounts["Drilling: labour"] == D("6.25")
    assert amounts["Drilling: setup"] == D("0.18")
    assert amounts["Tooling: CNMG 120408 insert edge"] == D("7.50")  # 450 / 60
    assert amounts["One-time: Drilling fixture"] == D("2.50")  # 15000 / 6000
    # plating 1.10 × 18 = 19.80/pc → 9900 per batch > 2500 minimum
    assert amounts["Secondary: Zinc plating"] == D("19.80")
    # direct = 226.75 − 49 + 81.25 + 18.75 + 1.20 + 37.50 + 6.25 + 0.18 + 7.50 + 2.50 + 19.80 = 352.68
    assert r.direct_cost == D("352.68")
    assert r.rejection == D("7.05")  # 352.68 × 2% = 7.0536
    assert r.overhead == D("43.17")  # 359.73 × 12% = 43.1676
    assert r.cost_per_piece == D("402.90")  # 352.68 + 7.05 + 43.17
    assert r.profit == D("60.44")  # 402.90 × 15% = 60.435 → 60.44 (half-up)
    assert r.price_per_piece == D("463.34")
    assert r.batch_price == D("231670.00")
    assert r.subtotals["machining"] == D("118.75") and r.subtotals["setup"] == D("1.38")


def test_breakdown_always_adds_up():
    r = calculate_estimate(flange(), [7]).results[0]
    assert sum(line.amount for line in r.lines) == r.direct_cost
    assert r.direct_cost + r.rejection + r.overhead == r.cost_per_piece
    assert r.cost_per_piece + r.profit == r.price_per_piece
    assert sum(r.subtotals.values()) == r.direct_cost


def test_price_breaks_spread_setup_and_minimum_charges():
    res = calculate_estimate(flange(), [1000, 100]).results
    assert [x.quantity for x in res] == [100, 1000]  # sorted
    small = {line.description: line for line in res[0].lines}
    big = {line.description: line for line in res[1].lines}
    assert small["Turning op 1: setup"].amount == D("6.00")  # 45/60 × 800 / 100
    assert big["Turning op 1: setup"].amount == D("0.60")
    # plating: 100 × 19.80 = 1980 < 2500 minimum → 25.00/pc
    assert small["Secondary: Zinc plating"].amount == D("25.00")
    assert "minimum charge" in small["Secondary: Zinc plating"].basis
    assert res[0].price_per_piece > res[1].price_per_piece


def test_secondary_bases():
    data = flange(
        secondary=[SecondaryIn("Heat treatment", "per_batch", D("3000")), SecondaryIn("Packing", "per_piece", D("4.5"))]
    )
    amounts = {line.description: line.amount for line in calculate_estimate(data, [400]).results[0].lines}
    assert amounts["Secondary: Heat treatment"] == D("7.50")  # 3000 / 400
    assert amounts["Secondary: Packing"] == D("4.50")


def test_multiple_operators_and_zero_setup():
    data = flange(
        operations=[OperationIn("Assembly", D("0"), D("120"), D("0"), D("6"), operators=D("2"))],
        tooling=[],
        one_time=[],
    )
    lines = {line.description: line.amount for line in calculate_estimate(data, [10]).results[0].lines}
    assert lines["Assembly: labour"] == D("24.00")  # 6/60 × 120 × 2
    assert "Assembly: setup" not in lines


def test_no_net_weight_means_no_scrap_credit_and_a_warning():
    data = flange(material=MaterialIn("EN8", D("78"), D("2.85"), D("0")))
    result = calculate_estimate(data, [500])
    assert all(line.category != "scrap_credit" for line in result.results[0].lines)
    assert "no scrap credit" in result.warnings[0]


def test_missing_inputs_are_all_named():
    data = flange(
        material=MaterialIn("EN8", None, D("2.85"), None),
        operations=[OperationIn("Turning", D("650"), None, D("30"), None)],
        overhead_pct=None,
    )
    with pytest.raises(MissingInputsError) as exc:
        calculate_estimate(data, [500])
    assert exc.value.missing == [
        "material.rate_per_kg",
        "material.wastage_pct",
        "operations[0].labour_rate_per_hour",
        "operations[0].cycle_minutes",
        "overhead_pct",
    ]


def test_per_kg_secondary_requires_weight_and_net_weight_requires_scrap_rate():
    data = flange(
        secondary=[SecondaryIn("Plating", "per_kg", D("18"))],
        material=MaterialIn("EN8", D("78"), D("2.85"), D("2"), net_weight_kg=D("1.1")),
    )
    with pytest.raises(MissingInputsError) as exc:
        calculate_estimate(data, [10])
    assert set(exc.value.missing) == {"material.scrap_rate_per_kg", "secondary[0].weight_kg"}


@pytest.mark.parametrize(
    "over",
    [
        {"rejection_pct": D("-1")},
        {"material": MaterialIn("EN8", D("78"), D("1.0"), D("0"), net_weight_kg=D("2.0"), scrap_rate_per_kg=D("28"))},
        {"tooling": [ToolingIn("Insert", D("450"), D("0"))]},
        {"operations": [OperationIn("Turning", D("650"), D("150"), D("0"), D("5"), operators=D("0"))]},
        {"secondary": [SecondaryIn("Plating", "per_area", D("1"))]},
    ],
)
def test_invalid_inputs(over):
    with pytest.raises(InvalidInputsError):
        calculate_estimate(flange(**over), [10])


@pytest.mark.parametrize("qty", [[], [0]])
def test_quantities_required(qty):
    with pytest.raises((MissingInputsError, InvalidInputsError)):
        calculate_estimate(flange(), qty)


def test_deterministic():
    a = calculate_estimate(flange(), [250, 500])
    b = calculate_estimate(flange(), [500, 250])
    assert a == b
