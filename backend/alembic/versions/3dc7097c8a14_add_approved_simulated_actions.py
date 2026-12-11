"""add versioned action proposals approvals and executions

Revision ID: 3dc7097c8a14
Revises: 9a36e1f4102d
Create Date: 2026-12-10 15:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "3dc7097c8a14"
down_revision: str | None = "9a36e1f4102d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "action_proposals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("investigation_id", sa.Uuid(), nullable=True),
        sa.Column("proposed_by", sa.Uuid(), nullable=False),
        sa.Column("simulation_run_id", sa.Uuid(), nullable=False),
        sa.Column("action_type", sa.String(60), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_category", sa.String(80), nullable=True),
        sa.CheckConstraint(
            "action_type IN ('RESTOCK_PRODUCT', 'PAUSE_CAMPAIGN', 'UPDATE_REORDER_LEVEL', "
            "'CREATE_SUPPORT_TICKET', 'APPLY_SIMULATED_DISCOUNT')",
            name="ck_action_proposal_type",
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'PENDING_APPROVAL', 'APPROVED', 'EXECUTING', 'EXECUTED', "
            "'FAILED', 'REJECTED', 'EXPIRED', 'CANCELLED')",
            name="ck_action_proposal_status",
        ),
        sa.CheckConstraint("version > 0", name="ck_action_proposal_version_positive"),
        sa.ForeignKeyConstraint(["investigation_id"], ["investigations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["proposed_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["simulation_run_id"], ["simulation_runs.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_action_proposals_status_created", "action_proposals", ["status", "created_at"]
    )
    op.create_index(
        "ix_action_proposals_proposer_created", "action_proposals", ["proposed_by", "created_at"]
    )
    op.create_table(
        "action_approvals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("proposal_id", sa.Uuid(), nullable=False),
        sa.Column("approver_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(12), nullable=False),
        sa.Column("proposal_version", sa.Integer(), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "decided_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("decision IN ('APPROVE', 'REJECT')", name="ck_action_approval_decision"),
        sa.ForeignKeyConstraint(["proposal_id"], ["action_proposals.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["approver_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("proposal_id", "proposal_version", name="uq_action_approval_version"),
    )
    op.create_table(
        "action_executions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("proposal_id", sa.Uuid(), nullable=False),
        sa.Column("approval_id", sa.Uuid(), nullable=False),
        sa.Column("executor_id", sa.Uuid(), nullable=False),
        sa.Column("simulation_run_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(160), nullable=False),
        sa.Column("adapter", sa.String(80), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error_category", sa.String(80), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('EXECUTING', 'EXECUTED', 'FAILED')", name="ck_action_execution_status"
        ),
        sa.ForeignKeyConstraint(["proposal_id"], ["action_proposals.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["approval_id"], ["action_approvals.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["executor_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["simulation_run_id"], ["simulation_runs.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key", name="uq_action_execution_idempotency"),
        sa.UniqueConstraint("proposal_id", name="uq_action_execution_proposal"),
    )
    op.create_index(
        "ix_action_executions_run_created", "action_executions", ["simulation_run_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_action_executions_run_created", table_name="action_executions")
    op.drop_table("action_executions")
    op.drop_table("action_approvals")
    op.drop_index("ix_action_proposals_proposer_created", table_name="action_proposals")
    op.drop_index("ix_action_proposals_status_created", table_name="action_proposals")
    op.drop_table("action_proposals")
