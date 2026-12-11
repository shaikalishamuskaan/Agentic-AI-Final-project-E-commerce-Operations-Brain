"""add request correlation id to durable investigations

Revision ID: a41d8911e27c
Revises: 3dc7097c8a14
Create Date: 2026-12-10 18:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a41d8911e27c"
down_revision: str | None = "3dc7097c8a14"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("investigations", sa.Column("request_id", sa.String(36), nullable=True))


def downgrade() -> None:
    op.drop_column("investigations", "request_id")
