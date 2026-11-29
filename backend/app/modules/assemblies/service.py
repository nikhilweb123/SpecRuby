"""Assemblies and versioned assembly estimates (all org-scoped)."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, NotFoundError
from app.modules.assemblies.models import Assembly, AssemblyEstimate
from app.modules.assemblies.schemas import (
    AssemblyEstimateOut,
    AssemblyEstimateRequest,
    AssemblyIn,
    AssemblyOut,
    AssemblyUpdate,
    BomItemIn,
)
from app.modules.audit.service import record
from app.modules.costing.models import CostEstimate
from app.modules.costing.service import get_estimate
from app.modules.identity.deps import AuthContext
from app.modules.identity.models import Organization, User
from app.modules.rfqs.models import Rfq
from app.modules.rfqs.service import get_rfq
from engines.bom import assembly_cost as engine


def _s(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def get_assembly(db: Session, ctx: AuthContext, assembly_id: uuid.UUID, lock: bool = False) -> Assembly:
    query = select(Assembly).where(
        Assembly.id == assembly_id, Assembly.organization_id == ctx.org_id, Assembly.deleted_at.is_(None)
    )
    assembly = db.scalar(query.with_for_update() if lock else query)
    if assembly is None:
        raise NotFoundError("Assembly not found", code="ASSEMBLY_NOT_FOUND")
    return assembly


def list_assemblies(db: Session, ctx: AuthContext) -> list[Assembly]:
    return list(
        db.scalars(
            select(Assembly)
            .where(Assembly.organization_id == ctx.org_id, Assembly.deleted_at.is_(None))
            .order_by(Assembly.assembly_number, Assembly.revision)
        )
    )


def _check_structure(items: list[BomItemIn]) -> None:
    """A saved BOM may still lack costs, but its tree must be valid."""
    if not items:
        return
    try:
        engine.validate_structure(
            [engine.BomItem(i.key, i.part_name, i.quantity, parent_key=i.parent_key) for i in items]
        )
    except ValueError as exc:
        raise AppError(str(exc), code="INVALID_BOM", status_code=422) from exc
    parents = {i.parent_key for i in items}
    for item in items:
        if item.key in parents and (item.known_unit_cost is not None or item.estimate_id):
            raise AppError(
                f"{item.part_name}: a sub-assembly's cost comes from its children; remove its own cost",
                code="INVALID_BOM",
                status_code=422,
            )


def _apply(db: Session, ctx: AuthContext, assembly: Assembly, data: AssemblyIn) -> None:
    _check_structure(data.items)
    if data.rfq_id:
        get_rfq(db, ctx, data.rfq_id)
    for item in data.items:
        if item.estimate_id:
            get_estimate(db, ctx, item.estimate_id)  # another tenant's estimate → 404, never linked
    dumped = data.model_dump(mode="json")
    for name in ("assembly_number", "revision", "name", "notes", "items", "operations", "other_costs"):
        setattr(assembly, name, dumped[name])
    assembly.rfq_id, assembly.overhead_pct, assembly.profit_pct = data.rfq_id, data.overhead_pct, data.profit_pct


def _flush_unique(db: Session) -> None:
    try:
        db.flush()
    except IntegrityError as exc:
        raise ConflictError("That assembly number and revision already exist", code="NUMBER_TAKEN") from exc


def snapshot_of(assembly: Assembly) -> dict:
    return {
        "assembly_number": assembly.assembly_number,
        "revision": assembly.revision,
        "name": assembly.name,
        "items": assembly.items,
        "operations": assembly.operations,
        "other_costs": assembly.other_costs,
        "overhead_pct": _s(assembly.overhead_pct),
        "profit_pct": _s(assembly.profit_pct),
    }


def _audit(db: Session, ctx: AuthContext, assembly: Assembly, action: str, detail: str, **kw) -> None:
    record(
        db,
        ctx,
        action=action,
        entity_type="assembly",
        entity_id=assembly.id,
        entity_label=f"{assembly.assembly_number} Rev {assembly.revision}",
        detail=detail,
        **kw,
    )


def create(db: Session, ctx: AuthContext, data: AssemblyIn) -> Assembly:
    assembly = Assembly(organization_id=ctx.org_id, created_by=ctx.user.id, edit_version=1)
    _apply(db, ctx, assembly, data)
    db.add(assembly)
    _flush_unique(db)
    _audit(db, ctx, assembly, "create", f"Assembly created with {len(assembly.items)} BOM rows")
    return assembly


def update(db: Session, ctx: AuthContext, assembly_id: uuid.UUID, data: AssemblyUpdate) -> Assembly:
    assembly = get_assembly(db, ctx, assembly_id, lock=True)
    if data.edit_version != assembly.edit_version:
        raise ConflictError("Someone else changed this assembly. Reload before saving.", code="EDIT_CONFLICT")
    before = snapshot_of(assembly)
    _apply(db, ctx, assembly, data)
    assembly.edit_version += 1
    _flush_unique(db)
    _audit(db, ctx, assembly, "update", "Assembly updated", before=before, after=snapshot_of(assembly))
    return assembly


def replace_items(db: Session, ctx: AuthContext, assembly_id: uuid.UUID, items: list[BomItemIn]) -> Assembly:
    assembly = get_assembly(db, ctx, assembly_id, lock=True)
    _check_structure(items)
    before = snapshot_of(assembly)
    assembly.items = [i.model_dump(mode="json") for i in items]
    assembly.edit_version += 1
    db.flush()
    _audit(
        db,
        ctx,
        assembly,
        "import",
        f"BOM replaced from Excel: {len(items)} rows",
        before=before,
        after=snapshot_of(assembly),
    )
    return assembly


def delete(db: Session, ctx: AuthContext, assembly_id: uuid.UUID) -> None:
    assembly = get_assembly(db, ctx, assembly_id, lock=True)
    approved = db.scalar(
        select(AssemblyEstimate.id).where(
            AssemblyEstimate.assembly_id == assembly.id, AssemblyEstimate.status == "approved"
        )
    )
    if approved:
        raise ConflictError("An assembly with an approved estimate can't be deleted", code="HAS_APPROVED_ESTIMATE")
    assembly.deleted_at = datetime.now(UTC)
    _audit(db, ctx, assembly, "delete", "Assembly removed")


# ── Estimates ───────────────────────────────────────────────────────────────
def resolve(db: Session, ctx: AuthContext, assembly: Assembly) -> tuple[engine.AssemblyIn, dict]:
    """Fill every leaf row's unit cost (typed, or the cost per piece of a linked approved estimate; never its
    selling price, so profit isn't counted twice) and snapshot where each came from."""
    org = db.get(Organization, ctx.org_id)
    assert org is not None
    settings = org.settings or {}
    rows = [BomItemIn.model_validate(i) for i in assembly.items]
    if not rows:
        raise AppError("Add at least one BOM row first", code="INVALID_BOM", status_code=422)
    parents = {r.parent_key for r in rows}

    items, resolved, stale, missing = [], [], [], []
    for row in rows:
        cost: Decimal | None = None
        source = "Sum of child rows" if row.key in parents else None
        extra: dict = {}
        if row.key not in parents and row.cost_source == "known_cost":
            cost = row.known_unit_cost
            source = None if cost is None else f"Entered{f' · {row.cost_note}' if row.cost_note else ''}"
        elif row.key not in parents and row.estimate_id:
            estimate = get_estimate(db, ctx, row.estimate_id)
            rfq = db.get(Rfq, estimate.rfq_id)
            assert rfq is not None
            priced = {r["quantity"]: r["cost_per_piece"] for r in estimate.result["results"]}
            quantity = row.estimate_quantity or (next(iter(priced)) if len(priced) == 1 else None)
            if estimate.status != "approved":
                stale.append(f"{row.part_name} ({rfq.rfq_number} v{estimate.version} is {estimate.status})")
            elif quantity not in priced:
                missing.append(row.part_name)
            else:
                cost = Decimal(priced[quantity])
                source = f"Cost per piece from {rfq.rfq_number} estimate v{estimate.version} at {quantity} pcs"
                extra = {"estimate_version": estimate.version, "estimate_quantity": quantity}
        items.append(engine.BomItem(row.key, row.part_name, row.quantity, cost, row.parent_key))
        resolved.append({**row.model_dump(mode="json"), "unit_cost": _s(cost), "source": source, **extra})

    if stale:
        raise ConflictError(
            f"Linked estimates are no longer approved: {'; '.join(stale)}", code="STALE", details={"parts": stale}
        )
    if missing:
        raise AppError(
            f"Choose a quoted quantity for: {', '.join(missing)}",
            code="MISSING_CHILD_COSTS",
            status_code=422,
            details={"parts": missing},
        )

    def percentage(value: Decimal | None, key: str) -> tuple[Decimal | None, str | None]:
        if value is not None:
            return value, "Entered"
        if settings.get(key) not in (None, ""):
            return Decimal(str(settings[key])), "Organisation settings"
        return None, None

    overhead, overhead_source = percentage(assembly.overhead_pct, "default_overhead_pct")
    profit, profit_source = percentage(assembly.profit_pct, "default_margin_pct")

    def dec(value) -> Decimal | None:
        return None if value is None else Decimal(str(value))

    data = engine.AssemblyIn(
        items=items,
        overhead_pct=overhead,
        profit_pct=profit,
        operations=[
            engine.AssemblyOp(o["description"], dec(o["minutes"]), dec(o["rate_per_hour"])) for o in assembly.operations
        ],
        other_costs=[engine.OtherCost(o["description"], dec(o["amount"])) for o in assembly.other_costs],
    )
    snapshot = {
        **snapshot_of(assembly),
        "items": resolved,
        "overhead_pct": _s(overhead),
        "profit_pct": _s(profit),
        "sources": {"overhead_pct": overhead_source, "profit_pct": profit_source},
    }
    return data, snapshot


def serialise(result: engine.AssemblyResult) -> dict:
    def value(v):
        return _s(v) if isinstance(v, Decimal) else v

    out = {k: value(v) for k, v in vars(result).items() if k not in ("lines", "operations", "other_costs")}
    out["lines"] = [{k: value(v) for k, v in vars(line).items()} for line in result.lines]
    out["operations"] = [{"description": d, "amount": _s(a)} for d, a in result.operations]
    out["other_costs"] = [{"description": d, "amount": _s(a)} for d, a in result.other_costs]
    return out


def calculate(db: Session, ctx: AuthContext, assembly: Assembly, build_quantity: int) -> tuple[dict, dict]:
    data, snapshot = resolve(db, ctx, assembly)
    try:
        result = engine.calculate_assembly(data, build_quantity)
    except engine.MissingChildCostsError as exc:
        raise AppError(str(exc), code="MISSING_CHILD_COSTS", status_code=422, details={"parts": exc.parts}) from exc
    except engine.MissingInputsError as exc:
        raise AppError(str(exc), code="MISSING_INPUTS", status_code=422, details={"missing": exc.missing}) from exc
    except ValueError as exc:
        raise AppError(str(exc), code="INVALID_INPUTS", status_code=422) from exc
    return snapshot, serialise(result)


def save_estimate(
    db: Session, ctx: AuthContext, assembly_id: uuid.UUID, req: AssemblyEstimateRequest
) -> AssemblyEstimate:
    assembly = get_assembly(db, ctx, assembly_id, lock=True)  # serialises version numbering
    snapshot, result = calculate(db, ctx, assembly, req.build_quantity)
    version = (
        db.scalar(select(func.max(AssemblyEstimate.version)).where(AssemblyEstimate.assembly_id == assembly.id)) or 0
    ) + 1
    estimate = AssemblyEstimate(
        organization_id=ctx.org_id,
        assembly_id=assembly.id,
        version=version,
        status="draft",
        build_quantity=req.build_quantity,
        inputs=snapshot,
        result=result,
        engine_version=result["engine_version"],
        notes=req.notes,
        created_by=ctx.user.id,
    )
    db.add(estimate)
    db.flush()
    _audit(db, ctx, assembly, "estimate", f"Estimate v{version} saved: ₹{result['price_per_assembly']} per assembly")
    return estimate


def list_estimates(db: Session, ctx: AuthContext, assembly_id: uuid.UUID) -> list[AssemblyEstimate]:
    get_assembly(db, ctx, assembly_id)
    return list(
        db.scalars(
            select(AssemblyEstimate)
            .where(AssemblyEstimate.assembly_id == assembly_id, AssemblyEstimate.organization_id == ctx.org_id)
            .order_by(AssemblyEstimate.version.desc())
        )
    )


def get_assembly_estimate(db: Session, ctx: AuthContext, estimate_id: uuid.UUID) -> AssemblyEstimate:
    estimate = db.scalar(
        select(AssemblyEstimate).where(
            AssemblyEstimate.id == estimate_id, AssemblyEstimate.organization_id == ctx.org_id
        )
    )
    if estimate is None:
        raise NotFoundError("Assembly estimate not found", code="ASSEMBLY_ESTIMATE_NOT_FOUND")
    return estimate


def approve(db: Session, ctx: AuthContext, estimate_id: uuid.UUID) -> AssemblyEstimate:
    found = get_assembly_estimate(db, ctx, estimate_id)
    assembly = get_assembly(db, ctx, found.assembly_id, lock=True)
    db.refresh(found, with_for_update=True)
    if found.status != "draft":
        raise ConflictError(f"This estimate is already {found.status}", code="NOT_DRAFT")
    # Re-resolve: the BOM and every linked estimate must still give exactly what is being approved.
    _, current = calculate(db, ctx, assembly, found.build_quantity)
    if current != found.result:
        raise ConflictError(
            "The BOM or a linked cost changed since this version was saved. Save a new version.", code="STALE"
        )
    for other in db.scalars(
        select(AssemblyEstimate)
        .where(AssemblyEstimate.assembly_id == assembly.id, AssemblyEstimate.status == "approved")
        .with_for_update()
    ):
        other.status = "superseded"
    found.status, found.approved_by, found.approved_at = "approved", ctx.user.id, datetime.now(UTC)
    _audit(db, ctx, assembly, "approve", f"Approved estimate v{found.version}")
    return found


def linkable_estimates(db: Session, ctx: AuthContext) -> list[dict]:
    rows = db.execute(
        select(CostEstimate, Rfq)
        .join(Rfq, Rfq.id == CostEstimate.rfq_id)
        .where(CostEstimate.organization_id == ctx.org_id, CostEstimate.status == "approved")
        .order_by(Rfq.rfq_number)
    ).all()
    return [
        {
            "estimate_id": e.id,
            "version": e.version,
            "rfq_number": r.rfq_number,
            "part_name": r.part_name,
            "part_number": r.part_number,
            "options": [
                {"quantity": x["quantity"], "cost_per_piece": x["cost_per_piece"]} for x in e.result["results"]
            ],
        }
        for e, r in rows
    ]


# ── Output ──────────────────────────────────────────────────────────────────
def to_out(db: Session, assembly: Assembly) -> AssemblyOut:
    latest = db.scalar(
        select(AssemblyEstimate)
        .where(AssemblyEstimate.assembly_id == assembly.id)
        .order_by(AssemblyEstimate.version.desc())
        .limit(1)
    )
    fields = ("id", "assembly_number", "revision", "name", "rfq_id", "notes", "items", "operations", "other_costs")
    return AssemblyOut(
        **{f: getattr(assembly, f) for f in fields},
        overhead_pct=assembly.overhead_pct,
        profit_pct=assembly.profit_pct,
        edit_version=assembly.edit_version,
        updated_at=assembly.updated_at,
        latest_estimate=None
        if latest is None
        else {
            "version": latest.version,
            "status": latest.status,
            "cost_per_assembly": latest.result["cost_per_assembly"],
            "price_per_assembly": latest.result["price_per_assembly"],
        },
    )


def estimate_out(db: Session, estimate: AssemblyEstimate) -> AssemblyEstimateOut:
    ids = {i for i in (estimate.created_by, estimate.approved_by) if i}
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()) if ids else {}
    fields = (
        "id",
        "assembly_id",
        "version",
        "status",
        "build_quantity",
        "inputs",
        "result",
        "engine_version",
        "notes",
        "approved_at",
        "created_at",
    )
    return AssemblyEstimateOut(
        **{f: getattr(estimate, f) for f in fields},
        created_by_name=names.get(estimate.created_by),
        approved_by_name=names.get(estimate.approved_by),
    )
