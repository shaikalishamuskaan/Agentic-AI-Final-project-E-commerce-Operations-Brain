"""At-least-once dispatcher for durable Temporal workflow starts."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select
from temporalio.client import Client
from temporalio.common import WorkflowIDConflictPolicy, WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError

from app.config import Settings
from app.database.models import Investigation, OutboxEvent
from app.workflows.investigations import BusinessInvestigationWorkflow

logger = logging.getLogger(__name__)
LEASE = timedelta(minutes=5)
MAX_ATTEMPTS = 10


def claim_event(session_factory) -> tuple[UUID, str, UUID, dict[str, object], int] | None:
    """Claim one eligible event; stale claims become available after a process crash."""
    now = datetime.now(UTC)
    with session_factory() as session:
        event = session.scalar(
            select(OutboxEvent)
            .where(
                OutboxEvent.delivery_status == "PENDING",
                OutboxEvent.next_attempt_at <= now,
                or_(OutboxEvent.locked_at.is_(None), OutboxEvent.locked_at < now - LEASE),
            )
            .order_by(OutboxEvent.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if event is None:
            return None
        event.locked_at = now
        event.attempts += 1
        claimed = (event.id, event.event_type, event.aggregate_id, event.payload, event.attempts)
        session.commit()
        return claimed


async def dispatch_one(session_factory, settings: Settings) -> bool:
    claimed = claim_event(session_factory)
    if claimed is None:
        return False
    event_id, event_type, aggregate_id, payload, attempts = claimed
    try:
        client = await Client.connect(
            settings.temporal_address,
            namespace=settings.temporal_namespace,
        )
        if event_type == "INVESTIGATION_START":
            if UUID(str(payload.get("investigation_id"))) != aggregate_id:
                raise ValueError("Outbox payload does not match aggregate")
            workflow_id = f"business-investigation:{aggregate_id}"
            try:
                await client.start_workflow(
                    BusinessInvestigationWorkflow.run,
                    str(aggregate_id),
                    id=workflow_id,
                    task_queue=settings.temporal_task_queue,
                    id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
                    id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE,
                )
            except WorkflowAlreadyStartedError:
                pass
        else:
            raise ValueError("Unsupported outbox event type")
        with session_factory() as session:
            event = session.get(OutboxEvent, event_id)
            if event is not None and event.delivery_status == "PENDING":
                event.delivery_status = "PUBLISHED"
                event.published_at = datetime.now(UTC)
                event.locked_at = None
                event.last_error = None
                record = (
                    session.get(Investigation, aggregate_id)
                    if event_type == "INVESTIGATION_START"
                    else None
                )
                if record is not None:
                    record.temporal_workflow_id = workflow_id
                session.commit()
    except Exception as error:
        logger.warning(
            "workflow_outbox_dispatch_failed",
            extra={"event_id": str(event_id), "error_category": type(error).__name__},
        )
        with session_factory() as session:
            event = session.get(OutboxEvent, event_id)
            if event is not None and event.delivery_status == "PENDING":
                event.locked_at = None
                event.last_error = type(error).__name__[:120]
                if attempts >= MAX_ATTEMPTS:
                    event.delivery_status = "PERMANENT_FAILURE"
                    record = session.get(Investigation, aggregate_id)
                    if record is not None and record.status == "QUEUED":
                        record.status = "FAILED"
                        record.failure_category = "TEMPORAL_DISPATCH_FAILED"
                        record.completed_at = datetime.now(UTC)
                else:
                    event.next_attempt_at = datetime.now(UTC) + timedelta(
                        seconds=min(2**attempts, 300)
                    )
                session.commit()
    return True


async def dispatch_forever(session_factory, settings: Settings) -> None:
    while True:
        try:
            processed = await dispatch_one(session_factory, settings)
            if not processed:
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning(
                "workflow_outbox_loop_error",
                extra={"error_category": type(error).__name__},
            )
            await asyncio.sleep(3)
