from decimal import Decimal

import pytest

from engines.bom.assembly_cost import BomLine, MissingChildCostsError, calculate_assembly_cost


def test_prototype_case_is_preserved():
    result = calculate_assembly_cost([BomLine("Housing", 1, "500"), BomLine("Cover", 2, "100")])
    assert result.total == Decimal("700.00")


def test_missing_child_cost_blocks_total():
    with pytest.raises(MissingChildCostsError) as exc:
        calculate_assembly_cost([BomLine("Housing", 1, "500"), BomLine("Cover", 2, None), BomLine("Pin", 4, None)])
    assert exc.value.parts == ["Cover", "Pin"]


def test_fifty_parts_allowed_fifty_one_rejected():
    assert calculate_assembly_cost([BomLine(f"P{i}", 1, "1.10") for i in range(50)]).total == Decimal("55.00")
    with pytest.raises(ValueError, match="at most 50"):
        calculate_assembly_cost([BomLine(f"P{i}", 1, "1") for i in range(51)])


def test_empty_and_invalid_quantity_rejected():
    with pytest.raises(ValueError):
        calculate_assembly_cost([])
    with pytest.raises(ValueError):
        calculate_assembly_cost([BomLine("Housing", 0, "5")])
