"""merge normalized source and simulation event heads

Revision ID: 865ca37ac1e2
Revises: 6a1f2b3c4d5e, d4e7a9c21b63
Create Date: 2026-12-17 00:56:34.954365
"""

from collections.abc import Sequence

revision: str = "865ca37ac1e2"
down_revision: str | None = ("6a1f2b3c4d5e", "d4e7a9c21b63")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
