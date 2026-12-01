"""Account tasks run by whoever operates the server (`python -m app.cli ...`).

There is no email service yet, so on a production server invitations and password resets can't be delivered.
These commands cover that gap. Passwords are generated here, shown once to the operator and never logged.
"""

import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.modules.audit.service import record
from app.modules.identity.models import ROLES, Membership, User
from app.modules.identity.service import _revoke_all_sessions
from app.modules.subscriptions.service import ensure_seat_available

OPERATOR = "Server operator"


class OperatorError(ValueError):
    pass


def _password() -> str:
    return secrets.token_urlsafe(12)  # 16 characters


def _user(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.strip().lower()))


def add_member(db: Session, owner_email: str, email: str, full_name: str, role: str) -> str:
    """Create a new account in the organisation that `owner_email` owns. Returns the one-time password."""
    if role not in ROLES:
        raise OperatorError(f"role must be one of: {', '.join(ROLES)}")
    email, full_name = email.strip().lower(), full_name.strip()
    if "@" not in email or len(full_name) < 2:
        raise OperatorError("give a valid email address and the person's name")
    owner = _user(db, owner_email)
    if owner is None:
        raise OperatorError("no account has that owner email")
    organisations = list(
        db.scalars(
            select(Membership.organization_id).where(
                Membership.user_id == owner.id, Membership.role == "org_owner", Membership.status == "active"
            )
        )
    )
    if len(organisations) != 1:
        raise OperatorError("that account must be the active owner of exactly one organisation")
    if _user(db, email) is not None:
        raise OperatorError("an account with this email already exists")
    org_id = organisations[0]
    ensure_seat_available(db, org_id)  # plan limits apply here too
    password = _password()
    user = User(email=email, full_name=full_name, password_hash=hash_password(password))
    db.add(user)
    db.flush()
    db.add(Membership(organization_id=org_id, user_id=user.id, role=role))
    record(
        db,
        None,
        action="create",
        entity_type="user",
        entity_id=user.id,
        entity_label=email,
        organization_id=org_id,
        actor_name=OPERATOR,
        detail=f"Account created on the server as {role}",
    )
    return password


def reset_password(db: Session, email: str) -> str:
    """Give an account a new password, unlock it and end its sessions. Returns the one-time password."""
    user = _user(db, email)
    if user is None:
        raise OperatorError("no account has that email")
    password = _password()
    user.password_hash = hash_password(password)
    user.failed_login_count, user.locked_until = 0, None
    _revoke_all_sessions(db, user.id)
    for org_id in db.scalars(select(Membership.organization_id).where(Membership.user_id == user.id)):
        record(
            db,
            None,
            action="reset",
            entity_type="user",
            entity_id=user.id,
            entity_label=user.email,
            organization_id=org_id,
            actor_name=OPERATOR,
            detail="Password reset on the server",
        )
    return password
