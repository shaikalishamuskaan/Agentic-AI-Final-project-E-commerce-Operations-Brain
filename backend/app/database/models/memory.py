"""Structured incident memory and its re-indexable learning documents."""

from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint(
            "root_cause_classification IN ('SUPPORTED', 'POSSIBLE', 'UNKNOWN')",
            name="ck_incidents_root_cause_classification",
        ),
        CheckConstraint(
            "severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')", name="ck_incidents_severity"
        ),
        CheckConstraint("status IN ('OPEN', 'RESOLVED', 'CLOSED')", name="ck_incidents_status"),
        CheckConstraint(
            "record_origins IS NOT NULL AND json_array_length(record_origins) > 0",
            name="ck_incidents_record_origins_nonempty",
        ),
        CheckConstraint(
            "period_start IS NULL OR period_end IS NULL OR period_start < period_end",
            name="ck_incidents_period_order",
        ),
        Index("ix_incidents_owner_created", "requested_by", "created_at"),
        Index("ix_incidents_simulation_run", "simulation_run_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    investigation_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("investigations.id", ondelete="SET NULL")
    )
    requested_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    scenario_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("simulation_scenarios.id", ondelete="RESTRICT")
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="MEDIUM")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="OPEN")
    domains: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    root_cause_classification: Mapped[str] = mapped_column(String(20), nullable=False)
    root_cause_summary: Mapped[str | None] = mapped_column(Text)
    root_cause_evidence_refs: Mapped[list[dict[str, object]] | None] = mapped_column(JSON)
    record_origins: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    simulation_run_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    outcomes: Mapped[list["IncidentOutcome"]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )
    learning_documents: Mapped[list["IncidentLearningDocument"]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )


class IncidentOutcome(Base):
    __tablename__ = "incident_outcomes"
    __table_args__ = (
        CheckConstraint(
            "status IN ('MEASURED', 'NOT_MEASURED')", name="ck_incident_outcomes_status"
        ),
        CheckConstraint(
            "(status = 'MEASURED' AND measured_outcome IS NOT NULL AND measured_at IS NOT NULL) "
            "OR (status = 'NOT_MEASURED' AND measured_outcome IS NULL AND measured_at IS NULL)",
            name="ck_incident_outcomes_measurement_consistency",
        ),
        Index("ix_incident_outcomes_incident_measured", "incident_id", "measured_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    incident_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
    )
    action_execution_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    measured_outcome: Mapped[dict[str, object] | None] = mapped_column(JSON(none_as_null=True))
    evidence_refs: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False)
    measured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    incident: Mapped[Incident] = relationship(back_populates="outcomes")


class IncidentLearningDocument(Base):
    __tablename__ = "incident_learning_documents"
    __table_args__ = (
        UniqueConstraint("incident_id", "learning_version", name="uq_incident_learning_version"),
        CheckConstraint("embedding_dimension > 0", name="ck_learning_embedding_dimension"),
        CheckConstraint(
            "indexing_status IN ('PENDING', 'INDEXED', 'FAILED')",
            name="ck_learning_indexing_status",
        ),
        Index("ix_incident_learning_index_status", "indexing_status", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    incident_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
    )
    learning_version: Mapped[int] = mapped_column(Integer, nullable=False)
    document_text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(200), nullable=False)
    embedding_version: Mapped[str] = mapped_column(String(80), nullable=False)
    embedding_dimension: Mapped[int] = mapped_column(Integer, nullable=False)
    point_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), unique=True, nullable=False)
    indexing_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING", server_default="PENDING"
    )
    last_error: Mapped[str | None] = mapped_column(String(120))
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    incident: Mapped[Incident] = relationship(back_populates="learning_documents")
