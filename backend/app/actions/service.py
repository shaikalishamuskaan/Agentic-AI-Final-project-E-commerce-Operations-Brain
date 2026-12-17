"""Transactional action proposal, approval, and simulated execution services."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.actions.registry import (
    ActionPayload,
    ActionType,
    ApplySimulatedDiscount,
    CreateSupportTicket,
    PauseCampaign,
    RestockProduct,
    UpdateReorderLevel,
    validate_payload,
)
from app.audit.service import record_audit_event
from app.core.permissions import UserRole
from app.database.models import (
    ActionApproval,
    ActionExecution,
    ActionProposal,
    Investigation,
    OutboxEvent,
    SimulationActionResult,
    SimulationEvent,
    SimulationRun,
    SimulationScenario,
    User,
)
from app.simulation.schemas import SimulationConfig

APPROVAL_WINDOW = timedelta(hours=24)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class ActionValidationError(ValueError):
    """The proposal is not valid for the referenced simulation run."""


class ActionStateError(RuntimeError):
    """An action cannot transition from its current state."""


def _parse_payload(action_type: ActionType | str, raw_payload: dict[str, object]) -> ActionPayload:
    try:
        return validate_payload(action_type, raw_payload)
    except (ValidationError, ValueError) as error:
        raise ActionValidationError(
            "The payload does not match the selected simulated action."
        ) from error


def canonical_payload(
    action_type: ActionType | str, payload: ActionPayload
) -> tuple[dict[str, Any], str]:
    normalized = {
        "schema_version": "simulated-action-v1",
        "action_type": ActionType(action_type).value,
        "payload": payload.model_dump(mode="json"),
    }
    encoded = json.dumps(normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return normalized["payload"], hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def validate_run_target(
    session: Session,
    actor: User,
    action_type: ActionType | str,
    payload: ActionPayload,
) -> tuple[SimulationRun, SimulationConfig]:
    run = session.get(SimulationRun, payload.simulation_run_id)
    if run is None or run.status != "COMPLETED":
        raise ActionValidationError("The action must target a completed simulation run.")
    if actor.role != UserRole.ADMIN and actor.id != run.created_by:
        raise ActionValidationError("The selected simulation run is not available to this user.")
    scenario = session.get(SimulationScenario, run.scenario_id)
    if scenario is None:
        raise ActionValidationError("The simulation scenario could not be loaded.")
    try:
        configuration = SimulationConfig.model_validate(scenario.configuration)
    except ValueError as error:
        raise ActionValidationError("The simulation scenario is invalid.") from error

    ActionType(action_type)
    product_keys = {product.product_key for product in configuration.products}
    campaign_keys = {campaign.campaign_key for campaign in configuration.campaigns}
    if isinstance(payload, (RestockProduct, UpdateReorderLevel)):
        if payload.product_key not in product_keys:
            raise ActionValidationError("The product is not part of this simulation run.")
    elif isinstance(payload, PauseCampaign):
        if payload.campaign_key not in campaign_keys:
            raise ActionValidationError("The campaign is not part of this simulation run.")
    elif isinstance(payload, CreateSupportTicket):
        if payload.category not in configuration.support_categories:
            raise ActionValidationError("The ticket category is not supported by this simulation.")
    elif isinstance(payload, ApplySimulatedDiscount):
        if not set(payload.product_keys).issubset(product_keys):
            raise ActionValidationError("Every discounted product must belong to this simulation.")
        if payload.currency != configuration.currency:
            raise ActionValidationError("The discount currency must match the simulation currency.")
        run_start = configuration.start_date
        run_end = run_start + timedelta(days=configuration.duration_days)
        if payload.valid_from < run_start or payload.valid_until_exclusive > run_end:
            raise ActionValidationError(
                "Discount validity must remain inside the simulation period."
            )
    return run, configuration


def _action_event(
    run: SimulationRun,
    proposal: ActionProposal,
    event_key: str,
    event_type: str,
    entity_key: str,
    occurred_at: datetime,
    payload: dict[str, Any],
) -> SimulationEvent:
    return SimulationEvent(
        simulation_run_id=run.id,
        scenario_id=run.scenario_id,
        scenario_version=run.scenario_version,
        seed=run.seed,
        generator_version=run.generator_version,
        record_origin="SIMULATED",
        event_key=event_key,
        event_type=event_type,
        entity_key=entity_key,
        occurred_at=occurred_at,
        payload={**payload, "action_proposal_id": str(proposal.id)},
    )


def _apply_simulated_effect(
    session: Session,
    run: SimulationRun,
    proposal: ActionProposal,
    execution: ActionExecution,
    payload: ActionPayload,
    configuration: SimulationConfig,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    base_key = f"action:{proposal.id}:v{proposal.version}"
    products = {product.product_key: product for product in configuration.products}
    campaigns = {campaign.campaign_key: campaign for campaign in configuration.campaigns}
    if isinstance(payload, RestockProduct):
        product = products[payload.product_key]
        key = f"{base_key}:restock"
        session.add(
            _action_event(
                run,
                proposal,
                key,
                "inventory.movement",
                payload.product_key,
                now,
                {
                    "product_key": payload.product_key,
                    "source_product_id": product.source_product_id,
                    "source_warehouse_id": product.source_warehouse_id,
                    "movement_type": "approved_restock",
                    "units_delta": payload.quantity,
                    "reason": payload.reason,
                },
            )
        )
        return {
            "product_key": payload.product_key,
            "source_product_id": product.source_product_id,
            "source_warehouse_id": product.source_warehouse_id,
            "stock_added": payload.quantity,
        }
    if isinstance(payload, PauseCampaign):
        campaign = campaigns[payload.campaign_key]
        key = f"{base_key}:pause"
        session.add(
            _action_event(
                run,
                proposal,
                key,
                "campaign.status",
                payload.campaign_key,
                now,
                {
                    "status": "PAUSED",
                    "source_campaign_id": campaign.source_campaign_id,
                    "reason": payload.reason,
                },
            )
        )
        return {
            "campaign_key": payload.campaign_key,
            "source_campaign_id": campaign.source_campaign_id,
            "status": "PAUSED",
        }
    if isinstance(payload, UpdateReorderLevel):
        product = products[payload.product_key]
        key = f"{base_key}:reorder"
        session.add(
            _action_event(
                run,
                proposal,
                key,
                "inventory.movement",
                payload.product_key,
                now,
                {
                    "product_key": payload.product_key,
                    "source_product_id": product.source_product_id,
                    "source_warehouse_id": product.source_warehouse_id,
                    "movement_type": "approved_reorder_level_update",
                    "units_delta": 0,
                    "reorder_level": payload.new_reorder_level,
                    "reason": payload.reason,
                },
            )
        )
        return {
            "product_key": payload.product_key,
            "source_product_id": product.source_product_id,
            "source_warehouse_id": product.source_warehouse_id,
            "reorder_level": payload.new_reorder_level,
        }
    if isinstance(payload, CreateSupportTicket):
        ticket_key = f"{base_key}:ticket"
        ticket_payload = {
            "category": payload.category,
            "priority": payload.priority,
            "status": "OPEN",
            "description": payload.description,
            "customer_ref": payload.customer_ref,
            "narrative_provider": "approved_action",
            "narrative_version": "simulated-action-v1",
        }
        session.add_all(
            [
                _action_event(
                    run, proposal, ticket_key, "support.ticket", ticket_key, now, ticket_payload
                ),
                _action_event(
                    run,
                    proposal,
                    f"{base_key}:ticket-opened",
                    "support.event",
                    ticket_key,
                    now,
                    {"status": "OPEN", "event_type": "TICKET_CREATED"},
                ),
            ]
        )
        return {"ticket_key": ticket_key, "status": "OPEN", "category": payload.category}
    if isinstance(payload, ApplySimulatedDiscount):
        promo_key = f"{base_key}:discount"
        session.add(
            _action_event(
                run,
                proposal,
                promo_key,
                "campaign.status",
                promo_key,
                now,
                {
                    "status": "DISCOUNT_ACTIVE",
                    "product_keys": payload.product_keys,
                    "source_product_ids": [
                        products[key].source_product_id for key in payload.product_keys
                    ],
                    "discount_type": payload.discount_type,
                    "value": str(payload.value),
                    "currency": payload.currency,
                    "valid_from": payload.valid_from.isoformat(),
                    "valid_until_exclusive": payload.valid_until_exclusive.isoformat(),
                    "reason": payload.reason,
                },
            )
        )
        return {
            "promotion_key": promo_key,
            "source_product_ids": [products[key].source_product_id for key in payload.product_keys],
            "status": "DISCOUNT_ACTIVE",
        }
    raise ActionValidationError("The requested action has no registered simulated adapter.")


def create_proposal(
    session: Session,
    actor: User,
    action_type: ActionType,
    raw_payload: dict[str, object],
    investigation_id: UUID | None = None,
) -> ActionProposal:
    payload_model = _parse_payload(action_type, raw_payload)
    normalized, payload_hash = canonical_payload(action_type, payload_model)
    with session.begin():
        if investigation_id is not None:
            investigation = session.get(Investigation, investigation_id)
            if (
                investigation is None
                or (actor.role != UserRole.ADMIN and investigation.requested_by != actor.id)
                or investigation.simulation_run_id != payload_model.simulation_run_id
            ):
                raise ActionValidationError(
                    "The linked investigation must belong to this user and simulation run."
                )
        validate_run_target(session, actor, action_type, payload_model)
        proposal = ActionProposal(
            investigation_id=investigation_id,
            proposed_by=actor.id,
            simulation_run_id=payload_model.simulation_run_id,
            action_type=action_type.value,
            payload=normalized,
            payload_hash=payload_hash,
            version=1,
            status="DRAFT",
        )
        session.add(proposal)
        session.flush()
        record_audit_event(
            session,
            actor_id=actor.id,
            action="action.proposal.created",
            resource_type="action_proposal",
            resource_id=str(proposal.id),
            after_data={
                "action_type": proposal.action_type,
                "simulation_run_id": str(proposal.simulation_run_id),
                "payload_hash": proposal.payload_hash,
                "version": proposal.version,
            },
        )
        return proposal


def update_draft(
    session: Session,
    actor: User,
    proposal_id: UUID,
    raw_payload: dict[str, object],
) -> ActionProposal:
    with session.begin():
        proposal = session.scalar(
            select(ActionProposal).where(ActionProposal.id == proposal_id).with_for_update()
        )
        if proposal is None or proposal.proposed_by != actor.id:
            raise ActionStateError("The proposal is not available to this user.")
        if proposal.status not in {"DRAFT", "REJECTED"}:
            raise ActionStateError("Only draft or rejected proposals can be edited.")
        action_type = ActionType(proposal.action_type)
        payload_model = _parse_payload(action_type, raw_payload)
        validate_run_target(session, actor, action_type, payload_model)
        normalized, payload_hash = canonical_payload(action_type, payload_model)
        previous = {
            "status": proposal.status,
            "version": proposal.version,
            "payload_hash": proposal.payload_hash,
        }
        proposal.payload = normalized
        proposal.payload_hash = payload_hash
        proposal.simulation_run_id = payload_model.simulation_run_id
        proposal.version += 1
        proposal.status = "DRAFT"
        proposal.expires_at = None
        proposal.submitted_at = None
        proposal.completed_at = None
        proposal.failure_category = None
        record_audit_event(
            session,
            actor_id=actor.id,
            action="action.proposal.edited",
            resource_type="action_proposal",
            resource_id=str(proposal.id),
            before_data=previous,
            after_data={"version": proposal.version, "payload_hash": payload_hash},
        )
        session.flush()
        return proposal


def submit_proposal(session: Session, actor: User, proposal_id: UUID) -> ActionProposal:
    now = datetime.now(UTC)
    with session.begin():
        proposal = session.scalar(
            select(ActionProposal).where(ActionProposal.id == proposal_id).with_for_update()
        )
        if proposal is None or proposal.proposed_by != actor.id:
            raise ActionStateError("The proposal is not available to this user.")
        if proposal.status != "DRAFT":
            raise ActionStateError("Only draft proposals can be submitted.")
        payload_model = _parse_payload(proposal.action_type, proposal.payload)
        validate_run_target(session, actor, proposal.action_type, payload_model)
        normalized, current_hash = canonical_payload(proposal.action_type, payload_model)
        if current_hash != proposal.payload_hash:
            raise ActionStateError("The proposal payload hash does not match its stored payload.")
        proposal.payload = normalized
        proposal.status = "PENDING_APPROVAL"
        proposal.expires_at = now + APPROVAL_WINDOW
        proposal.submitted_at = now
        workflow_id = f"action-approval:{proposal.id}:v{proposal.version}"
        session.add(
            OutboxEvent(
                event_type="ACTION_APPROVAL_START",
                aggregate_id=proposal.id,
                payload={"proposal_id": str(proposal.id), "version": proposal.version},
                dedupe_key=f"action-approval-start:{proposal.id}:v{proposal.version}",
            )
        )
        record_audit_event(
            session,
            actor_id=actor.id,
            action="action.proposal.submitted",
            resource_type="action_proposal",
            resource_id=str(proposal.id),
            after_data={
                "status": proposal.status,
                "version": proposal.version,
                "payload_hash": proposal.payload_hash,
                "workflow_id": workflow_id,
            },
        )
        session.flush()
        return proposal


def decide_proposal(
    session: Session,
    actor: User,
    proposal_id: UUID,
    *,
    decision: str,
    version: int,
    payload_hash: str,
    comment: str | None,
) -> ActionProposal:
    if actor.role not in {UserRole.ADMIN, UserRole.OPS_MANAGER}:
        raise ActionStateError("This role cannot decide action proposals.")
    now = datetime.now(UTC)
    with session.begin():
        proposal = session.scalar(
            select(ActionProposal).where(ActionProposal.id == proposal_id).with_for_update()
        )
        if proposal is None:
            raise ActionStateError("The proposal was not found.")
        if proposal.proposed_by == actor.id:
            raise ActionStateError("A proposer cannot approve or reject their own action.")
        if proposal.status != "PENDING_APPROVAL":
            previous = session.scalar(
                select(ActionApproval).where(
                    ActionApproval.proposal_id == proposal.id,
                    ActionApproval.proposal_version == version,
                )
            )
            if (
                previous is not None
                and previous.decision == decision
                and previous.payload_hash == payload_hash
                and previous.approver_id == actor.id
            ):
                return proposal
            raise ActionStateError("The proposal is not pending approval.")
        if proposal.expires_at is None or _utc(proposal.expires_at) <= now:
            proposal.status = "EXPIRED"
            proposal.completed_at = now
            record_audit_event(
                session,
                actor_id=None,
                action="action.proposal.expired",
                resource_type="action_proposal",
                resource_id=str(proposal.id),
                before_data={"status": "PENDING_APPROVAL"},
                after_data={"status": "EXPIRED"},
            )
            session.flush()
            expired = True
        else:
            expired = False
        if not expired:
            if proposal.version != version or proposal.payload_hash != payload_hash:
                raise ActionStateError("The proposal version or payload hash is stale.")
            normalized, current_hash = canonical_payload(
                proposal.action_type, _parse_payload(proposal.action_type, proposal.payload)
            )
            if current_hash != proposal.payload_hash:
                raise ActionStateError("The proposal payload was changed after submission.")
            approval = ActionApproval(
                proposal_id=proposal.id,
                approver_id=actor.id,
                decision=decision,
                proposal_version=version,
                payload_hash=payload_hash,
                comment=comment,
            )
            session.add(approval)
            proposal.status = "APPROVED" if decision == "APPROVE" else "REJECTED"
            if decision == "REJECT":
                proposal.completed_at = now
            session.flush()
            session.add(
                OutboxEvent(
                    event_type="ACTION_DECISION",
                    aggregate_id=proposal.id,
                    payload={
                        "proposal_id": str(proposal.id),
                        "decision": decision,
                        "version": version,
                    },
                    dedupe_key=f"action-decision:{proposal.id}:v{version}",
                )
            )
            audit_decision = "approved" if decision == "APPROVE" else "rejected"
            record_audit_event(
                session,
                actor_id=actor.id,
                action=f"action.proposal.{audit_decision}",
                resource_type="action_proposal",
                resource_id=str(proposal.id),
                before_data={"status": "PENDING_APPROVAL"},
                after_data={
                    "status": proposal.status,
                    "version": version,
                    "payload_hash": payload_hash,
                    "approval_id": str(approval.id),
                },
            )
            session.flush()
    if expired:
        raise ActionStateError("The proposal has expired.")
    return proposal


def cancel_proposal(session: Session, actor: User, proposal_id: UUID) -> ActionProposal:
    with session.begin():
        proposal = session.scalar(
            select(ActionProposal).where(ActionProposal.id == proposal_id).with_for_update()
        )
        if proposal is None or (actor.role != UserRole.ADMIN and proposal.proposed_by != actor.id):
            raise ActionStateError("The proposal is not available to this user.")
        if proposal.status not in {"DRAFT", "PENDING_APPROVAL", "APPROVED"}:
            raise ActionStateError("This proposal can no longer be cancelled.")
        before = proposal.status
        proposal.status = "CANCELLED"
        proposal.completed_at = datetime.now(UTC)
        if before in {"PENDING_APPROVAL", "APPROVED"}:
            session.add(
                OutboxEvent(
                    event_type="ACTION_DECISION",
                    aggregate_id=proposal.id,
                    payload={
                        "proposal_id": str(proposal.id),
                        "decision": "CANCEL",
                        "version": proposal.version,
                    },
                    dedupe_key=f"action-cancel:{proposal.id}:v{proposal.version}",
                )
            )
        record_audit_event(
            session,
            actor_id=actor.id,
            action="action.proposal.cancelled",
            resource_type="action_proposal",
            resource_id=str(proposal.id),
            before_data={"status": before},
            after_data={"status": "CANCELLED"},
        )
        return proposal


def execute_approved_action(
    session: Session, proposal_id: UUID, expected_version: int | None = None
) -> dict[str, Any]:
    """Revalidate every approval invariant and commit one isolated effect atomically."""
    now = datetime.now(UTC)
    with session.begin():
        proposal = session.scalar(
            select(ActionProposal).where(ActionProposal.id == proposal_id).with_for_update()
        )
        if proposal is None:
            raise ActionValidationError("The proposal was not found.")
        if expected_version is not None and proposal.version != expected_version:
            raise ActionValidationError("The approval workflow targets a stale proposal version.")
        existing = session.scalar(
            select(ActionExecution).where(ActionExecution.proposal_id == proposal.id)
        )
        if existing is not None and existing.status == "EXECUTED":
            return existing.result or {}
        approval = session.scalar(
            select(ActionApproval)
            .where(
                ActionApproval.proposal_id == proposal.id,
                ActionApproval.proposal_version == proposal.version,
                ActionApproval.decision == "APPROVE",
            )
            .with_for_update()
        )
        if proposal.status != "APPROVED" or approval is None:
            raise ActionValidationError("Only an approved proposal can execute.")
        if approval.approver_id == proposal.proposed_by:
            raise ActionValidationError("The proposer cannot execute their own approval.")
        if (
            approval.payload_hash != proposal.payload_hash
            or approval.proposal_version != proposal.version
        ):
            raise ActionValidationError("The approval does not match the current proposal version.")
        if proposal.expires_at is None or _utc(proposal.expires_at) <= now:
            raise ActionValidationError("The proposal expired before execution.")
        executor = session.get(User, approval.approver_id)
        if (
            executor is None
            or not executor.is_active
            or executor.role not in {UserRole.ADMIN, UserRole.OPS_MANAGER}
        ):
            raise ActionValidationError("The approving user is not authorized to execute actions.")
        proposer = session.get(User, proposal.proposed_by)
        if (
            proposer is None
            or not proposer.is_active
            or proposer.role not in {UserRole.ADMIN, UserRole.OPS_MANAGER}
        ):
            raise ActionValidationError(
                "The proposer is not authorized to act on this simulation run."
            )
        payload_model = _parse_payload(proposal.action_type, proposal.payload)
        normalized, current_hash = canonical_payload(proposal.action_type, payload_model)
        if current_hash != proposal.payload_hash or normalized != proposal.payload:
            raise ActionValidationError("The proposal payload failed its integrity check.")
        run, configuration = validate_run_target(
            session, proposer, proposal.action_type, payload_model
        )
        if run.id != proposal.simulation_run_id:
            raise ActionValidationError("The simulation run does not match the submitted proposal.")

        proposal.status = "EXECUTING"
        execution = existing or ActionExecution(
            proposal_id=proposal.id,
            approval_id=approval.id,
            executor_id=executor.id,
            simulation_run_id=run.id,
            idempotency_key=f"action:{proposal.id}:v{proposal.version}",
            adapter=f"simulated:{proposal.action_type.lower()}:v1",
            status="EXECUTING",
        )
        session.add(execution)
        session.flush()
        result = _apply_simulated_effect(
            session, run, proposal, execution, payload_model, configuration
        )
        execution.status = "EXECUTED"
        execution.result = result
        execution.completed_at = datetime.now(UTC)
        proposal.status = "EXECUTED"
        proposal.completed_at = execution.completed_at
        action_result = SimulationActionResult(
            simulation_run_id=run.id,
            record_origin="SIMULATED",
            action_execution_id=execution.id,
            idempotency_key=execution.idempotency_key,
            action_type=proposal.action_type,
            before_state=None,
            after_state=result,
            result={"status": "EXECUTED", "action_type": proposal.action_type, **result},
        )
        session.add(action_result)
        record_audit_event(
            session,
            actor_id=executor.id,
            action="action.proposal.executed",
            resource_type="action_proposal",
            resource_id=str(proposal.id),
            before_data={"status": "APPROVED"},
            after_data={
                "status": "EXECUTED",
                "execution_id": str(execution.id),
                "simulation_run_id": str(run.id),
                "action_type": proposal.action_type,
                "result": result,
            },
        )
        session.flush()
        return result


def expire_proposal(session: Session, proposal_id: UUID) -> None:
    with session.begin():
        proposal = session.scalar(
            select(ActionProposal).where(ActionProposal.id == proposal_id).with_for_update()
        )
        if (
            proposal is not None
            and proposal.status == "PENDING_APPROVAL"
            and proposal.expires_at is not None
            and _utc(proposal.expires_at) <= datetime.now(UTC)
        ):
            proposal.status = "EXPIRED"
            proposal.completed_at = datetime.now(UTC)
            record_audit_event(
                session,
                actor_id=None,
                action="action.proposal.expired",
                resource_type="action_proposal",
                resource_id=str(proposal.id),
                before_data={"status": "PENDING_APPROVAL"},
                after_data={"status": "EXPIRED"},
            )
