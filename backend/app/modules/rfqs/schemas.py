import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

RfqStatus = Literal["draft", "in_analysis", "in_review", "costed", "approved", "quoted", "won", "lost", "cancelled"]
PartFamily = Literal["shaft", "flange", "housing", "bracket", "bush", "other"]


class CustomerIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    code: str = Field(pattern=r"^[A-Za-z0-9-]{2,10}$")
    city: str = Field(default="", max_length=100)
    is_premium: bool = False
    contact_name: str = Field(default="", max_length=200)
    contact_email: EmailStr | Literal[""] = ""

    @field_validator("code")
    @classmethod
    def upper(cls, v: str) -> str:
        return v.upper()


class CustomerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    city: str | None = Field(default=None, max_length=100)
    is_premium: bool | None = None
    contact_name: str | None = Field(default=None, max_length=200)
    contact_email: EmailStr | Literal[""] | None = None


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str
    city: str
    is_premium: bool
    contact_name: str
    contact_email: str


def _quantities(v: list[int]) -> list[int]:
    if not v:
        raise ValueError("Enter at least one quantity")
    if any(q < 1 or q > 10_000_000 for q in v):
        raise ValueError("Quantities must be whole numbers from 1 to 10,000,000")
    return sorted(set(v))


class RfqCreate(BaseModel):
    customer_id: uuid.UUID
    part_name: str = Field(min_length=2, max_length=200)
    part_number: str = Field(min_length=1, max_length=100)
    part_revision: str = Field(default="A", max_length=20)
    part_family: PartFamily = "other"
    quantities: list[int] = Field(max_length=10)
    due_date: date
    notes: str = Field(default="", max_length=5000)
    assigned_to: uuid.UUID | None = None

    _q = field_validator("quantities")(_quantities)


class RfqUpdate(BaseModel):
    part_name: str | None = Field(default=None, min_length=2, max_length=200)
    part_number: str | None = Field(default=None, min_length=1, max_length=100)
    part_revision: str | None = Field(default=None, max_length=20)
    part_family: PartFamily | None = None
    quantities: list[int] | None = Field(default=None, max_length=10)
    due_date: date | None = None
    notes: str | None = Field(default=None, max_length=5000)
    assigned_to: uuid.UUID | None = None

    @field_validator("quantities")
    @classmethod
    def q(cls, v: list[int] | None) -> list[int] | None:
        return None if v is None else _quantities(v)


class StatusChange(BaseModel):
    to_status: RfqStatus
    comment: str = Field(default="", max_length=500)


class RfqOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rfq_number: str
    customer_id: uuid.UUID
    part_name: str
    part_number: str
    part_revision: str
    part_family: PartFamily
    quantities: list[int]
    due_date: date
    status: RfqStatus
    notes: str
    assigned_to: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class RfqPage(BaseModel):
    items: list[RfqOut]
    total: int
    page: int
    page_size: int


class StatusHistoryOut(BaseModel):
    from_status: str | None
    to_status: str
    changed_by_name: str
    comment: str
    created_at: datetime
