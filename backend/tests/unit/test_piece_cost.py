from decimal import Decimal

import pytest

from engines.costing.piece_cost import MissingInputsError, calculate_piece_cost

BASE = {
    "material_rate_per_kg": "100",
    "gross_weight_kg": "2",
    "machine_rate_per_hour": "500",
    "cycle_time_hours": "1",
    "setup_time_hours": "0.5",
    "batch_quantity": 1,
    "secondary_cost_per_piece": "50",
    "overhead_pct": "10",
    "margin_pct": "15",
}


def test_prototype_case_is_preserved():
    # Hand calculation (same case as the prototype test):
    # material 200 + machining 500 + setup 250 + secondary 50 = 1000; +10% = 1100; +15% = 1265
    result = calculate_piece_cost(BASE)
    assert result.cost_per_piece == Decimal("1100.00")
    assert result.price_per_piece == Decimal("1265.00")
    assert {line.category: line.amount for line in result.lines}["setup"] == Decimal("250.00")


def test_setup_is_amortised_over_batch():
    result = calculate_piece_cost({**BASE, "batch_quantity": 50})
    # setup 250 / 50 = 5 → direct 755, +10% = 830.50, +15% = 955.075 → 955.08 (half-up)
    assert {line.category: line.amount for line in result.lines}["setup"] == Decimal("5.00")
    assert result.cost_per_piece == Decimal("830.50")
    assert result.price_per_piece == Decimal("955.08")


def test_missing_inputs_are_all_reported():
    inputs = {**BASE, "material_rate_per_kg": None}
    del inputs["cycle_time_hours"]
    with pytest.raises(MissingInputsError) as exc:
        calculate_piece_cost(inputs)
    assert exc.value.missing == ["material_rate_per_kg", "cycle_time_hours"]


def test_secondary_cost_is_optional():
    inputs = {k: v for k, v in BASE.items() if k != "secondary_cost_per_piece"}
    assert calculate_piece_cost(inputs).cost_per_piece == Decimal("1045.00")


@pytest.mark.parametrize(
    "override",
    [{"overhead_pct": "-1"}, {"batch_quantity": 0}, {"batch_quantity": "2.5"}, {"gross_weight_kg": "NaN"}],
)
def test_invalid_inputs_rejected(override):
    with pytest.raises(ValueError):
        calculate_piece_cost({**BASE, **override})


def test_floats_rejected():
    with pytest.raises(TypeError):
        calculate_piece_cost({**BASE, "gross_weight_kg": 2.1})
