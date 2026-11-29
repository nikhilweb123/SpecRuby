"""Deterministic manufacturing cost estimate (REQUIREMENTS FR-09). Pure Python + Decimal; no I/O.

Every line is rounded half-up to 0.01 per piece, and subtotals/totals are sums of the rounded lines, so a
breakdown always adds up exactly. Percentages are applied in this order:

    direct      = material − scrap credit + Σ operations (machine + labour + setup) + tooling + secondary
    rejection   = direct × rejection %
    overhead    = (direct + rejection) × overhead %
    cost        = direct + rejection + overhead
    profit      = cost × profit %
    price       = cost + profit

Nothing is assumed: a required value that is missing raises MissingInputsError naming every missing field.
Optional items (scrap credit, tooling, secondary operations) are simply absent when not provided, and the result
says so in `warnings` where it matters.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

ENGINE_VERSION = "estimate/1.0"
CENT = Decimal("0.01")
HUNDRED = Decimal(100)
SIXTY = Decimal(60)


class MissingInputsError(ValueError):
    def __init__(self, missing: list[str]):
        super().__init__(f"Missing cost inputs: {', '.join(missing)}")
        self.missing = missing


class InvalidInputsError(ValueError):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def _r(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class MaterialIn:
    description: str
    rate_per_kg: Decimal | None
    gross_weight_kg: Decimal | None
    wastage_pct: Decimal | None
    net_weight_kg: Decimal | None = None
    scrap_rate_per_kg: Decimal | None = None


@dataclass(frozen=True)
class OperationIn:
    description: str
    machine_rate_per_hour: Decimal | None
    labour_rate_per_hour: Decimal | None
    setup_minutes: Decimal | None
    cycle_minutes: Decimal | None
    operators: Decimal = Decimal(1)


@dataclass(frozen=True)
class ToolingIn:
    """Perishable tooling: cost of one tool/insert edge and how many parts it makes."""

    description: str
    tool_cost: Decimal | None
    parts_per_tool: Decimal | None


@dataclass(frozen=True)
class OneTimeIn:
    """Fixtures, programming, special gauges: amortised over an explicit quantity."""

    description: str
    amount: Decimal | None
    amortise_over_qty: int | None


@dataclass(frozen=True)
class SecondaryIn:
    description: str
    basis: str  # per_piece | per_kg | per_batch
    rate: Decimal | None
    weight_kg: Decimal | None = None  # required for per_kg
    minimum_charge: Decimal | None = None  # per batch


@dataclass(frozen=True)
class EstimateIn:
    material: MaterialIn
    operations: list[OperationIn]
    tooling: list[ToolingIn] = field(default_factory=list)
    one_time: list[OneTimeIn] = field(default_factory=list)
    secondary: list[SecondaryIn] = field(default_factory=list)
    rejection_pct: Decimal | None = None
    overhead_pct: Decimal | None = None
    profit_pct: Decimal | None = None


@dataclass(frozen=True)
class Line:
    category: str
    description: str
    basis: str
    amount: Decimal  # per piece


@dataclass(frozen=True)
class QuantityResult:
    quantity: int
    lines: list[Line]
    subtotals: dict[str, Decimal]
    direct_cost: Decimal
    rejection: Decimal
    overhead: Decimal
    cost_per_piece: Decimal
    profit: Decimal
    price_per_piece: Decimal
    batch_cost: Decimal
    batch_price: Decimal


@dataclass(frozen=True)
class EstimateResult:
    engine_version: str
    results: list[QuantityResult]
    warnings: list[str]


def _fmt(d: Decimal) -> str:
    return format(d.normalize(), "f") if d == d.to_integral_value() else format(d, "f")


def _validate(data: EstimateIn, quantities: list[int]) -> None:
    missing: list[str] = []
    problems: list[str] = []

    def need(value, path):
        if value is None:
            missing.append(path)
        elif isinstance(value, Decimal) and value < 0:
            problems.append(f"{path} must not be negative")

    if not quantities:
        missing.append("quantities")
    problems += [f"quantity {q} must be a whole number ≥ 1" for q in quantities if not isinstance(q, int) or q < 1]
    m = data.material
    need(m.rate_per_kg, "material.rate_per_kg")
    need(m.gross_weight_kg, "material.gross_weight_kg")
    need(m.wastage_pct, "material.wastage_pct")
    if m.net_weight_kg is not None:
        need(m.net_weight_kg, "material.net_weight_kg")
        if m.gross_weight_kg is not None and m.net_weight_kg > m.gross_weight_kg:
            problems.append("material.net_weight_kg cannot exceed the gross (stock) weight")
        if m.scrap_rate_per_kg is None:
            missing.append("material.scrap_rate_per_kg")
    if m.scrap_rate_per_kg is not None:
        need(m.scrap_rate_per_kg, "material.scrap_rate_per_kg")
    if not data.operations:
        missing.append("operations")
    for i, op in enumerate(data.operations):
        for name in ("machine_rate_per_hour", "labour_rate_per_hour", "setup_minutes", "cycle_minutes"):
            need(getattr(op, name), f"operations[{i}].{name}")
        if op.operators <= 0:
            problems.append(f"operations[{i}].operators must be greater than 0")
    for i, t in enumerate(data.tooling):
        need(t.tool_cost, f"tooling[{i}].tool_cost")
        need(t.parts_per_tool, f"tooling[{i}].parts_per_tool")
        if t.parts_per_tool is not None and t.parts_per_tool <= 0:
            problems.append(f"tooling[{i}].parts_per_tool must be greater than 0")
    for i, o in enumerate(data.one_time):
        need(o.amount, f"one_time[{i}].amount")
        if o.amortise_over_qty is None:
            missing.append(f"one_time[{i}].amortise_over_qty")
        elif o.amortise_over_qty < 1:
            problems.append(f"one_time[{i}].amortise_over_qty must be ≥ 1")
    for i, s in enumerate(data.secondary):
        if s.basis not in ("per_piece", "per_kg", "per_batch"):
            problems.append(f"secondary[{i}].basis must be per_piece, per_kg or per_batch")
        need(s.rate, f"secondary[{i}].rate")
        if s.basis == "per_kg":
            need(s.weight_kg, f"secondary[{i}].weight_kg")
        if s.minimum_charge is not None:
            need(s.minimum_charge, f"secondary[{i}].minimum_charge")
    need(data.rejection_pct, "rejection_pct")
    need(data.overhead_pct, "overhead_pct")
    need(data.profit_pct, "profit_pct")
    if missing:
        raise MissingInputsError(missing)
    if problems:
        raise InvalidInputsError(problems)


def _for_quantity(data: EstimateIn, qty: int) -> QuantityResult:
    q = Decimal(qty)
    lines: list[Line] = []
    m = data.material
    gross, rate, wastage = m.gross_weight_kg, m.rate_per_kg, m.wastage_pct
    assert gross is not None and rate is not None and wastage is not None
    lines.append(
        Line(
            "material",
            f"Raw material: {m.description}",
            f"{_fmt(gross)} kg × (1 + {_fmt(wastage)}% wastage) × ₹{_fmt(rate)}/kg",
            _r(gross * (1 + wastage / HUNDRED) * rate),
        )
    )
    if m.net_weight_kg is not None and m.scrap_rate_per_kg is not None:
        scrap = gross - m.net_weight_kg
        lines.append(
            Line(
                "scrap_credit",
                "Scrap credit (chips/offcuts sold)",
                f"({_fmt(gross)} − {_fmt(m.net_weight_kg)}) kg × ₹{_fmt(m.scrap_rate_per_kg)}/kg",
                -_r(scrap * m.scrap_rate_per_kg),
            )
        )

    for op in data.operations:
        mr, lr, setup, cycle = op.machine_rate_per_hour, op.labour_rate_per_hour, op.setup_minutes, op.cycle_minutes
        assert mr is not None and lr is not None and setup is not None and cycle is not None
        ops = op.operators
        lines.append(
            Line(
                "machining",
                f"{op.description}: machine",
                f"{_fmt(cycle)} min ÷ 60 × ₹{_fmt(mr)}/h",
                _r(cycle / SIXTY * mr),
            )
        )
        lines.append(
            Line(
                "labour",
                f"{op.description}: labour",
                f"{_fmt(cycle)} min ÷ 60 × ₹{_fmt(lr)}/h × {_fmt(ops)} operator(s)",
                _r(cycle / SIXTY * lr * ops),
            )
        )
        if setup:
            lines.append(
                Line(
                    "setup",
                    f"{op.description}: setup",
                    f"{_fmt(setup)} min ÷ 60 × (₹{_fmt(mr)} + ₹{_fmt(lr)} × {_fmt(ops)})/h ÷ {qty} pcs",
                    _r(setup / SIXTY * (mr + lr * ops) / q),
                )
            )
    for t in data.tooling:
        assert t.tool_cost is not None and t.parts_per_tool is not None
        lines.append(
            Line(
                "tooling",
                f"Tooling: {t.description}",
                f"₹{_fmt(t.tool_cost)} ÷ {_fmt(t.parts_per_tool)} parts/tool",
                _r(t.tool_cost / t.parts_per_tool),
            )
        )
    for o in data.one_time:
        assert o.amount is not None and o.amortise_over_qty is not None
        lines.append(
            Line(
                "one_time",
                f"One-time: {o.description}",
                f"₹{_fmt(o.amount)} ÷ {o.amortise_over_qty} pcs",
                _r(o.amount / Decimal(o.amortise_over_qty)),
            )
        )
    for s in data.secondary:
        assert s.rate is not None
        if s.basis == "per_piece":
            per_piece, basis = s.rate, f"₹{_fmt(s.rate)}/pc"
        elif s.basis == "per_kg":
            assert s.weight_kg is not None
            per_piece, basis = s.rate * s.weight_kg, f"{_fmt(s.weight_kg)} kg × ₹{_fmt(s.rate)}/kg"
        else:
            per_piece, basis = s.rate / q, f"₹{_fmt(s.rate)}/batch ÷ {qty} pcs"
        if s.minimum_charge is not None and per_piece * q < s.minimum_charge:
            per_piece, basis = s.minimum_charge / q, f"minimum charge ₹{_fmt(s.minimum_charge)}/batch ÷ {qty} pcs"
        lines.append(Line("secondary", f"Secondary: {s.description}", basis, _r(per_piece)))

    subtotals: dict[str, Decimal] = {}
    for line in lines:
        subtotals[line.category] = subtotals.get(line.category, Decimal(0)) + line.amount
    direct = sum((line.amount for line in lines), Decimal(0))
    assert data.rejection_pct is not None and data.overhead_pct is not None and data.profit_pct is not None
    rejection = _r(direct * data.rejection_pct / HUNDRED)
    overhead = _r((direct + rejection) * data.overhead_pct / HUNDRED)
    cost = direct + rejection + overhead
    profit = _r(cost * data.profit_pct / HUNDRED)
    price = cost + profit
    return QuantityResult(
        quantity=qty,
        lines=lines,
        subtotals=subtotals,
        direct_cost=direct,
        rejection=rejection,
        overhead=overhead,
        cost_per_piece=cost,
        profit=profit,
        price_per_piece=price,
        batch_cost=cost * q,
        batch_price=price * q,
    )


def calculate_estimate(data: EstimateIn, quantities: list[int]) -> EstimateResult:
    _validate(data, quantities)
    warnings = []
    if data.material.net_weight_kg is None:
        warnings.append("No finished (net) weight given: no scrap credit applied.")
    if not data.tooling and not data.one_time:
        warnings.append("No tooling cost included.")
    return EstimateResult(ENGINE_VERSION, [_for_quantity(data, q) for q in sorted(set(quantities))], warnings)


def from_snapshot(snapshot: dict) -> EstimateIn:
    """Rebuild the engine input from a saved estimate's resolved snapshot (values are decimal strings).

    Re-running a snapshot reproduces the saved result exactly; VA/VE changes a copy and re-runs it."""

    def d(value) -> Decimal | None:
        return None if value is None else Decimal(str(value))

    m = snapshot["material"]
    return EstimateIn(
        material=MaterialIn(
            description=m.get("description") or "Material",
            rate_per_kg=d(m.get("rate_per_kg")),
            gross_weight_kg=d(m.get("gross_weight_kg")),
            wastage_pct=d(m.get("wastage_pct")),
            net_weight_kg=d(m.get("net_weight_kg")),
            scrap_rate_per_kg=d(m.get("scrap_rate_per_kg")),
        ),
        operations=[
            OperationIn(
                description=o["description"],
                machine_rate_per_hour=d(o.get("machine_rate_per_hour")),
                labour_rate_per_hour=d(o.get("labour_rate_per_hour")),
                setup_minutes=d(o.get("setup_minutes")),
                cycle_minutes=d(o.get("cycle_minutes")),
                operators=d(o.get("operators")) or Decimal(1),
            )
            for o in snapshot.get("operations", [])
        ],
        tooling=[
            ToolingIn(t["description"], d(t.get("tool_cost")), d(t.get("parts_per_tool")))
            for t in snapshot.get("tooling", [])
        ],
        one_time=[
            OneTimeIn(o["description"], d(o.get("amount")), o.get("amortise_over_qty"))
            for o in snapshot.get("one_time", [])
        ],
        secondary=[
            SecondaryIn(
                s["description"], s["basis"], d(s.get("rate")), d(s.get("weight_kg")), d(s.get("minimum_charge"))
            )
            for s in snapshot.get("secondary", [])
        ],
        rejection_pct=d(snapshot.get("rejection_pct")),
        overhead_pct=d(snapshot.get("overhead_pct")),
        profit_pct=d(snapshot.get("profit_pct")),
    )
