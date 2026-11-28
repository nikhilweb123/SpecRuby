"""Assembly cost roll-up (ported from the prototype; Phase 12 adds sub-assemblies and overheads).

Unlike the prototype, a child part without a cost blocks the total instead of being counted as zero.
"""

from dataclasses import dataclass
from decimal import Decimal

from engines.money import round_money, to_decimal

MAX_CHILD_PARTS = 50  # REQUIREMENTS FR-16.1


@dataclass(frozen=True)
class BomLine:
    part_name: str
    quantity: int
    unit_cost: Decimal | int | str | None


@dataclass(frozen=True)
class AssemblyCostResult:
    lines: list[tuple[str, int, Decimal, Decimal]]  # (part, qty, unit cost, line total)
    total: Decimal


class MissingChildCostsError(ValueError):
    def __init__(self, parts: list[str]):
        super().__init__(f"Cost missing for: {', '.join(parts)}")
        self.parts = parts


def calculate_assembly_cost(items: list[BomLine]) -> AssemblyCostResult:
    if not items:
        raise ValueError("An assembly needs at least one child part")
    if len(items) > MAX_CHILD_PARTS:
        raise ValueError(f"An assembly can have at most {MAX_CHILD_PARTS} child parts (got {len(items)})")

    missing = [item.part_name for item in items if item.unit_cost is None]
    if missing:
        raise MissingChildCostsError(missing)

    lines = []
    total = Decimal(0)
    for item in items:
        if item.quantity < 1:
            raise ValueError(f"{item.part_name}: quantity must be ≥ 1")
        unit = to_decimal(item.unit_cost, f"{item.part_name}.unit_cost")  # type: ignore[arg-type]
        if unit < 0:
            raise ValueError(f"{item.part_name}: unit cost must not be negative")
        line_total = unit * item.quantity
        total += line_total
        lines.append((item.part_name, item.quantity, unit, round_money(line_total)))
    return AssemblyCostResult(lines=lines, total=round_money(total))
