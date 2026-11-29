"""Subscription & credits (members), audit log (admins), platform administration (SpecRuby operators)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.session import get_db
from app.modules.audit.models import AuditLog
from app.modules.identity.deps import AuthContext, require, require_platform_admin
from app.modules.identity.models import Membership, Organization
from app.modules.subscriptions import service
from app.modules.subscriptions.models import Plan, PlanChangeRequest

router = APIRouter(tags=["subscription"])
admin_router = APIRouter(prefix="/admin", tags=["platform-admin"])


class PlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    name: str
    monthly_credits: int
    max_users: int
    max_rfqs_per_month: int
    price_per_month: Decimal


class CreditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    delta: int
    reason: str
    note: str
    created_at: datetime


class PlanRequestOut(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    organization_name: str
    from_plan: str
    to_plan: str
    status: str
    note: str
    decision_note: str
    created_at: datetime


class PlanRequestIn(BaseModel):
    plan_code: str = Field(min_length=1, max_length=30)
    note: str = Field(default="", max_length=500)


class PlanDecision(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=500)


class Renewal(BaseModel):
    expected_period_end: datetime
    payment_reference: str = Field(min_length=3, max_length=200)


class StatusChange(BaseModel):
    status: Literal["active", "past_due", "cancelled"]
    note: str = Field(min_length=3, max_length=300)


class SubscriptionOut(BaseModel):
    plan: PlanOut
    status: str
    effective_status: str
    pending_request: PlanRequestOut | None
    referrals: dict[str, int]
    period_end: datetime
    balance: int
    seats_used: int
    ledger: list[CreditOut]


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    actor_name: str
    action: str
    entity_type: str
    entity_id: uuid.UUID | None
    entity_label: str
    detail: str


class AdminOrgOut(BaseModel):
    id: uuid.UUID
    name: str
    city: str
    status: str
    plan_code: str
    balance: int
    active_users: int
    subscription_status: str
    effective_status: str
    period_end: datetime


class PlanChange(BaseModel):
    plan_code: str = Field(min_length=1, max_length=30)


class CreditAdjust(BaseModel):
    delta: int = Field(ge=-100_000, le=100_000)
    note: str = Field(min_length=3, max_length=300)

    @model_validator(mode="after")
    def nonzero(self) -> "CreditAdjust":
        if self.delta == 0:
            raise ValueError("delta must not be zero")
        return self


@router.get("/plans", response_model=list[PlanOut])
def list_plans(_: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
    return list(db.scalars(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.sort_order)))


@router.get("/subscription", response_model=SubscriptionOut)
def get_subscription(ctx: AuthContext = Depends(require("org:manage")), db: Session = Depends(get_db)):
    subscription, plan = service.current_plan(db, ctx.org_id)
    return SubscriptionOut(
        plan=PlanOut.model_validate(plan),
        status=subscription.status,
        effective_status=service.effective_status(subscription),
        pending_request=_request_out(db, pending) if (pending := service.pending_request(db, ctx.org_id)) else None,
        referrals=service.referral_summary(db, ctx.org_id),
        period_end=subscription.period_end,
        balance=service.credit_balance(db, ctx.org_id),
        seats_used=service.seats_in_use(db, ctx.org_id),
        ledger=[CreditOut.model_validate(c) for c in service.credit_ledger(db, ctx.org_id)],
    )


def _request_out(db: Session, r: PlanChangeRequest) -> PlanRequestOut:
    org = db.get(Organization, r.organization_id)
    old, new = db.get(Plan, r.from_plan_id), db.get(Plan, r.to_plan_id)
    assert org is not None and old is not None and new is not None
    return PlanRequestOut(
        id=r.id,
        organization_id=org.id,
        organization_name=org.name,
        from_plan=old.code,
        to_plan=new.code,
        status=r.status,
        note=r.note,
        decision_note=r.decision_note,
        created_at=r.created_at,
    )


@router.post("/subscription/change-requests", response_model=PlanRequestOut, status_code=201)
def request_plan_change(
    data: PlanRequestIn, ctx: AuthContext = Depends(require("billing:manage")), db: Session = Depends(get_db)
):
    request = service.request_change(db, ctx, data.plan_code, data.note)
    db.commit()
    return _request_out(db, request)


@router.delete("/subscription/change-requests/{request_id}", status_code=204)
def cancel_plan_change(
    request_id: uuid.UUID, ctx: AuthContext = Depends(require("billing:manage")), db: Session = Depends(get_db)
):
    service.cancel_request(db, ctx, request_id)
    db.commit()


@router.get("/audit", response_model=list[AuditOut])
def audit_log(
    ctx: AuthContext = Depends(require("audit:view")),
    db: Session = Depends(get_db),
    entity_type: str | None = Query(default=None, max_length=40),
    entity_id: uuid.UUID | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
):
    query = select(AuditLog).where(AuditLog.organization_id == ctx.org_id)
    if entity_type:
        query = query.where(AuditLog.entity_type == entity_type)
    if entity_id:
        query = query.where(AuditLog.entity_id == entity_id)
    return list(db.scalars(query.order_by(AuditLog.id.desc()).limit(limit)))


# ── Platform admin ──────────────────────────────────────────────────────────
@admin_router.get("/organizations", response_model=list[AdminOrgOut])
def admin_list_orgs(_: AuthContext = Depends(require_platform_admin), db: Session = Depends(get_db)):
    out = []
    for org in db.scalars(select(Organization).order_by(Organization.name)):
        subscription, plan = service.current_plan(db, org.id)
        users = db.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.organization_id == org.id, Membership.status == "active")
        )
        out.append(
            AdminOrgOut(
                id=org.id,
                name=org.name,
                city=org.city,
                status=org.status,
                plan_code=plan.code,
                balance=service.credit_balance(db, org.id),
                active_users=int(users or 0),
                subscription_status=subscription.status,
                effective_status=service.effective_status(subscription),
                period_end=subscription.period_end,
            )
        )
    return out


def _org(db: Session, org_id: uuid.UUID) -> Organization:
    org = db.get(Organization, org_id)
    if org is None:
        raise NotFoundError("Organisation not found")
    return org


@admin_router.post("/organizations/{org_id}/plan", response_model=PlanOut)
def admin_change_plan(
    org_id: uuid.UUID,
    data: PlanChange,
    ctx: AuthContext = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    _org(db, org_id)
    plan = service.change_plan(db, ctx, org_id, data.plan_code)
    db.commit()
    return plan


@admin_router.post("/organizations/{org_id}/credits", status_code=204)
def admin_adjust_credits(
    org_id: uuid.UUID,
    data: CreditAdjust,
    ctx: AuthContext = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    _org(db, org_id)
    service.admin_adjust_credits(db, ctx, org_id, data.delta, data.note)
    db.commit()


@admin_router.get("/plan-requests", response_model=list[PlanRequestOut])
def admin_plan_requests(_: AuthContext = Depends(require_platform_admin), db: Session = Depends(get_db)):
    pending = db.scalars(
        select(PlanChangeRequest).where(PlanChangeRequest.status == "pending").order_by(PlanChangeRequest.created_at)
    )
    return [_request_out(db, r) for r in pending]


@admin_router.post("/plan-requests/{request_id}/decide", response_model=PlanRequestOut)
def admin_decide_request(
    request_id: uuid.UUID,
    data: PlanDecision,
    ctx: AuthContext = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    request = service.decide_request(db, ctx, request_id, data.approve, data.note)
    db.commit()
    return _request_out(db, request)


@admin_router.post("/organizations/{org_id}/renew", status_code=204)
def admin_renew(
    org_id: uuid.UUID,
    data: Renewal,
    ctx: AuthContext = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    _org(db, org_id)
    service.renew(db, ctx, org_id, data.expected_period_end, data.payment_reference)
    db.commit()


@admin_router.post("/organizations/{org_id}/subscription-status", status_code=204)
def admin_subscription_status(
    org_id: uuid.UUID,
    data: StatusChange,
    ctx: AuthContext = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    _org(db, org_id)
    service.set_status(db, ctx, org_id, data.status, data.note)
    db.commit()
