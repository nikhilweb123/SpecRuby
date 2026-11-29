import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.identity.deps import AuthContext, require
from app.modules.reports.service import win_loss
from app.modules.rfqs import service
from app.modules.rfqs.schemas import (
    CustomerIn,
    CustomerOut,
    CustomerUpdate,
    RfqCreate,
    RfqOut,
    RfqPage,
    RfqStatus,
    RfqUpdate,
    StatusChange,
    StatusHistoryOut,
)

router = APIRouter(tags=["rfqs"])


@router.get("/customers", response_model=list[CustomerOut])
def list_customers(ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
    return service.list_customers(db, ctx)


@router.post("/customers", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
def create_customer(data: CustomerIn, ctx: AuthContext = Depends(require("rfq:write")), db: Session = Depends(get_db)):
    customer = service.create_customer(db, ctx, data)
    db.commit()
    return customer


@router.get("/customers/{customer_id}", response_model=CustomerOut)
def get_customer(
    customer_id: uuid.UUID, ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)
):
    return service.get_customer(db, ctx, customer_id)


@router.patch("/customers/{customer_id}", response_model=CustomerOut)
def update_customer(
    customer_id: uuid.UUID,
    data: CustomerUpdate,
    ctx: AuthContext = Depends(require("rfq:write")),
    db: Session = Depends(get_db),
):
    customer = service.update_customer(db, ctx, customer_id, data)
    db.commit()
    return customer


@router.get("/rfqs", response_model=RfqPage)
def list_rfqs(
    ctx: AuthContext = Depends(require("rfq:read")),
    db: Session = Depends(get_db),
    status_filter: RfqStatus | None = Query(default=None, alias="status"),
    customer_id: uuid.UUID | None = None,
    q: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1, le=1_000_000),
    page_size: int = Query(default=25, ge=1, le=100),
):
    items, total = service.list_rfqs(
        db, ctx, status=status_filter, customer_id=customer_id, q=q, page=page, page_size=page_size
    )
    return RfqPage(items=items, total=total, page=page, page_size=page_size)


@router.post("/rfqs", response_model=RfqOut, status_code=status.HTTP_201_CREATED)
def create_rfq(data: RfqCreate, ctx: AuthContext = Depends(require("rfq:write")), db: Session = Depends(get_db)):
    rfq = service.create_rfq(db, ctx, data)
    db.commit()
    return rfq


@router.get("/rfqs/{rfq_id}", response_model=RfqOut)
def get_rfq(rfq_id: uuid.UUID, ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
    return service.get_rfq(db, ctx, rfq_id)


@router.patch("/rfqs/{rfq_id}", response_model=RfqOut)
def update_rfq(
    rfq_id: uuid.UUID, data: RfqUpdate, ctx: AuthContext = Depends(require("rfq:write")), db: Session = Depends(get_db)
):
    rfq = service.update_rfq(db, ctx, rfq_id, data)
    db.commit()
    return rfq


@router.post("/rfqs/{rfq_id}/status", response_model=RfqOut)
def change_status(
    rfq_id: uuid.UUID,
    data: StatusChange,
    ctx: AuthContext = Depends(require("rfq:write")),
    db: Session = Depends(get_db),
):
    rfq = service.change_status(db, ctx, rfq_id, data.to_status, data.comment)
    db.commit()
    return rfq


@router.get("/rfqs/{rfq_id}/history", response_model=list[StatusHistoryOut])
def history(rfq_id: uuid.UUID, ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
    return service.status_history(db, ctx, rfq_id)


@router.get("/dashboard")
def dashboard(ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
    data = service.dashboard(db, ctx)
    quotes = win_loss(db, ctx, None, None)["summary"]
    data["quotations"] = {k: quotes[k] for k in ("quoted", "won", "lost", "open", "win_rate_pct")}
    return {**data, "due_soon": [RfqOut.model_validate(r) for r in data["due_soon"]]}
