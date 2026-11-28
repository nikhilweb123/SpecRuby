"""Baseline: PostgreSQL extensions used by the schema.

citext  - case-insensitive emails (users.email, Phase 4)
pgcrypto is not needed: gen_random_uuid() is built into PostgreSQL 13+.

Revision ID: 0001
Revises:
Create Date: 2026-11-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")


def downgrade() -> None:
    op.execute("DROP EXTENSION IF EXISTS citext")
