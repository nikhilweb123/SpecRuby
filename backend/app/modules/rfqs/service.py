"""Customers and RFQs. Every query is filtered by ctx.org_id: other tenants' rows are simply 'not found'."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, NotFoundError
from app.modules.audit.service import record
from app.modules.identity.deps import AuthContext
from app.modules.identity.models import Membership, Organization, User
from app.modules.rfqs.models import STATUS_TRANSITIONS, Customer, Rfq, RfqStatusHistory
from app.modules.rfqs.schemas import CustomerIn, CustomerUpdate, RfqCreate, RfqUpdate, StatusHistoryOut
from app.modules.subscriptions.service import PlanLimitError, current_plan, ensure_active, lock_limits


class InvalidTransitionError(AppError):
    status_code = 409
    code = "INVALID_TRANSITION"


# ── Customers ───────────────────────────────────────────────────────────────
def list_customers(db: Session, ctx: AuthContext) -> list[Customer]:
    return list(db.scalars(select(Customer).where(Customer.organization_id == ctx.org_id).order_by(Customer.name)))


def get_customer(db: Session, ctx: AuthContext, customer_id: uuid.UUID) -> Customer:
    customer = db.scalar(select(Customer).where(Customer.id == customer_id, Customer.organization_id == ctx.org_id))
    if customer is None:
        raise NotFoundError("Customer not found", code="CUSTOMER_NOT_FOUND")
    return customer


def create_customer(db: Session, ctx: AuthContext, data: CustomerIn) -> Customer:
    if db.scalar(select(Customer.id).where(Customer.organization_id == ctx.org_id, Customer.code == data.code)):
        raise ConflictError("Customer code already in use", code="CODE_TAKEN")
    customer = Customer(organization_id=ctx.org_id, **data.model_dump())
    db.add(customer)
    db.flush()
    record(
        db,
        ctx,
        action="create",
        entity_type="customer",
        entity_id=customer.id,
        entity_label=customer.name,
        detail="Customer created",
    )
    return customer


def update_customer(db: Session, ctx: AuthContext, customer_id: uuid.UUID, data: CustomerUpdate) -> Customer:
    customer = get_customer(db, ctx, customer_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(customer, field, value)
    record(
        db,
        ctx,
        action="update",
        entity_type="customer",
        entity_id=customer.id,
        entity_label=customer.name,
        detail="Customer updated",
    )
    return customer


# ── RFQs ────────────────────────────────────────────────────────────────────
def _scoped(ctx: AuthContext):
    return select(Rfq).where(Rfq.organization_id == ctx.org_id)


def get_rfq(db: Session, ctx: AuthContext, rfq_id: uuid.UUID, lock: bool = False) -> Rfq:
    query = _scoped(ctx).where(Rfq.id == rfq_id)
    rfq = db.scalar(query.with_for_update() if lock else query)
    if rfq is None:
        raise NotFoundError("RFQ not found", code="RFQ_NOT_FOUND")
    return rfq


def list_rfqs(
    db: Session,
    ctx: AuthContext,
    *,
    status: str | None,
    customer_id: uuid.UUID | None,
    q: str | None,
    page: int,
    page_size: int,
) -> tuple[list[Rfq], int]:
    query = _scoped(ctx)
    if status:
        query = query.where(Rfq.status == status)
    if customer_id:
        query = query.where(Rfq.customer_id == customer_id)
    if q and q.strip():
        like = f"%{q.strip().replace('%', r'\%').replace('_', r'\_')}%"
        query = query.join(Customer, Customer.id == Rfq.customer_id).where(
            or_(
                Rfq.rfq_number.ilike(like),
                Rfq.part_name.ilike(like),
                Rfq.part_number.ilike(like),
                Customer.name.ilike(like),
            )
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(
        query.order_by(Rfq.created_at.desc(), Rfq.rfq_number.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return list(items), int(total)


def _check_assignee(db: Session, ctx: AuthContext, user_id: uuid.UUID | None) -> None:
    if user_id is None:
        return
    if not db.scalar(
        select(Membership.id).where(
            Membership.organization_id == ctx.org_id, Membership.user_id == user_id, Membership.status == "active"
        )
    ):
        raise AppError(
            "Assignee is not an active member of this organisation", code="INVALID_ASSIGNEE", status_code=422
        )


def _enforce_monthly_limit(db: Session, ctx: AuthContext) -> None:
    lock_limits(db, ctx.org_id)
    ensure_active(db, ctx.org_id)
    _, plan = current_plan(db, ctx.org_id)
    month_start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    created = (
        db.scalar(
            select(func.count())
            .select_from(Rfq)
            .where(Rfq.organization_id == ctx.org_id, Rfq.created_at >= month_start)
        )
        or 0
    )
    if created >= plan.max_rfqs_per_month:
        raise PlanLimitError(f"Your {plan.name} plan allows {plan.max_rfqs_per_month} RFQs per month")


def create_rfq(db: Session, ctx: AuthContext, data: RfqCreate) -> Rfq:
    get_customer(db, ctx, data.customer_id)  # another tenant's customer id → 404, never linked
    _check_assignee(db, ctx, data.assigned_to)
    _enforce_monthly_limit(db, ctx)
    org = db.scalar(select(Organization).where(Organization.id == ctx.org_id).with_for_update())
    assert org is not None
    org.rfq_sequence += 1  # row lock above makes numbering gap-free and race-free per organisation
    rfq = Rfq(
        organization_id=ctx.org_id,
        rfq_number=f"RFQ-{org.rfq_sequence}",
        created_by=ctx.user.id,
        status="draft",
        **data.model_dump(),
    )
    db.add(rfq)
    db.flush()
    db.add(
        RfqStatusHistory(
            organization_id=ctx.org_id,
            rfq_id=rfq.id,
            from_status=None,
            to_status="draft",
            changed_by=ctx.user.id,
            comment="Created",
        )
    )
    record(
        db,
        ctx,
        action="create",
        entity_type="rfq",
        entity_id=rfq.id,
        entity_label=rfq.rfq_number,
        detail=f"Created RFQ for {rfq.part_name} {rfq.part_number}",
    )
    return rfq


def update_rfq(db: Session, ctx: AuthContext, rfq_id: uuid.UUID, data: RfqUpdate) -> Rfq:
    rfq = get_rfq(db, ctx, rfq_id, lock=True)
    if rfq.status in ("won", "lost", "cancelled"):
        raise ConflictError(f"A {rfq.status} RFQ can't be edited", code="RFQ_CLOSED")
    changes = data.model_dump(exclude_unset=True)
    if "assigned_to" in changes:
        _check_assignee(db, ctx, changes["assigned_to"])
    before = {k: _jsonable(getattr(rfq, k)) for k in changes}
    for field, value in changes.items():
        if value is None and field != "assigned_to":
            continue
        setattr(rfq, field, value)
    rfq.updated_at = datetime.now(UTC)
    record(
        db,
        ctx,
        action="update",
        entity_type="rfq",
        entity_id=rfq.id,
        entity_label=rfq.rfq_number,
        detail="RFQ details updated",
        before=before,
        after={k: _jsonable(getattr(rfq, k)) for k in changes},
    )
    return rfq


def _jsonable(value):
    return str(value) if isinstance(value, uuid.UUID) or hasattr(value, "isoformat") else value


def change_status(db: Session, ctx: AuthContext, rfq_id: uuid.UUID, to_status: str, comment: str) -> Rfq:
    rfq = get_rfq(db, ctx, rfq_id, lock=True)
    if to_status not in STATUS_TRANSITIONS[rfq.status]:
        allowed = ", ".join(STATUS_TRANSITIONS[rfq.status]) or "none"
        raise InvalidTransitionError(f"Cannot move from {rfq.status} to {to_status} (allowed: {allowed})")
    _check_status_preconditions(db, ctx, rfq, to_status)
    apply_status(db, ctx, rfq, to_status, comment)
    return rfq


def apply_status(db: Session, ctx: AuthContext, rfq: Rfq, to_status: str, comment: str) -> None:
    """Move an already-locked RFQ and record history + audit. Callers have checked their own preconditions."""
    if to_status not in STATUS_TRANSITIONS[rfq.status]:
        raise InvalidTransitionError(f"Cannot move from {rfq.status} to {to_status}")
    from_status = rfq.status
    sequence = (
        db.scalar(select(func.count()).select_from(RfqStatusHistory).where(RfqStatusHistory.rfq_id == rfq.id)) or 0
    )
    rfq.status = to_status
    rfq.updated_at = datetime.now(UTC)
    db.add(
        RfqStatusHistory(
            organization_id=ctx.org_id,
            rfq_id=rfq.id,
            from_status=from_status,
            to_status=to_status,
            changed_by=ctx.user.id,
            comment=comment,
            sequence=sequence,
        )
    )
    record(
        db,
        ctx,
        action="status",
        entity_type="rfq",
        entity_id=rfq.id,
        entity_label=rfq.rfq_number,
        detail=f"Status {from_status} → {to_status}" + (f": {comment}" if comment else ""),
    )
    db.flush()


def _check_status_preconditions(db: Session, ctx: AuthContext, rfq: Rfq, to_status: str) -> None:
    """Server-side workflow rules that depend on other modules' data."""
    from app.modules.costing.models import CostEstimate  # local import: avoid a module cycle
    from app.modules.quotations.models import Quotation

    if to_status in ("quoted", "won"):
        needed = ("sent", "accepted") if to_status == "quoted" else ("accepted",)
        found = db.scalar(
            select(Quotation.id)
            .where(Quotation.rfq_id == rfq.id, Quotation.organization_id == ctx.org_id, Quotation.status.in_(needed))
            .limit(1)
        )
        if found is None:
            message = "Send a quotation first" if to_status == "quoted" else "Record the accepted quotation first"
            raise InvalidTransitionError(message, code="PRECONDITION")

    estimates = select(CostEstimate.id).where(CostEstimate.rfq_id == rfq.id, CostEstimate.organization_id == ctx.org_id)
    if to_status == "costed" and db.scalar(estimates.limit(1)) is None:
        raise InvalidTransitionError("Save a cost estimate before marking the RFQ as costed", code="PRECONDITION")
    if to_status == "approved":
        from app.modules.engineering.models import FeasibilityReport, ProcessPlan

        if db.scalar(estimates.where(CostEstimate.status == "approved").limit(1)) is None:
            raise InvalidTransitionError("An engineer must approve an estimate first", code="PRECONDITION")
        approved_plan = db.scalar(
            select(ProcessPlan.id).where(
                ProcessPlan.rfq_id == rfq.id,
                ProcessPlan.organization_id == ctx.org_id,
                ProcessPlan.status == "approved",
            )
        )
        if approved_plan is None:
            raise InvalidTransitionError("An engineer must approve the process plan first", code="PRECONDITION")
        report = db.scalar(
            select(FeasibilityReport).where(
                FeasibilityReport.rfq_id == rfq.id,
                FeasibilityReport.organization_id == ctx.org_id,
                FeasibilityReport.status == "approved",
            )
        )
        if report is None or report.plan_id != approved_plan:
            raise InvalidTransitionError(
                "An engineer must approve a feasibility report for the approved plan first", code="PRECONDITION"
            )
        if report.verdict == "not_feasible":
            raise InvalidTransitionError("The approved feasibility report says not feasible", code="PRECONDITION")


def status_history(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> list[StatusHistoryOut]:
    get_rfq(db, ctx, rfq_id)
    rows = db.execute(
        select(RfqStatusHistory, User.full_name)
        .outerjoin(User, User.id == RfqStatusHistory.changed_by)
        .where(RfqStatusHistory.rfq_id == rfq_id, RfqStatusHistory.organization_id == ctx.org_id)
        .order_by(RfqStatusHistory.created_at, RfqStatusHistory.sequence)
    ).all()
    return [
        StatusHistoryOut(
            from_status=h.from_status,
            to_status=h.to_status,
            changed_by_name=name or "System",
            comment=h.comment,
            created_at=h.created_at,
        )
        for h, name in rows
    ]


def dashboard(db: Session, ctx: AuthContext) -> dict:
    by_status = dict(
        db.execute(select(Rfq.status, func.count()).where(Rfq.organization_id == ctx.org_id).group_by(Rfq.status)).all()
    )
    open_q = _scoped(ctx).where(Rfq.status.not_in(("won", "lost", "cancelled")))
    open_count = db.scalar(select(func.count()).select_from(open_q.subquery())) or 0
    due_soon = list(db.scalars(open_q.order_by(Rfq.due_date).limit(5)))
    from app.modules.analysis.models import AnalysisFinding, PartCharacteristic  # local: avoid import cycle

    pending_review = (
        db.scalar(
            select(func.count())
            .select_from(PartCharacteristic)
            .where(PartCharacteristic.organization_id == ctx.org_id, PartCharacteristic.review_status == "pending")
        )
        or 0
    )
    open_findings = (
        db.scalar(
            select(func.count())
            .select_from(AnalysisFinding)
            .where(
                AnalysisFinding.organization_id == ctx.org_id,
                AnalysisFinding.status == "open",
                AnalysisFinding.finding_type != "info",
            )
        )
        or 0
    )
    from app.modules.costing.models import CostEstimate
    from app.modules.engineering.models import FeasibilityReport, ProcessPlan, QualityPlan, VaveProposal

    pending_approvals = sum(
        db.scalar(
            select(func.count()).select_from(model).where(model.organization_id == ctx.org_id, model.status == status)
        )
        or 0
        for model, status in (
            (ProcessPlan, "draft"),
            (FeasibilityReport, "draft"),
            (QualityPlan, "draft"),
            (CostEstimate, "draft"),
            (VaveProposal, "proposed"),
        )
    )
    return {
        "pending_approvals": int(pending_approvals),
        "open_rfqs": int(open_count),
        "by_status": by_status,
        "due_soon": due_soon,
        "pending_review": int(pending_review),
        "open_findings": int(open_findings),
    }
