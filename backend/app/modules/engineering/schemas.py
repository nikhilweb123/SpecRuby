import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from engines.engineering.common import OPERATION_TYPES

OperationType = Literal[OPERATION_TYPES]  # type: ignore[valid-type]


class ToolRef(BaseModel):
    tool_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=160)


class OperationIn(BaseModel):
    id: uuid.UUID | None = None
    sequence: int = Field(ge=1, le=9999)
    operation_type: OperationType
    description: str = Field(min_length=1, max_length=300)
    machine_id: uuid.UUID | None = None
    process_id: uuid.UUID | None = None  # secondary-process master for vendor operations
    setup_minutes: Decimal | None = Field(default=None, ge=0, max_digits=8, decimal_places=2)
    cycle_minutes: Decimal | None = Field(default=None, ge=0, max_digits=8, decimal_places=3)
    is_outsourced: bool = False
    tools: list[ToolRef] = Field(default_factory=list, max_length=20)
    reason: str = Field(default="", max_length=500)


class PlanUpdate(BaseModel):
    operations: list[OperationIn] = Field(max_length=60)
    notes: str = Field(default="", max_length=4000)


class ApproveIn(BaseModel):
    note: str = Field(default="", max_length=1000)


class DocOut(BaseModel):
    id: uuid.UUID
    rfq_id: uuid.UUID
    version: int
    status: str
    assumptions: list
    risks: list
    created_by_name: str | None
    approved_by_name: str | None
    approved_at: datetime | None
    approval_note: str
    created_at: datetime


class PlanOut(DocOut):
    operations: list
    notes: str


class ResourcesOut(BaseModel):
    plan_id: uuid.UUID
    tools: list[dict]
    gauges: list[dict]
    to_procure: list[str]
    assumptions: list[str]


class FeasibilityOut(DocOut):
    plan_id: uuid.UUID
    plan_version: int
    verdict: str
    items: list
    requirements: dict
    machines: list
    characteristic_ids: list
    engine_version: str
    is_current: bool  # False once the plan has a newer version


class QualityItemIn(BaseModel):
    id: uuid.UUID | None = None
    characteristic_id: uuid.UUID | None = None
    characteristic: str = Field(min_length=1, max_length=120)
    specification: str = Field(min_length=1, max_length=200)
    method: str = Field(min_length=1, max_length=120)
    gauge: str = Field(default="", max_length=160)
    sample_size: str = Field(min_length=1, max_length=40)
    frequency: str = Field(min_length=1, max_length=80)
    stage: Literal["incoming", "in_process", "final"]
    is_critical: bool = False
    source: str = Field(default="user_entered", max_length=20)


class QualityUpdate(BaseModel):
    items: list[QualityItemIn] = Field(max_length=200)


class QualityOut(DocOut):
    items: list


class VaveOut(BaseModel):
    id: uuid.UUID
    rfq_id: uuid.UUID
    estimate_id: uuid.UUID | None
    estimate_version: int | None
    rule: str
    title: str
    rationale: str
    change: dict
    assumptions: list
    risks: list
    savings: list
    quantified: bool
    status: str
    decided_by_name: str | None
    decided_at: datetime | None
    decision_note: str
    created_at: datetime


class DecisionIn(BaseModel):
    decision: Literal["accepted", "rejected"]
    note: str = Field(default="", max_length=1000)
