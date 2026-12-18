"""Authenticated operator endpoints for durable incident learning records."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth.dependencies import require_roles
from app.core.exceptions import ApiError
from app.core.permissions import UserRole
from app.database.models import User
from app.database.models.core import Investigation
from app.database.models.memory import Incident, IncidentLearningDocument
from app.database.models.simulation import SimulationRun
from app.database.session import get_session
from app.memory.service import (
    IncidentLearningInput,
    MeasuredOutcomeInput,
    index_learning_document,
    record_incident_learning,
    record_measured_outcome,
)

router = APIRouter(prefix="/incidents", tags=["incident memory"])
incident_operators = require_roles(UserRole.ADMIN, UserRole.OPS_MANAGER)


@router.get("")
def list_incident_history(
    actor: User = Depends(incident_operators),
    session: Session = Depends(get_session),
) -> list[dict[str, object]]:
    """Return owner-scoped incident history with its recorded outcomes."""
    query = select(Incident).options(
        selectinload(Incident.outcomes),
        selectinload(Incident.learning_documents),
    )
    if actor.role != UserRole.ADMIN:
        query = query.where(Incident.requested_by == actor.id)
    incidents = session.scalars(query.order_by(Incident.created_at.desc()).limit(100)).all()
    history = []
    for incident in incidents:
        latest_document = max(
            incident.learning_documents,
            key=lambda document: document.learning_version,
            default=None,
        )
        history.append(
            {
                "id": str(incident.id),
                "title": incident.title,
                "summary": incident.summary,
                "severity": incident.severity,
                "status": incident.status,
                "domains": incident.domains,
                "root_cause_classification": incident.root_cause_classification,
                "root_cause_summary": incident.root_cause_summary,
                "record_origins": incident.record_origins,
                "period_start": incident.period_start.isoformat()
                if incident.period_start
                else None,
                "period_end": incident.period_end.isoformat() if incident.period_end else None,
                "created_at": incident.created_at.isoformat() if incident.created_at else None,
                "learning_document_id": str(latest_document.id) if latest_document else None,
                "learning_version": latest_document.learning_version if latest_document else None,
                "indexing_status": latest_document.indexing_status if latest_document else None,
                "outcomes": [
                    {
                        "status": outcome.status,
                        "measured_outcome": outcome.measured_outcome,
                        "evidence_refs": outcome.evidence_refs,
                        "measured_at": outcome.measured_at.isoformat()
                        if outcome.measured_at
                        else None,
                    }
                    for outcome in sorted(incident.outcomes, key=lambda item: item.created_at)
                ],
            }
        )
    return history


class IncidentLearningResponse(BaseModel):
    incident_id: UUID
    learning_document_id: UUID
    indexing_status: str
    outcome_status: str


class OutcomeLearningResponse(BaseModel):
    learning_document_id: UUID
    indexing_status: str


@router.post("/learn", response_model=IncidentLearningResponse, status_code=201)
def learn_from_incident(
    payload: IncidentLearningInput,
    request: Request,
    actor: User = Depends(incident_operators),
) -> IncidentLearningResponse:
    """Store incident facts in PostgreSQL before attempting semantic indexing."""
    scenario_id = None
    with request.app.state.session_factory() as session:
        if payload.investigation_id is not None:
            investigation = session.get(Investigation, payload.investigation_id)
            if investigation is None or (
                actor.role != "ADMIN" and investigation.requested_by != actor.id
            ):
                raise ApiError(404, "RESOURCE_NOT_FOUND", "The investigation was not found.")
        if payload.simulation_run_id is not None:
            run = session.get(SimulationRun, payload.simulation_run_id)
            if run is None or (actor.role != "ADMIN" and run.created_by != actor.id):
                raise ApiError(404, "RESOURCE_NOT_FOUND", "The simulation run was not found.")
            scenario_id = run.scenario_id
    safe_payload = payload.model_copy(update={"requested_by": actor.id, "scenario_id": scenario_id})
    incident_id, document_id, indexing_status = record_incident_learning(
        request.app.state.session_factory,
        request.app.state.settings,
        safe_payload,
    )
    return IncidentLearningResponse(
        incident_id=incident_id,
        learning_document_id=document_id,
        indexing_status=indexing_status,
        outcome_status=payload.outcome_status,
    )


@router.post("/learning-documents/{document_id}/index", status_code=204)
def reindex_learning_document(
    document_id: UUID,
    request: Request,
    actor: User = Depends(incident_operators),
) -> None:
    """Retry vector indexing without modifying the authoritative PostgreSQL record."""
    with request.app.state.session_factory() as session:
        document = session.get(IncidentLearningDocument, document_id)
        incident = session.get(Incident, document.incident_id) if document else None
        if (
            document is None
            or incident is None
            or (actor.role != "ADMIN" and incident.requested_by != actor.id)
        ):
            raise ApiError(404, "RESOURCE_NOT_FOUND", "The learning document was not found.")
    try:
        index_learning_document(
            request.app.state.session_factory,
            request.app.state.settings,
            document_id,
        )
    except Exception as error:
        raise ApiError(
            503,
            "INCIDENT_MEMORY_UNAVAILABLE",
            "The learning document could not be indexed; its PostgreSQL record is retained.",
        ) from error


@router.post("/{incident_id}/outcomes", response_model=OutcomeLearningResponse, status_code=201)
def add_measured_outcome(
    incident_id: UUID,
    payload: MeasuredOutcomeInput,
    request: Request,
    actor: User = Depends(incident_operators),
) -> OutcomeLearningResponse:
    """Append an evidence-referenced measurement and create a new learning version."""
    with request.app.state.session_factory() as session:
        incident = session.get(Incident, incident_id)
        if incident is None or (actor.role != "ADMIN" and incident.requested_by != actor.id):
            raise ApiError(404, "RESOURCE_NOT_FOUND", "The incident was not found.")
    try:
        document_id, indexing_status = record_measured_outcome(
            request.app.state.session_factory,
            request.app.state.settings,
            incident_id,
            payload,
        )
    except LookupError as error:
        raise ApiError(404, "RESOURCE_NOT_FOUND", "The incident was not found.") from error
    return OutcomeLearningResponse(
        learning_document_id=document_id,
        indexing_status=indexing_status,
    )
