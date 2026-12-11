"""Synchronous evaluation and durable investigation API endpoints."""

from datetime import datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.contracts import InvestigationReport, InvestigationRequest
from app.agents.graph import InvestigationValidationError, invoke_investigation
from app.agents.planner import PlannerProviderError
from app.auth.dependencies import get_current_user
from app.core.exceptions import ApiError
from app.core.request_context import current_request_id
from app.core.time import business_date_utc_bounds
from app.database.models import (
    Investigation,
    OutboxEvent,
    User,
)
from app.database.models import (
    InvestigationReport as InvestigationReportRecord,
)
from app.database.session import get_session

router = APIRouter(prefix="/investigations", tags=["investigations"])


class InvestigationAccepted(BaseModel):
    investigation_id: UUID
    status: str
    polling_url: str


class InvestigationStatus(BaseModel):
    investigation_id: UUID
    status: str
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    workflow_id: str
    failure_category: str | None


def _visible_investigation(session: Session, investigation_id: UUID, actor: User) -> Investigation:
    record = session.get(Investigation, investigation_id)
    if record is None or (actor.role != "ADMIN" and record.requested_by != actor.id):
        raise ApiError(404, "RESOURCE_NOT_FOUND", "The requested resource was not found.")
    return record


@router.post("", response_model=InvestigationAccepted, status_code=status.HTTP_202_ACCEPTED)
def create_investigation(
    payload: InvestigationRequest,
    response: Response,
    actor: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> InvestigationAccepted:
    """Atomically persist the request and its Temporal start notification."""
    investigation_id = uuid4()
    workflow_id = f"business-investigation:{investigation_id}"
    start, end = (
        business_date_utc_bounds(payload.start_date, payload.end_date_exclusive)
        if payload.start_date is not None and payload.end_date_exclusive is not None
        else (None, None)
    )
    record = Investigation(
        id=investigation_id,
        requested_by=actor.id,
        query=payload.question,
        data_mode=payload.data_mode.value,
        simulation_run_id=payload.simulation_run_id,
        period_start=start,
        period_end=end,
        request_id=current_request_id(),
        status="QUEUED",
        temporal_workflow_id=workflow_id,
    )
    event = OutboxEvent(
        event_type="INVESTIGATION_START",
        aggregate_id=investigation_id,
        payload={"investigation_id": str(investigation_id)},
        dedupe_key=f"investigation-start:{investigation_id}",
    )
    try:
        session.add_all([record, event])
        session.commit()
    except Exception:
        session.rollback()
        raise
    polling_url = f"/api/v1/investigations/{investigation_id}"
    response.headers["Location"] = polling_url
    return InvestigationAccepted(
        investigation_id=investigation_id,
        status="QUEUED",
        polling_url=polling_url,
    )


@router.get("/{investigation_id}", response_model=InvestigationStatus)
def get_investigation(
    investigation_id: UUID,
    actor: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> InvestigationStatus:
    record = _visible_investigation(session, investigation_id, actor)
    return InvestigationStatus(
        investigation_id=record.id,
        status=record.status,
        created_at=record.created_at,
        started_at=record.started_at,
        completed_at=record.completed_at,
        workflow_id=record.temporal_workflow_id or f"business-investigation:{record.id}",
        failure_category=record.failure_category,
    )


@router.get("/{investigation_id}/report", response_model=InvestigationReport)
def get_investigation_report(
    investigation_id: UUID,
    actor: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> InvestigationReport:
    record = _visible_investigation(session, investigation_id, actor)
    report = session.scalar(
        select(InvestigationReportRecord).where(
            InvestigationReportRecord.investigation_id == record.id
        )
    )
    if record.status != "COMPLETED" or report is None:
        raise ApiError(409, "REPORT_NOT_READY", "The investigation report is not ready.")
    return InvestigationReport.model_validate(report.report_json)


@router.post("/analyze", response_model=InvestigationReport)
def analyze_investigation(
    payload: InvestigationRequest,
    request: Request,
    actor: User = Depends(get_current_user),
) -> InvestigationReport:
    """Run the Phase 8 graph synchronously without persisting an investigation report."""
    try:
        return invoke_investigation(
            payload,
            session_factory=request.app.state.session_factory,
            actor=actor,
            settings=request.app.state.settings,
            request_id=current_request_id(),
        )
    except InvestigationValidationError as error:
        raise ApiError(
            404,
            "RESOURCE_NOT_FOUND",
            "The selected simulation run was not found.",
        ) from error
    except PlannerProviderError as error:
        raise ApiError(
            503,
            "INVESTIGATION_PROVIDER_UNAVAILABLE",
            "The configured investigation provider is temporarily unavailable.",
        ) from error
