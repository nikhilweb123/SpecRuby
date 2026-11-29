"""Authentication, organisations, members and invitations."""

import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, NotFoundError, PermissionDeniedError
from app.core.security import create_access_token, hash_password, hash_token, new_opaque_token, verify_password
from app.modules.audit.service import record
from app.modules.identity.deps import AuthContext, AuthenticationError
from app.modules.identity.models import (
    Invitation,
    Membership,
    Organization,
    PasswordResetToken,
    RefreshToken,
    User,
)
from app.modules.identity.permissions import ROLE_PERMISSIONS
from app.modules.identity.schemas import (
    InvitationOut,
    InviteRequest,
    MemberOut,
    MembershipOut,
    MemberUpdate,
    MeResponse,
    OrganizationOut,
    OrganizationUpdate,
    RegisterRequest,
    UserOut,
)
from app.modules.subscriptions import service as subscriptions

logger = logging.getLogger(__name__)
_INVALID_LOGIN = "Incorrect email or password"


def _now() -> datetime:
    return datetime.now(UTC)


# ── Tokens ──────────────────────────────────────────────────────────────────
def issue_tokens(
    db: Session, user: User, org_id: uuid.UUID | None, user_agent: str = "", family_id: uuid.UUID | None = None
) -> tuple[str, int, str]:
    """Access JWT + a new refresh token (stored hashed). Returns (access, expires_in, raw_refresh)."""
    access, expires_in = create_access_token(user.id, org_id)
    raw = new_opaque_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            organization_id=org_id,
            family_id=family_id or uuid.uuid4(),
            token_hash=hash_token(raw),
            user_agent=user_agent[:300],
            expires_at=_now() + timedelta(days=get_settings().refresh_token_days),
        )
    )
    return access, expires_in, raw


def rotate_refresh_token(db: Session, raw: str | None, user_agent: str = "") -> tuple[str, int, str]:
    if not raw:
        raise AuthenticationError("Sign in to continue", code="NO_SESSION")
    token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw)).with_for_update())
    if token is None or token.revoked_at is not None or token.expires_at <= _now():
        raise AuthenticationError("Your session has ended. Sign in again.", code="SESSION_ENDED")
    if token.used_at is not None:
        # A rotated token was presented again: assume theft and end every session in this family.
        _revoke_family(db, token.family_id)
        db.commit()
        logger.warning("refresh token reuse detected; family revoked")
        raise AuthenticationError("Your session has ended. Sign in again.", code="SESSION_ENDED")
    user = db.get(User, token.user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("Your account is not active", code="ACCOUNT_INACTIVE")
    org_id = token.organization_id
    if org_id is not None and not _active_membership(db, user.id, org_id):
        org_id = _default_org(db, user.id)
    token.used_at = _now()
    return issue_tokens(db, user, org_id, user_agent, family_id=token.family_id)


def _revoke_family(db: Session, family_id: uuid.UUID) -> None:
    for t in db.scalars(
        select(RefreshToken).where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
    ):
        t.revoked_at = _now()


def logout(db: Session, raw: str | None) -> None:
    if not raw:
        return
    token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw)))
    if token is not None:
        _revoke_family(db, token.family_id)


def _revoke_all_sessions(db: Session, user_id: uuid.UUID) -> None:
    for t in db.scalars(select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))):
        t.revoked_at = _now()


# ── Registration & login ────────────────────────────────────────────────────
def _active_membership(db: Session, user_id: uuid.UUID, org_id: uuid.UUID) -> Membership | None:
    return db.scalar(
        select(Membership)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(
            Membership.user_id == user_id,
            Membership.organization_id == org_id,
            Membership.status == "active",
            Organization.status == "active",
        )
    )


def _default_org(db: Session, user_id: uuid.UUID) -> uuid.UUID | None:
    return db.scalar(
        select(Membership.organization_id)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(Membership.user_id == user_id, Membership.status == "active", Organization.status == "active")
        .order_by(Membership.created_at)
    )


def _new_referral_code(db: Session) -> str:
    while True:
        code = secrets.token_hex(4).upper()
        if not db.scalar(select(Organization.id).where(Organization.referral_code == code)):
            return code


def register(db: Session, data: RegisterRequest) -> tuple[User, Organization]:
    if db.scalar(select(User.id).where(User.email == data.email)):
        raise ConflictError("An account with this email already exists. Sign in instead.", code="EMAIL_TAKEN")
    referrer = None
    if data.referral_code:
        referrer = db.scalar(
            select(Organization).where(Organization.referral_code == data.referral_code.strip().upper())
        )
        if referrer is None:
            raise AppError("Referral code not recognised", code="INVALID_REFERRAL", status_code=422)

    org = Organization(
        name=data.company.strip(),
        legal_name=data.company.strip(),
        city=data.city.strip(),
        referral_code=_new_referral_code(db),
        referred_by_org_id=referrer.id if referrer else None,
        settings={"gst_pct": "18", "quote_validity_days": 30, "quote_terms": ""},
    )
    user = User(
        email=data.email,
        full_name=data.full_name.strip(),
        password_hash=hash_password(data.password),
        last_login_at=_now(),
    )
    db.add_all([org, user])
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=user.id, role="org_owner"))
    subscriptions.start_subscription(db, org.id, subscriptions.plan_by_code(db, "starter"), user.id)
    ctx = AuthContext(user=user, organization_id=org.id, role="org_owner", ip=None, request_id=None)
    record(
        db,
        ctx,
        action="create",
        entity_type="organization",
        entity_id=org.id,
        entity_label=org.name,
        detail="Workspace registered",
    )
    if referrer is not None and get_settings().referral_credits:
        subscriptions.add_credits(
            db, referrer.id, get_settings().referral_credits, "referral", f"Referral: {org.name} registered", None
        )
        record(
            db,
            None,
            action="referral",
            entity_type="credits",
            entity_label=org.name,
            organization_id=referrer.id,
            detail=f"+{get_settings().referral_credits} referral credits",
        )
    return user, org


def login(db: Session, email: str, password: str, org_id: uuid.UUID | None) -> tuple[User, uuid.UUID | None]:
    settings = get_settings()
    user = db.scalar(select(User).where(User.email == email).with_for_update())
    if user is not None and user.locked_until is not None and user.locked_until > _now():
        raise AuthenticationError(
            "Too many failed attempts. Try again later or reset your password.", code="ACCOUNT_LOCKED"
        )
    if not verify_password(password, user.password_hash if user else None) or user is None:
        if user is not None:
            user.failed_login_count += 1
            if user.failed_login_count >= settings.login_max_failures:
                user.locked_until = _now() + timedelta(minutes=settings.login_lockout_minutes)
                user.failed_login_count = 0
            db.commit()
        raise AuthenticationError(_INVALID_LOGIN, code="INVALID_CREDENTIALS")
    if not user.is_active:
        raise AuthenticationError("Your account is not active", code="ACCOUNT_INACTIVE")
    if org_id is not None:
        if not _active_membership(db, user.id, org_id):
            raise PermissionDeniedError("You are not a member of that organisation")
    else:
        org_id = _default_org(db, user.id)
        if org_id is None and not user.is_platform_admin:
            raise PermissionDeniedError("Your account has no active organisation", code="NO_ORGANIZATION")
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = _now()
    return user, org_id


def switch_organization(db: Session, ctx: AuthContext, org_id: uuid.UUID) -> uuid.UUID:
    if not _active_membership(db, ctx.user.id, org_id):
        raise PermissionDeniedError("You are not a member of that organisation")
    return org_id


# ── Password reset ──────────────────────────────────────────────────────────
def request_password_reset(db: Session, email: str) -> None:
    """Always succeeds from the caller's view, so it can't be used to discover accounts."""
    user = db.scalar(select(User).where(User.email == email, User.is_active.is_(True)))
    if user is None:
        return
    raw = new_opaque_token()
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw),
            expires_at=_now() + timedelta(minutes=get_settings().password_reset_minutes),
        )
    )
    # No email service yet (REQUIREMENTS Q10). The link is never returned over HTTP. In development it goes to
    # the server log; in production a live token must not be logged, so password reset cannot be delivered.
    if get_settings().is_production:
        logger.error("password reset requested but email delivery is not configured")
    else:
        logger.info(
            "password reset link (email delivery not configured): %s/reset-password?token=%s",
            get_settings().public_app_url,
            raw,
        )


def reset_password(db: Session, raw: str, password: str) -> None:
    token = db.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(raw)).with_for_update()
    )
    if token is None or token.used_at is not None or token.expires_at <= _now():
        raise AppError("This reset link is invalid or has expired", code="INVALID_TOKEN", status_code=400)
    user = db.get(User, token.user_id)
    assert user is not None
    token.used_at = _now()
    user.password_hash = hash_password(password)
    user.failed_login_count = 0
    user.locked_until = None
    _revoke_all_sessions(db, user.id)  # a reset ends every existing session
    for org_id in db.scalars(select(Membership.organization_id).where(Membership.user_id == user.id)):
        record(
            db,
            None,
            action="reset",
            entity_type="user",
            entity_id=user.id,
            entity_label=user.email,
            organization_id=org_id,
            actor_name=user.full_name,
            detail="Password reset",
        )


# ── Me / organisation ───────────────────────────────────────────────────────
def organization_out(org: Organization) -> OrganizationOut:
    return OrganizationOut.model_validate(org)


def me(db: Session, ctx: AuthContext) -> MeResponse:
    rows = db.execute(
        select(Membership.organization_id, Organization.name, Membership.role)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(Membership.user_id == ctx.user.id, Membership.status == "active", Organization.status == "active")
        .order_by(Organization.name)
    ).all()
    org = db.get(Organization, ctx.organization_id) if ctx.organization_id else None
    return MeResponse(
        user=UserOut(
            id=ctx.user.id,
            email=ctx.user.email,
            full_name=ctx.user.full_name,
            is_platform_admin=ctx.user.is_platform_admin,
        ),
        organization=organization_out(org) if org else None,
        role=ctx.role,  # type: ignore[arg-type]
        permissions=sorted(ROLE_PERMISSIONS.get(ctx.role or "", frozenset())),
        memberships=[MembershipOut(organization_id=r[0], organization_name=r[1], role=r[2]) for r in rows],
    )


def update_organization(db: Session, ctx: AuthContext, data: OrganizationUpdate) -> Organization:
    org = db.get(Organization, ctx.org_id)
    assert org is not None
    before = organization_out(org).model_dump(mode="json")
    for field in ("name", "legal_name", "gstin", "address", "city"):
        value = getattr(data, field)
        if value is not None:
            setattr(org, field, value.strip())
    if data.settings is not None:
        org.settings = data.settings.model_dump(mode="json")
    after = organization_out(org).model_dump(mode="json")
    record(
        db,
        ctx,
        action="update",
        entity_type="organization",
        entity_id=org.id,
        entity_label=org.name,
        detail="Organisation settings updated",
        before=before,
        after=after,
    )
    return org


# ── Members ─────────────────────────────────────────────────────────────────
def list_members(db: Session, ctx: AuthContext) -> list[MemberOut]:
    rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == ctx.org_id)
        .order_by(User.full_name)
    ).all()
    return [
        MemberOut(
            user_id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=m.role,
            status=m.status,  # type: ignore[arg-type]
            last_login_at=u.last_login_at,
        )
        for m, u in rows
    ]


def _active_owner_count(db: Session, org_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.organization_id == org_id, Membership.role == "org_owner", Membership.status == "active")
        )
        or 0
    )


def update_member(db: Session, ctx: AuthContext, user_id: uuid.UUID, data: MemberUpdate) -> MemberOut:
    membership = db.scalar(
        select(Membership)
        .where(Membership.organization_id == ctx.org_id, Membership.user_id == user_id)
        .with_for_update()
    )
    if membership is None:
        raise NotFoundError("User not found in this organisation")
    if user_id == ctx.user.id:
        raise PermissionDeniedError("You can't change your own role or status", code="SELF_CHANGE")
    if membership.role == "org_owner" and ctx.role != "org_owner":
        raise PermissionDeniedError("Only an owner can change another owner")
    if data.role == "org_owner" and ctx.role != "org_owner":
        raise PermissionDeniedError("Only an owner can make someone an owner")
    losing_owner = (
        membership.role == "org_owner"
        and membership.status == "active"
        and ((data.role is not None and data.role != "org_owner") or data.status == "disabled")
    )
    if losing_owner and _active_owner_count(db, ctx.org_id) <= 1:
        raise ConflictError("The organisation needs at least one active owner", code="LAST_OWNER")
    if data.status == "active" and membership.status == "disabled":
        subscriptions.ensure_seat_available(db, ctx.org_id)
    before = {"role": membership.role, "status": membership.status}
    if data.role is not None:
        membership.role = data.role
    if data.status is not None:
        membership.status = data.status
    user = db.get(User, user_id)
    assert user is not None
    if data.status == "disabled":
        for t in db.scalars(
            select(RefreshToken).where(
                RefreshToken.user_id == user_id,
                RefreshToken.organization_id == ctx.org_id,
                RefreshToken.revoked_at.is_(None),
            )
        ):
            t.revoked_at = _now()
    record(
        db,
        ctx,
        action="update",
        entity_type="user",
        entity_id=user_id,
        entity_label=user.email,
        detail=f"Role {membership.role}, status {membership.status}",
        before=before,
        after={"role": membership.role, "status": membership.status},
    )
    return MemberOut(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=membership.role,  # type: ignore[arg-type]
        status=membership.status,
        last_login_at=user.last_login_at,
    )  # type: ignore[arg-type]


# ── Invitations ─────────────────────────────────────────────────────────────
def _pending(org_id: uuid.UUID):
    return select(Invitation).where(
        Invitation.organization_id == org_id,
        Invitation.accepted_at.is_(None),
        Invitation.revoked_at.is_(None),
        Invitation.expires_at > _now(),
    )


def list_invitations(db: Session, ctx: AuthContext) -> list[Invitation]:
    return list(db.scalars(_pending(ctx.org_id).order_by(Invitation.created_at.desc())))


def create_invitation(db: Session, ctx: AuthContext, data: InviteRequest) -> InvitationOut:
    if data.role == "org_owner" and ctx.role != "org_owner":
        raise PermissionDeniedError("Only an owner can invite another owner")
    existing_member = db.scalar(
        select(Membership.id)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == ctx.org_id, User.email == data.email)
    )
    if existing_member:
        raise ConflictError("This person is already a member", code="ALREADY_MEMBER")
    if db.scalar(_pending(ctx.org_id).where(Invitation.email == data.email)):
        raise ConflictError("An invitation for this email is already pending", code="ALREADY_INVITED")
    subscriptions.ensure_seat_available(db, ctx.org_id)
    raw = new_opaque_token()
    invitation = Invitation(
        organization_id=ctx.org_id,
        email=data.email,
        full_name=data.full_name.strip(),
        role=data.role,
        token_hash=hash_token(raw),
        invited_by=ctx.user.id,
        expires_at=_now() + timedelta(days=get_settings().invitation_days),
    )
    db.add(invitation)
    db.flush()
    record(db, ctx, action="invite", entity_type="user", entity_label=data.email, detail=f"Invited as {data.role}")
    url = f"{get_settings().public_app_url}/accept-invite?token={raw}"
    out = InvitationOut.model_validate(invitation, from_attributes=True)
    if not get_settings().is_production:
        logger.info("invitation link (email delivery not configured): %s", url)
        out.invite_url = url  # no email service yet: let the admin share the link
    return out


def revoke_invitation(db: Session, ctx: AuthContext, invitation_id: uuid.UUID) -> None:
    invitation = db.scalar(_pending(ctx.org_id).where(Invitation.id == invitation_id))
    if invitation is None:
        raise NotFoundError("Invitation not found")
    invitation.revoked_at = _now()
    record(db, ctx, action="revoke", entity_type="user", entity_label=invitation.email, detail="Invitation revoked")


def _invitation_by_token(db: Session, raw: str, lock: bool = False) -> Invitation:
    query = select(Invitation).where(Invitation.token_hash == hash_token(raw))
    invitation = db.scalar(query.with_for_update() if lock else query)
    if (
        invitation is None
        or invitation.accepted_at is not None
        or invitation.revoked_at is not None
        or invitation.expires_at <= _now()
    ):
        raise AppError("This invitation is invalid or has expired", code="INVALID_TOKEN", status_code=400)
    return invitation


def preview_invitation(db: Session, raw: str) -> dict:
    invitation = _invitation_by_token(db, raw)
    org = db.get(Organization, invitation.organization_id)
    return {
        "organization_name": org.name if org else "",
        "email": invitation.email,
        "full_name": invitation.full_name,
        "role": invitation.role,
        "existing_user": bool(db.scalar(select(User.id).where(User.email == invitation.email))),
    }


def accept_invitation(db: Session, raw: str, password: str, full_name: str | None) -> tuple[User, uuid.UUID]:
    invitation = _invitation_by_token(db, raw, lock=True)
    user = db.scalar(select(User).where(User.email == invitation.email))
    if user is None:
        user = User(
            email=invitation.email,
            full_name=(full_name or invitation.full_name).strip(),
            password_hash=hash_password(password),
        )
        db.add(user)
        db.flush()
    elif not verify_password(password, user.password_hash):
        raise AuthenticationError("Enter your existing SpecRuby password to join", code="INVALID_CREDENTIALS")
    membership = db.scalar(
        select(Membership).where(
            Membership.organization_id == invitation.organization_id, Membership.user_id == user.id
        )
    )
    if membership is None:
        db.add(Membership(organization_id=invitation.organization_id, user_id=user.id, role=invitation.role))
    else:
        membership.role, membership.status = invitation.role, "active"
    invitation.accepted_at = _now()
    user.last_login_at = _now()
    ctx = AuthContext(
        user=user, organization_id=invitation.organization_id, role=invitation.role, ip=None, request_id=None
    )
    record(
        db,
        ctx,
        action="accept",
        entity_type="user",
        entity_id=user.id,
        entity_label=user.email,
        detail=f"Joined as {invitation.role}",
    )
    return user, invitation.organization_id
