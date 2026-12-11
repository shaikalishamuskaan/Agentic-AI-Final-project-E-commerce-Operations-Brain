"""Durable approval wait and execution workflow for simulated actions."""

from datetime import timedelta
from typing import Any

from temporalio import activity, workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError


@workflow.defn(name="ActionApprovalWorkflow")
class ActionApprovalWorkflow:
    def __init__(self) -> None:
        self.decision: str | None = None

    @workflow.signal
    async def decide(self, decision: str) -> None:
        self.decision = decision

    @workflow.run
    async def run(self, proposal_id: str, version: int) -> str:
        try:
            await workflow.wait_condition(
                lambda: self.decision is not None,
                timeout=timedelta(hours=24),
                timeout_summary="action_approval_window_expired",
            )
        except TimeoutError:
            await workflow.execute_activity(
                "expire_simulated_action",
                proposal_id,
                start_to_close_timeout=timedelta(seconds=30),
            )
            return "EXPIRED"
        if self.decision != "APPROVE":
            return self.decision or "CANCELLED"
        retry = RetryPolicy(initial_interval=timedelta(seconds=2), maximum_attempts=4)
        try:
            await workflow.execute_activity(
                "execute_simulated_action",
                args=[proposal_id, version],
                start_to_close_timeout=timedelta(minutes=2),
                retry_policy=retry,
            )
            return "EXECUTED"
        except ActivityError as error:
            category = type(error.cause).__name__ if error.cause is not None else "ActivityFailure"
            await workflow.execute_activity(
                "fail_simulated_action",
                args=[proposal_id, category[:80]],
                start_to_close_timeout=timedelta(seconds=30),
            )
            return "FAILED"


class ActionActivities:
    def __init__(self, session_factory) -> None:
        self.session_factory = session_factory

    @activity.defn(name="execute_simulated_action")
    async def execute_action(self, proposal_id: str, version: int) -> dict[str, Any]:
        from uuid import UUID

        from app.actions.service import execute_approved_action

        with self.session_factory() as session:
            return execute_approved_action(session, UUID(proposal_id), expected_version=version)

    @activity.defn(name="expire_simulated_action")
    async def expire_action(self, proposal_id: str) -> None:
        from uuid import UUID

        from app.actions.service import expire_proposal

        with self.session_factory() as session:
            expire_proposal(session, UUID(proposal_id))

    @activity.defn(name="fail_simulated_action")
    async def fail_action(self, proposal_id: str, category: str) -> None:
        from datetime import UTC, datetime
        from uuid import UUID

        from sqlalchemy import select

        from app.audit.service import record_audit_event
        from app.database.models import ActionExecution, ActionProposal

        with self.session_factory() as session:
            proposal = session.scalar(
                select(ActionProposal)
                .where(ActionProposal.id == UUID(proposal_id))
                .with_for_update()
            )
            if proposal is None or proposal.status in {"EXECUTED", "FAILED", "CANCELLED"}:
                return
            proposal.status = "FAILED"
            proposal.failure_category = category[:80]
            proposal.completed_at = datetime.now(UTC)
            execution = session.scalar(
                select(ActionExecution).where(ActionExecution.proposal_id == proposal.id)
            )
            if execution is not None:
                execution.status = "FAILED"
                execution.error_category = category[:80]
                execution.completed_at = proposal.completed_at
            record_audit_event(
                session,
                actor_id=None,
                action="action.proposal.execution_failed",
                resource_type="action_proposal",
                resource_id=str(proposal.id),
                after_data={"status": "FAILED", "failure_category": category[:80]},
            )
            session.commit()
