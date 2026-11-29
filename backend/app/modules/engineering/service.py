"""Process plans, feasibility, tool/gauge requirements, quality plans and VA/VE. All org-scoped.

Engines read only engineer-confirmed drawing values. Every document is versioned: drafts are edited, approval
(`engineering:approve`) locks a version and supersedes the previously approved one, and editing an approved
version starts a new draft.
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, NotFoundError
from app.modules.analysis.models import PartCharacteristic
from app.modules.audit.service import record
from app.modules.costing import service as costing
from app.modules.costing.models import CostEstimate, CuttingTool, Machine, SecondaryProcess
from app.modules.engineering.models import FeasibilityReport, ProcessPlan, QualityPlan, VaveProposal
from app.modules.engineering.schemas import PlanUpdate, QualityUpdate
from app.modules.identity.deps import AuthContext
from app.modules.rfqs.models import Rfq
from app.modules.rfqs.service import get_rfq
from engines.engineering import feasibility, planning, quality, resources, vave
from engines.engineering.common import Char, MachineCap, PlanOp

CLOSED = ("won", "lost", "cancelled")


def _now() -> datetime:
    return datetime.now(UTC)


def _s(d: Decimal | None) -> str | None:
    return None if d is None else str(d)


def _open_rfq(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> Rfq:
    rfq = get_rfq(db, ctx, rfq_id, lock=True)  # serialises version numbering per RFQ
    if rfq.status in CLOSED:
        raise ConflictError(f"A {rfq.status} RFQ can't be changed", code="RFQ_CLOSED")
    return rfq


# ── Inputs for the engines ──────────────────────────────────────────────────
def confirmed_chars(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> list[Char]:
    rows = db.scalars(
        select(PartCharacteristic)
        .where(
            PartCharacteristic.organization_id == ctx.org_id,
            PartCharacteristic.rfq_id == rfq_id,
            PartCharacteristic.review_status == "confirmed",
        )
        .order_by(PartCharacteristic.created_at, PartCharacteristic.id)
    )
    return [
        Char(
            str(c.id),
            c.characteristic_type,
            c.label,
            c.nominal_value,
            c.unit,
            c.upper_tol,
            c.lower_tol,
            c.fit_code,
            c.text_value,
            c.is_critical,
            c.provenance,
        )
        for c in rows
    ]


def _pending(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> int:
    return db.scalar(
        select(func.count())
        .select_from(PartCharacteristic)
        .where(
            PartCharacteristic.organization_id == ctx.org_id,
            PartCharacteristic.rfq_id == rfq_id,
            PartCharacteristic.review_status == "pending",
        )
    )


def _machines(db: Session, ctx: AuthContext) -> list[Machine]:
    return costing.list_masters(db, ctx, "machine")


def _cap(m: Machine) -> MachineCap:
    return MachineCap(
        str(m.id),
        m.name,
        tuple(m.operations),
        m.is_available,
        m.achievable_tolerance_mm,
        m.achievable_ra_um,
        m.max_diameter_mm,
        m.max_length_mm,
        m.travel_x_mm,
        m.travel_y_mm,
        m.travel_z_mm,
    )


def _cap_dict(m: Machine) -> dict:
    return {
        "id": str(m.id),
        "name": m.name,
        "operations": list(m.operations),
        "is_available": m.is_available,
        "achievable_tolerance_mm": _s(m.achievable_tolerance_mm),
        "achievable_ra_um": _s(m.achievable_ra_um),
        "max_diameter_mm": _s(m.max_diameter_mm),
        "max_length_mm": _s(m.max_length_mm),
        "travel_mm": [_s(m.travel_x_mm), _s(m.travel_y_mm), _s(m.travel_z_mm)],
    }


def _plan_ops(plan: ProcessPlan | None) -> list[PlanOp]:
    if plan is None:
        return []
    return [
        PlanOp(o["sequence"], o["operation_type"], o["description"], o.get("machine_id"), o.get("is_outsourced", False))
        for o in plan.operations
    ]


# ── Versioned documents ─────────────────────────────────────────────────────
def _get(db: Session, ctx: AuthContext, model, doc_id: uuid.UUID, what: str, lock: bool = False):
    query = select(model).where(model.id == doc_id, model.organization_id == ctx.org_id)
    obj = db.scalar(query.with_for_update() if lock else query)
    if obj is None:
        raise NotFoundError(f"{what} not found", code=f"{model.__tablename__.upper()}_NOT_FOUND")
    return obj


def _list(db: Session, ctx: AuthContext, model, rfq_id: uuid.UUID) -> list:
    get_rfq(db, ctx, rfq_id)
    return list(
        db.scalars(
            select(model)
            .where(model.organization_id == ctx.org_id, model.rfq_id == rfq_id)
            .order_by(model.version.desc())
        )
    )


def _next_version(db: Session, model, rfq_id: uuid.UUID) -> int:
    return (db.scalar(select(func.max(model.version)).where(model.rfq_id == rfq_id)) or 0) + 1


def _draft(db: Session, ctx: AuthContext, model, rfq_id: uuid.UUID):
    return db.scalar(
        select(model).where(model.organization_id == ctx.org_id, model.rfq_id == rfq_id, model.status == "draft")
    )


def current(db: Session, ctx: AuthContext, model, rfq_id: uuid.UUID):
    """The version being worked on: the newest that isn't superseded (a draft, else the approved one)."""
    return db.scalar(
        select(model)
        .where(model.organization_id == ctx.org_id, model.rfq_id == rfq_id, model.status != "superseded")
        .order_by(model.version.desc())
        .limit(1)
    )


def _approve(db: Session, ctx: AuthContext, doc, note: str) -> None:
    if doc.status != "draft":
        raise ConflictError(f"Only a draft can be approved; this version is {doc.status}", code="NOT_DRAFT")
    model = type(doc)
    for old in db.scalars(
        select(model).where(
            model.organization_id == ctx.org_id,
            model.rfq_id == doc.rfq_id,
            model.status == "approved",
            model.id != doc.id,
        )
    ):
        old.status = "superseded"
    doc.status = "approved"
    doc.approved_by = ctx.user.id
    doc.approved_at = _now()
    doc.approval_note = note


def _locked(doc) -> None:
    if doc.status != "draft":
        raise ConflictError(
            f"Version {doc.version} is {doc.status} and can't be edited; start a revision", code="NOT_DRAFT"
        )


def _audit(db, ctx, action: str, entity: str, rfq: Rfq, doc, detail: str) -> None:
    record(
        db,
        ctx,
        action=action,
        entity_type=entity,
        entity_id=doc.id,
        entity_label=f"{rfq.rfq_number} v{doc.version}" if hasattr(doc, "version") else rfq.rfq_number,
        detail=detail,
    )


# ── Process plans ───────────────────────────────────────────────────────────
def list_plans(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> list[ProcessPlan]:
    return _list(db, ctx, ProcessPlan, rfq_id)


def get_plan(db: Session, ctx: AuthContext, plan_id: uuid.UUID, lock: bool = False) -> ProcessPlan:
    return _get(db, ctx, ProcessPlan, plan_id, "Process plan", lock)


def generate_plan(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> ProcessPlan:
    rfq = _open_rfq(db, ctx, rfq_id)
    if _draft(db, ctx, ProcessPlan, rfq.id):
        raise ConflictError("A draft plan already exists; edit it or approve it first", code="DRAFT_EXISTS")
    generated = planning.generate(
        rfq.part_family, [_cap(m) for m in _machines(db, ctx)], confirmed_chars(db, ctx, rfq.id)
    )
    plan = ProcessPlan(
        organization_id=ctx.org_id,
        rfq_id=rfq.id,
        version=_next_version(db, ProcessPlan, rfq.id),
        status="draft",
        operations=[
            {
                "id": str(uuid.uuid4()),
                "sequence": o.sequence,
                "operation_type": o.operation_type,
                "description": o.description,
                "machine_id": o.machine_id,
                "process_id": None,
                "setup_minutes": None,
                "cycle_minutes": None,
                "is_outsourced": o.is_outsourced,
                "tools": [],
                "reason": o.reason,
            }
            for o in generated.operations
        ],
        assumptions=generated.assumptions,
        risks=[{"severity": "medium", "message": r} for r in generated.risks],
        created_by=ctx.user.id,
    )
    db.add(plan)
    db.flush()
    _audit(db, ctx, "create", "process_plan", rfq, plan, f"Generated {rfq.part_family} plan (times to be entered)")
    return plan


def _check_refs(db: Session, ctx: AuthContext, model, ids: set, what: str) -> None:
    if not ids:
        return
    found = set(
        db.scalars(
            select(model.id).where(model.id.in_(ids), model.organization_id == ctx.org_id, model.deleted_at.is_(None))
        )
    )
    if missing := ids - found:
        raise AppError(
            f"Unknown {what}", code="UNKNOWN_REFERENCE", status_code=422, details={what: [str(i) for i in missing]}
        )


def update_plan(db: Session, ctx: AuthContext, plan_id: uuid.UUID, data: PlanUpdate) -> ProcessPlan:
    plan = get_plan(db, ctx, plan_id, lock=True)
    rfq = _open_rfq(db, ctx, plan.rfq_id)
    _locked(plan)
    sequences = [o.sequence for o in data.operations]
    if len(set(sequences)) != len(sequences):
        raise AppError("Each operation needs its own sequence number", code="DUPLICATE_SEQUENCE", status_code=422)
    _check_refs(db, ctx, Machine, {o.machine_id for o in data.operations if o.machine_id}, "machines")
    _check_refs(db, ctx, SecondaryProcess, {o.process_id for o in data.operations if o.process_id}, "processes")
    _check_refs(db, ctx, CuttingTool, {t.tool_id for o in data.operations for t in o.tools if t.tool_id}, "tools")
    plan.operations = [
        {
            "id": str(o.id or uuid.uuid4()),
            "sequence": o.sequence,
            "operation_type": o.operation_type,
            "description": o.description,
            "machine_id": None if o.is_outsourced or not o.machine_id else str(o.machine_id),
            "process_id": str(o.process_id) if o.process_id else None,
            "setup_minutes": _s(o.setup_minutes),
            "cycle_minutes": _s(o.cycle_minutes),
            "is_outsourced": o.is_outsourced,
            "tools": [{"tool_id": str(t.tool_id) if t.tool_id else None, "name": t.name} for t in o.tools],
            "reason": o.reason or "Entered by engineer",
        }
        for o in sorted(data.operations, key=lambda o: o.sequence)
    ]
    plan.notes = data.notes
    # A feasibility check (even an approved one) never carries over to operations it didn't see
    for report in db.scalars(
        select(FeasibilityReport).where(
            FeasibilityReport.organization_id == ctx.org_id,
            FeasibilityReport.plan_id == plan.id,
            FeasibilityReport.status != "superseded",
        )
    ):
        report.status = "superseded"
    _audit(db, ctx, "update", "process_plan", rfq, plan, f"Plan v{plan.version} edited")
    return plan


def revise(db: Session, ctx: AuthContext, model, doc_id: uuid.UUID, entity: str):
    source = _get(db, ctx, model, doc_id, entity.replace("_", " ").capitalize())
    rfq = _open_rfq(db, ctx, source.rfq_id)
    if source.status == "draft":
        raise ConflictError("This version is already a draft", code="ALREADY_DRAFT")
    if _draft(db, ctx, model, rfq.id):
        raise ConflictError("A draft already exists; edit that one", code="DRAFT_EXISTS")
    copy = model(
        organization_id=ctx.org_id,
        rfq_id=rfq.id,
        version=_next_version(db, model, rfq.id),
        status="draft",
        assumptions=list(source.assumptions),
        risks=list(source.risks),
        created_by=ctx.user.id,
    )
    if model is ProcessPlan:
        copy.operations, copy.notes = [dict(o) for o in source.operations], source.notes
    else:
        copy.items = [dict(i) for i in source.items]
    db.add(copy)
    db.flush()
    _audit(db, ctx, "create", entity, rfq, copy, f"Revision v{copy.version} started from v{source.version}")
    return copy


def approve_plan(db: Session, ctx: AuthContext, plan_id: uuid.UUID, note: str) -> ProcessPlan:
    plan = get_plan(db, ctx, plan_id, lock=True)
    rfq = _open_rfq(db, ctx, plan.rfq_id)
    ops = [
        planning.OpForApproval(
            o["sequence"],
            o["operation_type"],
            o.get("machine_id"),
            o.get("is_outsourced", False),
            Decimal(o["setup_minutes"]) if o.get("setup_minutes") is not None else None,
            Decimal(o["cycle_minutes"]) if o.get("cycle_minutes") is not None else None,
        )
        for o in plan.operations
    ]
    problems = planning.approval_problems(ops, {str(m.id) for m in _machines(db, ctx)})
    if problems:
        raise AppError(
            "The plan isn't ready for approval", code="PRECONDITION", status_code=409, details={"problems": problems}
        )
    _approve(db, ctx, plan, note)
    _audit(db, ctx, "approve", "process_plan", rfq, plan, f"Approved process plan v{plan.version}")
    return plan


def plan_resources(db: Session, ctx: AuthContext, plan_id: uuid.UUID) -> dict:
    plan = get_plan(db, ctx, plan_id)
    rfq = get_rfq(db, ctx, plan.rfq_id)
    chars = confirmed_chars(db, ctx, rfq.id)
    tools = [resources.ToolItem(str(t.id), t.name, t.in_stock) for t in costing.list_masters(db, ctx, "tool")]
    gauges = [
        resources.GaugeItem(str(g.id), g.name, g.gauge_type, g.size, g.in_stock)
        for g in costing.list_masters(db, ctx, "gauge")
    ]
    op_tools = [
        resources.OpTools(
            o["sequence"],
            o["operation_type"],
            o.get("is_outsourced", False),
            tuple((t.get("tool_id"), t["name"]) for t in o.get("tools", [])),
        )
        for o in plan.operations
    ]
    needs = resources.gauge_requirements(chars, rfq.part_family)
    tool_lines = resources.check_tools(op_tools, tools, chars)
    gauge_lines = resources.check_gauges(needs, gauges)
    lines = tool_lines + gauge_lines
    return {
        "plan_id": plan.id,
        "tools": [ln.__dict__ for ln in tool_lines],
        "gauges": [ln.__dict__ for ln in gauge_lines],
        "to_procure": resources.summary(lines)["to_procure"],
        "assumptions": [
            "Gauges follow from engineer-confirmed drawing values; tools from what the plan lists per operation",
            "Instruments follow the 10:1 rule (resolution at most a tenth of the tolerance band)",
            *[n.assumption for n in needs if n.assumption],
        ],
    }


# ── Feasibility ─────────────────────────────────────────────────────────────
def list_feasibility(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> list[FeasibilityReport]:
    return _list(db, ctx, FeasibilityReport, rfq_id)


def run_feasibility(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> FeasibilityReport:
    rfq = _open_rfq(db, ctx, rfq_id)
    plan = current(db, ctx, ProcessPlan, rfq.id)
    if plan is None:
        raise AppError(
            "Create a process plan first: feasibility checks each planned operation",
            code="PRECONDITION",
            status_code=409,
        )
    machines = _machines(db, ctx)
    chars = confirmed_chars(db, ctx, rfq.id)
    result = feasibility.evaluate(_plan_ops(plan), [_cap(m) for m in machines], chars)
    risks = [{"severity": r.severity, "message": r.message} for r in result.risks]
    if pending := _pending(db, ctx, rfq.id):
        risks.insert(
            0, {"severity": "high", "message": f"{pending} drawing value(s) still await review and weren't used"}
        )
    if plan.status == "draft":
        risks.append({"severity": "low", "message": f"Checked against draft plan v{plan.version}"})
    for old in db.scalars(
        select(FeasibilityReport).where(
            FeasibilityReport.organization_id == ctx.org_id,
            FeasibilityReport.rfq_id == rfq.id,
            FeasibilityReport.status == "draft",
        )
    ):
        old.status = "superseded"
    report = FeasibilityReport(
        organization_id=ctx.org_id,
        rfq_id=rfq.id,
        version=_next_version(db, FeasibilityReport, rfq.id),
        status="draft",
        plan_id=plan.id,
        plan_version=plan.version,
        verdict=result.verdict,
        items=[i.__dict__ for i in result.items],
        requirements=result.requirements,
        machines=[_cap_dict(m) for m in machines],
        characteristic_ids=[c.id for c in chars],
        assumptions=result.assumptions,
        risks=risks,
        engine_version=result.engine_version,
        created_by=ctx.user.id,
    )
    db.add(report)
    db.flush()
    _audit(db, ctx, "run", "feasibility", rfq, report, f"Feasibility v{report.version}: {result.verdict}")
    return report


def approve_feasibility(db: Session, ctx: AuthContext, report_id: uuid.UUID, note: str) -> FeasibilityReport:
    report = _get(db, ctx, FeasibilityReport, report_id, "Feasibility report", lock=True)
    rfq = _open_rfq(db, ctx, report.rfq_id)
    if report.status == "draft" and not is_current_report(db, ctx, report):
        raise ConflictError(
            "The process plan, drawing values or machines changed after this check; run it again", code="STALE"
        )
    if report.verdict == "not_feasible" and not note.strip():
        raise AppError(
            "Approving a not-feasible report needs a note (e.g. the agreed action)",
            code="NOTE_REQUIRED",
            status_code=422,
        )
    _approve(db, ctx, report, note.strip())
    _audit(db, ctx, "approve", "feasibility", rfq, report, f"Approved feasibility v{report.version}: {report.verdict}")
    return report


def is_current_report(db: Session, ctx: AuthContext, report: FeasibilityReport) -> bool:
    """False once the plan, the confirmed drawing values or the machine capabilities differ from those checked."""
    plan = current(db, ctx, ProcessPlan, report.rfq_id)
    if plan is None or plan.id != report.plan_id:
        return False
    if {c.id for c in confirmed_chars(db, ctx, report.rfq_id)} != set(report.characteristic_ids):
        return False
    return [_cap_dict(m) for m in _machines(db, ctx)] == report.machines


# ── Quality plans ───────────────────────────────────────────────────────────
def list_quality(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> list[QualityPlan]:
    return _list(db, ctx, QualityPlan, rfq_id)


def generate_quality(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> QualityPlan:
    rfq = _open_rfq(db, ctx, rfq_id)
    rows, assumptions = quality.generate(confirmed_chars(db, ctx, rfq.id), rfq.part_family)
    if not rows:
        raise AppError(
            "No confirmed critical, toleranced or specified characteristics to inspect yet",
            code="PRECONDITION",
            status_code=409,
        )
    risks = []
    if pending := _pending(db, ctx, rfq.id):
        risks.append({"severity": "high", "message": f"{pending} drawing value(s) still await review and weren't used"})
    draft = _draft(db, ctx, QualityPlan, rfq.id)
    if draft:
        draft.status = "superseded"
    plan = QualityPlan(
        organization_id=ctx.org_id,
        rfq_id=rfq.id,
        version=_next_version(db, QualityPlan, rfq.id),
        status="draft",
        items=[{"id": str(uuid.uuid4()), **r.__dict__} for r in rows],
        assumptions=assumptions,
        risks=risks,
        created_by=ctx.user.id,
    )
    db.add(plan)
    db.flush()
    _audit(db, ctx, "create", "quality_plan", rfq, plan, f"Generated {len(rows)} inspection rows")
    return plan


def update_quality(db: Session, ctx: AuthContext, plan_id: uuid.UUID, data: QualityUpdate) -> QualityPlan:
    plan = _get(db, ctx, QualityPlan, plan_id, "Quality plan", lock=True)
    rfq = _open_rfq(db, ctx, plan.rfq_id)
    _locked(plan)
    plan.items = [
        {
            **i.model_dump(mode="json"),
            "id": str(i.id or uuid.uuid4()),
            "characteristic_id": str(i.characteristic_id) if i.characteristic_id else None,
        }
        for i in data.items
    ]
    _audit(db, ctx, "update", "quality_plan", rfq, plan, f"Quality plan v{plan.version} edited")
    return plan


def approve_quality(db: Session, ctx: AuthContext, plan_id: uuid.UUID, note: str) -> QualityPlan:
    plan = _get(db, ctx, QualityPlan, plan_id, "Quality plan", lock=True)
    rfq = _open_rfq(db, ctx, plan.rfq_id)
    if not plan.items:
        raise AppError("A quality plan needs at least one inspection row", code="PRECONDITION", status_code=409)
    valid = {c.id for c in confirmed_chars(db, ctx, rfq.id)}
    if stale := [i["characteristic"] for i in plan.items if i.get("characteristic_id") not in (None, *valid)]:
        raise ConflictError(
            f"Drawing values changed since these rows were made: {', '.join(stale)}. Regenerate or edit them",
            code="STALE",
        )
    _approve(db, ctx, plan, note.strip())
    _audit(db, ctx, "approve", "quality_plan", rfq, plan, f"Approved quality plan v{plan.version}")
    return plan


# ── VA/VE ───────────────────────────────────────────────────────────────────
def list_vave(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> list[VaveProposal]:
    get_rfq(db, ctx, rfq_id)
    return list(
        db.scalars(
            select(VaveProposal)
            .where(
                VaveProposal.organization_id == ctx.org_id,
                VaveProposal.rfq_id == rfq_id,
                VaveProposal.status != "withdrawn",
            )
            .order_by(VaveProposal.created_at.desc(), VaveProposal.title)
        )
    )


def generate_vave(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> list[VaveProposal]:
    rfq = _open_rfq(db, ctx, rfq_id)
    estimates = select(CostEstimate).where(CostEstimate.organization_id == ctx.org_id, CostEstimate.rfq_id == rfq.id)
    estimate = db.scalar(estimates.where(CostEstimate.status == "approved")) or db.scalar(
        estimates.order_by(CostEstimate.version.desc()).limit(1)
    )
    materials = []
    for m in costing.list_masters(db, ctx, "material"):
        rate = costing.current_rate(db, ctx.org_id, "material", m.id)
        materials.append(
            vave.MaterialOption(
                str(m.id),
                m.grade,
                m.category,
                m.density_kg_m3,
                rate.rate_per_kg if rate else None,
                rate.scrap_rate_per_kg if rate else None,
            )
        )
    proposals = vave.analyse(
        confirmed_chars(db, ctx, rfq.id),
        _plan_ops(current(db, ctx, ProcessPlan, rfq.id)),
        [_cap(m) for m in _machines(db, ctx)],
        estimate.inputs if estimate else None,
        materials,
    )
    for old in db.scalars(
        select(VaveProposal).where(
            VaveProposal.organization_id == ctx.org_id,
            VaveProposal.rfq_id == rfq.id,
            VaveProposal.status == "proposed",
        )
    ):
        old.status = "withdrawn"
    decided = {
        (p.rule, p.title)
        for p in db.scalars(
            select(VaveProposal).where(
                VaveProposal.organization_id == ctx.org_id,
                VaveProposal.rfq_id == rfq.id,
                VaveProposal.status.in_(("accepted", "rejected")),
                VaveProposal.estimate_id == (estimate.id if estimate else None),
            )
        )
    }
    created = []
    for p in proposals:
        if (p.rule, p.title) in decided:
            continue  # already decided against this estimate
        row = VaveProposal(
            organization_id=ctx.org_id,
            rfq_id=rfq.id,
            estimate_id=estimate.id if estimate else None,
            estimate_version=estimate.version if estimate else None,
            rule=p.rule,
            title=p.title,
            rationale=p.rationale,
            change=p.change,
            assumptions=p.assumptions,
            risks=p.risks,
            savings=p.savings,
            quantified=p.quantified,
            status="proposed",
            created_by=ctx.user.id,
        )
        db.add(row)
        created.append(row)
    db.flush()
    record(
        db,
        ctx,
        action="run",
        entity_type="vave",
        entity_id=rfq.id,
        entity_label=rfq.rfq_number,
        detail=f"VA/VE review: {len(created)} proposal(s)"
        + (f" against estimate v{estimate.version}" if estimate else " (no estimate: savings not calculated)"),
    )
    return created


def decide_vave(db: Session, ctx: AuthContext, proposal_id: uuid.UUID, decision: str, note: str) -> VaveProposal:
    p = _get(db, ctx, VaveProposal, proposal_id, "VA/VE proposal", lock=True)
    rfq = _open_rfq(db, ctx, p.rfq_id)
    if p.status != "proposed":
        raise ConflictError(f"This proposal is already {p.status}", code="ALREADY_DECIDED")
    if decision == "rejected" and not note.strip():
        raise AppError("Say why the proposal is rejected", code="NOTE_REQUIRED", status_code=422)
    p.status, p.decided_by, p.decided_at, p.decision_note = decision, ctx.user.id, _now(), note.strip()
    record(
        db,
        ctx,
        action="approve" if decision == "accepted" else "reject",
        entity_type="vave",
        entity_id=p.id,
        entity_label=rfq.rfq_number,
        detail=f"VA/VE {decision}: {p.title}",
    )
    return p
