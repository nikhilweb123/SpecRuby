import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.engineering import service
from app.modules.engineering.models import FeasibilityReport, ProcessPlan, QualityPlan, VaveProposal
from app.modules.engineering.schemas import (
    ApproveIn,
    DecisionIn,
    FeasibilityOut,
    PlanOut,
    PlanUpdate,
    QualityOut,
    QualityUpdate,
    ResourcesOut,
    VaveOut,
)
from app.modules.identity.deps import AuthContext, require
from app.modules.identity.models import User

router = APIRouter(tags=["engineering"])
READ, WRITE, APPROVE = require("rfq:read"), require("rfq:write"), require("engineering:approve")


def _names(db: Session, *ids) -> dict:
    wanted = {i for i in ids if i}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(wanted))).all()) if wanted else {}


def _doc(db: Session, d) -> dict:
    names = _names(db, d.created_by, d.approved_by)
    return {
        "id": d.id,
        "rfq_id": d.rfq_id,
        "version": d.version,
        "status": d.status,
        "assumptions": d.assumptions,
        "risks": d.risks,
        "created_by_name": names.get(d.created_by),
        "approved_by_name": names.get(d.approved_by),
        "approved_at": d.approved_at,
        "approval_note": d.approval_note,
        "created_at": d.created_at,
    }


def _plan(db: Session, p: ProcessPlan) -> PlanOut:
    return PlanOut(**_doc(db, p), operations=p.operations, notes=p.notes)


def _report(db: Session, ctx: AuthContext, r: FeasibilityReport) -> FeasibilityOut:
    return FeasibilityOut(
        **_doc(db, r),
        plan_id=r.plan_id,
        plan_version=r.plan_version,
        verdict=r.verdict,
        items=r.items,
        requirements=r.requirements,
        machines=r.machines,
        characteristic_ids=r.characteristic_ids,
        engine_version=r.engine_version,
        is_current=service.is_current_report(db, ctx, r),
    )


def _quality(db: Session, q: QualityPlan) -> QualityOut:
    return QualityOut(**_doc(db, q), items=q.items)


def _vave(db: Session, p: VaveProposal) -> VaveOut:
    names = _names(db, p.decided_by)
    return VaveOut(
        **{k: getattr(p, k) for k in VaveOut.model_fields if k != "decided_by_name"},
        decided_by_name=names.get(p.decided_by),
    )


# ── Process plans ───────────────────────────────────────────────────────────
@router.get("/rfqs/{rfq_id}/process-plans", response_model=list[PlanOut])
def list_plans(rfq_id: uuid.UUID, ctx: AuthContext = Depends(READ), db: Session = Depends(get_db)):
    return [_plan(db, p) for p in service.list_plans(db, ctx, rfq_id)]


@router.post("/rfqs/{rfq_id}/process-plans/generate", response_model=PlanOut, status_code=201)
def generate_plan(rfq_id: uuid.UUID, ctx: AuthContext = Depends(WRITE), db: Session = Depends(get_db)):
    plan = service.generate_plan(db, ctx, rfq_id)
    db.commit()
    return _plan(db, plan)


@router.get("/process-plans/{plan_id}", response_model=PlanOut)
def get_plan(plan_id: uuid.UUID, ctx: AuthContext = Depends(READ), db: Session = Depends(get_db)):
    return _plan(db, service.get_plan(db, ctx, plan_id))


@router.put("/process-plans/{plan_id}", response_model=PlanOut)
def update_plan(plan_id: uuid.UUID, data: PlanUpdate, ctx: AuthContext = Depends(WRITE), db: Session = Depends(get_db)):
    plan = service.update_plan(db, ctx, plan_id, data)
    db.commit()
    return _plan(db, plan)


@router.post("/process-plans/{plan_id}/revise", response_model=PlanOut, status_code=201)
def revise_plan(plan_id: uuid.UUID, ctx: AuthContext = Depends(WRITE), db: Session = Depends(get_db)):
    plan = service.revise(db, ctx, ProcessPlan, plan_id, "process_plan")
    db.commit()
    return _plan(db, plan)


@router.post("/process-plans/{plan_id}/approve", response_model=PlanOut)
def approve_plan(
    plan_id: uuid.UUID, data: ApproveIn, ctx: AuthContext = Depends(APPROVE), db: Session = Depends(get_db)
):
    plan = service.approve_plan(db, ctx, plan_id, data.note)
    db.commit()
    return _plan(db, plan)


@router.get("/process-plans/{plan_id}/resources", response_model=ResourcesOut)
def plan_resources(plan_id: uuid.UUID, ctx: AuthContext = Depends(READ), db: Session = Depends(get_db)):
    return service.plan_resources(db, ctx, plan_id)


# ── Feasibility ─────────────────────────────────────────────────────────────
@router.get("/rfqs/{rfq_id}/feasibility", response_model=list[FeasibilityOut])
def list_feasibility(rfq_id: uuid.UUID, ctx: AuthContext = Depends(READ), db: Session = Depends(get_db)):
    return [_report(db, ctx, r) for r in service.list_feasibility(db, ctx, rfq_id)]


@router.post("/rfqs/{rfq_id}/feasibility", response_model=FeasibilityOut, status_code=201)
def run_feasibility(rfq_id: uuid.UUID, ctx: AuthContext = Depends(WRITE), db: Session = Depends(get_db)):
    report = service.run_feasibility(db, ctx, rfq_id)
    db.commit()
    return _report(db, ctx, report)


@router.post("/feasibility/{report_id}/approve", response_model=FeasibilityOut)
def approve_feasibility(
    report_id: uuid.UUID, data: ApproveIn, ctx: AuthContext = Depends(APPROVE), db: Session = Depends(get_db)
):
    report = service.approve_feasibility(db, ctx, report_id, data.note)
    db.commit()
    return _report(db, ctx, report)


# ── Quality plans ───────────────────────────────────────────────────────────
@router.get("/rfqs/{rfq_id}/quality-plans", response_model=list[QualityOut])
def list_quality(rfq_id: uuid.UUID, ctx: AuthContext = Depends(READ), db: Session = Depends(get_db)):
    return [_quality(db, q) for q in service.list_quality(db, ctx, rfq_id)]


@router.post("/rfqs/{rfq_id}/quality-plans/generate", response_model=QualityOut, status_code=201)
def generate_quality(rfq_id: uuid.UUID, ctx: AuthContext = Depends(WRITE), db: Session = Depends(get_db)):
    plan = service.generate_quality(db, ctx, rfq_id)
    db.commit()
    return _quality(db, plan)


@router.put("/quality-plans/{plan_id}", response_model=QualityOut)
def update_quality(
    plan_id: uuid.UUID, data: QualityUpdate, ctx: AuthContext = Depends(WRITE), db: Session = Depends(get_db)
):
    plan = service.update_quality(db, ctx, plan_id, data)
    db.commit()
    return _quality(db, plan)


@router.post("/quality-plans/{plan_id}/revise", response_model=QualityOut, status_code=201)
def revise_quality(plan_id: uuid.UUID, ctx: AuthContext = Depends(WRITE), db: Session = Depends(get_db)):
    plan = service.revise(db, ctx, QualityPlan, plan_id, "quality_plan")
    db.commit()
    return _quality(db, plan)


@router.post("/quality-plans/{plan_id}/approve", response_model=QualityOut)
def approve_quality(
    plan_id: uuid.UUID, data: ApproveIn, ctx: AuthContext = Depends(APPROVE), db: Session = Depends(get_db)
):
    plan = service.approve_quality(db, ctx, plan_id, data.note)
    db.commit()
    return _quality(db, plan)


# ── VA/VE ───────────────────────────────────────────────────────────────────
@router.get("/rfqs/{rfq_id}/vave", response_model=list[VaveOut])
def list_vave(rfq_id: uuid.UUID, ctx: AuthContext = Depends(READ), db: Session = Depends(get_db)):
    return [_vave(db, p) for p in service.list_vave(db, ctx, rfq_id)]


@router.post("/rfqs/{rfq_id}/vave/generate", response_model=list[VaveOut], status_code=201)
def generate_vave(rfq_id: uuid.UUID, ctx: AuthContext = Depends(WRITE), db: Session = Depends(get_db)):
    created = service.generate_vave(db, ctx, rfq_id)
    db.commit()
    return [_vave(db, p) for p in created]


@router.post("/vave/{proposal_id}/decide", response_model=VaveOut)
def decide_vave(
    proposal_id: uuid.UUID, data: DecisionIn, ctx: AuthContext = Depends(APPROVE), db: Session = Depends(get_db)
):
    p = service.decide_vave(db, ctx, proposal_id, data.decision, data.note)
    db.commit()
    return _vave(db, p)
