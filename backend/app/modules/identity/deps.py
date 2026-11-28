"""Request authentication and tenant context.

Every tenant-scoped endpoint depends on `require(...)`, which yields an AuthContext whose organization_id comes
from the verified token AND an active membership re-checked in the database on every request. Services filter
every query by ctx.organization_id, so a resource from another organisation is indistinguishable from a
missing one (404), and role changes or deactivation take effect immediately.
"""

import uuid
from dataclasses import dataclass

import jwt
from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, PermissionDeniedError
from app.core.logging import request_id_var
from app.core.security import decode_access_token
from app.db.session import get_db
from app.modules.identity.models import Membership, Organization, User
from app.modules.identity.permissions import ROLE_PERMISSIONS


class AuthenticationError(AppError):
    status_code = 401
    code = "UNAUTHORIZED"


@dataclass(frozen=True)
class AuthContext:
    user: User
    organization_id: uuid.UUID | None
    role: str | None
    ip: str | None
    request_id: str | None

    @property
    def permissions(self) -> frozenset[str]:
        return ROLE_PERMISSIONS.get(self.role or "", frozenset())

    def can(self, permission: str) -> bool:
        return permission in self.permissions

    @property
    def org_id(self) -> uuid.UUID:
        """The tenant id; only call on contexts produced by `require` (which guarantees an organisation)."""
        if self.organization_id is None:
            raise PermissionDeniedError("Select an organisation first", code="NO_ORGANIZATION")
        return self.organization_id


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise AuthenticationError("Sign in to continue")
    return token


def get_context(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    try:
        payload = decode_access_token(_bearer(request))
        user_id = uuid.UUID(payload["sub"])
        org_id = uuid.UUID(payload["org"]) if payload.get("org") else None
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise AuthenticationError("Your session has expired. Sign in again.", code="TOKEN_INVALID") from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("Your account is not active", code="ACCOUNT_INACTIVE")

    role = None
    if org_id is not None:
        row = db.execute(
            select(Membership.role, Organization.status)
            .join(Organization, Organization.id == Membership.organization_id)
            .where(Membership.user_id == user_id, Membership.organization_id == org_id, Membership.status == "active")
        ).first()
        if row is None:
            raise AuthenticationError("You no longer have access to this organisation", code="MEMBERSHIP_REVOKED")
        if row.status != "active":
            raise PermissionDeniedError("This organisation is suspended", code="ORG_SUSPENDED")
        role = row.role

    return AuthContext(
        user=user,
        organization_id=org_id,
        role=role,
        ip=request.client.host if request.client else None,
        request_id=request_id_var.get(),
    )


def require(*permissions: str):
    """Dependency: an authenticated member of an organisation holding every listed permission."""

    def dependency(ctx: AuthContext = Depends(get_context)) -> AuthContext:
        if ctx.organization_id is None:
            raise PermissionDeniedError("Select an organisation first", code="NO_ORGANIZATION")
        missing = [p for p in permissions if not ctx.can(p)]
        if missing:
            raise PermissionDeniedError("Your role does not allow this action", details={"missing": missing})
        return ctx

    return dependency


def require_platform_admin(ctx: AuthContext = Depends(get_context)) -> AuthContext:
    if not ctx.user.is_platform_admin:
        raise PermissionDeniedError("Platform administrators only")
    return ctx
