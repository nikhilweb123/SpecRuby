"""Import every module's models here so Base.metadata is complete for Alembic.

No domain tables exist yet (Phase 2). Phase 4 onwards adds imports such as:
    from app.modules.auth import models as _auth  # noqa: F401
"""

from app.db.base import Base

__all__ = ["Base"]
