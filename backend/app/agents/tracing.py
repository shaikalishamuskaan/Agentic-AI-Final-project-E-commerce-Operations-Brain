"""Optional privacy-preserving LangSmith trace context for investigation graphs."""

import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

from app.config import Settings

logger = logging.getLogger(__name__)


def investigation_trace_metadata(
    *,
    request_id: str | None,
    conversation_id: UUID | None,
    investigation_id: UUID,
    workflow_id: str | None,
    data_mode: str,
    model_id: str | None,
) -> dict[str, Any]:
    """Return only non-content correlation fields for external trace metadata."""
    return {
        "request_id": request_id,
        "conversation_id": str(conversation_id) if conversation_id else None,
        "investigation_id": str(investigation_id),
        "workflow_id": workflow_id,
        "agent_name": "INVESTIGATION_GRAPH",
        "prompt_version": "investigation-prompts-v1",
        "data_mode": data_mode,
        "model_id": model_id,
    }


@contextmanager
def investigation_trace_context(
    settings: Settings,
    *,
    metadata: dict[str, Any],
) -> Iterator[None]:
    """Trace graph structure while suppressing graph inputs and outputs by default."""
    if not settings.langsmith_tracing or settings.langsmith_api_key is None:
        yield
        return

    client = None
    trace_context = None
    try:
        from langsmith import Client
        from langsmith.run_helpers import tracing_context

        client = Client(
            api_key=settings.langsmith_api_key.get_secret_value(),
            api_url=settings.langsmith_endpoint,
            hide_inputs=False,
            hide_outputs=False,
        )
        trace_context = tracing_context(
            project_name=settings.langsmith_project,
            tags=["business-investigation", "evidence-first"],
            metadata=metadata,
            enabled=True,
            client=client,
        )
        trace_context.__enter__()
    except Exception as error:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
        logger.warning(
            "langsmith_trace_setup_failed",
            extra={"error_category": type(error).__name__},
        )
        yield
        return

    try:
        yield
    except BaseException:
        try:
            trace_context.__exit__(*sys.exc_info())
        except Exception as error:
            logger.warning(
                "langsmith_trace_close_failed",
                extra={"error_category": type(error).__name__},
            )
        raise
    else:
        try:
            trace_context.__exit__(None, None, None)
        except Exception as error:
            logger.warning(
                "langsmith_trace_close_failed",
                extra={"error_category": type(error).__name__},
            )
    finally:
        try:
            client.close()
        except Exception as error:
            logger.warning(
                "langsmith_trace_client_close_failed",
                extra={"error_category": type(error).__name__},
            )
