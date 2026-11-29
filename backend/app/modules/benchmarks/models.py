"""Benchmark datasets: platform-wide reference data (not tenant tables), maintained by platform admins.

A dataset is editable while draft. Once published it never changes, so a comparison made against it stays
explainable; corrections go into a new dataset.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class BenchmarkDataset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "benchmark_datasets"

    name: Mapped[str] = mapped_column(String(160), unique=True)
    source: Mapped[str] = mapped_column(String(300))
    collected_on: Mapped[date] = mapped_column(Date)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    __table_args__ = (CheckConstraint("status IN ('draft','published','retired')", name="status"),)


class BenchmarkRate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "benchmark_rates"

    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmark_datasets.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(20))
    city: Mapped[str] = mapped_column(String(100))
    item: Mapped[str] = mapped_column(String(160))  # machine type, material grade or secondary process name
    route: Mapped[str] = mapped_column(String(20), default="")  # machines only: oem | series | prototype
    unit: Mapped[str] = mapped_column(String(20))
    low: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    typical: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    high: Mapped[Decimal] = mapped_column(Numeric(14, 2))

    __table_args__ = (
        UniqueConstraint("dataset_id", "category", "city", "item", "route", "unit", name="uq_benchmark_rates_key"),
        CheckConstraint("category IN ('machine','material','process')", name="category"),
        CheckConstraint("low >= 0 AND low <= typical AND typical <= high", name="range"),
    )
