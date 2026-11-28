from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class RFQCreate(BaseModel):
    customer_name: str = Field(min_length=1, max_length=200)
    part_name: str = Field(min_length=1, max_length=200)
    part_number: Optional[str] = Field(default=None, max_length=100)
    quantity: int = Field(default=1, ge=1)
    material: Optional[str] = Field(default=None, max_length=100)
    notes: Optional[str] = None


class RFQResponse(RFQCreate):
    id: int
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class DocumentResponse(BaseModel):
    id: int
    rfq_id: int
    filename: str
    document_type: str
    content_type: Optional[str]
    size_bytes: int
    uploaded_at: datetime

    model_config = {"from_attributes": True}


class CostRequest(BaseModel):
    material_rate: float = Field(default=0, ge=0)
    weight_kg: float = Field(default=0, ge=0)
    machine_rate: float = Field(default=0, ge=0)
    machine_hours: float = Field(default=0, ge=0)
    setup_hours: float = Field(default=0, ge=0)
    secondary_cost: float = Field(default=0, ge=0)
    overhead_percent: float = Field(default=10, ge=0)
    profit_percent: float = Field(default=15, ge=0)


class CostResponse(BaseModel):
    id: int
    rfq_id: int
    material_cost: float
    machine_cost: float
    setup_cost: float
    secondary_cost: float
    overhead_cost: float
    profit_cost: float
    total_cost: float
    created_at: datetime

    model_config = {"from_attributes": True}


class DrawingAnalysisResponse(BaseModel):
    rfq_id: int
    status: str
    detected_items: list[str]
    missing_or_unclear: list[str]
    suggested_clarifications: list[str]
    disclaimer: str


class FeasibilityRequest(BaseModel):
    required_operations: list[str] = Field(default_factory=list)
    available_machines: list[str] = Field(default_factory=list)


class FeasibilityResponse(BaseModel):
    rfq_id: int
    feasible: bool
    matched_operations: list[str]
    unsupported_operations: list[str]
    recommendations: list[str]


class ProcessPlanResponse(BaseModel):
    rfq_id: int
    operations: list[str]
    cutting_tools: list[str]
    gauges: list[str]
    quality_checks: list[str]
    missing_resources: list[str]


class AssemblyPart(BaseModel):
    part_name: str
    quantity: int = Field(default=1, ge=1)
    known_cost: Optional[float] = Field(default=None, ge=0)


class AssemblyCostRequest(BaseModel):
    parts: list[AssemblyPart] = Field(min_length=1)


class AssemblyCostResponse(BaseModel):
    assembly_cost: float
    part_breakdown: list[dict]
    warnings: list[str]
