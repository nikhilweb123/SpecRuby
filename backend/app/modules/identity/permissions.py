"""Role → permission map. Mirrors frontend/src/app/auth.tsx; the server is the authority."""

from typing import Literal

Permission = Literal[
    "rfq:read",
    "rfq:write",
    "analysis:review",
    "engineering:approve",
    "quote:write",
    "masters:write",
    "users:manage",
    "org:manage",
    "audit:view",
]

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "org_owner": frozenset(
        {
            "rfq:read",
            "rfq:write",
            "analysis:review",
            "engineering:approve",
            "quote:write",
            "masters:write",
            "users:manage",
            "org:manage",
            "audit:view",
        }
    ),
    "org_admin": frozenset(
        {"rfq:read", "rfq:write", "quote:write", "masters:write", "users:manage", "org:manage", "audit:view"}
    ),
    "engineer": frozenset({"rfq:read", "rfq:write", "analysis:review", "engineering:approve", "quote:write"}),
    "estimator": frozenset({"rfq:read", "rfq:write", "quote:write"}),
    "viewer": frozenset({"rfq:read"}),
}
