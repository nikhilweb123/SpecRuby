import logging
import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai.extract import render_page_png
from app.core.errors import AppError
from app.core.storage import get_storage
from app.db.session import get_db
from app.modules.analysis import service
from app.modules.analysis.models import AnalysisFinding, AnalysisJob, PartCharacteristic
from app.modules.documents.service import get_document
from app.modules.identity.deps import AuthContext, require
from app.modules.identity.models import User

logger = logging.getLogger(__name__)
router = APIRouter(tags=["analysis"])

CHARACTERISTIC_TYPES = Literal[
    "linear_dim",
    "diameter",
    "radius",
    "angle",
    "thread",
    "surface_finish",
    "gdt",
    "material",
    "heat_treatment",
    "hardness",
    "coating",
    "envelope",
    "mass",
    "note",
    "general_tolerance",
]


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    progress_pct: int
    document_ids: list[uuid.UUID]
    methods: list[str]
    warnings: list[str]
    error_code: str | None
    error_message: str | None
    credits_charged: int
    created_at: datetime
    finished_at: datetime | None


class CharacteristicOut(BaseModel):
    id: uuid.UUID
    rfq_id: uuid.UUID
    characteristic_type: str
    label: str
    nominal_value: str | None
    unit: str | None
    upper_tol: str | None
    lower_tol: str | None
    fit_code: str | None
    text_value: str | None
    is_critical: bool
    provenance: str
    method: str
    source_document_id: uuid.UUID | None
    page: int | None
    bbox: list[float] | None
    raw_text: str | None
    confidence: float
    review_status: str
    reviewed_by: str | None
    supersedes_id: uuid.UUID | None


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rfq_id: uuid.UUID
    finding_type: str
    severity: str
    field: str
    message: str
    suggested_clarification: str
    status: str
    resolution_note: str | None


class AnalysisOut(BaseModel):
    run: JobOut | None
    characteristics: list[CharacteristicOut]
    findings: list[FindingOut]


class StartAnalysis(BaseModel):
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)


class CharacteristicIn(BaseModel):
    characteristic_type: CHARACTERISTIC_TYPES
    label: str = Field(min_length=1, max_length=120)
    nominal_value: str | None = Field(default=None, max_length=60)
    unit: str | None = Field(default=None, max_length=20)
    upper_tol: str | None = Field(default=None, max_length=20)
    lower_tol: str | None = Field(default=None, max_length=20)
    fit_code: str | None = Field(default=None, max_length=10)
    text_value: str | None = Field(default=None, max_length=500)
    is_critical: bool = False

    @model_validator(mode="after")
    def check(self) -> "CharacteristicIn":
        if not (self.nominal_value or self.text_value):
            raise ValueError("Enter a value or a text specification")
        if (self.upper_tol is None) != (self.lower_tol is None):
            raise ValueError("Enter both tolerance limits or neither")
        for name in ("upper_tol", "lower_tol"):
            value = getattr(self, name)
            if value is not None:
                try:
                    float(value)
                except ValueError as exc:
                    raise ValueError(f"{name} must be a number") from exc
        return self


class FindingResolve(BaseModel):
    status: Literal["resolved", "waived"]
    note: str = Field(min_length=3, max_length=1000)


def _names(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()) if ids else {}


def _char_out(c: PartCharacteristic, names: dict[uuid.UUID, str]) -> CharacteristicOut:
    return CharacteristicOut(
        id=c.id,
        rfq_id=c.rfq_id,
        characteristic_type=c.characteristic_type,
        label=c.label,
        nominal_value=c.nominal_value,
        unit=c.unit,
        upper_tol=c.upper_tol,
        lower_tol=c.lower_tol,
        fit_code=c.fit_code,
        text_value=c.text_value,
        is_critical=c.is_critical,
        provenance=c.provenance,
        method=c.method,
        source_document_id=c.source_document_id,
        page=c.page,
        bbox=c.bbox,
        raw_text=c.raw_text,
        confidence=c.confidence,
        review_status=c.review_status,
        reviewed_by=names.get(c.reviewed_by) if c.reviewed_by else None,
        supersedes_id=c.supersedes_id,
    )


@router.post("/rfqs/{rfq_id}/analysis", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def start_analysis(
    rfq_id: uuid.UUID,
    data: StartAnalysis,
    ctx: AuthContext = Depends(require("rfq:write")),
    db: Session = Depends(get_db),
) -> AnalysisJob:
    from app.modules.analysis.tasks import run_drawing_analysis

    job = service.start_job(db, ctx, rfq_id, data.document_ids)
    db.commit()  # the worker must see the job before it starts
    try:
        run_drawing_analysis.delay(str(job.id))
    except Exception as exc:  # broker errors come in many types; the charge must never be left behind
        logger.exception("could not queue analysis job")
        service.abandon_unqueued(db, job.id)
        raise AppError(
            "The analysis service is unavailable. You have not been charged.",
            code="QUEUE_UNAVAILABLE",
            status_code=503,
        ) from exc
    db.refresh(job)
    return job


@router.get("/rfqs/{rfq_id}/analysis", response_model=AnalysisOut)
def get_analysis(rfq_id: uuid.UUID, ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
    chars = service.list_characteristics(db, ctx, rfq_id)
    names = _names(db, {c.reviewed_by for c in chars})
    job = service.latest_job(db, ctx, rfq_id)
    return AnalysisOut(
        run=JobOut.model_validate(job) if job else None,
        characteristics=[_char_out(c, names) for c in chars],
        findings=[FindingOut.model_validate(f) for f in service.list_findings(db, ctx, rfq_id)],
    )


@router.get("/analysis-jobs/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
    return service.get_job(db, ctx, job_id)


@router.post("/rfqs/{rfq_id}/characteristics", response_model=CharacteristicOut, status_code=status.HTTP_201_CREATED)
def add_characteristic(
    rfq_id: uuid.UUID,
    data: CharacteristicIn,
    ctx: AuthContext = Depends(require("analysis:review")),
    db: Session = Depends(get_db),
):
    c = service.add_manual(db, ctx, rfq_id, data.model_dump())
    db.commit()
    return _char_out(c, {ctx.user.id: ctx.user.full_name})


@router.patch("/characteristics/{cid}", response_model=CharacteristicOut)
def correct_characteristic(
    cid: uuid.UUID,
    data: CharacteristicIn,
    ctx: AuthContext = Depends(require("analysis:review")),
    db: Session = Depends(get_db),
):
    c = service.correct(db, ctx, cid, data.model_dump())
    db.commit()
    return _char_out(c, {ctx.user.id: ctx.user.full_name})


@router.post("/characteristics/{cid}/confirm", response_model=CharacteristicOut)
def confirm_characteristic(
    cid: uuid.UUID, ctx: AuthContext = Depends(require("analysis:review")), db: Session = Depends(get_db)
):
    c = service.confirm(db, ctx, cid)
    db.commit()
    return _char_out(c, {ctx.user.id: ctx.user.full_name})


@router.post("/characteristics/{cid}/reject", response_model=CharacteristicOut)
def reject_characteristic(
    cid: uuid.UUID, ctx: AuthContext = Depends(require("analysis:review")), db: Session = Depends(get_db)
):
    c = service.reject(db, ctx, cid)
    db.commit()
    return _char_out(c, {ctx.user.id: ctx.user.full_name})


@router.patch("/findings/{fid}", response_model=FindingOut)
def resolve_finding(
    fid: uuid.UUID,
    data: FindingResolve,
    ctx: AuthContext = Depends(require("analysis:review")),
    db: Session = Depends(get_db),
) -> AnalysisFinding:
    f = service.resolve_finding(db, ctx, fid, data.status, data.note.strip())
    db.commit()
    return f


@router.get("/documents/{document_id}/pages/{page}/image")
def page_image(
    document_id: uuid.UUID, page: int, ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)
) -> Response:
    document = get_document(db, ctx, document_id)
    try:
        png = render_page_png(document.detected_type, get_storage().get(document.object_key), page)
    except (IndexError, ValueError) as exc:
        raise AppError(str(exc), code="NO_PREVIEW", status_code=404) from exc
    except RuntimeError as exc:  # PyMuPDF's errors for damaged files
        raise AppError("This document can't be previewed", code="NO_PREVIEW", status_code=404) from exc
    return Response(
        content=png,
        media_type="image/png",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )
