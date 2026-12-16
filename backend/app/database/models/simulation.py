"""Versioned simulation scenarios, runs, events, and isolated action effects."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class SimulationScenario(Base):
    __tablename__ = "simulation_scenarios"
    __table_args__ = (
        UniqueConstraint("scenario_key", "scenario_version", name="uq_simulation_scenario_version"),
        CheckConstraint("length(scenario_key) > 0", name="ck_simulation_scenario_key_nonempty"),
        Index("ix_simulation_scenarios_created", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    scenario_key: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    scenario_version: Mapped[str] = mapped_column(String(40), nullable=False)
    configuration: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SimulationRun(Base):
    __tablename__ = "simulation_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('RUNNING', 'COMPLETED', 'FAILED', 'RESET')",
            name="ck_simulation_runs_status",
        ),
        CheckConstraint(
            "baseline_origin IS NULL OR baseline_origin = 'HISTORICAL'",
            name="ck_simulation_run_baseline_origin",
        ),
        Index("ix_simulation_runs_scenario_created", "scenario_id", "created_at"),
        Index("ix_simulation_runs_owner_status", "created_by", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    scenario_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("simulation_scenarios.id", ondelete="RESTRICT"),
        nullable=False,
    )
    scenario_version: Mapped[str] = mapped_column(String(40), nullable=False)
    seed: Mapped[int] = mapped_column(BigInteger, nullable=False)
    generator_version: Mapped[str] = mapped_column(String(40), nullable=False)
    baseline_source_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("dataset_sources.source_id", ondelete="RESTRICT")
    )
    baseline_origin: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(80))


class SimulationEvent(Base):
    __tablename__ = "simulation_events"
    __table_args__ = (
        CheckConstraint("record_origin = 'SIMULATED'", name="ck_simulation_events_origin"),
        CheckConstraint(
            "event_type IN ('inventory.snapshot', 'inventory.movement', "
            "'sales.daily', 'payment.daily', 'product.funnel', 'campaign.metric', "
            "'campaign.status', "
            "'support.ticket', 'support.event')",
            name="ck_simulation_events_type",
        ),
        UniqueConstraint("simulation_run_id", "event_key", name="uq_simulation_event_run_key"),
        Index("ix_simulation_events_run_time", "simulation_run_id", "occurred_at"),
        Index("ix_simulation_events_run_type", "simulation_run_id", "event_type"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    simulation_run_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("simulation_runs.id", ondelete="CASCADE"), nullable=False
    )
    scenario_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("simulation_scenarios.id", ondelete="RESTRICT"),
        nullable=False,
    )
    scenario_version: Mapped[str] = mapped_column(String(40), nullable=False)
    seed: Mapped[int] = mapped_column(BigInteger, nullable=False)
    generator_version: Mapped[str] = mapped_column(String(40), nullable=False)
    record_origin: Mapped[str] = mapped_column(String(20), nullable=False, default="SIMULATED")
    event_key: Mapped[str] = mapped_column(String(160), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_key: Mapped[str] = mapped_column(String(160), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SimulationActionResult(Base):
    __tablename__ = "simulation_action_results"
    __table_args__ = (
        UniqueConstraint(
            "simulation_run_id", "idempotency_key", name="uq_sim_action_run_idempotency"
        ),
        CheckConstraint("record_origin = 'SIMULATED'", name="ck_simulation_action_result_origin"),
        Index("ix_simulation_action_results_run_created", "simulation_run_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    simulation_run_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("simulation_runs.id", ondelete="RESTRICT"), nullable=False
    )
    record_origin: Mapped[str] = mapped_column(String(20), nullable=False, default="SIMULATED")
    action_execution_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    action_type: Mapped[str] = mapped_column(String(60), nullable=False)
    before_state: Mapped[dict[str, object] | None] = mapped_column(JSON)
    after_state: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    result: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
