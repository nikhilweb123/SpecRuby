import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from engines.quotation.template import unknown_placeholders


def money(**kw):
    return Field(ge=0, max_digits=14, decimal_places=2, **kw)


class TemplateContent(BaseModel):
    """Wording and layout options. Text may use the placeholders in engines.quotation.template."""

    model_config = ConfigDict(extra="forbid")

    heading: str = Field(default="QUOTATION", min_length=1, max_length=60)
    intro: str = Field(default="", max_length=2000)
    terms: str = Field(default="", max_length=4000)  # blank → organisation's standard terms
    footer: str = Field(default="", max_length=500)
    signature_label: str = Field(default="", max_length=120)
    tax_label: str = Field(default="GST", min_length=1, max_length=20)
    validity_days: int | None = Field(default=None, ge=1, le=365)  # blank → organisation setting
    accent_color: str = Field(default="#1f3a66", pattern=r"^#[0-9a-fA-F]{6}$")
    show_rfq_reference: bool = True

    @field_validator("heading", "intro", "terms", "footer", "signature_label")
    @classmethod
    def known_placeholders(cls, value: str) -> str:
        unknown = unknown_placeholders(value)
        if unknown:
            raise ValueError(f"Unknown placeholder(s): {', '.join(unknown)}")
        return value


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    customer_id: uuid.UUID | None = None
    is_default: bool = False
    content: TemplateContent = Field(default_factory=TemplateContent)


class TemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    customer_id: uuid.UUID | None
    is_default: bool
    content: TemplateContent
    version: int
    updated_at: datetime


class ChargeIn(BaseModel):
    description: str = Field(min_length=1, max_length=200)
    amount: Decimal = money()


class PriceOverride(BaseModel):
    quantity: int = Field(ge=1)
    unit_price: Decimal = money()
    reason: str = Field(min_length=3, max_length=300)


class QuotationIn(BaseModel):
    """Unit prices are not accepted directly: they come from the approved estimate unless overridden with a
    reason. Blank tax, validity and terms are filled from the template and organisation settings."""

    model_config = ConfigDict(extra="forbid")

    estimate_id: uuid.UUID
    template_id: uuid.UUID | None = None  # blank → customer default, then organisation default
    quantities: list[int] | None = Field(default=None, min_length=1, max_length=10)
    price_overrides: list[PriceOverride] = Field(default_factory=list, max_length=10)
    charges: list[ChargeIn] = Field(default_factory=list, max_length=20)
    discount_pct: Decimal = Field(default=Decimal(0), ge=0, le=100)
    freight: Decimal = money(default=Decimal(0))
    tax_pct: Decimal | None = Field(default=None, ge=0, le=100)
    valid_until: date | None = None
    terms: str | None = Field(default=None, max_length=4000)


class OutcomeIn(BaseModel):
    outcome: Literal["accepted", "rejected", "expired"]
    accepted_quantity: int | None = Field(default=None, ge=1)
    note: str = Field(default="", max_length=500)


class QuotationOut(BaseModel):
    id: uuid.UUID
    rfq_id: uuid.UUID
    rfq_number: str
    customer_id: uuid.UUID
    customer_name: str
    quote_number: str
    revision: int
    status: str
    estimate_id: uuid.UUID
    estimate_version: int
    estimate_is_current: bool
    template_id: uuid.UUID | None
    template_name: str
    pricing: dict
    totals: dict
    headline_total: str
    valid_until: date
    terms: str
    document: dict  # exactly what is printed (live for drafts, frozen once sent)
    sent_at: datetime | None
    sent_by_name: str | None
    decided_at: datetime | None
    accepted_quantity: int | None
    outcome_note: str
    created_by_name: str | None
    created_at: datetime
