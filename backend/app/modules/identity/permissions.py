"""Role → permission map. Mirrors frontend/src/app/auth.tsx; the server is the authority."""

from typing import Literal

Permission = Literal[
    "rfq:read",
    "rfq:write",
    "analysis:review",
    "engineering:approve",
    "quote:write",
    "quote:approve",
    "templates:write",
    "masters:write",
    "users:manage",
    "org:manage",
    "billing:manage",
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
            "quote:approve",
            "templates:write",
            "masters:write",
            "users:manage",
            "org:manage",
            "billing:manage",
            "audit:view",
        }
    ),
    "org_admin": frozenset(
        {
            "rfq:read",
            "rfq:write",
            "quote:write",
            "quote:approve",
            "templates:write",
            "masters:write",
            "users:manage",
            "org:manage",
            "audit:view",
        }
    ),
    "engineer": frozenset({"rfq:read", "rfq:write", "analysis:review", "engineering:approve", "quote:write"}),
    "estimator": frozenset({"rfq:read", "rfq:write", "quote:write"}),
    "viewer": frozenset({"rfq:read"}),
}
