import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

PROVENANCE = ("extracted", "inferred", "calculated", "user_entered", "user_confirmed")
REVIEW = ("pending", "confirmed", "corrected", "rejected")


class AnalysisJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "analysis_jobs"

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    rfq_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    document_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    progress_pct: Mapped[int] = mapped_column(Integer, default=0)
    methods: Mapped[list[str]] = mapped_column(ARRAY(String(40)), default=list)
    warnings: Mapped[list[str]] = mapped_column(ARRAY(String(300)), default=list)
    error_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    credits_charged: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    __table_args__ = (CheckConstraint("status IN ('queued','running','succeeded','failed')", name="status"),)


class ExtractedTextSpan(UUIDPrimaryKeyMixin, Base):
    """Every line/word read from a document, with its position: the evidence behind each characteristic."""

    __tablename__ = "extracted_text_spans"

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_jobs.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page: Mapped[int] = mapped_column(Integer)
    bbox: Mapped[list[float]] = mapped_column(ARRAY(Float))  # normalised 0..1, top-left origin
    text: Mapped[str] = mapped_column(Text)
    method: Mapped[str] = mapped_column(String(20))
    confidence: Mapped[float] = mapped_column(Float)


class PartCharacteristic(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A manufacturing fact about the part. Never overwritten: corrections add a row that supersedes it."""

    __tablename__ = "part_characteristics"

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    rfq_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("analysis_jobs.id", ondelete="SET NULL"), nullable=True)
    characteristic_type: Mapped[str] = mapped_column(String(30))
    label: Mapped[str] = mapped_column(String(120))
    nominal_value: Mapped[str | None] = mapped_column(String(60), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(20), nullable=True)
    upper_tol: Mapped[str | None] = mapped_column(String(20), nullable=True)
    lower_tol: Mapped[str | None] = mapped_column(String(20), nullable=True)
    fit_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    text_value: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_critical: Mapped[bool] = mapped_column(Boolean, default=False)
    provenance: Mapped[str] = mapped_column(String(20))
    method: Mapped[str] = mapped_column(String(20))
    source_document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    source_span_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("extracted_text_spans.id", ondelete="SET NULL"), nullable=True
    )
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bbox: Mapped[list[float] | None] = mapped_column(ARRAY(Float), nullable=True)
    raw_text: Mapped[str | None] = mapped_column(String(500), nullable=True)
    confidence: Mapped[float] = mapped_column(Float)
    review_status: Mapped[str] = mapped_column(String(20), default="pending")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("part_characteristics.id"), nullable=True)

    __table_args__ = (
        CheckConstraint(f"provenance IN {PROVENANCE}", name="provenance"),
        CheckConstraint(f"review_status IN {REVIEW}", name="review_status"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence"),
    )


class AnalysisFinding(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "analysis_findings"

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    rfq_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("analysis_jobs.id", ondelete="SET NULL"), nullable=True)
    finding_type: Mapped[str] = mapped_column(String(20))
    severity: Mapped[str] = mapped_column(String(20))
    field: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(String(500))
    suggested_clarification: Mapped[str] = mapped_column(String(500))
    evidence: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="open")
    resolution_note: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        CheckConstraint("finding_type IN ('missing','conflict','unclear','info')", name="finding_type"),
        CheckConstraint("severity IN ('critical','major','minor')", name="severity"),
        CheckConstraint("status IN ('open','resolved','waived')", name="status"),
    )
