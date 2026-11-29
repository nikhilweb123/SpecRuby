import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.costing import service
from app.modules.costing.models import CostEstimate
from app.modules.costing.schemas import (
    EstimateOut,
    EstimateRequest,
    GaugeIn,
    GaugeOut,
    MachineIn,
    MachineOut,
    MachineRateIn,
    MaterialIn,
    MaterialOut,
    MaterialRateIn,
    ProcessIn,
    ProcessOut,
    ProcessRateIn,
    RateOut,
    ToolIn,
    ToolOut,
)
from app.modules.identity.deps import AuthContext, require
from app.modules.identity.models import User

router = APIRouter(tags=["costing"])

# kind → (url segment, input schema, output schema, rate input schema | None)
MASTER_ROUTES: dict[str, tuple[str, type[BaseModel], type[BaseModel], type[BaseModel] | None]] = {
    "machine": ("machines", MachineIn, MachineOut, MachineRateIn),
    "material": ("materials", MaterialIn, MaterialOut, MaterialRateIn),
    "process": ("secondary-processes", ProcessIn, ProcessOut, ProcessRateIn),
    "tool": ("tools", ToolIn, ToolOut, None),
    "gauge": ("gauges", GaugeIn, GaugeOut, None),
}


def _out(db: Session, ctx: AuthContext, kind: str, obj, out_schema: type[BaseModel]):
    data = {k: getattr(obj, k) for k in out_schema.model_fields if k not in ("current_rate",)}
    if "current_rate" in out_schema.model_fields:
        rate = service.current_rate(db, ctx.org_id, kind, obj.id)
        data["current_rate"] = RateOut.model_validate(rate) if rate else None
    return out_schema(**data)


def _register_master(kind: str, segment: str, in_schema, out_schema, rate_schema) -> None:
    def list_(ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
        return [_out(db, ctx, kind, o, out_schema) for o in service.list_masters(db, ctx, kind)]

    def create(
        data: in_schema,
        ctx: AuthContext = Depends(require("masters:write")),  # type: ignore[valid-type]
        db: Session = Depends(get_db),
    ):
        obj = service.create_master(db, ctx, kind, data.model_dump())  # type: ignore[attr-defined]
        db.commit()
        return _out(db, ctx, kind, obj, out_schema)

    def update(
        master_id: uuid.UUID,
        data: in_schema,
        ctx: AuthContext = Depends(require("masters:write")),  # type: ignore[valid-type]
        db: Session = Depends(get_db),
    ):
        obj = service.update_master(db, ctx, kind, master_id, data.model_dump())  # type: ignore[attr-defined]
        db.commit()
        return _out(db, ctx, kind, obj, out_schema)

    def delete(
        master_id: uuid.UUID, ctx: AuthContext = Depends(require("masters:write")), db: Session = Depends(get_db)
    ) -> Response:
        service.delete_master(db, ctx, kind, master_id)
        db.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    router.add_api_route(f"/{segment}", list_, methods=["GET"], response_model=list[out_schema], name=f"list_{kind}")
    router.add_api_route(
        f"/{segment}", create, methods=["POST"], response_model=out_schema, status_code=201, name=f"create_{kind}"
    )
    router.add_api_route(
        f"/{segment}/{{master_id}}", update, methods=["PUT"], response_model=out_schema, name=f"update_{kind}"
    )
    router.add_api_route(
        f"/{segment}/{{master_id}}", delete, methods=["DELETE"], status_code=204, name=f"delete_{kind}"
    )

    if rate_schema is None:
        return

    def rates(master_id: uuid.UUID, ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
        return [RateOut.model_validate(r) for r in service.rate_history(db, ctx, kind, master_id)]

    def add_rate(
        master_id: uuid.UUID,
        data: rate_schema,
        ctx: AuthContext = Depends(require("masters:write")),  # type: ignore[valid-type]
        db: Session = Depends(get_db),
    ):
        rate = service.add_rate(db, ctx, kind, master_id, data.model_dump())  # type: ignore[attr-defined]
        db.commit()
        return RateOut.model_validate(rate)

    router.add_api_route(
        f"/{segment}/{{master_id}}/rates", rates, methods=["GET"], response_model=list[RateOut], name=f"rates_{kind}"
    )
    router.add_api_route(
        f"/{segment}/{{master_id}}/rates",
        add_rate,
        methods=["POST"],
        response_model=RateOut,
        status_code=201,
        name=f"add_rate_{kind}",
    )


for _kind, (_segment, _in, _out_schema, _rate) in MASTER_ROUTES.items():
    _register_master(_kind, _segment, _in, _out_schema, _rate)


# ── Estimates ───────────────────────────────────────────────────────────────
def _estimate_out(db: Session, e: CostEstimate) -> EstimateOut:
    ids = {i for i in (e.created_by, e.approved_by) if i}
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()) if ids else {}
    return EstimateOut(
        id=e.id,
        rfq_id=e.rfq_id,
        version=e.version,
        status=e.status,
        quantities=e.quantities,
        inputs=e.inputs,
        result=e.result,
        engine_version=e.engine_version,
        notes=e.notes,
        created_by_name=names.get(e.created_by),
        approved_by_name=names.get(e.approved_by),
        approved_at=e.approved_at,
        created_at=e.created_at,
    )


@router.post("/rfqs/{rfq_id}/estimates/preview")
def preview_estimate(
    rfq_id: uuid.UUID,
    data: EstimateRequest,
    ctx: AuthContext = Depends(require("rfq:write")),
    db: Session = Depends(get_db),
):
    from app.modules.rfqs.service import get_rfq

    get_rfq(db, ctx, rfq_id)
    inputs, result = service.calculate(db, ctx, data)
    return {"inputs": inputs, "result": result}


@router.post("/rfqs/{rfq_id}/estimates", response_model=EstimateOut, status_code=201)
def save_estimate(
    rfq_id: uuid.UUID,
    data: EstimateRequest,
    ctx: AuthContext = Depends(require("rfq:write")),
    db: Session = Depends(get_db),
):
    estimate = service.save_estimate(db, ctx, rfq_id, data)
    db.commit()
    return _estimate_out(db, estimate)


@router.get("/rfqs/{rfq_id}/estimates", response_model=list[EstimateOut])
def list_estimates(rfq_id: uuid.UUID, ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
    return [_estimate_out(db, e) for e in service.list_estimates(db, ctx, rfq_id)]


@router.get("/estimates/compare")
def compare_estimates(
    a: uuid.UUID = Query(...),
    b: uuid.UUID = Query(...),
    ctx: AuthContext = Depends(require("rfq:read")),
    db: Session = Depends(get_db),
):
    return service.compare(service.get_estimate(db, ctx, a), service.get_estimate(db, ctx, b))


@router.get("/estimates/{estimate_id}", response_model=EstimateOut)
def get_estimate(
    estimate_id: uuid.UUID, ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)
):
    return _estimate_out(db, service.get_estimate(db, ctx, estimate_id))


@router.post("/estimates/{estimate_id}/approve", response_model=EstimateOut)
def approve_estimate(
    estimate_id: uuid.UUID, ctx: AuthContext = Depends(require("engineering:approve")), db: Session = Depends(get_db)
):
    estimate = service.approve(db, ctx, estimate_id)
    db.commit()
    return _estimate_out(db, estimate)
