import uuid
from datetime import date

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

RFQ_STATUSES = ("draft", "in_analysis", "in_review", "costed", "approved", "quoted", "won", "lost", "cancelled")
PART_FAMILIES = ("shaft", "flange", "housing", "bracket", "bush", "other")

# Allowed workflow moves (mirrors frontend/src/demo/rules.ts STATUS_TRANSITIONS).
STATUS_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("in_analysis", "cancelled"),
    "in_analysis": ("in_review", "cancelled"),
    "in_review": ("costed", "in_analysis", "cancelled"),
    "costed": ("approved", "in_review", "cancelled"),
    "approved": ("quoted", "costed", "cancelled"),
    "quoted": ("won", "lost", "approved"),
    "won": (),
    "lost": ("quoted",),
    "cancelled": ("draft",),
}


class Customer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "customers"

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    code: Mapped[str] = mapped_column(String(10))
    city: Mapped[str] = mapped_column(String(100), default="")
    is_premium: Mapped[bool] = mapped_column(Boolean, default=False)
    contact_name: Mapped[str] = mapped_column(String(200), default="")
    contact_email: Mapped[str] = mapped_column(String(254), default="")

    __table_args__ = (UniqueConstraint("organization_id", "code", name="uq_customers_org_code"),)


class Rfq(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "rfqs"

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    rfq_number: Mapped[str] = mapped_column(String(30))
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
    part_name: Mapped[str] = mapped_column(String(200))
    part_number: Mapped[str] = mapped_column(String(100))
    part_revision: Mapped[str] = mapped_column(String(20), default="A")
    part_family: Mapped[str] = mapped_column(String(20), default="other")
    quantities: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    due_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        UniqueConstraint("organization_id", "rfq_number", name="uq_rfqs_org_number"),
        CheckConstraint(f"status IN {RFQ_STATUSES}", name="status"),
        CheckConstraint(f"part_family IN {PART_FAMILIES}", name="part_family"),
        CheckConstraint("cardinality(quantities) >= 1", name="quantities"),
    )


class RfqStatusHistory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "rfq_status_history"

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    rfq_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str] = mapped_column(String(20))
    changed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    comment: Mapped[str] = mapped_column(String(500), default="")
    sequence: Mapped[int] = mapped_column(Integer, default=0)
