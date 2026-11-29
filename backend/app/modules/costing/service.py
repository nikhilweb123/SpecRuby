"""Masters with effective-dated rates, and server-resolved, versioned cost estimates (all org-scoped)."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, NotFoundError
from app.modules.audit.service import record
from app.modules.costing.models import (
    CostEstimate,
    CuttingTool,
    Gauge,
    Machine,
    MachineRate,
    Material,
    MaterialRate,
    ProcessRate,
    SecondaryProcess,
)
from app.modules.costing.schemas import EstimateRequest
from app.modules.identity.deps import AuthContext
from app.modules.identity.models import Organization
from app.modules.rfqs.service import get_rfq
from engines.costing.estimate import (
    EstimateIn,
    EstimateResult,
    InvalidInputsError,
    MaterialIn,
    MissingInputsError,
    OneTimeIn,
    OperationIn,
    SecondaryIn,
    ToolingIn,
    calculate_estimate,
)

MASTERS = {
    "machine": Machine,
    "material": Material,
    "process": SecondaryProcess,
    "tool": CuttingTool,
    "gauge": Gauge,
}
RATES = {
    "machine": (MachineRate, "machine_id"),
    "material": (MaterialRate, "material_id"),
    "process": (ProcessRate, "process_id"),
}
LABELS = {"machine": "name", "material": "grade", "process": "name", "tool": "name", "gauge": "name"}


# ── Masters ─────────────────────────────────────────────────────────────────
def list_masters(db: Session, ctx: AuthContext, kind: str) -> list:
    model = MASTERS[kind]
    return list(
        db.scalars(
            select(model)
            .where(model.organization_id == ctx.org_id, model.deleted_at.is_(None))
            .order_by(getattr(model, LABELS[kind]))
        )
    )


def get_master(db: Session, ctx: AuthContext, kind: str, master_id: uuid.UUID):
    model = MASTERS[kind]
    obj = db.scalar(
        select(model).where(model.id == master_id, model.organization_id == ctx.org_id, model.deleted_at.is_(None))
    )
    if obj is None:
        raise NotFoundError(f"{kind.title()} not found", code=f"{kind.upper()}_NOT_FOUND")
    return obj


def create_master(db: Session, ctx: AuthContext, kind: str, data: dict):
    obj = MASTERS[kind](organization_id=ctx.org_id, **data)
    db.add(obj)
    db.flush()
    record(
        db,
        ctx,
        action="create",
        entity_type=kind,
        entity_id=obj.id,
        entity_label=getattr(obj, LABELS[kind]),
        detail=f"{kind.title()} added",
    )
    return obj


def update_master(db: Session, ctx: AuthContext, kind: str, master_id: uuid.UUID, data: dict):
    obj = get_master(db, ctx, kind, master_id)
    before = {k: str(getattr(obj, k)) for k in data}
    for k, v in data.items():
        setattr(obj, k, v)
    record(
        db,
        ctx,
        action="update",
        entity_type=kind,
        entity_id=obj.id,
        entity_label=getattr(obj, LABELS[kind]),
        detail=f"{kind.title()} updated",
        before=before,
        after={k: str(v) for k, v in data.items()},
    )
    return obj


def delete_master(db: Session, ctx: AuthContext, kind: str, master_id: uuid.UUID) -> None:
    obj = get_master(db, ctx, kind, master_id)
    obj.deleted_at = datetime.now(UTC)  # soft: saved estimates keep referring to it
    record(
        db,
        ctx,
        action="delete",
        entity_type=kind,
        entity_id=obj.id,
        entity_label=getattr(obj, LABELS[kind]),
        detail=f"{kind.title()} removed",
    )


def rate_history(db: Session, ctx: AuthContext, kind: str, master_id: uuid.UUID) -> list:
    get_master(db, ctx, kind, master_id)
    model, fk = RATES[kind]
    return list(
        db.scalars(
            select(model)
            .where(getattr(model, fk) == master_id, model.organization_id == ctx.org_id)
            .order_by(model.effective_from.desc())
        )
    )


def current_rate(db: Session, org_id: uuid.UUID, kind: str, master_id: uuid.UUID, on: date | None = None):
    model, fk = RATES[kind]
    return db.scalar(
        select(model)
        .where(
            getattr(model, fk) == master_id,
            model.organization_id == org_id,
            model.effective_from <= (on or date.today()),
        )
        .order_by(model.effective_from.desc())
        .limit(1)
    )


def add_rate(db: Session, ctx: AuthContext, kind: str, master_id: uuid.UUID, data: dict):
    master = get_master(db, ctx, kind, master_id)
    model, fk = RATES[kind]
    rate = model(organization_id=ctx.org_id, created_by=ctx.user.id, **{fk: master.id}, **data)
    db.add(rate)
    try:
        db.flush()
    except IntegrityError as exc:
        raise ConflictError(
            "A rate with this effective date already exists; use a different date", code="RATE_DATE_TAKEN"
        ) from exc
    values = {k: str(v) for k, v in data.items() if k not in ("note", "effective_from")}
    record(
        db,
        ctx,
        action="rate",
        entity_type=kind,
        entity_id=master.id,
        entity_label=getattr(master, LABELS[kind]),
        detail=f"New rate from {data['effective_from']}: {values}",
    )
    return rate


def bulk_current_rates(db: Session, ctx: AuthContext, kind: str, ids: list[uuid.UUID]) -> dict[uuid.UUID, object]:
    return {i: current_rate(db, ctx.org_id, kind, i) for i in ids}


# ── Estimates ───────────────────────────────────────────────────────────────
def _s(v: Decimal | None) -> str | None:
    return None if v is None else format(v, "f")


def _pick(value, fallback, source_entered: str, source_master: str | None, sources: dict, key: str):
    """Use the entered value if present (recorded as entered/override), else the master value, else None."""
    if value is not None:
        sources[key] = source_entered
        return value
    if fallback is not None and source_master:
        sources[key] = source_master
        return fallback
    return None


def resolve(db: Session, ctx: AuthContext, req: EstimateRequest) -> tuple[EstimateIn, dict]:
    """Turn a request (which may reference masters) into fully-valued engine input + a provenance snapshot."""
    org = db.get(Organization, ctx.org_id)
    assert org is not None
    settings = org.settings or {}
    sources: dict[str, str] = {}
    rate_ids: dict[str, str] = {}

    def org_default(key: str) -> Decimal | None:
        value = settings.get(key)
        return None if value in (None, "") else Decimal(str(value))

    m = req.material
    mat_rate = None
    material_name = m.description or "Material"
    if m.material_id:
        material = get_master(db, ctx, "material", m.material_id)
        material_name = m.description or f"{material.grade} {material.form}"
        mat_rate = current_rate(db, ctx.org_id, "material", material.id)
        if mat_rate:
            rate_ids["material"] = str(mat_rate.id)
    src = f"Material master · {material_name} (rate from {mat_rate.effective_from})" if mat_rate else None
    entered = "Override" if m.material_id else "Entered"
    material_in = MaterialIn(
        description=material_name,
        rate_per_kg=_pick(
            m.rate_per_kg, mat_rate.rate_per_kg if mat_rate else None, entered, src, sources, "material.rate_per_kg"
        ),
        scrap_rate_per_kg=_pick(
            m.scrap_rate_per_kg,
            mat_rate.scrap_rate_per_kg if mat_rate else None,
            entered,
            src,
            sources,
            "material.scrap_rate_per_kg",
        )
        if m.net_weight_kg is not None
        else None,
        gross_weight_kg=_pick(m.gross_weight_kg, None, "Entered", None, sources, "material.gross_weight_kg"),
        net_weight_kg=_pick(m.net_weight_kg, None, "Entered", None, sources, "material.net_weight_kg"),
        wastage_pct=_pick(
            m.wastage_pct,
            org_default("default_wastage_pct"),
            "Entered",
            "Organisation settings",
            sources,
            "material.wastage_pct",
        ),
    )

    operations = []
    for i, op in enumerate(req.operations):
        rate = None
        if op.machine_id:
            machine = get_master(db, ctx, "machine", op.machine_id)
            rate = current_rate(db, ctx.org_id, "machine", machine.id)
            if rate:
                rate_ids[f"operations[{i}]"] = str(rate.id)
            src = f"Machine master · {machine.name} (rate from {rate.effective_from})" if rate else None
        else:
            src = None
        entered = "Override" if op.machine_id else "Entered"
        operations.append(
            OperationIn(
                description=op.description,
                machine_rate_per_hour=_pick(
                    op.machine_rate_per_hour,
                    rate.hourly_rate if rate else None,
                    entered,
                    src,
                    sources,
                    f"operations[{i}].machine_rate_per_hour",
                ),
                labour_rate_per_hour=_pick(
                    op.labour_rate_per_hour,
                    rate.labour_rate_per_hour if rate else None,
                    entered,
                    src,
                    sources,
                    f"operations[{i}].labour_rate_per_hour",
                ),
                setup_minutes=_pick(op.setup_minutes, None, "Entered", None, sources, f"operations[{i}].setup_minutes"),
                cycle_minutes=_pick(op.cycle_minutes, None, "Entered", None, sources, f"operations[{i}].cycle_minutes"),
                operators=op.operators,
            )
        )

    tooling = []
    for i, t in enumerate(req.tooling):
        tool = get_master(db, ctx, "tool", t.tool_id) if t.tool_id else None
        src = f"Tool master · {tool.name}" if tool else None
        entered = "Override" if tool else "Entered"
        tooling.append(
            ToolingIn(
                description=t.description or (tool.name if tool else "Tool"),
                tool_cost=_pick(
                    t.tool_cost, tool.unit_cost if tool else None, entered, src, sources, f"tooling[{i}].tool_cost"
                ),
                parts_per_tool=_pick(
                    t.parts_per_tool,
                    Decimal(tool.parts_per_tool) if tool else None,
                    entered,
                    src,
                    sources,
                    f"tooling[{i}].parts_per_tool",
                ),
            )
        )

    secondary = []
    for i, s in enumerate(req.secondary):
        process = get_master(db, ctx, "process", s.process_id) if s.process_id else None
        rate = current_rate(db, ctx.org_id, "process", process.id) if process else None
        if rate:
            rate_ids[f"secondary[{i}]"] = str(rate.id)
        src = f"Process master · {process.name} (rate from {rate.effective_from})" if process and rate else None
        entered = "Override" if process else "Entered"
        basis = s.basis or (process.rate_basis if process else None)
        if basis is None:
            raise AppError(
                f"secondary[{i}]: choose a process or a rate basis",
                code="MISSING_INPUTS",
                status_code=422,
                details={"missing": [f"secondary[{i}].basis"]},
            )
        secondary.append(
            SecondaryIn(
                description=s.description or (process.name if process else "Secondary operation"),
                basis=basis,
                rate=_pick(s.rate, rate.rate if rate else None, entered, src, sources, f"secondary[{i}].rate"),
                minimum_charge=_pick(
                    s.minimum_charge,
                    rate.minimum_charge if rate else None,
                    entered,
                    src,
                    sources,
                    f"secondary[{i}].minimum_charge",
                ),
                weight_kg=s.weight_kg,
            )
        )

    data = EstimateIn(
        material=material_in,
        operations=operations,
        tooling=tooling,
        one_time=[OneTimeIn(o.description, o.amount, o.amortise_over_qty) for o in req.one_time],
        secondary=secondary,
        rejection_pct=_pick(
            req.rejection_pct,
            org_default("default_rejection_pct"),
            "Entered",
            "Organisation settings",
            sources,
            "rejection_pct",
        ),
        overhead_pct=_pick(
            req.overhead_pct,
            org_default("default_overhead_pct"),
            "Entered",
            "Organisation settings",
            sources,
            "overhead_pct",
        ),
        profit_pct=_pick(
            req.profit_pct, org_default("default_margin_pct"), "Entered", "Organisation settings", sources, "profit_pct"
        ),
    )
    snapshot = {
        "quantities": sorted(set(req.quantities)),
        "material": {
            "description": material_in.description,
            "material_id": str(m.material_id) if m.material_id else None,
            "rate_per_kg": _s(material_in.rate_per_kg),
            "scrap_rate_per_kg": _s(material_in.scrap_rate_per_kg),
            "gross_weight_kg": _s(material_in.gross_weight_kg),
            "net_weight_kg": _s(material_in.net_weight_kg),
            "wastage_pct": _s(material_in.wastage_pct),
        },
        "operations": [
            {
                "description": o.description,
                "machine_id": str(r.machine_id) if r.machine_id else None,
                "machine_rate_per_hour": _s(o.machine_rate_per_hour),
                "labour_rate_per_hour": _s(o.labour_rate_per_hour),
                "setup_minutes": _s(o.setup_minutes),
                "cycle_minutes": _s(o.cycle_minutes),
                "operators": _s(o.operators),
            }
            for o, r in zip(operations, req.operations, strict=True)
        ],
        "tooling": [
            {
                "description": t.description,
                "tool_id": str(r.tool_id) if r.tool_id else None,
                "tool_cost": _s(t.tool_cost),
                "parts_per_tool": _s(t.parts_per_tool),
            }
            for t, r in zip(tooling, req.tooling, strict=True)
        ],
        "one_time": [
            {"description": o.description, "amount": _s(o.amount), "amortise_over_qty": o.amortise_over_qty}
            for o in data.one_time
        ],
        "secondary": [
            {
                "description": s.description,
                "process_id": str(r.process_id) if r.process_id else None,
                "basis": s.basis,
                "rate": _s(s.rate),
                "minimum_charge": _s(s.minimum_charge),
                "weight_kg": _s(s.weight_kg),
            }
            for s, r in zip(secondary, req.secondary, strict=True)
        ],
        "rejection_pct": _s(data.rejection_pct),
        "overhead_pct": _s(data.overhead_pct),
        "profit_pct": _s(data.profit_pct),
        "sources": sources,
        "rate_ids": rate_ids,
        "rates_as_of": date.today().isoformat(),
    }
    return data, snapshot


def serialise(result: EstimateResult) -> dict:
    return {
        "engine_version": result.engine_version,
        "warnings": result.warnings,
        "results": [
            {
                "quantity": r.quantity,
                "lines": [
                    {"category": ln.category, "description": ln.description, "basis": ln.basis, "amount": _s(ln.amount)}
                    for ln in r.lines
                ],
                "subtotals": {k: _s(v) for k, v in r.subtotals.items()},
                "direct_cost": _s(r.direct_cost),
                "rejection": _s(r.rejection),
                "overhead": _s(r.overhead),
                "cost_per_piece": _s(r.cost_per_piece),
                "profit": _s(r.profit),
                "price_per_piece": _s(r.price_per_piece),
                "batch_cost": _s(r.batch_cost),
                "batch_price": _s(r.batch_price),
            }
            for r in result.results
        ],
    }


def calculate(db: Session, ctx: AuthContext, req: EstimateRequest) -> tuple[dict, dict]:
    data, snapshot = resolve(db, ctx, req)
    try:
        result = calculate_estimate(data, snapshot["quantities"])
    except MissingInputsError as exc:
        raise AppError(str(exc), code="MISSING_INPUTS", status_code=422, details={"missing": exc.missing}) from exc
    except InvalidInputsError as exc:
        raise AppError(str(exc), code="INVALID_INPUTS", status_code=422, details={"problems": exc.problems}) from exc
    return snapshot, serialise(result)


def save_estimate(db: Session, ctx: AuthContext, rfq_id: uuid.UUID, req: EstimateRequest) -> CostEstimate:
    rfq = get_rfq(db, ctx, rfq_id, lock=True)  # serialises version numbering
    if rfq.status in ("won", "lost", "cancelled"):
        raise ConflictError(f"A {rfq.status} RFQ can't be re-estimated", code="RFQ_CLOSED")
    snapshot, result = calculate(db, ctx, req)  # never trust a client-supplied result
    version = (db.scalar(select(func.max(CostEstimate.version)).where(CostEstimate.rfq_id == rfq.id)) or 0) + 1
    estimate = CostEstimate(
        organization_id=ctx.org_id,
        rfq_id=rfq.id,
        version=version,
        status="draft",
        quantities=snapshot["quantities"],
        inputs=snapshot,
        result=result,
        engine_version=result["engine_version"],
        notes=req.notes,
        created_by=ctx.user.id,
    )
    db.add(estimate)
    db.flush()
    first = result["results"][0]
    record(
        db,
        ctx,
        action="create",
        entity_type="estimate",
        entity_id=estimate.id,
        entity_label=f"{rfq.rfq_number} v{version}",
        detail=f"Estimate saved: ₹{first['price_per_piece']}/pc at {first['quantity']} pcs",
    )
    return estimate


def list_estimates(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> list[CostEstimate]:
    get_rfq(db, ctx, rfq_id)
    return list(
        db.scalars(
            select(CostEstimate)
            .where(CostEstimate.rfq_id == rfq_id, CostEstimate.organization_id == ctx.org_id)
            .order_by(CostEstimate.version.desc())
        )
    )


def get_estimate(db: Session, ctx: AuthContext, estimate_id: uuid.UUID, lock: bool = False) -> CostEstimate:
    query = select(CostEstimate).where(CostEstimate.id == estimate_id, CostEstimate.organization_id == ctx.org_id)
    estimate = db.scalar(query.with_for_update() if lock else query)
    if estimate is None:
        raise NotFoundError("Estimate not found", code="ESTIMATE_NOT_FOUND")
    return estimate


def approve(db: Session, ctx: AuthContext, estimate_id: uuid.UUID) -> CostEstimate:
    estimate = get_estimate(db, ctx, estimate_id, lock=True)
    rfq = get_rfq(db, ctx, estimate.rfq_id, lock=True)  # quotation issue takes the same lock
    if estimate.status != "draft":
        raise ConflictError(f"This estimate is already {estimate.status}", code="NOT_DRAFT")
    for other in db.scalars(
        select(CostEstimate)
        .where(CostEstimate.rfq_id == estimate.rfq_id, CostEstimate.status == "approved")
        .with_for_update()
    ):
        other.status = "superseded"
    estimate.status, estimate.approved_by, estimate.approved_at = "approved", ctx.user.id, datetime.now(UTC)
    first = estimate.result["results"][0]
    record(
        db,
        ctx,
        action="approve",
        entity_type="estimate",
        entity_id=estimate.id,
        entity_label=f"{rfq.rfq_number} v{estimate.version}",
        detail=f"Approved estimate: ₹{first['price_per_piece']}/pc at {first['quantity']} pcs",
    )
    return estimate


def compare(a: CostEstimate, b: CostEstimate) -> dict:
    """Line-by-line difference at the quantities both versions share."""
    out = []
    by_qty_b = {r["quantity"]: r for r in b.result["results"]}
    for ra in a.result["results"]:
        rb = by_qty_b.get(ra["quantity"])
        if rb is None:
            continue
        lines_a = {ln["description"]: Decimal(ln["amount"]) for ln in ra["lines"]}
        lines_b = {ln["description"]: Decimal(ln["amount"]) for ln in rb["lines"]}
        rows = []
        for name in list(dict.fromkeys([*lines_a, *lines_b])):
            va, vb = lines_a.get(name), lines_b.get(name)
            if va != vb:
                rows.append(
                    {
                        "description": name,
                        "a": _s(va),
                        "b": _s(vb),
                        "difference": _s((vb or Decimal(0)) - (va or Decimal(0))),
                    }
                )
        for key in ("direct_cost", "rejection", "overhead", "cost_per_piece", "profit", "price_per_piece"):
            if ra[key] != rb[key]:
                rows.append(
                    {
                        "description": key,
                        "a": ra[key],
                        "b": rb[key],
                        "difference": _s(Decimal(rb[key]) - Decimal(ra[key])),
                    }
                )
        out.append({"quantity": ra["quantity"], "changes": rows})
    return {
        "a": {"id": str(a.id), "version": a.version},
        "b": {"id": str(b.id), "version": b.version},
        "by_quantity": out,
    }
