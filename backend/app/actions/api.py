"""HTTP API for proposing and approving isolated simulated operations."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.actions.registry import ActionType
from app.actions.service import (
    ActionStateError,
    ActionValidationError,
    cancel_proposal,
    create_proposal,
    decide_proposal,
    submit_proposal,
    update_draft,
)
from app.auth.dependencies import get_current_user, require_roles
from app.core.exceptions import ApiError
from app.core.permissions import UserRole
from app.database.models import ActionApproval, ActionProposal, User
from app.database.session import get_session

router = APIRouter(prefix="/action-proposals", tags=["actions"])
action_operators = require_roles(UserRole.ADMIN, UserRole.OPS_MANAGER)


class ProposalCreate(BaseModel):
    action_type: ActionType
    payload: dict[str, object]
    investigation_id: UUID | None = None


class DecisionRequest(BaseModel):
    version: int = Field(ge=1)
    payload_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    comment: str | None = Field(default=None, max_length=2000)


def _translate(error: Exception) -> None:
    if isinstance(error, ActionValidationError):
        raise ApiError(422, "INVALID_ACTION", str(error)) from error
    if isinstance(error, ActionStateError):
        raise ApiError(409, "INVALID_ACTION_STATE", str(error)) from error
    raise error


def _response(session: Session, item: ActionProposal) -> dict[str, object]:
    approvals = session.scalars(
        select(ActionApproval)
        .where(ActionApproval.proposal_id == item.id)
        .order_by(ActionApproval.decided_at)
    ).all()
    return {
        "id": str(item.id),
        "investigation_id": str(item.investigation_id) if item.investigation_id else None,
        "simulation_run_id": str(item.simulation_run_id),
        "action_type": item.action_type,
        "payload": item.payload,
        "payload_hash": item.payload_hash,
        "version": item.version,
        "status": item.status,
        "proposed_by": str(item.proposed_by),
        "expires_at": item.expires_at.isoformat() if item.expires_at else None,
        "created_at": item.created_at.isoformat() if item.created_at else None,
        "completed_at": item.completed_at.isoformat() if item.completed_at else None,
        "failure_category": item.failure_category,
        "approvals": [
            {
                "approver_id": str(approval.approver_id),
                "decision": approval.decision,
                "comment": approval.comment,
                "decided_at": approval.decided_at.isoformat(),
            }
            for approval in approvals
        ],
    }


def _visible(session: Session, proposal_id: UUID, actor: User) -> ActionProposal:
    item = session.get(ActionProposal, proposal_id)
    if item is None or (
        actor.role not in {UserRole.ADMIN, UserRole.OPS_MANAGER} and actor.id != item.proposed_by
    ):
        raise ApiError(404, "RESOURCE_NOT_FOUND", "The requested resource was not found.")
    return item


@router.post("", status_code=status.HTTP_201_CREATED)
def post_proposal(
    payload: ProposalCreate,
    actor: User = Depends(action_operators),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    try:
        proposal = create_proposal(
            session, actor, payload.action_type, payload.payload, payload.investigation_id
        )
    except (ActionStateError, ActionValidationError) as error:
        _translate(error)
    return _response(session, proposal)


@router.get("")
def get_proposals(
    status_filter: str | None = Query(default=None, alias="status"),
    actor: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[dict[str, object]]:
    query = select(ActionProposal).order_by(ActionProposal.created_at.desc())
    if actor.role not in {UserRole.ADMIN, UserRole.OPS_MANAGER}:
        query = query.where(ActionProposal.proposed_by == actor.id)
    if status_filter:
        query = query.where(ActionProposal.status == status_filter.upper())
    return [_response(session, item) for item in session.scalars(query).all()]


@router.get("/{proposal_id}")
def get_proposal(
    proposal_id: UUID,
    actor: User = Depends(action_operators),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    return _response(session, _visible(session, proposal_id, actor))


@router.patch("/{proposal_id}")
def patch_proposal(
    proposal_id: UUID,
    payload: dict[str, object],
    actor: User = Depends(action_operators),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    try:
        proposal = update_draft(session, actor, proposal_id, payload)
    except (ActionStateError, ActionValidationError) as error:
        _translate(error)
    return _response(session, proposal)


@router.post("/{proposal_id}/submit")
def post_submit(
    proposal_id: UUID,
    actor: User = Depends(action_operators),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    try:
        proposal = submit_proposal(session, actor, proposal_id)
    except (ActionStateError, ActionValidationError) as error:
        _translate(error)
    return _response(session, proposal)


@router.post("/{proposal_id}/approve")
def post_approve(
    proposal_id: UUID,
    payload: DecisionRequest,
    actor: User = Depends(action_operators),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    try:
        proposal = decide_proposal(
            session,
            actor,
            proposal_id,
            decision="APPROVE",
            version=payload.version,
            payload_hash=payload.payload_hash,
            comment=payload.comment,
        )
    except (ActionStateError, ActionValidationError) as error:
        _translate(error)
    return _response(session, proposal)


@router.post("/{proposal_id}/reject")
def post_reject(
    proposal_id: UUID,
    payload: DecisionRequest,
    actor: User = Depends(action_operators),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    try:
        proposal = decide_proposal(
            session,
            actor,
            proposal_id,
            decision="REJECT",
            version=payload.version,
            payload_hash=payload.payload_hash,
            comment=payload.comment,
        )
    except (ActionStateError, ActionValidationError) as error:
        _translate(error)
    return _response(session, proposal)


@router.post("/{proposal_id}/cancel")
def post_cancel(
    proposal_id: UUID,
    actor: User = Depends(action_operators),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    try:
        proposal = cancel_proposal(session, actor, proposal_id)
    except (ActionStateError, ActionValidationError) as error:
        _translate(error)
    return _response(session, proposal)
