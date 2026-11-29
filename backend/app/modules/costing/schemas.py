import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

NonNeg = Decimal  # validated with ge=0 per field
OPERATIONS = Literal[
    "sawing",
    "turning",
    "facing",
    "boring",
    "drilling",
    "tapping",
    "milling",
    "grooving",
    "threading",
    "cylindrical_grinding",
]


# ── Masters ─────────────────────────────────────────────────────────────────
class MachineIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    machine_type: str = Field(min_length=1, max_length=80)
    make: str = Field(default="", max_length=80)
    model: str = Field(default="", max_length=80)
    max_diameter_mm: Decimal | None = Field(default=None, ge=0)
    max_length_mm: Decimal | None = Field(default=None, ge=0)
    travel_x_mm: Decimal | None = Field(default=None, ge=0)
    travel_y_mm: Decimal | None = Field(default=None, ge=0)
    travel_z_mm: Decimal | None = Field(default=None, ge=0)
    achievable_tolerance_mm: Decimal = Field(ge=0)
    achievable_ra_um: Decimal = Field(ge=0)
    operations: list[OPERATIONS] = Field(min_length=1)
    is_available: bool = True


class RateIn(BaseModel):
    effective_from: date
    note: str = Field(default="", max_length=300)


class MachineRateIn(RateIn):
    hourly_rate: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    labour_rate_per_hour: Decimal = Field(ge=0, max_digits=14, decimal_places=2)


class MaterialIn(BaseModel):
    grade: str = Field(min_length=1, max_length=120)
    standard: str = Field(default="", max_length=80)
    category: str = Field(default="", max_length=80)
    form: Literal["bar", "plate", "tube", "forging", "casting", "sheet"]
    density_kg_m3: Decimal = Field(gt=0)


class MaterialRateIn(RateIn):
    rate_per_kg: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    scrap_rate_per_kg: Decimal = Field(ge=0, max_digits=14, decimal_places=2)


class ProcessIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    category: str = Field(default="", max_length=60)
    rate_basis: Literal["per_piece", "per_kg", "per_batch"]
    vendor: str = Field(default="", max_length=120)


class ProcessRateIn(RateIn):
    rate: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    minimum_charge: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)


class ToolIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    tool_type: str = Field(default="", max_length=60)
    unit_cost: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    parts_per_tool: int = Field(ge=1)
    in_stock: bool = True


GAUGE_TYPES = Literal[
    "plug",
    "snap",
    "ring",
    "thread_plug",
    "thread_ring",
    "micrometer",
    "bore_gauge",
    "caliper",
    "roughness_tester",
    "hardness_tester",
    "coating_gauge",
    "other",
]


class GaugeIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    gauge_type: GAUGE_TYPES
    size: str = Field(default="", max_length=60)
    in_stock: bool = True


class GaugeOut(GaugeIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID


class RateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    effective_from: date
    note: str
    created_at: datetime
    hourly_rate: Decimal | None = None
    labour_rate_per_hour: Decimal | None = None
    rate_per_kg: Decimal | None = None
    scrap_rate_per_kg: Decimal | None = None
    rate: Decimal | None = None
    minimum_charge: Decimal | None = None


class MachineOut(MachineIn):
    id: uuid.UUID
    current_rate: RateOut | None


class MaterialOut(MaterialIn):
    id: uuid.UUID
    current_rate: RateOut | None


class ProcessOut(ProcessIn):
    id: uuid.UUID
    current_rate: RateOut | None


class ToolOut(ToolIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID


# ── Estimate request (values optional when a master is referenced: the server resolves them) ───────────
class MaterialLine(BaseModel):
    material_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=160)
    rate_per_kg: Decimal | None = Field(default=None, ge=0)
    scrap_rate_per_kg: Decimal | None = Field(default=None, ge=0)
    gross_weight_kg: Decimal | None = Field(default=None, ge=0)
    net_weight_kg: Decimal | None = Field(default=None, ge=0)
    wastage_pct: Decimal | None = Field(default=None, ge=0, le=100)


class OperationLine(BaseModel):
    description: str = Field(min_length=1, max_length=160)
    machine_id: uuid.UUID | None = None
    machine_rate_per_hour: Decimal | None = Field(default=None, ge=0)
    labour_rate_per_hour: Decimal | None = Field(default=None, ge=0)
    setup_minutes: Decimal | None = Field(default=None, ge=0)
    cycle_minutes: Decimal | None = Field(default=None, ge=0)
    operators: Decimal = Field(default=Decimal(1), gt=0, le=20)


class ToolingLine(BaseModel):
    tool_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=160)
    tool_cost: Decimal | None = Field(default=None, ge=0)
    parts_per_tool: Decimal | None = Field(default=None, gt=0)


class OneTimeLine(BaseModel):
    description: str = Field(min_length=1, max_length=160)
    amount: Decimal | None = Field(default=None, ge=0)
    amortise_over_qty: int | None = Field(default=None, ge=1)


class SecondaryLine(BaseModel):
    process_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=160)
    basis: Literal["per_piece", "per_kg", "per_batch"] | None = None
    rate: Decimal | None = Field(default=None, ge=0)
    minimum_charge: Decimal | None = Field(default=None, ge=0)
    weight_kg: Decimal | None = Field(default=None, ge=0)


class EstimateRequest(BaseModel):
    quantities: list[int] = Field(min_length=1, max_length=10)
    material: MaterialLine
    operations: list[OperationLine] = Field(min_length=1, max_length=30)
    tooling: list[ToolingLine] = Field(default_factory=list, max_length=30)
    one_time: list[OneTimeLine] = Field(default_factory=list, max_length=10)
    secondary: list[SecondaryLine] = Field(default_factory=list, max_length=20)
    rejection_pct: Decimal | None = Field(default=None, ge=0, le=100)
    overhead_pct: Decimal | None = Field(default=None, ge=0, le=500)
    profit_pct: Decimal | None = Field(default=None, ge=0, le=500)
    notes: str = Field(default="", max_length=1000)


class EstimateOut(BaseModel):
    id: uuid.UUID
    rfq_id: uuid.UUID
    version: int
    status: str
    quantities: list[int]
    inputs: dict
    result: dict
    engine_version: str
    notes: str
    created_by_name: str | None
    approved_by_name: str | None
    approved_at: datetime | None
    created_at: datetime
