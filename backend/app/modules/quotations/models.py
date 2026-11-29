"""Quotation templates and quotations. A sent quotation is never edited; changes create a new revision."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

QUOTE_STATUSES = ("draft", "sent", "accepted", "rejected", "expired", "superseded")


class QuotationTemplate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Wording and layout options. customer_id NULL = usable for any customer. `version` counts edits; each
    quotation keeps its own copy of the template, so editing one never changes an existing quotation."""

    __tablename__ = "quotation_templates"

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    content: Mapped[dict] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(Integer, default=1)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        # At most one live default for the organisation, and one per customer.
        Index(
            "uq_quotation_templates_org_default",
            "organization_id",
            unique=True,
            postgresql_where=text("is_default AND customer_id IS NULL AND deleted_at IS NULL"),
        ),
        Index(
            "uq_quotation_templates_customer_default",
            "organization_id",
            "customer_id",
            unique=True,
            postgresql_where=text("is_default AND customer_id IS NOT NULL AND deleted_at IS NULL"),
        ),
    )


class Quotation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "quotations"

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    rfq_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    quote_number: Mapped[str] = mapped_column(String(30))
    revision: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    estimate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cost_estimates.id"))
    estimate_version: Mapped[int] = mapped_column(Integer)
    template_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("quotation_templates.id"), nullable=True)
    template_snapshot: Mapped[dict] = mapped_column(JSONB)
    # Inputs: {options: [{quantity, unit_price, estimate_price, override_reason}], charges, discount_pct,
    # freight, tax_pct}
    pricing: Mapped[dict] = mapped_column(JSONB)
    totals: Mapped[dict] = mapped_column(JSONB)  # engine output, decimal strings
    valid_until: Mapped[date] = mapped_column(Date)
    terms: Mapped[str] = mapped_column(Text, default="")
    # Company, customer and part details, frozen when sent.
    snapshot: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    pdf_object_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    pdf_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    xlsx_object_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    xlsx_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    accepted_total: Mapped[Decimal | None] = mapped_column(Numeric(16, 2), nullable=True)
    outcome_note: Mapped[str] = mapped_column(String(500), default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        UniqueConstraint("organization_id", "quote_number", "revision", name="uq_quotations_org_number_revision"),
        # Only one draft revision of a quote can exist at a time.
        Index(
            "uq_quotations_one_draft",
            "organization_id",
            "quote_number",
            unique=True,
            postgresql_where=text("status = 'draft'"),
        ),
        CheckConstraint(f"status IN {QUOTE_STATUSES}", name="status"),
    )


class QuotationSequence(Base):
    """Per-organisation, per-year quote numbering (row-locked, so numbers are race-free)."""

    __tablename__ = "quotation_sequences"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_number: Mapped[int] = mapped_column(Integer, default=0)
