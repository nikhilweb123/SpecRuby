"""Versioned engineering documents. Approved versions are never edited: a change starts a new draft version.

Plans, reports and quality plans keep what they were built from (operations, requirements, machine capabilities,
assumptions and risks) as JSON, so an approved document still explains itself after masters or drawings change.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

DOC_STATUS = "status IN ('draft','approved','superseded')"


class _Approvable:
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    rfq_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    assumptions: Mapped[list] = mapped_column(JSONB, default=list)
    risks: Mapped[list] = mapped_column(JSONB, default=list)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approval_note: Mapped[str] = mapped_column(String(1000), default="")


class ProcessPlan(_Approvable, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """`operations`: [{id, sequence, operation_type, description, machine_id, process_id, setup_minutes,
    cycle_minutes, is_outsourced, tools: [{tool_id, name}], reason}] (minutes as decimal strings or null)."""

    __tablename__ = "process_plans"

    operations: Mapped[list] = mapped_column(JSONB, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")

    __table_args__ = (
        UniqueConstraint("rfq_id", "version", name="uq_process_plans_rfq_version"),
        CheckConstraint(DOC_STATUS, name="status"),
    )


class FeasibilityReport(_Approvable, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "feasibility_reports"

    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("process_plans.id", ondelete="CASCADE"), index=True)
    plan_version: Mapped[int] = mapped_column(Integer)
    verdict: Mapped[str] = mapped_column(String(30))
    items: Mapped[list] = mapped_column(JSONB, default=list)
    requirements: Mapped[dict] = mapped_column(JSONB, default=dict)
    machines: Mapped[list] = mapped_column(JSONB, default=list)  # capabilities as checked
    characteristic_ids: Mapped[list] = mapped_column(JSONB, default=list)  # drawing values used
    engine_version: Mapped[str] = mapped_column(String(30))

    __table_args__ = (
        UniqueConstraint("rfq_id", "version", name="uq_feasibility_reports_rfq_version"),
        CheckConstraint(DOC_STATUS, name="status"),
        CheckConstraint("verdict IN ('feasible','feasible_with_outsourcing','not_feasible')", name="verdict"),
    )


class QualityPlan(_Approvable, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """`items`: [{id, characteristic_id, characteristic, specification, method, gauge, sample_size, frequency,
    stage, is_critical, source}]."""

    __tablename__ = "quality_plans"

    items: Mapped[list] = mapped_column(JSONB, default=list)

    __table_args__ = (
        UniqueConstraint("rfq_id", "version", name="uq_quality_plans_rfq_version"),
        CheckConstraint(DOC_STATUS, name="status"),
    )


class VaveProposal(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "vave_proposals"

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    rfq_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    estimate_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("cost_estimates.id", ondelete="SET NULL"), nullable=True
    )
    estimate_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rule: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    rationale: Mapped[str] = mapped_column(String(1000))
    change: Mapped[dict] = mapped_column(JSONB, default=dict)
    assumptions: Mapped[list] = mapped_column(JSONB, default=list)
    risks: Mapped[list] = mapped_column(JSONB, default=list)
    savings: Mapped[list] = mapped_column(JSONB, default=list)
    quantified: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="proposed")
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str] = mapped_column(String(1000), default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    __table_args__ = (CheckConstraint("status IN ('proposed','accepted','rejected','withdrawn')", name="status"),)
