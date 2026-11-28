"""Stateless calculation endpoints exposing the Decimal engines.

They persist nothing: the UI sends resolved inputs and gets a full, explainable breakdown back.
Phase 4 puts them behind authentication; Phase 7 adds stored, versioned estimates on top.
"""

from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.errors import AppError
from app.modules.identity.deps import require
from engines.bom.assembly_cost import BomLine, MissingChildCostsError, calculate_assembly_cost
from engines.costing.piece_cost import MissingInputsError, calculate_piece_cost
from engines.quotation.totals import QuoteLineIn, calculate_quote_totals

router = APIRouter(prefix="/calculations", tags=["calculations"], dependencies=[Depends(require("rfq:read"))])

# Strings or numbers are accepted; JSON numbers are converted via str so no float error creeps in.
Money = Decimal


class PieceCostRequest(BaseModel):
    material_rate_per_kg: Money | None = Field(default=None, ge=0)
    gross_weight_kg: Money | None = Field(default=None, ge=0)
    machine_rate_per_hour: Money | None = Field(default=None, ge=0)
    cycle_time_hours: Money | None = Field(default=None, ge=0)
    setup_time_hours: Money | None = Field(default=None, ge=0)
    batch_quantity: int | None = Field(default=None, ge=1)
    secondary_cost_per_piece: Money | None = Field(default=None, ge=0)
    overhead_pct: Money | None = Field(default=None, ge=0, le=500)
    margin_pct: Money | None = Field(default=None, ge=0, le=500)


class CostLineOut(BaseModel):
    category: str
    description: str
    amount: Decimal


class PieceCostResponse(BaseModel):
    lines: list[CostLineOut]
    cost_per_piece: Decimal
    price_per_piece: Decimal
    batch_quantity: int
    batch_price: Decimal
    engine_version: str


class AssemblyItemIn(BaseModel):
    part_name: str = Field(min_length=1, max_length=200)
    quantity: int = Field(ge=1)
    unit_cost: Money | None = Field(default=None, ge=0)


class AssemblyCostRequest(BaseModel):
    items: list[AssemblyItemIn] = Field(min_length=1)


class AssemblyLineOut(BaseModel):
    part_name: str
    quantity: int
    unit_cost: Decimal
    line_total: Decimal


class AssemblyCostResponse(BaseModel):
    lines: list[AssemblyLineOut]
    total: Decimal


@router.post("/piece-cost", response_model=PieceCostResponse)
def piece_cost(payload: PieceCostRequest) -> PieceCostResponse:
    try:
        result = calculate_piece_cost(payload.model_dump())
    except MissingInputsError as exc:
        raise AppError(str(exc), code="MISSING_INPUTS", details={"missing": exc.missing}, status_code=422) from exc
    except ValueError as exc:
        raise AppError(str(exc), code="INVALID_INPUTS", status_code=422) from exc
    qty = payload.batch_quantity or 1
    return PieceCostResponse(
        lines=[
            CostLineOut(category=line.category, description=line.description, amount=line.amount)
            for line in result.lines
        ],
        cost_per_piece=result.cost_per_piece,
        price_per_piece=result.price_per_piece,
        batch_quantity=qty,
        batch_price=result.price_per_piece * qty,
        engine_version=result.engine_version,
    )


@router.post("/assembly-cost", response_model=AssemblyCostResponse)
def assembly_cost(payload: AssemblyCostRequest) -> AssemblyCostResponse:
    try:
        result = calculate_assembly_cost([BomLine(i.part_name, i.quantity, i.unit_cost) for i in payload.items])
    except MissingChildCostsError as exc:
        raise AppError(str(exc), code="MISSING_CHILD_COSTS", details={"parts": exc.parts}, status_code=422) from exc
    except ValueError as exc:
        raise AppError(str(exc), code="INVALID_INPUTS", status_code=422) from exc
    return AssemblyCostResponse(
        lines=[AssemblyLineOut(part_name=p, quantity=q, unit_cost=u, line_total=t) for p, q, u, t in result.lines],
        total=result.total,
    )


class QuoteLineRequest(BaseModel):
    description: str = Field(min_length=1, max_length=300)
    quantity: int = Field(ge=1)
    unit_price: Money = Field(ge=0)


class QuoteTotalsRequest(BaseModel):
    lines: list[QuoteLineRequest] = Field(min_length=1, max_length=50)
    tax_pct: Money = Field(ge=0, le=100)


class QuoteTotalsResponse(BaseModel):
    line_totals: list[Decimal]
    subtotal: Decimal
    tax_amount: Decimal
    grand_total: Decimal


@router.post("/quotation-totals", response_model=QuoteTotalsResponse)
def quotation_totals(payload: QuoteTotalsRequest) -> QuoteTotalsResponse:
    try:
        result = calculate_quote_totals(
            [QuoteLineIn(line.description, line.quantity, line.unit_price) for line in payload.lines], payload.tax_pct
        )
    except ValueError as exc:
        raise AppError(str(exc), code="INVALID_INPUTS", status_code=422) from exc
    return QuoteTotalsResponse(**result.__dict__)
