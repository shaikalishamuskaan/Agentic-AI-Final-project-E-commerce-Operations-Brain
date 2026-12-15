"""index order references for bounded cleanup and joins

Revision ID: 3e6b8c9d1a20
Revises: 9a36e1f4102d
Create Date: 2026-12-13 17:05:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "3e6b8c9d1a20"
down_revision: str | Sequence[str] | None = ("9a36e1f4102d", "a41d8911e27c")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_order_items_order", "order_items", ["order_id"])
    op.create_index("ix_commerce_payments_order", "commerce_payments", ["order_id"])
    op.create_index("ix_commerce_reviews_order", "commerce_reviews", ["order_id"])


def downgrade() -> None:
    op.drop_index("ix_commerce_reviews_order", table_name="commerce_reviews")
    op.drop_index("ix_commerce_payments_order", table_name="commerce_payments")
    op.drop_index("ix_order_items_order", table_name="order_items")
