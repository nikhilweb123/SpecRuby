import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.modules.audit.service import record
from app.modules.identity.models import Invitation, Membership, Organization
from app.modules.subscriptions.models import CreditEntry, Plan, PlanChangeRequest, Subscription


class PlanLimitError(AppError):
    status_code = 403
    code = "PLAN_LIMIT"


class SubscriptionInactiveError(AppError):
    status_code = 403
    code = "SUBSCRIPTION_INACTIVE"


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


def lock_limits(db: Session, org_id: uuid.UUID) -> None:
    """Serialise everything that reads an organisation's usage and then adds to it (credits, seats, monthly
    RFQs). Held until the transaction ends. Take it *before* reading the total, and before other row locks."""
    db.execute(select(Subscription.id).where(Subscription.organization_id == org_id).with_for_update())


def effective_status(subscription: Subscription, now: datetime | None = None) -> str:
    """The stored status, or `expired` once the period and the grace days are over."""
    if subscription.status == "cancelled":
        return "cancelled"
    grace = timedelta(days=get_settings().subscription_grace_days)
    return "expired" if subscription.period_end + grace < (now or datetime.now(UTC)) else subscription.status


def ensure_active(db: Session, org_id: uuid.UUID) -> None:
    """Blocks *new* work (RFQs, analyses, invitations). Reading and finishing existing work stays possible."""
    subscription, _ = current_plan(db, org_id)
    state = effective_status(subscription)
    if state in ("cancelled", "expired"):
        raise SubscriptionInactiveError(
            f"Your subscription is {state}. Existing work stays available; renew to start new work."
        )


def ensure_seat_available(db: Session, org_id: uuid.UUID) -> None:
    lock_limits(db, org_id)
    ensure_active(db, org_id)
    _, plan = current_plan(db, org_id)
    if seats_in_use(db, org_id) >= plan.max_users:
        raise PlanLimitError(f"Your {plan.name} plan allows {plan.max_users} users (including pending invitations)")


def change_plan(db: Session, ctx, org_id: uuid.UUID, plan_code: str) -> Plan:
    lock_limits(db, org_id)
    subscription, old = current_plan(db, org_id)
    plan = plan_by_code(db, plan_code)
    used = seats_in_use(db, org_id)
    if used > plan.max_users:
        raise ConflictError(
            f"{plan.name} allows {plan.max_users} users, but {used} are in use (including invitations). "
            "Disable users or revoke invitations first.",
            code="TOO_MANY_USERS",
        )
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
        before={"plan": old.code},
        after={"plan": plan.code},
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


# ── Renewal and status (platform admin) ─────────────────────────────────────
def _locked_subscription(db: Session, org_id: uuid.UUID) -> Subscription:
    subscription = db.scalar(select(Subscription).where(Subscription.organization_id == org_id).with_for_update())
    if subscription is None:
        raise NotFoundError("No subscription for this organisation")
    return subscription


def renew(db: Session, ctx, org_id: uuid.UUID, expected_period_end: datetime, payment_reference: str) -> None:
    """Start the next period and grant its credits. `expected_period_end` is the period the operator is looking
    at, so a double click or two operators can't renew (and grant credits) twice."""
    subscription = _locked_subscription(db, org_id)
    if subscription.period_end != expected_period_end:
        raise ConflictError("This subscription was already renewed or changed. Reload.", code="ALREADY_RENEWED")
    _, plan = current_plan(db, org_id)
    start = max(subscription.period_end, datetime.now(UTC))
    before = {"status": subscription.status, "period_end": subscription.period_end.isoformat()}
    subscription.period_start = start
    subscription.period_end = start + timedelta(days=get_settings().subscription_period_days)
    subscription.status = "active"
    if plan.monthly_credits:
        add_credits(db, org_id, plan.monthly_credits, "plan_grant", f"{plan.name} plan – renewal", ctx.user.id)
    record(
        db,
        ctx,
        action="renew",
        entity_type="subscription",
        entity_label=plan.name,
        organization_id=org_id,
        detail=f"Renewed (+{plan.monthly_credits} credits). Payment reference: {payment_reference}",
        before=before,
        after={"status": "active", "period_end": subscription.period_end.isoformat()},
    )


def set_status(db: Session, ctx, org_id: uuid.UUID, status: str, note: str) -> None:
    subscription = _locked_subscription(db, org_id)
    old = subscription.status
    subscription.status = status
    record(
        db,
        ctx,
        action="status",
        entity_type="subscription",
        entity_label=status,
        organization_id=org_id,
        detail=f"Subscription {old} → {status}: {note}",
        before={"status": old},
        after={"status": status},
    )


# ── Upgrade / downgrade requests ────────────────────────────────────────────
def pending_request(db: Session, org_id: uuid.UUID) -> PlanChangeRequest | None:
    return db.scalar(
        select(PlanChangeRequest).where(
            PlanChangeRequest.organization_id == org_id, PlanChangeRequest.status == "pending"
        )
    )


def request_change(db: Session, ctx, plan_code: str, note: str) -> PlanChangeRequest:
    _locked_subscription(db, ctx.org_id)  # serialises concurrent requests
    _, current = current_plan(db, ctx.org_id)
    target = plan_by_code(db, plan_code)
    if target.id == current.id:
        raise ConflictError(f"You are already on the {current.name} plan", code="SAME_PLAN")
    if pending_request(db, ctx.org_id):
        raise ConflictError("A plan change request is already waiting", code="REQUEST_PENDING")
    request = PlanChangeRequest(
        organization_id=ctx.org_id,
        from_plan_id=current.id,
        to_plan_id=target.id,
        status="pending",
        note=note,
        requested_by=ctx.user.id,
    )
    db.add(request)
    db.flush()
    record(
        db,
        ctx,
        action="request",
        entity_type="subscription",
        entity_id=request.id,
        entity_label=target.name,
        detail=f"Requested plan change {current.name} → {target.name}",
    )
    return request


def get_request(db: Session, request_id: uuid.UUID, org_id: uuid.UUID | None = None) -> PlanChangeRequest:
    query = select(PlanChangeRequest).where(PlanChangeRequest.id == request_id)
    if org_id is not None:
        query = query.where(PlanChangeRequest.organization_id == org_id)
    request = db.scalar(query.with_for_update())
    if request is None:
        raise NotFoundError("Plan change request not found", code="REQUEST_NOT_FOUND")
    if request.status != "pending":
        raise ConflictError(f"This request is already {request.status}", code="NOT_PENDING")
    return request


def cancel_request(db: Session, ctx, request_id: uuid.UUID) -> None:
    request = get_request(db, request_id, ctx.org_id)
    request.status, request.decided_by, request.decided_at = "cancelled", ctx.user.id, datetime.now(UTC)
    record(
        db,
        ctx,
        action="cancel",
        entity_type="subscription",
        entity_id=request.id,
        entity_label="Plan change request",
        detail="Plan change request withdrawn",
    )


def decide_request(db: Session, ctx, request_id: uuid.UUID, approve: bool, note: str) -> PlanChangeRequest:
    request = get_request(db, request_id)
    if approve:
        target = db.get(Plan, request.to_plan_id)
        assert target is not None
        change_plan(db, ctx, request.organization_id, target.code)
    request.status = "approved" if approve else "declined"
    request.decision_note, request.decided_by, request.decided_at = note, ctx.user.id, datetime.now(UTC)
    record(
        db,
        ctx,
        action="approve" if approve else "decline",
        entity_type="subscription",
        entity_id=request.id,
        entity_label="Plan change request",
        organization_id=request.organization_id,
        detail=f"Plan change request {request.status}" + (f": {note}" if note else ""),
    )
    return request


def referral_summary(db: Session, org_id: uuid.UUID) -> dict:
    referred = db.scalar(
        select(func.count()).select_from(Organization).where(Organization.referred_by_org_id == org_id)
    )
    earned = db.scalar(
        select(func.coalesce(func.sum(CreditEntry.delta), 0)).where(
            CreditEntry.organization_id == org_id, CreditEntry.reason == "referral"
        )
    )
    return {"referred_organizations": int(referred or 0), "credits_earned": int(earned or 0)}
