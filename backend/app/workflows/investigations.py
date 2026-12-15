"""Deterministic Temporal workflow for a persisted business investigation."""

from datetime import timedelta
from typing import Any

from temporalio import activity, workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError


@workflow.defn(name="BusinessInvestigationWorkflow")
class BusinessInvestigationWorkflow:
    @workflow.run
    async def run(self, investigation_id: str) -> str:
        policy = RetryPolicy(
            initial_interval=timedelta(seconds=2),
            backoff_coefficient=2,
            maximum_interval=timedelta(seconds=30),
            maximum_attempts=4,
        )
        try:
            await workflow.execute_activity(
                "load_and_validate_investigation",
                investigation_id,
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=policy,
            )
            report = await workflow.execute_activity(
                "run_langgraph_investigation",
                investigation_id,
                start_to_close_timeout=timedelta(minutes=10),
                schedule_to_close_timeout=timedelta(minutes=30),
                retry_policy=policy,
            )
            await workflow.execute_activity(
                "persist_agent_runs",
                args=[investigation_id, report],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=policy,
            )
            await workflow.execute_activity(
                "persist_report",
                args=[investigation_id, report],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=policy,
            )
            return "COMPLETED"
        except ActivityError as error:
            cause = error.cause
            category = type(cause).__name__ if cause is not None else "ActivityFailure"
            await workflow.execute_activity(
                "mark_investigation_failed",
                args=[investigation_id, category[:80]],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=policy,
            )
            raise ApplicationError(
                "Investigation failed after bounded activity retries.",
                type="INVESTIGATION_FAILED",
                non_retryable=True,
            ) from error


class InvestigationActivities:
    """Database and LangGraph side effects used by the workflow."""

    def __init__(self, session_factory, settings) -> None:
        self.session_factory = session_factory
        self.settings = settings

    @staticmethod
    def _business_date(value, timezone):
        from datetime import UTC

        if value is None:
            return None
        aware_value = value.replace(tzinfo=UTC) if value.tzinfo is None else value
        return aware_value.astimezone(timezone).date()

    @activity.defn(name="load_and_validate_investigation")
    async def load_and_validate(self, investigation_id: str) -> None:
        from uuid import UUID

        from app.database.models import Investigation

        with self.session_factory() as session:
            record = session.get(Investigation, UUID(investigation_id))
            if record is None:
                raise ApplicationError(
                    "Investigation record was not found.", type="NOT_FOUND", non_retryable=True
                )
            if record.status in {"COMPLETED", "FAILED", "CANCELLED"}:
                raise ApplicationError(
                    "Investigation is already terminal.",
                    type="INVALID_STATE",
                    non_retryable=True,
                )

    @activity.defn(name="run_langgraph_investigation")
    async def run_graph(self, investigation_id: str) -> dict[str, Any]:
        import asyncio
        from uuid import UUID

        from sqlalchemy import select

        from app.agents.contracts import InvestigationRequest
        from app.agents.graph import InvestigationValidationError, invoke_investigation
        from app.core.time import BUSINESS_TIMEZONE
        from app.database.models import AgentRun, Investigation, User

        with self.session_factory() as session:
            record = session.get(Investigation, UUID(investigation_id))
            if record is None:
                raise ApplicationError(
                    "Investigation record was not found.", type="NOT_FOUND", non_retryable=True
                )
            actor = session.get(User, record.requested_by)
            if actor is None or not actor.is_active:
                raise ApplicationError(
                    "Investigation requester is unavailable.",
                    type="INVALID_REQUESTER",
                    non_retryable=True,
                )
            request = InvestigationRequest(
                question=record.query,
                data_mode=record.data_mode,
                simulation_run_id=record.simulation_run_id,
                start_date=self._business_date(record.period_start, BUSINESS_TIMEZONE),
                end_date_exclusive=self._business_date(record.period_end, BUSINESS_TIMEZONE),
            )
            request_id = record.request_id
            conversation_id = record.conversation_id
            workflow_id = record.temporal_workflow_id
            record.status = "RUNNING"
            record.failure_category = None
            if record.started_at is None:
                from datetime import UTC, datetime

                record.started_at = datetime.now(UTC)
            agent_run = session.scalar(
                select(AgentRun).where(
                    AgentRun.investigation_id == record.id,
                    AgentRun.agent_name == "LANGGRAPH_INVESTIGATION",
                    AgentRun.iteration == 0,
                )
            )
            if agent_run is None:
                agent_run = AgentRun(
                    investigation_id=record.id,
                    agent_name="LANGGRAPH_INVESTIGATION",
                    status="RUNNING",
                    iteration=0,
                    input_summary={
                        "data_mode": record.data_mode,
                        "simulation_run_id": (
                            str(record.simulation_run_id) if record.simulation_run_id else None
                        ),
                    },
                )
                session.add(agent_run)
            else:
                agent_run.status = "RUNNING"
                agent_run.error_category = None
            session.commit()

        try:
            report = await asyncio.to_thread(
                invoke_investigation,
                request,
                session_factory=self.session_factory,
                actor=actor,
                settings=self.settings,
                investigation_id=UUID(investigation_id),
                request_id=request_id,
                conversation_id=conversation_id,
                workflow_id=workflow_id,
            )
        except InvestigationValidationError as error:
            raise ApplicationError(
                "Investigation input failed validation.",
                type="INVALID_INVESTIGATION",
                non_retryable=True,
            ) from error
        return report.model_dump(mode="json")

    @activity.defn(name="persist_agent_runs")
    async def persist_agent_runs(self, investigation_id: str, report: dict[str, Any]) -> None:
        from datetime import UTC, datetime
        from uuid import UUID

        from sqlalchemy import select

        from app.database.models import AgentRun

        report_findings = report.get("findings")
        activities = report.get("agent_activity", [])
        with self.session_factory() as session:
            run = session.scalar(
                select(AgentRun).where(
                    AgentRun.investigation_id == UUID(investigation_id),
                    AgentRun.agent_name == "LANGGRAPH_INVESTIGATION",
                    AgentRun.iteration == 0,
                )
            )
            if run is None:
                raise ApplicationError(
                    "Investigation execution summary was not initialized.",
                    type="MISSING_AGENT_RUN",
                    non_retryable=True,
                )
            run.status = "COMPLETED"
            run.output_summary = {
                "finding_count": len(report_findings) if isinstance(report_findings, list) else 0,
                "schema_version": report.get("schema_version"),
                "source_coverage": report.get("source_coverage", []),
                "agent_count": len(activities) if isinstance(activities, list) else 0,
            }
            run.completed_at = datetime.now(UTC)
            run.error_category = None
            if isinstance(activities, list):
                for activity_summary in activities:
                    if not isinstance(activity_summary, dict):
                        continue
                    agent_name = activity_summary.get("agent_name")
                    iteration = activity_summary.get("iteration", 0)
                    if not isinstance(agent_name, str) or not isinstance(iteration, int):
                        continue
                    specialist_run = session.scalar(
                        select(AgentRun).where(
                            AgentRun.investigation_id == UUID(investigation_id),
                            AgentRun.agent_name == agent_name,
                            AgentRun.iteration == iteration,
                        )
                    )
                    if specialist_run is None:
                        specialist_run = AgentRun(
                            investigation_id=UUID(investigation_id),
                            agent_name=agent_name,
                            status="COMPLETED",
                            iteration=iteration,
                        )
                        session.add(specialist_run)
                    specialist_run.status = str(activity_summary.get("status", "COMPLETED"))
                    specialist_run.input_summary = activity_summary.get("input_summary", {})
                    specialist_run.output_summary = activity_summary.get("output_summary", {})
                    specialist_run.completed_at = datetime.now(UTC)
                    specialist_run.error_category = None
            session.commit()

    @activity.defn(name="persist_report")
    async def persist_report(self, investigation_id: str, report: dict[str, Any]) -> None:
        from datetime import UTC, datetime
        from uuid import UUID

        from sqlalchemy import select

        from app.database.models import Investigation, InvestigationReport

        with self.session_factory() as session:
            record = session.get(Investigation, UUID(investigation_id))
            if record is None:
                raise ApplicationError(
                    "Investigation record was not found.", type="NOT_FOUND", non_retryable=True
                )
            report_row = session.scalar(
                select(InvestigationReport).where(InvestigationReport.investigation_id == record.id)
            )
            if report_row is None:
                report_row = InvestigationReport(
                    investigation_id=record.id,
                    schema_version=str(report.get("schema_version", "unknown")),
                    report_json=report,
                    summary=str(report.get("executive_summary", "")),
                )
                session.add(report_row)
            else:
                report_row.schema_version = str(report.get("schema_version", "unknown"))
                report_row.report_json = report
                report_row.summary = str(report.get("executive_summary", ""))
            record.status = "COMPLETED"
            record.failure_category = None
            record.completed_at = datetime.now(UTC)
            session.commit()

    @activity.defn(name="mark_investigation_failed")
    async def mark_failed(self, investigation_id: str, category: str) -> None:
        from datetime import UTC, datetime
        from uuid import UUID

        from sqlalchemy import select

        from app.database.models import AgentRun, Investigation

        with self.session_factory() as session:
            record = session.get(Investigation, UUID(investigation_id))
            if record is None:
                return
            if record.status in {"COMPLETED", "FAILED", "CANCELLED"}:
                return
            record.status = "FAILED"
            record.failure_category = category[:80]
            record.completed_at = datetime.now(UTC)
            run = session.scalar(
                select(AgentRun).where(
                    AgentRun.investigation_id == record.id,
                    AgentRun.agent_name == "LANGGRAPH_INVESTIGATION",
                    AgentRun.iteration == 0,
                )
            )
            if run is not None and run.status != "COMPLETED":
                run.status = "FAILED"
                run.error_category = category[:80]
                run.completed_at = datetime.now(UTC)
            session.commit()
