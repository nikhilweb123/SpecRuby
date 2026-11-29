"""BOM roll-up engine. Expected figures are worked by hand."""

from decimal import Decimal

import pytest

from app.core.errors import AppError
from app.modules.assemblies import xlsx
from engines.bom.assembly_cost import (
    AssemblyIn,
    AssemblyOp,
    BomItem,
    MissingChildCostsError,
    MissingInputsError,
    OtherCost,
    calculate_assembly,
)

D = Decimal


def assembly(items, **kw):
    kw.setdefault("overhead_pct", "0")
    kw.setdefault("profit_pct", "0")
    return AssemblyIn(items=items, **kw)


def test_flat_bom_with_operations_other_costs_overhead_and_profit():
    result = calculate_assembly(
        assembly(
            [BomItem("1", "Housing", 1, "500"), BomItem("2", "Cover", 2, "100.55")],
            operations=[AssemblyOp("Press fit", "7", "450")],  # 7/60 × 450 = 52.50
            other_costs=[OtherCost("Packing", "25")],
            overhead_pct="12",
            profit_pct="15",
        ),
        build_quantity=10,
    )
    assert result.parts_cost == D("701.10")
    assert result.operations_cost == D("52.50")
    assert result.direct_cost == D("778.60")  # 701.10 + 52.50 + 25.00
    assert result.overhead == D("93.43")  # 12% = 93.432
    assert result.cost_per_assembly == D("872.03")
    assert result.profit == D("130.80")  # 15% = 130.8045
    assert result.price_per_assembly == D("1002.83")
    assert (result.batch_cost, result.batch_price) == (D("8720.30"), D("10028.30"))


def test_nested_sub_assemblies_roll_up_and_multiply_quantities():
    result = calculate_assembly(
        assembly(
            [
                BomItem("A", "Gear set", 2),  # sub-assembly
                BomItem("A1", "Gear", 3, "40", "A"),
                BomItem("B", "Bearing pack", 4, None, "A"),  # nested sub-assembly
                BomItem("B1", "Ball", 5, "1.25", "B"),
                BomItem("C", "Shaft", 1, "99.99"),
            ]
        )
    )
    lines = {line.key: line for line in result.lines}
    assert lines["B"].unit_cost == D("6.25") and lines["B"].line_total == D("25.00")
    assert lines["A"].unit_cost == D("145.00") and lines["A"].line_total == D("290.00")
    assert lines["B1"].total_quantity == 40 and lines["B1"].level == 3  # 5 × 4 × 2
    assert result.parts_cost == D("389.99") == result.cost_per_assembly
    assert [line.key for line in result.lines] == ["A", "A1", "B", "B1", "C"]


def test_rows_may_be_listed_before_their_parent():
    result = calculate_assembly(assembly([BomItem("c", "Child", 2, "5", "p"), BomItem("p", "Parent", 3)]))
    assert result.parts_cost == D("30.00")


def test_missing_leaf_cost_blocks_the_total_and_names_every_part():
    with pytest.raises(MissingChildCostsError) as exc:
        calculate_assembly(
            assembly([BomItem("1", "Housing", 1, "500"), BomItem("2", "Cover", 2), BomItem("3", "Pin", 4)])
        )
    assert exc.value.parts == ["Cover", "Pin"]


def test_zero_is_a_cost_but_blank_is_not():
    assert calculate_assembly(assembly([BomItem("1", "Free issue", 1, "0")])).cost_per_assembly == D("0.00")


def test_fifty_rows_allowed_and_fifty_one_rejected_including_sub_assembly_rows():
    fifty = [BomItem(str(i), f"P{i}", 1, "1.10") for i in range(50)]
    assert calculate_assembly(assembly(fifty)).cost_per_assembly == D("55.00")
    with pytest.raises(ValueError, match="at most 50"):
        calculate_assembly(assembly([*fifty, BomItem("x", "One more", 1, "1")]))
    nested = [BomItem("root", "Sub", 1)] + [BomItem(str(i), f"P{i}", 1, "1", "root") for i in range(50)]
    with pytest.raises(ValueError, match="at most 50"):
        calculate_assembly(assembly(nested))


@pytest.mark.parametrize(
    ("items", "message"),
    [
        ([], "at least one"),
        ([BomItem("1", "A", 0, "1")], "quantity"),
        ([BomItem("1", "A", 1, "-1")], "negative"),
        ([BomItem("1", "A", 1, "1"), BomItem("1", "B", 1, "1")], "unique"),
        ([BomItem("1", "A", 1, "1", "nope")], "parent item does not exist"),
        ([BomItem("1", "A", 1, None, "1")], "loop"),
        ([BomItem("1", "A", 1, None, "2"), BomItem("2", "B", 1, None, "1")], "loop"),
        ([BomItem("1", "A", 1, "9"), BomItem("2", "B", 1, "1", "1")], "comes from its children"),
        (
            [BomItem(str(i), f"L{i}", 1, "1" if i == 5 else None, str(i - 1) if i else None) for i in range(6)],
            "5 levels",
        ),
    ],
)
def test_invalid_structures_are_rejected(items, message):
    with pytest.raises(ValueError, match=message):
        calculate_assembly(assembly(items))


def test_missing_percentages_and_operation_inputs_are_listed():
    with pytest.raises(MissingInputsError) as exc:
        calculate_assembly(
            AssemblyIn(
                [BomItem("1", "A", 1, "1")], None, None, [AssemblyOp("Fit", None, "100")], [OtherCost("x", None)]
            )
        )
    assert exc.value.missing == ["overhead_pct", "profit_pct", "operations[0].minutes", "other_costs[0].amount"]


# ── Excel import ────────────────────────────────────────────────────────────
def workbook(*rows, header=xlsx.COLUMNS) -> bytes:
    import io

    from openpyxl import Workbook

    book = Workbook()
    book.active.append(list(header))
    for row in rows:
        book.active.append(list(row))
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def test_import_reads_rows_nesting_and_exact_costs():
    items = xlsx.parse_bom(
        workbook((1, None, "Sub", None, 2, None, None), (2, 1, "Pin", "P-1", 4.0, 12.1, "supplier quote 7"), ())
    )
    assert [(i.key, i.parent_key, i.quantity) for i in items] == [("1", None, 2), ("2", "1", 4)]
    assert items[1].known_unit_cost == D("12.1") and items[0].known_unit_cost is None


@pytest.mark.parametrize(
    ("content", "fragment"),
    [
        (b"not a zip", "readable"),
        (workbook(header=("ref", "part_name")), "Missing column"),
        (workbook(), "no BOM rows"),
        (workbook((1, None, "A", None, "two", None, None)), "Row 2"),
        (workbook((1, None, "A", None, 1.5, None, None)), "Row 2"),
        (workbook((1, None, "A", None, 1, -3, None)), "Row 2"),
        (workbook((1, None, "A", None, 1, "abc", None)), "Row 2"),
        (workbook(*[(i, None, f"P{i}", None, 1, 1, None) for i in range(51)]), "at most 50"),
        (b"0" * (xlsx.MAX_FILE_BYTES + 1), "larger than 1 MB"),
    ],
)
def test_import_rejects_bad_files_and_names_the_row(content, fragment):
    with pytest.raises(AppError) as exc:
        xlsx.parse_bom(content)
    assert fragment in " ".join(exc.value.details["problems"]) + exc.value.message
