"""allow commerce and product-funnel events in isolated simulations

Revision ID: d4e7a9c21b63
Revises: fd40b50dc8bf
Create Date: 2026-12-17 12:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "d4e7a9c21b63"
down_revision: str | None = "fd40b50dc8bf"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("simulation_events") as batch_op:
        batch_op.drop_constraint("ck_simulation_events_type", type_="check")
        batch_op.create_check_constraint(
            "ck_simulation_events_type",
            "event_type IN ('inventory.snapshot', 'inventory.movement', 'sales.daily', "
            "'payment.daily', 'product.funnel', 'campaign.metric', 'campaign.status', "
            "'support.ticket', 'support.event')",
        )


def downgrade() -> None:
    with op.batch_alter_table("simulation_events") as batch_op:
        batch_op.drop_constraint("ck_simulation_events_type", type_="check")
        batch_op.create_check_constraint(
            "ck_simulation_events_type",
            "event_type IN ('inventory.snapshot', 'inventory.movement', 'campaign.metric', "
            "'campaign.status', 'support.ticket', 'support.event')",
        )
