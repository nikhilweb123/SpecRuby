import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from engines.bom.assembly_cost import MAX_CHILD_PARTS, MAX_QUANTITY


class BomItemIn(BaseModel):
    """A BOM row. A row that others point to with parent_key is a sub-assembly and has no cost of its own."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$")
    parent_key: str | None = Field(default=None, max_length=40)
    part_name: str = Field(min_length=1, max_length=200)
    part_number: str = Field(default="", max_length=100)
    quantity: int = Field(ge=1, le=MAX_QUANTITY)
    cost_source: Literal["known_cost", "estimate"] = "known_cost"
    known_unit_cost: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    cost_note: str = Field(default="", max_length=300)  # e.g. supplier quote reference
    estimate_id: uuid.UUID | None = None
    estimate_quantity: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def one_cost_source(self) -> "BomItemIn":
        if self.cost_source == "known_cost" and (self.estimate_id or self.estimate_quantity):
            raise ValueError("A known-cost row can't also link an estimate")
        if self.cost_source == "estimate" and self.known_unit_cost is not None:
            raise ValueError("A row linked to an estimate can't also have a typed cost")
        return self


class AssemblyOpIn(BaseModel):
    description: str = Field(min_length=1, max_length=200)
    minutes: Decimal | None = Field(default=None, ge=0, le=100_000)
    rate_per_hour: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)


class OtherCostIn(BaseModel):
    description: str = Field(min_length=1, max_length=200)
    amount: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)


class AssemblyIn(BaseModel):
    assembly_number: str = Field(min_length=1, max_length=100)
    revision: str = Field(default="A", min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=200)
    rfq_id: uuid.UUID | None = None
    notes: str = Field(default="", max_length=1000)
    items: list[BomItemIn] = Field(default_factory=list, max_length=MAX_CHILD_PARTS)
    operations: list[AssemblyOpIn] = Field(default_factory=list, max_length=30)
    other_costs: list[OtherCostIn] = Field(default_factory=list, max_length=30)
    overhead_pct: Decimal | None = Field(default=None, ge=0, le=500, decimal_places=2)
    profit_pct: Decimal | None = Field(default=None, ge=0, le=500, decimal_places=2)


class AssemblyUpdate(AssemblyIn):
    edit_version: int = Field(ge=1)


class AssemblyOut(AssemblyIn):
    id: uuid.UUID
    edit_version: int
    updated_at: datetime
    latest_estimate: dict | None  # {version, status, cost_per_assembly}


class AssemblyEstimateRequest(BaseModel):
    build_quantity: int = Field(default=1, ge=1, le=1_000_000)
    notes: str = Field(default="", max_length=1000)


class AssemblyEstimateOut(BaseModel):
    id: uuid.UUID
    assembly_id: uuid.UUID
    version: int
    status: str
    build_quantity: int
    inputs: dict
    result: dict
    engine_version: str
    notes: str
    created_by_name: str | None
    approved_by_name: str | None
    approved_at: datetime | None
    created_at: datetime


class LinkableEstimate(BaseModel):
    estimate_id: uuid.UUID
    version: int
    rfq_number: str
    part_name: str
    part_number: str
    options: list[dict]  # [{quantity, cost_per_piece}]
