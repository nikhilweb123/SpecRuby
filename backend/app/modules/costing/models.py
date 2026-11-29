"""Masters (machines, materials, secondary processes, tools) with effective-dated rates, and cost estimates."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


def _org():
    return mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)


class Machine(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "machines"

    organization_id: Mapped[uuid.UUID] = _org()
    name: Mapped[str] = mapped_column(String(120))
    machine_type: Mapped[str] = mapped_column(String(80))
    make: Mapped[str] = mapped_column(String(80), default="")
    model: Mapped[str] = mapped_column(String(80), default="")
    max_diameter_mm: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    max_length_mm: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    travel_x_mm: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    travel_y_mm: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    travel_z_mm: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    achievable_tolerance_mm: Mapped[Decimal] = mapped_column(Numeric(10, 4))
    achievable_ra_um: Mapped[Decimal] = mapped_column(Numeric(10, 3))
    operations: Mapped[list[str]] = mapped_column(ARRAY(String(40)))
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MachineRate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Rates are never edited: a change adds a row with a new effective date (estimates keep the old one)."""

    __tablename__ = "machine_rates"

    organization_id: Mapped[uuid.UUID] = _org()
    machine_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("machines.id", ondelete="CASCADE"), index=True)
    hourly_rate: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    labour_rate_per_hour: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    effective_from: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(String(300), default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        UniqueConstraint("machine_id", "effective_from", name="uq_machine_rates_machine_date"),
        CheckConstraint("hourly_rate >= 0 AND labour_rate_per_hour >= 0", name="non_negative"),
    )


class Material(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "materials"

    organization_id: Mapped[uuid.UUID] = _org()
    grade: Mapped[str] = mapped_column(String(120))
    standard: Mapped[str] = mapped_column(String(80), default="")
    category: Mapped[str] = mapped_column(String(80), default="")
    form: Mapped[str] = mapped_column(String(20))
    density_kg_m3: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (CheckConstraint("form IN ('bar','plate','tube','forging','casting','sheet')", name="form"),)


class MaterialRate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "material_rates"

    organization_id: Mapped[uuid.UUID] = _org()
    material_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("materials.id", ondelete="CASCADE"), index=True)
    rate_per_kg: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    scrap_rate_per_kg: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    effective_from: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(String(300), default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        UniqueConstraint("material_id", "effective_from", name="uq_material_rates_material_date"),
        CheckConstraint("rate_per_kg >= 0 AND scrap_rate_per_kg >= 0", name="non_negative"),
    )


class SecondaryProcess(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "secondary_processes"

    organization_id: Mapped[uuid.UUID] = _org()
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(60), default="")
    rate_basis: Mapped[str] = mapped_column(String(20))
    vendor: Mapped[str] = mapped_column(String(120), default="")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (CheckConstraint("rate_basis IN ('per_piece','per_kg','per_batch')", name="rate_basis"),)


class ProcessRate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "process_rates"

    organization_id: Mapped[uuid.UUID] = _org()
    process_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("secondary_processes.id", ondelete="CASCADE"), index=True)
    rate: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    minimum_charge: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    effective_from: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(String(300), default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        UniqueConstraint("process_id", "effective_from", name="uq_process_rates_process_date"),
        CheckConstraint("rate >= 0 AND (minimum_charge IS NULL OR minimum_charge >= 0)", name="non_negative"),
    )


class CuttingTool(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "cutting_tools"

    organization_id: Mapped[uuid.UUID] = _org()
    name: Mapped[str] = mapped_column(String(160))
    tool_type: Mapped[str] = mapped_column(String(60), default="")
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    parts_per_tool: Mapped[int] = mapped_column(Integer)  # parts one tool/edge makes before replacement
    in_stock: Mapped[bool] = mapped_column(Boolean, default=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (CheckConstraint("unit_cost >= 0 AND parts_per_tool >= 1", name="valid"),)


class CostEstimate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An immutable, versioned calculation. `inputs` is the fully resolved snapshot (values + where each came
    from, including rate-version ids), so it can be re-run and audited even after masters change."""

    __tablename__ = "cost_estimates"

    organization_id: Mapped[uuid.UUID] = _org()
    rfq_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    quantities: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    inputs: Mapped[dict] = mapped_column(JSONB)
    result: Mapped[dict] = mapped_column(JSONB)
    engine_version: Mapped[str] = mapped_column(String(30))
    notes: Mapped[str] = mapped_column(String(1000), default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("rfq_id", "version", name="uq_cost_estimates_rfq_version"),
        CheckConstraint("status IN ('draft','approved','superseded')", name="status"),
    )


class Gauge(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Inspection gauges and instruments. `size` identifies sized gauges ("Ø40 H7", "M18x1.5"); blank for
    general instruments (micrometer, roughness tester)."""

    __tablename__ = "gauges"

    organization_id: Mapped[uuid.UUID] = _org()
    name: Mapped[str] = mapped_column(String(160))
    gauge_type: Mapped[str] = mapped_column(String(30))
    size: Mapped[str] = mapped_column(String(60), default="")
    in_stock: Mapped[bool] = mapped_column(Boolean, default=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
