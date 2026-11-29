"""Drawing analysis jobs and engineering review. Every query is scoped to ctx.org_id."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ai.gaps import find_gaps
from ai.pipeline import ANALYSABLE_TYPES, analyse_document
from ai.types import ExtractedValue
from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.storage import get_storage
from app.modules.analysis.models import AnalysisFinding, AnalysisJob, ExtractedTextSpan, PartCharacteristic
from app.modules.audit.service import record
from app.modules.documents.models import Document
from app.modules.identity.deps import AuthContext
from app.modules.rfqs.service import get_rfq
from app.modules.subscriptions.service import add_credits, credit_balance, ensure_active, lock_limits

logger = logging.getLogger(__name__)
ANALYSABLE_KINDS = ("drawing_pdf", "drawing_image", "dxf")
REVIEWED = ("confirmed", "corrected")


class InsufficientCreditsError(AppError):
    status_code = 402
    code = "INSUFFICIENT_CREDITS"


def _now() -> datetime:
    return datetime.now(UTC)


# ── Jobs ────────────────────────────────────────────────────────────────────
def start_job(db: Session, ctx: AuthContext, rfq_id: uuid.UUID, document_ids: list[uuid.UUID] | None) -> AnalysisJob:
    lock_limits(db, ctx.org_id)  # held until commit, so the balance check and the debit can't interleave
    ensure_active(db, ctx.org_id)
    rfq = get_rfq(db, ctx, rfq_id, lock=True)
    cutoff = _now() - timedelta(minutes=get_settings().analysis_job_timeout_minutes)
    for active in db.scalars(
        select(AnalysisJob)
        .where(
            AnalysisJob.rfq_id == rfq.id,
            AnalysisJob.organization_id == ctx.org_id,
            AnalysisJob.status.in_(("queued", "running")),
        )
        .with_for_update()
    ):
        if (active.started_at or active.created_at) > cutoff:
            raise ConflictError("An analysis is already running for this RFQ", code="ANALYSIS_RUNNING")
        fail_job(db, active, "ANALYSIS_TIMED_OUT", "The analysis did not finish in time")
    query = select(Document).where(
        Document.organization_id == ctx.org_id, Document.rfq_id == rfq.id, Document.deleted_at.is_(None)
    )
    if document_ids:
        docs = list(db.scalars(query.where(Document.id.in_(document_ids))))
        if len(docs) != len(set(document_ids)):
            raise NotFoundError("Document not found", code="DOCUMENT_NOT_FOUND")
        unsupported = [d.original_filename for d in docs if d.detected_type not in ANALYSABLE_TYPES]
        if unsupported:
            raise AppError(
                f"These files can't be analysed yet: {', '.join(unsupported)}", code="NOT_ANALYSABLE", status_code=422
            )
    else:
        docs = list(
            db.scalars(query.where(Document.kind.in_(ANALYSABLE_KINDS), Document.detected_type.in_(ANALYSABLE_TYPES)))
        )
        if not docs:
            raise AppError("Upload a drawing (PDF, image or DXF) first", code="NO_DRAWINGS", status_code=422)

    cost = get_settings().analysis_credits_per_document * len(docs)
    if cost and credit_balance(db, ctx.org_id) < cost:
        raise InsufficientCreditsError(f"Analysing {len(docs)} document(s) needs {cost} credits")
    job = AnalysisJob(
        organization_id=ctx.org_id,
        rfq_id=rfq.id,
        document_ids=[d.id for d in docs],
        status="queued",
        credits_charged=cost,
        requested_by=ctx.user.id,
        methods=[],
        warnings=[],
    )
    db.add(job)
    db.flush()
    if cost:
        add_credits(
            db,
            ctx.org_id,
            -cost,
            "analysis",
            f"Drawing analysis – {rfq.rfq_number} ({len(docs)} document(s))",
            ctx.user.id,
        )
    record(
        db,
        ctx,
        action="analyse",
        entity_type="rfq",
        entity_id=rfq.id,
        entity_label=rfq.rfq_number,
        detail=f"Drawing analysis requested for {len(docs)} document(s), {cost} credits",
    )
    return job


def run_job(db: Session, job_id: uuid.UUID) -> None:
    """Executed by the worker. Idempotent: only a queued job runs."""
    job = db.scalar(select(AnalysisJob).where(AnalysisJob.id == job_id).with_for_update())
    if job is None or job.status != "queued":
        return
    job.status, job.started_at = "running", _now()
    db.commit()
    try:
        _execute(db, job)
        job.status, job.progress_pct, job.finished_at = "succeeded", 100, _now()
        record(
            db,
            None,
            action="analyse",
            entity_type="rfq",
            entity_id=job.rfq_id,
            organization_id=job.organization_id,
            entity_label="Drawing analysis",
            detail=f"Analysis finished: methods {', '.join(job.methods) or '—'}",
        )
        db.commit()
    except Exception as exc:  # report, refund, never leave a job stuck in "running"
        db.rollback()
        job = db.get(AnalysisJob, job_id)
        assert job is not None
        logger.exception("analysis job failed", extra={"path": str(job_id)})
        if job.status != "running":
            return  # already failed (and refunded) as timed out
        fail_job(
            db,
            job,
            "ANALYSIS_FAILED" if not isinstance(exc, ValueError) else "UNREADABLE_DOCUMENT",
            str(exc) if isinstance(exc, ValueError) else "The analysis failed unexpectedly",
        )
        db.commit()


def fail_job(db: Session, job: AnalysisJob, code: str, message: str) -> None:
    """Mark a job failed and refund its credits. Callers make sure it is still queued or running."""
    job.status, job.finished_at = "failed", _now()
    job.error_code, job.error_message = code, message[:500]
    if job.credits_charged:
        add_credits(db, job.organization_id, job.credits_charged, "refund", "Refund: drawing analysis failed", None)
    record(
        db,
        None,
        action="analyse",
        entity_type="rfq",
        entity_id=job.rfq_id,
        organization_id=job.organization_id,
        entity_label="Drawing analysis",
        detail=f"Analysis failed: {job.error_message}",
    )


def abandon_unqueued(db: Session, job_id: uuid.UUID) -> None:
    """The task could not be handed to the worker queue."""
    job = db.scalar(select(AnalysisJob).where(AnalysisJob.id == job_id).with_for_update())
    if job is not None and job.status == "queued":
        fail_job(db, job, "QUEUE_UNAVAILABLE", "The analysis service is unavailable")
        db.commit()


def _execute(db: Session, job: AnalysisJob) -> None:
    storage = get_storage()
    docs = list(
        db.scalars(
            select(Document).where(Document.id.in_(job.document_ids), Document.organization_id == job.organization_id)
        )
    )
    # A re-run replaces unreviewed machine readings and open machine findings; reviewed work is kept.
    db.execute(
        delete(PartCharacteristic).where(
            PartCharacteristic.rfq_id == job.rfq_id,
            PartCharacteristic.organization_id == job.organization_id,
            PartCharacteristic.review_status == "pending",
            PartCharacteristic.provenance.in_(("extracted", "inferred")),
        )
    )
    db.execute(
        delete(AnalysisFinding).where(
            AnalysisFinding.rfq_id == job.rfq_id,
            AnalysisFinding.status == "open",
            AnalysisFinding.organization_id == job.organization_id,
        )
    )
    reviewed = list(
        db.scalars(
            select(PartCharacteristic).where(
                PartCharacteristic.rfq_id == job.rfq_id,
                PartCharacteristic.organization_id == job.organization_id,
                PartCharacteristic.review_status.in_(REVIEWED + ("rejected",)),
            )
        )
    )
    already = {(c.source_document_id, c.raw_text, c.characteristic_type) for c in reviewed}
    known_types = frozenset(c.characteristic_type for c in reviewed if c.review_status == "confirmed")

    all_values: list[ExtractedValue] = []
    methods: set[str] = set()
    warnings: list[str] = []
    text_found = False
    pages = 0
    for index, doc in enumerate(docs):
        result = analyse_document(doc.detected_type, storage.get(doc.object_key))
        methods.update(result.methods)
        warnings.extend(f"{doc.original_filename}: {w}" for w in result.warnings)
        pages += result.page_count
        text_found = text_found or bool(result.spans)
        span_ids: dict[int, uuid.UUID] = {}
        for span in result.spans:
            row = ExtractedTextSpan(
                organization_id=job.organization_id,
                job_id=job.id,
                document_id=doc.id,
                page=span.page,
                bbox=list(span.bbox),
                text=span.text[:2000],
                method=span.method,
                confidence=span.confidence,
            )
            db.add(row)
            db.flush()
            span_ids[id(span)] = row.id
        for value in result.values:
            if (doc.id, value.raw_text, value.characteristic_type) in already:
                continue  # an engineer already reviewed this exact reading
            all_values.append(value)
            db.add(
                PartCharacteristic(
                    organization_id=job.organization_id,
                    rfq_id=job.rfq_id,
                    job_id=job.id,
                    characteristic_type=value.characteristic_type,
                    label=value.label,
                    nominal_value=value.nominal_value,
                    unit=value.unit,
                    upper_tol=value.upper_tol,
                    lower_tol=value.lower_tol,
                    fit_code=value.fit_code,
                    text_value=value.text_value,
                    is_critical=value.is_critical,
                    provenance="inferred" if value.inferred else "extracted",
                    method=value.span.method,
                    source_document_id=doc.id,
                    source_span_id=span_ids.get(id(value.span)),
                    page=value.span.page,
                    bbox=list(value.span.bbox),
                    raw_text=value.raw_text[:500],
                    confidence=value.confidence,
                )
            )
        job.progress_pct = int((index + 1) / len(docs) * 90)
    for f in find_gaps(all_values, text_found or bool(reviewed), pages, known_types):
        db.add(
            AnalysisFinding(
                organization_id=job.organization_id,
                rfq_id=job.rfq_id,
                job_id=job.id,
                finding_type=f.finding_type,
                severity=f.severity,
                field=f.field,
                message=f.message,
                suggested_clarification=f.suggested_clarification,
                evidence=f.evidence,
            )
        )
    job.methods, job.warnings = sorted(methods), warnings[:20]


def latest_job(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> AnalysisJob | None:
    return db.scalar(
        select(AnalysisJob)
        .where(AnalysisJob.rfq_id == rfq_id, AnalysisJob.organization_id == ctx.org_id)
        .order_by(AnalysisJob.created_at.desc())
        .limit(1)
    )


def get_job(db: Session, ctx: AuthContext, job_id: uuid.UUID) -> AnalysisJob:
    job = db.scalar(select(AnalysisJob).where(AnalysisJob.id == job_id, AnalysisJob.organization_id == ctx.org_id))
    if job is None:
        raise NotFoundError("Analysis job not found")
    return job


# ── Review ──────────────────────────────────────────────────────────────────
def list_characteristics(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> list[PartCharacteristic]:
    get_rfq(db, ctx, rfq_id)
    return list(
        db.scalars(
            select(PartCharacteristic)
            .where(PartCharacteristic.rfq_id == rfq_id, PartCharacteristic.organization_id == ctx.org_id)
            .order_by(PartCharacteristic.created_at, PartCharacteristic.page, PartCharacteristic.label)
        )
    )


def list_findings(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> list[AnalysisFinding]:
    get_rfq(db, ctx, rfq_id)
    return list(
        db.scalars(
            select(AnalysisFinding)
            .where(AnalysisFinding.rfq_id == rfq_id, AnalysisFinding.organization_id == ctx.org_id)
            .order_by(AnalysisFinding.created_at)
        )
    )


def _characteristic(db: Session, ctx: AuthContext, cid: uuid.UUID, lock: bool = True) -> PartCharacteristic:
    query = select(PartCharacteristic).where(
        PartCharacteristic.id == cid, PartCharacteristic.organization_id == ctx.org_id
    )
    c = db.scalar(query.with_for_update() if lock else query)
    if c is None:
        raise NotFoundError("Characteristic not found")
    return c


def _label(db: Session, ctx: AuthContext, c: PartCharacteristic) -> str:
    return get_rfq(db, ctx, c.rfq_id).rfq_number


def confirm(db: Session, ctx: AuthContext, cid: uuid.UUID) -> PartCharacteristic:
    c = _characteristic(db, ctx, cid)
    if c.review_status != "pending":
        raise ConflictError(f"This value is already {c.review_status}", code="ALREADY_REVIEWED")
    c.review_status, c.reviewed_by, c.reviewed_at = "confirmed", ctx.user.id, _now()
    if c.provenance in ("extracted", "inferred"):
        c.provenance = "user_confirmed"
    record(
        db,
        ctx,
        action="confirm",
        entity_type="characteristic",
        entity_id=c.id,
        entity_label=_label(db, ctx, c),
        detail=f"Confirmed {c.label}: {c.raw_text or c.text_value or c.nominal_value}",
    )
    return c


def reject(db: Session, ctx: AuthContext, cid: uuid.UUID) -> PartCharacteristic:
    c = _characteristic(db, ctx, cid)
    if c.review_status != "pending":
        raise ConflictError(f"This value is already {c.review_status}", code="ALREADY_REVIEWED")
    c.review_status, c.reviewed_by, c.reviewed_at = "rejected", ctx.user.id, _now()
    record(
        db,
        ctx,
        action="reject",
        entity_type="characteristic",
        entity_id=c.id,
        entity_label=_label(db, ctx, c),
        detail=f"Rejected reading “{c.raw_text}”",
    )
    return c


VALUE_FIELDS = (
    "characteristic_type",
    "label",
    "nominal_value",
    "unit",
    "upper_tol",
    "lower_tol",
    "fit_code",
    "text_value",
    "is_critical",
)


def correct(db: Session, ctx: AuthContext, cid: uuid.UUID, values: dict) -> PartCharacteristic:
    """The original row is kept (status corrected); a new user_confirmed row supersedes it."""
    original = _characteristic(db, ctx, cid)
    if original.review_status not in ("pending", "confirmed"):
        raise ConflictError(f"A {original.review_status} value can't be corrected", code="ALREADY_REVIEWED")
    original.review_status, original.reviewed_by, original.reviewed_at = "corrected", ctx.user.id, _now()
    new = PartCharacteristic(
        organization_id=ctx.org_id,
        rfq_id=original.rfq_id,
        job_id=original.job_id,
        provenance="user_confirmed",
        method="manual",
        source_document_id=original.source_document_id,
        source_span_id=original.source_span_id,
        page=original.page,
        bbox=original.bbox,
        raw_text=original.raw_text,
        confidence=1.0,
        review_status="confirmed",
        reviewed_by=ctx.user.id,
        reviewed_at=_now(),
        supersedes_id=original.id,
        **values,
    )
    db.add(new)
    db.flush()
    record(
        db,
        ctx,
        action="correct",
        entity_type="characteristic",
        entity_id=new.id,
        entity_label=_label(db, ctx, new),
        detail=f"Corrected {original.label}",
        before={k: getattr(original, k) for k in VALUE_FIELDS},
        after={k: getattr(new, k) for k in VALUE_FIELDS},
    )
    return new


def add_manual(db: Session, ctx: AuthContext, rfq_id: uuid.UUID, values: dict) -> PartCharacteristic:
    rfq = get_rfq(db, ctx, rfq_id)
    c = PartCharacteristic(
        organization_id=ctx.org_id,
        rfq_id=rfq.id,
        provenance="user_entered",
        method="manual",
        confidence=1.0,
        review_status="confirmed",
        reviewed_by=ctx.user.id,
        reviewed_at=_now(),
        **values,
    )
    db.add(c)
    db.flush()
    record(
        db,
        ctx,
        action="create",
        entity_type="characteristic",
        entity_id=c.id,
        entity_label=rfq.rfq_number,
        detail=f"Entered {c.label} manually",
    )
    return c


def resolve_finding(db: Session, ctx: AuthContext, fid: uuid.UUID, status: str, note: str) -> AnalysisFinding:
    f = db.scalar(
        select(AnalysisFinding)
        .where(AnalysisFinding.id == fid, AnalysisFinding.organization_id == ctx.org_id)
        .with_for_update()
    )
    if f is None:
        raise NotFoundError("Finding not found")
    if f.status != "open":
        raise ConflictError(f"This finding is already {f.status}", code="ALREADY_CLOSED")
    f.status, f.resolution_note, f.resolved_by = status, note, ctx.user.id
    record(
        db,
        ctx,
        action=status,
        entity_type="finding",
        entity_id=f.id,
        entity_label=get_rfq(db, ctx, f.rfq_id).rfq_number,
        detail=f"{status.title()}: {f.message} — {note}",
    )
    return f
