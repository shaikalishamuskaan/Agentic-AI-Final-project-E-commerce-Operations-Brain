"""Synchronous, non-persistent investigation analysis endpoint for graph evaluation."""

from fastapi import APIRouter, Depends, Request

from app.agents.contracts import InvestigationReport, InvestigationRequest
from app.agents.graph import InvestigationValidationError, invoke_investigation
from app.agents.planner import PlannerProviderError
from app.auth.dependencies import get_current_user
from app.core.exceptions import ApiError
from app.database.models import User

router = APIRouter(prefix="/investigations", tags=["investigations"])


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
