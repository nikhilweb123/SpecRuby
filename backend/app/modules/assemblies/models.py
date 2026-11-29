"""Assemblies (BOMs) and their versioned cost estimates."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Assembly(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "assemblies"

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    assembly_number: Mapped[str] = mapped_column(String(100))
    revision: Mapped[str] = mapped_column(String(20), default="A")
    name: Mapped[str] = mapped_column(String(200))
    rfq_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("rfqs.id", ondelete="SET NULL"), nullable=True)
    notes: Mapped[str] = mapped_column(String(1000), default="")
    # The working BOM and assembly-level costs. History lives in assembly_estimates snapshots and the audit log.
    items: Mapped[list] = mapped_column(JSONB, default=list)
    operations: Mapped[list] = mapped_column(JSONB, default=list)
    other_costs: Mapped[list] = mapped_column(JSONB, default=list)
    overhead_pct: Mapped[Decimal | None] = mapped_column(Numeric(7, 2), nullable=True)
    profit_pct: Mapped[Decimal | None] = mapped_column(Numeric(7, 2), nullable=True)
    edit_version: Mapped[int] = mapped_column(Integer, default=1)  # guards against overwriting someone else's edit
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index(
            "uq_assemblies_org_number_revision",
            "organization_id",
            "assembly_number",
            "revision",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )


class AssemblyEstimate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable: `inputs` is the resolved BOM (unit costs and where each came from)."""

    __tablename__ = "assembly_estimates"

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    assembly_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("assemblies.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    build_quantity: Mapped[int] = mapped_column(Integer)
    inputs: Mapped[dict] = mapped_column(JSONB)
    result: Mapped[dict] = mapped_column(JSONB)
    engine_version: Mapped[str] = mapped_column(String(30))
    notes: Mapped[str] = mapped_column(String(1000), default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("assembly_id", "version", name="uq_assembly_estimates_assembly_version"),
        CheckConstraint("status IN ('draft','approved','superseded')", name="status"),
    )
