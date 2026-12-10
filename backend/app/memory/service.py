"""PostgreSQL-first incident learning and vector-index lifecycle."""

import logging
from datetime import UTC, date, datetime
from importlib.metadata import version as package_version
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.database.models.memory import Incident, IncidentLearningDocument, IncidentOutcome
from app.memory.embeddings import embed_text
from app.memory.qdrant import (
    create_client,
    deterministic_point_id,
    upsert_learning_document,
)

logger = logging.getLogger(__name__)


class IncidentLearningInput(BaseModel):
    requested_by: UUID | None = None
    investigation_id: UUID | None = None
    scenario_id: UUID | None = None
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=8000)
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "MEDIUM"
    status: Literal["OPEN", "RESOLVED", "CLOSED"] = "OPEN"
    domains: list[str] = Field(min_length=1, max_length=5)
    root_cause_classification: Literal["SUPPORTED", "POSSIBLE", "UNKNOWN"] = "UNKNOWN"
    root_cause_summary: str | None = Field(default=None, max_length=4000)
    root_cause_evidence_refs: list[dict[str, object]] = Field(default_factory=list, max_length=100)
    record_origins: list[Literal["HISTORICAL", "SIMULATED"]] = Field(min_length=1, max_length=2)
    simulation_run_id: UUID | None = None
    period_start: date | None = None
    period_end: date | None = None
    outcome_status: Literal["MEASURED", "NOT_MEASURED"] = "NOT_MEASURED"
    measured_outcome: dict[str, object] | None = None
    evidence_refs: list[dict[str, object]] = Field(default_factory=list, max_length=100)
    measured_at: datetime | None = None

    @model_validator(mode="after")
    def validate_measurement(self) -> "IncidentLearningInput":
        if (self.period_start is None) != (self.period_end is None):
            raise ValueError("Both incident period bounds must be provided together.")
        if self.period_start and self.period_end and self.period_end <= self.period_start:
            raise ValueError("Incident period end must be after its start.")
        if ("SIMULATED" in self.record_origins) != (self.simulation_run_id is not None):
            raise ValueError("Simulated incident evidence requires its run ID.")
        if self.scenario_id is not None and self.simulation_run_id is None:
            raise ValueError("A scenario ID requires a simulation run ID.")
        if self.outcome_status == "MEASURED":
            if not self.measured_outcome or not self.evidence_refs or self.measured_at is None:
                raise ValueError(
                    "Measured outcomes require values, evidence references and measured_at."
                )
            if self.measured_at.tzinfo is None:
                raise ValueError("Measured outcomes require a timezone-aware measured_at value.")
        elif (
            self.measured_outcome is not None or self.measured_at is not None or self.evidence_refs
        ):
            raise ValueError(
                "NOT_MEASURED outcomes cannot include measurement values or references."
            )
        if self.root_cause_classification == "UNKNOWN" and self.root_cause_summary is not None:
            raise ValueError("An UNKNOWN root cause cannot include a cause summary.")
        if self.root_cause_classification != "UNKNOWN" and not self.root_cause_summary:
            raise ValueError("Supported or possible causes require an evidence-based summary.")
        if self.root_cause_classification != "UNKNOWN" and not self.root_cause_evidence_refs:
            raise ValueError("Supported or possible causes require evidence references.")
        if self.root_cause_classification == "UNKNOWN" and self.root_cause_evidence_refs:
            raise ValueError("An UNKNOWN root cause cannot have supporting evidence references.")
        for evidence_ref in [*self.root_cause_evidence_refs, *self.evidence_refs]:
            if not str(evidence_ref.get("evidence_id", "")).strip():
                raise ValueError("Each memory evidence reference requires an evidence_id.")
        return self


class MeasuredOutcomeInput(BaseModel):
    measured_outcome: dict[str, object]
    evidence_refs: list[dict[str, object]] = Field(min_length=1, max_length=100)
    measured_at: datetime

    @model_validator(mode="after")
    def validate_evidence(self) -> "MeasuredOutcomeInput":
        if not self.measured_outcome:
            raise ValueError("A measured outcome must include observed values.")
        if self.measured_at.tzinfo is None:
            raise ValueError("Measured outcomes require a timezone-aware measured_at value.")
        if any(not str(item.get("evidence_id", "")).strip() for item in self.evidence_refs):
            raise ValueError("Each outcome evidence reference requires an evidence_id.")
        return self


def _learning_text(incident: Incident, outcome: IncidentOutcome | None) -> str:
    lines = [
        f"Incident: {incident.title}",
        f"Domains: {', '.join(incident.domains)}",
        f"Summary: {incident.summary}",
        f"Root-cause classification: {incident.root_cause_classification}",
    ]
    if incident.root_cause_summary:
        lines.append(f"Root-cause summary: {incident.root_cause_summary}")
        if incident.root_cause_evidence_refs:
            ids = [str(item.get("evidence_id", "")) for item in incident.root_cause_evidence_refs]
            lines.append(f"Root-cause evidence IDs: {', '.join(filter(None, ids))}")
    if outcome and outcome.status == "MEASURED":
        lines.append(f"Measured outcome: {outcome.measured_outcome}")
        lines.append(f"Outcome measured at: {outcome.measured_at.isoformat()}")
    else:
        lines.append("Outcome status: NOT_MEASURED. No intervention success is claimed.")
    return "\n".join(lines)


def index_learning_document(
    session_factory: sessionmaker[Session],
    settings: Settings,
    document_id: UUID,
) -> None:
    """Index one committed PostgreSQL document; repeated upserts are idempotent."""
    with session_factory() as session:
        document = session.get(IncidentLearningDocument, document_id)
        if document is None:
            raise LookupError("Incident learning document was not found.")
        incident = session.get(Incident, document.incident_id)
        if incident is None:
            raise LookupError("Incident record was not found.")
        outcome = session.scalar(
            select(IncidentOutcome)
            .where(IncidentOutcome.incident_id == incident.id)
            .order_by(IncidentOutcome.created_at.desc())
            .limit(1)
        )
        vector = embed_text(document.document_text, settings)
        if len(vector) != document.embedding_dimension:
            raise ValueError("The embedding dimension does not match the learning document.")
        client = create_client(settings)
        upsert_learning_document(
            client,
            settings,
            document,
            incident,
            vector,
            has_measured_outcome=bool(outcome and outcome.status == "MEASURED"),
        )
        document.indexing_status = "INDEXED"
        document.indexed_at = datetime.now(UTC)
        document.last_error = None
        session.commit()


def record_incident_learning(
    session_factory: sessionmaker[Session],
    settings: Settings,
    payload: IncidentLearningInput,
) -> tuple[UUID, UUID, str]:
    """Commit structured incident facts first, then best-effort index them in Qdrant."""
    if payload.requested_by is None:
        raise ValueError("An incident requester is required.")
    if payload.simulation_run_id is not None and payload.scenario_id is None:
        raise ValueError("A simulation incident must include its scenario ID.")
    with session_factory() as session:
        incident = Incident(
            investigation_id=payload.investigation_id,
            requested_by=payload.requested_by,
            scenario_id=payload.scenario_id,
            title=payload.title,
            summary=payload.summary,
            severity=payload.severity,
            status=payload.status,
            domains=payload.domains,
            root_cause_classification=payload.root_cause_classification,
            root_cause_summary=payload.root_cause_summary,
            root_cause_evidence_refs=payload.root_cause_evidence_refs,
            record_origins=payload.record_origins,
            simulation_run_id=payload.simulation_run_id,
            period_start=payload.period_start,
            period_end=payload.period_end,
        )
        session.add(incident)
        session.flush()
        outcome = IncidentOutcome(
            incident_id=incident.id,
            status=payload.outcome_status,
            measured_outcome=payload.measured_outcome,
            evidence_refs=payload.evidence_refs,
            measured_at=payload.measured_at,
        )
        session.add(outcome)
        document = IncidentLearningDocument(
            incident_id=incident.id,
            learning_version=1,
            document_text=_learning_text(incident, outcome),
            embedding_model=settings.embedding_model,
            embedding_version=package_version("sentence-transformers"),
            embedding_dimension=settings.embedding_dimension,
            point_id=deterministic_point_id(incident.id, 1),
        )
        session.add(document)
        session.flush()
        incident_id, document_id = incident.id, document.id
        session.commit()

    try:
        index_learning_document(session_factory, settings, document_id)
    except Exception as error:
        logger.warning(
            "incident_memory_index_failed",
            extra={"incident_id": str(incident_id), "error_type": type(error).__name__},
        )
        with session_factory() as session:
            document = session.get(IncidentLearningDocument, document_id)
            if document is not None:
                document.indexing_status = "FAILED"
                document.last_error = type(error).__name__[:120]
                session.commit()
    with session_factory() as session:
        document = session.get(IncidentLearningDocument, document_id)
        return incident_id, document_id, document.indexing_status if document else "UNKNOWN"


def record_measured_outcome(
    session_factory: sessionmaker[Session],
    settings: Settings,
    incident_id: UUID,
    payload: MeasuredOutcomeInput,
) -> tuple[UUID, str]:
    """Append a measured outcome and a new learning version before vector indexing."""
    with session_factory() as session:
        incident = session.get(Incident, incident_id)
        if incident is None:
            raise LookupError("Incident record was not found.")
        outcome = IncidentOutcome(
            incident_id=incident.id,
            status="MEASURED",
            measured_outcome=payload.measured_outcome,
            evidence_refs=payload.evidence_refs,
            measured_at=payload.measured_at,
        )
        session.add(outcome)
        session.flush()
        latest_version = session.scalar(
            select(func.max(IncidentLearningDocument.learning_version)).where(
                IncidentLearningDocument.incident_id == incident.id
            )
        )
        learning_version = int(latest_version or 0) + 1
        document = IncidentLearningDocument(
            incident_id=incident.id,
            learning_version=learning_version,
            document_text=_learning_text(incident, outcome),
            embedding_model=settings.embedding_model,
            embedding_version=package_version("sentence-transformers"),
            embedding_dimension=settings.embedding_dimension,
            point_id=deterministic_point_id(incident.id, learning_version),
        )
        session.add(document)
        session.flush()
        document_id = document.id
        session.commit()

    try:
        index_learning_document(session_factory, settings, document_id)
    except Exception as error:
        logger.warning(
            "incident_outcome_memory_index_failed",
            extra={"incident_id": str(incident_id), "error_type": type(error).__name__},
        )
        with session_factory() as session:
            document = session.get(IncidentLearningDocument, document_id)
            if document is not None:
                document.indexing_status = "FAILED"
                document.last_error = type(error).__name__[:120]
                session.commit()
    with session_factory() as session:
        document = session.get(IncidentLearningDocument, document_id)
        return document_id, document.indexing_status if document else "UNKNOWN"
