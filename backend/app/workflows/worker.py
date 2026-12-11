"""Temporal worker and outbox dispatcher process entrypoint."""

import asyncio
import logging

from temporalio import workflow
from temporalio.client import Client
from temporalio.worker import Worker

with workflow.unsafe.imports_passed_through():
    from app.config import get_settings
    from app.database.session import create_database_engine, create_session_factory
    from app.workflows.actions import ActionActivities, ActionApprovalWorkflow
    from app.workflows.investigations import BusinessInvestigationWorkflow, InvestigationActivities
    from app.workflows.outbox_dispatcher import dispatch_forever


async def run_worker_forever(settings, activities, action_activities) -> None:
    while True:
        try:
            client = await Client.connect(
                settings.temporal_address,
                namespace=settings.temporal_namespace,
            )
            worker = Worker(
                client,
                task_queue=settings.temporal_task_queue,
                workflows=[BusinessInvestigationWorkflow, ActionApprovalWorkflow],
                activities=[
                    activities.load_and_validate,
                    activities.run_graph,
                    activities.persist_agent_runs,
                    activities.persist_report,
                    activities.mark_failed,
                    action_activities.execute_action,
                    action_activities.expire_action,
                    action_activities.fail_action,
                ],
            )
            await worker.run()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logging.getLogger(__name__).error(
                "temporal_worker_disconnected",
                extra={"error_category": type(error).__name__},
            )
            await asyncio.sleep(3)


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    engine = create_database_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    activities = InvestigationActivities(session_factory, settings)
    action_activities = ActionActivities(session_factory)
    try:
        await asyncio.gather(
            run_worker_forever(settings, activities, action_activities),
            dispatch_forever(session_factory, settings),
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
