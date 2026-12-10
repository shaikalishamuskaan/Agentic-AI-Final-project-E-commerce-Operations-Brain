"""add long-term incident memory records

Revision ID: 71b2a850aa1c
Revises: fd40b50dc8bf
Create Date: 2026-12-09 17:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "71b2a850aa1c"
down_revision: str | None = "fd40b50dc8bf"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "incidents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("investigation_id", sa.Uuid(), nullable=True),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column("scenario_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("domains", sa.JSON(), nullable=False),
        sa.Column("root_cause_classification", sa.String(length=20), nullable=False),
        sa.Column("root_cause_summary", sa.Text(), nullable=True),
        sa.Column("root_cause_evidence_refs", sa.JSON(), nullable=True),
        sa.Column("record_origins", sa.JSON(), nullable=False),
        sa.Column("simulation_run_id", sa.Uuid(), nullable=True),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("period_end", sa.Date(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "root_cause_classification IN ('SUPPORTED', 'POSSIBLE', 'UNKNOWN')",
            name="ck_incidents_root_cause_classification",
        ),
        sa.CheckConstraint(
            "severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')", name="ck_incidents_severity"
        ),
        sa.CheckConstraint("status IN ('OPEN', 'RESOLVED', 'CLOSED')", name="ck_incidents_status"),
        sa.CheckConstraint(
            "record_origins IS NOT NULL AND json_array_length(record_origins) > 0",
            name="ck_incidents_record_origins_nonempty",
        ),
        sa.CheckConstraint(
            "period_start IS NULL OR period_end IS NULL OR period_start < period_end",
            name="ck_incidents_period_order",
        ),
        sa.ForeignKeyConstraint(["investigation_id"], ["investigations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["scenario_id"], ["simulation_scenarios.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_incidents_owner_created", "incidents", ["requested_by", "created_at"])
    op.create_index("ix_incidents_simulation_run", "incidents", ["simulation_run_id"])
    op.create_table(
        "incident_outcomes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("action_execution_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("measured_outcome", sa.JSON(), nullable=True),
        sa.Column("evidence_refs", sa.JSON(), nullable=False),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('MEASURED', 'NOT_MEASURED')", name="ck_incident_outcomes_status"
        ),
        sa.CheckConstraint(
            "(status = 'MEASURED' AND measured_outcome IS NOT NULL AND measured_at IS NOT NULL) "
            "OR (status = 'NOT_MEASURED' AND measured_outcome IS NULL AND measured_at IS NULL)",
            name="ck_incident_outcomes_measurement_consistency",
        ),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_incident_outcomes_incident_measured",
        "incident_outcomes",
        ["incident_id", "measured_at"],
    )
    op.create_table(
        "incident_learning_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("learning_version", sa.Integer(), nullable=False),
        sa.Column("document_text", sa.Text(), nullable=False),
        sa.Column("embedding_model", sa.String(length=200), nullable=False),
        sa.Column("embedding_version", sa.String(length=80), nullable=False),
        sa.Column("embedding_dimension", sa.Integer(), nullable=False),
        sa.Column("point_id", sa.Uuid(), nullable=False),
        sa.Column(
            "indexing_status",
            sa.String(length=20),
            server_default="PENDING",
            nullable=False,
        ),
        sa.Column("last_error", sa.String(length=120), nullable=True),
        sa.Column("indexed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("embedding_dimension > 0", name="ck_learning_embedding_dimension"),
        sa.CheckConstraint(
            "indexing_status IN ('PENDING', 'INDEXED', 'FAILED')",
            name="ck_learning_indexing_status",
        ),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("incident_id", "learning_version", name="uq_incident_learning_version"),
        sa.UniqueConstraint("point_id"),
    )
    op.create_index(
        "ix_incident_learning_index_status",
        "incident_learning_documents",
        ["indexing_status", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_incident_learning_index_status", table_name="incident_learning_documents")
    op.drop_table("incident_learning_documents")
    op.drop_index("ix_incident_outcomes_incident_measured", table_name="incident_outcomes")
    op.drop_table("incident_outcomes")
    op.drop_index("ix_incidents_simulation_run", table_name="incidents")
    op.drop_index("ix_incidents_owner_created", table_name="incidents")
    op.drop_table("incidents")
