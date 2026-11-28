"""Per-piece cost breakdown (ported from the prototype; Phase 7 extends it per REQUIREMENTS FR-09).

All rates are inputs — nothing here is a business rate. Missing inputs raise MissingInputsError listing
every missing field, so callers can tell the user exactly what to provide (no silent zeroes).
"""

from dataclasses import dataclass, field
from decimal import Decimal

from engines.money import round_money, to_decimal

ENGINE_VERSION = "piece-cost/0.1"

REQUIRED_FIELDS = (
    "material_rate_per_kg",
    "gross_weight_kg",
    "machine_rate_per_hour",
    "cycle_time_hours",
    "setup_time_hours",
    "batch_quantity",
    "overhead_pct",
    "margin_pct",
)


class MissingInputsError(ValueError):
    def __init__(self, missing: list[str]):
        super().__init__(f"Missing cost inputs: {', '.join(missing)}")
        self.missing = missing


@dataclass(frozen=True)
class CostLine:
    category: str
    description: str
    amount: Decimal


@dataclass(frozen=True)
class PieceCostResult:
    lines: list[CostLine]
    cost_per_piece: Decimal
    price_per_piece: Decimal
    engine_version: str = field(default=ENGINE_VERSION)


def calculate_piece_cost(inputs: dict[str, Decimal | int | str | None]) -> PieceCostResult:
    missing = [name for name in REQUIRED_FIELDS if inputs.get(name) is None]
    if missing:
        raise MissingInputsError(missing)

    v = {name: to_decimal(inputs[name], name) for name in REQUIRED_FIELDS}  # type: ignore[arg-type]
    secondary = to_decimal(inputs.get("secondary_cost_per_piece") or 0, "secondary_cost_per_piece")

    negative = [name for name, value in {**v, "secondary_cost_per_piece": secondary}.items() if value < 0]
    if negative:
        raise ValueError(f"Inputs must not be negative: {', '.join(negative)}")
    if v["batch_quantity"] < 1 or v["batch_quantity"] != v["batch_quantity"].to_integral_value():
        raise ValueError("batch_quantity must be a whole number ≥ 1")

    material = v["material_rate_per_kg"] * v["gross_weight_kg"]
    machining = v["machine_rate_per_hour"] * v["cycle_time_hours"]
    setup = v["machine_rate_per_hour"] * v["setup_time_hours"] / v["batch_quantity"]
    direct = material + machining + setup + secondary
    overhead = direct * v["overhead_pct"] / 100
    cost = direct + overhead
    margin = cost * v["margin_pct"] / 100

    lines = [
        CostLine("material", "Raw material (rate × gross weight)", round_money(material)),
        CostLine("machining", "Machining (machine rate × cycle time)", round_money(machining)),
        CostLine("setup", "Setup amortised over batch", round_money(setup)),
        CostLine("secondary", "Secondary operations", round_money(secondary)),
        CostLine("overhead", f"Overhead {v['overhead_pct']}%", round_money(overhead)),
        CostLine("margin", f"Margin {v['margin_pct']}%", round_money(margin)),
    ]
    # Totals are rounded from unrounded intermediates, so they can differ from the sum of
    # rounded lines by at most a cent per line; Phase 7 records both for transparency.
    return PieceCostResult(lines=lines, cost_per_piece=round_money(cost), price_per_piece=round_money(cost + margin))
