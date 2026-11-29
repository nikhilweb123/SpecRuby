"""Assembly / BOM cost roll-up (REQUIREMENTS FR-16). Pure Python + Decimal; no I/O.

The BOM is a tree given as a flat list: each item may name a parent item. An item with children is a
sub-assembly whose unit cost is the sum of its children; an item without children is a part and needs a unit
cost. A missing part cost blocks the whole total (it is never counted as zero).

Per assembly (every line is rounded half-up to 0.01 and totals are sums of rounded lines):

    parts     = Σ top-level items (unit cost × quantity)
    ops       = Σ minutes ÷ 60 × hourly rate
    direct    = parts + ops + Σ other costs
    overhead  = direct × overhead %
    cost      = direct + overhead
    profit    = cost × profit %
    price     = cost + profit
"""

from dataclasses import dataclass, field
from decimal import Decimal

from engines.money import round_money, to_decimal

ENGINE_VERSION = "assembly/1.0"
MAX_CHILD_PARTS = 50  # REQUIREMENTS FR-16.1: counts every BOM row, including sub-assembly rows
MAX_DEPTH = 5
MAX_QUANTITY = 100_000
ZERO = Decimal("0.00")


@dataclass(frozen=True)
class BomItem:
    key: str
    part_name: str
    quantity: int
    unit_cost: Decimal | int | str | None = None
    parent_key: str | None = None


@dataclass(frozen=True)
class AssemblyOp:
    description: str
    minutes: Decimal | int | str | None
    rate_per_hour: Decimal | int | str | None


@dataclass(frozen=True)
class OtherCost:
    description: str
    amount: Decimal | int | str | None


@dataclass(frozen=True)
class AssemblyIn:
    items: list[BomItem]
    overhead_pct: Decimal | int | str | None
    profit_pct: Decimal | int | str | None
    operations: list[AssemblyOp] = field(default_factory=list)
    other_costs: list[OtherCost] = field(default_factory=list)


@dataclass(frozen=True)
class BomLineResult:
    key: str
    parent_key: str | None
    level: int  # 1 = top level
    part_name: str
    quantity: int
    total_quantity: int  # per finished assembly (quantity × all parent quantities)
    is_subassembly: bool
    unit_cost: Decimal
    line_total: Decimal  # unit cost × quantity (within its parent)


@dataclass(frozen=True)
class AssemblyResult:
    engine_version: str
    lines: list[BomLineResult]  # depth-first, parents before their children
    operations: list[tuple[str, Decimal]]
    other_costs: list[tuple[str, Decimal]]
    parts_cost: Decimal
    operations_cost: Decimal
    other_cost: Decimal
    direct_cost: Decimal
    overhead: Decimal
    cost_per_assembly: Decimal
    profit: Decimal
    price_per_assembly: Decimal
    build_quantity: int
    batch_cost: Decimal
    batch_price: Decimal


class MissingChildCostsError(ValueError):
    def __init__(self, parts: list[str]):
        super().__init__(f"Cost missing for: {', '.join(parts)}")
        self.parts = parts


class MissingInputsError(ValueError):
    def __init__(self, missing: list[str]):
        super().__init__(f"Missing cost inputs: {', '.join(missing)}")
        self.missing = missing


def _non_negative(value, name: str) -> Decimal:
    result = to_decimal(value, name)
    if result < 0:
        raise ValueError(f"{name} must not be negative")
    return result


def _children_map(items: list[BomItem]) -> dict[str | None, list[BomItem]]:
    """Validate the tree (unique keys, known parents, no loops, bounded depth) and index children."""
    if not items:
        raise ValueError("An assembly needs at least one child part")
    if len(items) > MAX_CHILD_PARTS:
        raise ValueError(f"An assembly can have at most {MAX_CHILD_PARTS} child parts (got {len(items)})")
    by_key = {i.key: i for i in items}
    if len(by_key) != len(items):
        raise ValueError("BOM item keys must be unique")
    children: dict[str | None, list[BomItem]] = {}
    for item in items:
        if not isinstance(item.quantity, int) or not 1 <= item.quantity <= MAX_QUANTITY:
            raise ValueError(f"{item.part_name}: quantity must be a whole number from 1 to {MAX_QUANTITY}")
        if item.parent_key is not None and item.parent_key not in by_key:
            raise ValueError(f"{item.part_name}: its parent item does not exist")
        children.setdefault(item.parent_key, []).append(item)
    for item in items:
        seen, node = {item.key}, item
        while node.parent_key is not None:
            node = by_key[node.parent_key]
            if node.key in seen:
                raise ValueError(f"{item.part_name}: the BOM contains a loop")
            seen.add(node.key)
        if len(seen) > MAX_DEPTH:
            raise ValueError(f"{item.part_name}: sub-assemblies can be nested at most {MAX_DEPTH} levels")
    return children


def validate_structure(items: list[BomItem]) -> None:
    _children_map(items)


def calculate_assembly(data: AssemblyIn, build_quantity: int = 1) -> AssemblyResult:
    if not isinstance(build_quantity, int) or build_quantity < 1:
        raise ValueError("build_quantity must be a whole number ≥ 1")
    children = _children_map(data.items)

    missing_parts = [i.part_name for i in data.items if i.key not in children and i.unit_cost is None]
    if missing_parts:
        raise MissingChildCostsError(missing_parts)
    for item in data.items:
        if item.key in children and item.unit_cost is not None:
            raise ValueError(f"{item.part_name}: a sub-assembly's cost comes from its children; remove its own cost")

    missing = [name for name in ("overhead_pct", "profit_pct") if getattr(data, name) is None]
    for i, op in enumerate(data.operations):
        missing += [f"operations[{i}].{n}" for n in ("minutes", "rate_per_hour") if getattr(op, n) is None]
    missing += [f"other_costs[{i}].amount" for i, o in enumerate(data.other_costs) if o.amount is None]
    if missing:
        raise MissingInputsError(missing)

    def walk(item: BomItem, level: int, multiplier: int) -> tuple[Decimal, list[BomLineResult]]:
        total_quantity = multiplier * item.quantity
        below: list[BomLineResult] = []
        if item.key in children:
            unit = ZERO
            for child in children[item.key]:
                child_total, child_lines = walk(child, level + 1, total_quantity)
                unit += child_total
                below += child_lines
        else:
            unit = round_money(_non_negative(item.unit_cost, f"{item.part_name}.unit_cost"))
        line_total = unit * item.quantity
        line = BomLineResult(
            key=item.key,
            parent_key=item.parent_key,
            level=level,
            part_name=item.part_name,
            quantity=item.quantity,
            total_quantity=total_quantity,
            is_subassembly=item.key in children,
            unit_cost=unit,
            line_total=line_total,
        )
        return line_total, [line, *below]

    lines: list[BomLineResult] = []
    parts = ZERO
    for root in children[None]:
        root_total, tree = walk(root, 1, 1)
        parts += root_total
        lines += tree

    operations = []
    for op in data.operations:
        minutes = _non_negative(op.minutes, f"{op.description}.minutes")
        rate = _non_negative(op.rate_per_hour, f"{op.description}.rate_per_hour")
        operations.append((op.description, round_money(minutes * rate / 60)))
    others = [
        (o.description, round_money(_non_negative(o.amount, f"{o.description}.amount"))) for o in data.other_costs
    ]
    ops_cost = sum((a for _, a in operations), ZERO)
    other_cost = sum((a for _, a in others), ZERO)
    direct = parts + ops_cost + other_cost
    overhead = round_money(direct * _non_negative(data.overhead_pct, "overhead_pct") / 100)
    cost = direct + overhead
    profit = round_money(cost * _non_negative(data.profit_pct, "profit_pct") / 100)
    price = cost + profit
    return AssemblyResult(
        engine_version=ENGINE_VERSION,
        lines=lines,
        operations=operations,
        other_costs=others,
        parts_cost=parts,
        operations_cost=ops_cost,
        other_cost=other_cost,
        direct_cost=direct,
        overhead=overhead,
        cost_per_assembly=cost,
        profit=profit,
        price_per_assembly=price,
        build_quantity=build_quantity,
        batch_cost=cost * build_quantity,
        batch_price=price * build_quantity,
    )
