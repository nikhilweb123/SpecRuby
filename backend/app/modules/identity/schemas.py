import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Role = Literal["org_owner", "org_admin", "engineer", "estimator", "viewer"]
Password = str  # validated in validators below so the error message is friendly


def _check_password(value: str) -> str:
    if len(value) < 8:
        raise ValueError("Use at least 8 characters")
    if len(value) > 128:
        raise ValueError("Use at most 128 characters")
    if value.strip() != value or not value.strip():
        raise ValueError("Password must not start or end with spaces")
    return value


class RegisterRequest(BaseModel):
    company: str = Field(min_length=2, max_length=200)
    city: str = Field(min_length=1, max_length=100)
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    password: str
    referral_code: str | None = Field(default=None, max_length=16)

    _pw = field_validator("password")(_check_password)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    organization_id: uuid.UUID | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 (OAuth token type, not a secret)
    expires_in: int


class SwitchOrganizationRequest(BaseModel):
    organization_id: uuid.UUID


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str

    _pw = field_validator("password")(_check_password)


class OrganizationSettings(BaseModel):
    gst_pct: Decimal | None = Field(default=None, ge=0, le=100)
    quote_validity_days: int | None = Field(default=None, ge=1, le=365)
    quote_terms: str = Field(default="", max_length=4000)
    default_overhead_pct: Decimal | None = Field(default=None, ge=0, le=500)
    default_margin_pct: Decimal | None = Field(default=None, ge=0, le=500)
    default_rejection_pct: Decimal | None = Field(default=None, ge=0, le=100)
    default_wastage_pct: Decimal | None = Field(default=None, ge=0, le=100)


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    legal_name: str
    gstin: str
    address: str
    city: str
    currency: str
    status: str
    referral_code: str
    settings: OrganizationSettings


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    legal_name: str | None = Field(default=None, max_length=200)
    gstin: str | None = Field(default=None, pattern=r"^([0-9A-Z]{15})?$")
    address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=100)
    settings: OrganizationSettings | None = None


class MembershipOut(BaseModel):
    organization_id: uuid.UUID
    organization_name: str
    role: Role


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    is_platform_admin: bool


class MeResponse(BaseModel):
    user: UserOut
    organization: OrganizationOut | None
    role: Role | None
    permissions: list[str]
    memberships: list[MembershipOut]


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role: Role
    status: Literal["active", "disabled"]
    last_login_at: datetime | None


class MemberUpdate(BaseModel):
    role: Role | None = None
    status: Literal["active", "disabled"] | None = None


class InviteRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    role: Role


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: Role
    expires_at: datetime
    created_at: datetime
    # Only returned when created, and only outside production (no email service yet): the admin shares it.
    invite_url: str | None = None


class InvitationPreview(BaseModel):
    organization_name: str
    email: str
    full_name: str
    role: Role
    existing_user: bool


class AcceptInvitationRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str
    full_name: str | None = Field(default=None, min_length=2, max_length=200)

    _pw = field_validator("password")(_check_password)
