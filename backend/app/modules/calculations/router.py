"""Stateless calculation endpoints (assembly roll-up, quotation totals). Piece costing lives in
app/modules/costing (server-resolved, versioned estimates).

They persist nothing: the UI sends resolved inputs and gets a full, explainable breakdown back.
Phase 4 puts them behind authentication; Phase 7 adds stored, versioned estimates on top.
"""

from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.errors import AppError
from app.modules.identity.deps import require
from engines.bom.assembly_cost import BomLine, MissingChildCostsError, calculate_assembly_cost
from engines.quotation.totals import QuoteLineIn, calculate_quote_totals

router = APIRouter(prefix="/calculations", tags=["calculations"], dependencies=[Depends(require("rfq:read"))])

# Strings or numbers are accepted; JSON numbers are converted via str so no float error creeps in.
Money = Decimal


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
