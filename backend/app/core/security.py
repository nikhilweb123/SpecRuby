"""Password hashing (argon2id), access JWTs and opaque refresh/one-time tokens."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings

_hasher = PasswordHasher()  # argon2id with library defaults (OWASP-recommended parameters)
_ALGORITHM = "HS256"
# A real hash of a random value: verifying against it costs the same as a real user, so login timing
# doesn't reveal whether an email exists.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(user_id: uuid.UUID, organization_id: uuid.UUID | None) -> tuple[str, int]:
    settings = get_settings()
    now = datetime.now(UTC)
    expires = timedelta(minutes=settings.access_token_minutes)
    payload = {
        "sub": str(user_id),
        "org": str(organization_id) if organization_id else None,
        "iat": now,
        "exp": now + expires,
        "typ": "access",
    }
    return jwt.encode(payload, settings.secret_key, algorithm=_ALGORITHM), int(expires.total_seconds())


def decode_access_token(token: str) -> dict:
    """Raises jwt.PyJWTError for invalid, expired or wrong-type tokens."""
    payload = jwt.decode(
        token, get_settings().secret_key, algorithms=[_ALGORITHM], options={"require": ["sub", "exp", "typ"]}
    )
    if payload.get("typ") != "access":
        raise jwt.InvalidTokenError("Not an access token")
    return payload


def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Refresh, invitation and reset tokens are stored only as SHA-256 hashes."""
    return hashlib.sha256(token.encode()).hexdigest()
