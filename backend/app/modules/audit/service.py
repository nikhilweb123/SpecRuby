import uuid

from sqlalchemy.orm import Session

from app.modules.audit.models import AuditLog


def record(
    db: Session,
    ctx,  # AuthContext | None (typed loosely to avoid an import cycle)
    *,
    action: str,
    entity_type: str,
    entity_label: str,
    entity_id: uuid.UUID | None = None,
    detail: str = "",
    before: dict | None = None,
    after: dict | None = None,
    organization_id: uuid.UUID | None = None,
    actor_name: str | None = None,
) -> None:
    """Add an audit row to the current transaction (committed with the change it describes)."""
    db.add(
        AuditLog(
            organization_id=organization_id if organization_id is not None else getattr(ctx, "organization_id", None),
            actor_user_id=ctx.user.id if ctx else None,
            actor_name=actor_name or (ctx.user.full_name if ctx else "System"),
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            entity_label=entity_label[:200],
            detail=detail[:500],
            before=before,
            after=after,
            ip=getattr(ctx, "ip", None),
            request_id=getattr(ctx, "request_id", None),
        )
    )
