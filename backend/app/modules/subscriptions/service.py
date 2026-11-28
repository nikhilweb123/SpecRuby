import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFoundError
from app.modules.audit.service import record
from app.modules.identity.models import Invitation, Membership
from app.modules.subscriptions.models import CreditEntry, Plan, Subscription


class PlanLimitError(AppError):
    status_code = 403
    code = "PLAN_LIMIT"


def plan_by_code(db: Session, code: str) -> Plan:
    plan = db.scalar(select(Plan).where(Plan.code == code, Plan.is_active.is_(True)))
    if plan is None:
        raise NotFoundError(f"Plan {code!r} not found")
    return plan


def current_plan(db: Session, org_id: uuid.UUID) -> tuple[Subscription, Plan]:
    row = db.execute(
        select(Subscription, Plan)
        .join(Plan, Plan.id == Subscription.plan_id)
        .where(Subscription.organization_id == org_id)
    ).first()
    if row is None:
        raise NotFoundError("No subscription for this organisation")
    return row[0], row[1]


def start_subscription(db: Session, org_id: uuid.UUID, plan: Plan, user_id: uuid.UUID | None) -> None:
    now = datetime.now(UTC)
    db.add(
        Subscription(
            organization_id=org_id,
            plan_id=plan.id,
            status="trial",
            period_start=now,
            period_end=now + timedelta(days=30),
        )
    )
    add_credits(db, org_id, plan.monthly_credits, "plan_grant", f"{plan.name} plan – monthly credits", user_id)


def add_credits(db: Session, org_id: uuid.UUID, delta: int, reason: str, note: str, user_id: uuid.UUID | None) -> None:
    db.add(CreditEntry(organization_id=org_id, delta=delta, reason=reason, note=note, created_by=user_id))


def credit_balance(db: Session, org_id: uuid.UUID) -> int:
    return int(
        db.scalar(select(func.coalesce(func.sum(CreditEntry.delta), 0)).where(CreditEntry.organization_id == org_id))
    )


def credit_ledger(db: Session, org_id: uuid.UUID) -> list[CreditEntry]:
    return list(
        db.scalars(
            select(CreditEntry)
            .where(CreditEntry.organization_id == org_id)
            .order_by(CreditEntry.created_at.desc(), CreditEntry.id)
        )
    )


def seats_in_use(db: Session, org_id: uuid.UUID) -> int:
    active = db.scalar(
        select(func.count())
        .select_from(Membership)
        .where(Membership.organization_id == org_id, Membership.status == "active")
    )
    pending = db.scalar(
        select(func.count())
        .select_from(Invitation)
        .where(
            Invitation.organization_id == org_id,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > datetime.now(UTC),
        )
    )
    return int(active or 0) + int(pending or 0)


def ensure_seat_available(db: Session, org_id: uuid.UUID) -> None:
    _, plan = current_plan(db, org_id)
    if seats_in_use(db, org_id) >= plan.max_users:
        raise PlanLimitError(f"Your {plan.name} plan allows {plan.max_users} users (including pending invitations)")


def change_plan(db: Session, ctx, org_id: uuid.UUID, plan_code: str) -> Plan:
    subscription, old = current_plan(db, org_id)
    plan = plan_by_code(db, plan_code)
    subscription.plan_id = plan.id
    subscription.status = "active"
    record(
        db,
        ctx,
        action="update",
        entity_type="subscription",
        entity_label=plan.name,
        organization_id=org_id,
        detail=f"Plan changed from {old.name} to {plan.name} by platform admin",
    )
    return plan


def admin_adjust_credits(db: Session, ctx, org_id: uuid.UUID, delta: int, note: str) -> None:
    add_credits(db, org_id, delta, "admin_adjust", note, ctx.user.id)
    record(
        db,
        ctx,
        action="adjust",
        entity_type="credits",
        entity_label=f"{delta:+d} credits",
        organization_id=org_id,
        detail=note,
    )
