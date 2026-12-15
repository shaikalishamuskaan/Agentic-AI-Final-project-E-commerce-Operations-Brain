"""Owner-scoped conversation persistence services."""

import re
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.conversations.schemas import (
    ConversationCreateRequest,
    ConversationUpdateRequest,
    MessageCreateRequest,
)
from app.core.exceptions import ApiError
from app.core.request_context import current_request_id
from app.core.time import business_date_utc_bounds
from app.database.models import Investigation, OutboxEvent, SimulationRun
from app.database.models import InvestigationReport as InvestigationReportRecord
from app.database.models.core import Conversation, Message, User


def _require_owned_conversation(
    session: Session, actor: User, conversation_id: UUID
) -> Conversation:
    conversation = session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.owner_id == actor.id,
        )
    )
    if conversation is None:
        raise ApiError(404, "RESOURCE_NOT_FOUND", "The requested conversation was not found.")
    return conversation


_FOLLOW_UP_RE = re.compile(
    r"^(?:fix|resolve|do that|what should (?:i|we) do|what next|recommend(?: actions?)?|"
    r"take action|restock|pause|run|create (?:a )?ticket)\b|"
    r"\b(?:it|this|that|them|those)\b",
    re.IGNORECASE,
)


def _investigation_query(
    session: Session,
    conversation_id: UUID,
    actor: User,
    payload: MessageCreateRequest,
    content: str,
) -> str:
    """Attach the latest compatible finding summary to short contextual follow-ups."""
    if len(content) > 180 or not _FOLLOW_UP_RE.search(content):
        return content
    prior = session.execute(
        select(Investigation, InvestigationReportRecord)
        .join(
            InvestigationReportRecord,
            InvestigationReportRecord.investigation_id == Investigation.id,
        )
        .where(
            Investigation.conversation_id == conversation_id,
            Investigation.requested_by == actor.id,
            Investigation.status == "COMPLETED",
            Investigation.data_mode == payload.data_mode.value,
            Investigation.simulation_run_id == payload.simulation_run_id,
        )
        .order_by(Investigation.created_at.desc(), Investigation.id.desc())
        .limit(1)
    ).first()
    if prior is None:
        return content
    investigation, report = prior
    prior_question = investigation.query.split(
        "\n\nConversation context (prior turn):", maxsplit=1
    )[0]
    return (
        f"{content}\n\nConversation context (prior turn):\n"
        f"Previous question: {prior_question[:2000]}\n"
        f"Previous evidence summary: {report.summary[:2000]}"
    )


def _conversation_summary(session: Session, conversation: Conversation) -> dict[str, object]:
    count = session.scalar(
        select(func.count(Message.id)).where(Message.conversation_id == conversation.id)
    )
    return {
        "id": conversation.id,
        "title": conversation.title,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
        "message_count": int(count or 0),
    }


def create_conversation(
    session: Session,
    actor: User,
    payload: ConversationCreateRequest,
) -> dict[str, object]:
    with session.begin():
        conversation = Conversation(owner_id=actor.id, title=payload.title.strip())
        session.add(conversation)
        session.flush()
        record_audit_event(
            session,
            actor_id=actor.id,
            action="conversation.created",
            resource_type="conversation",
            resource_id=str(conversation.id),
        )
        result = _conversation_summary(session, conversation)
    return result


def list_conversations(
    session: Session,
    actor: User,
    *,
    limit: int,
    offset: int,
) -> dict[str, object]:
    conversations = list(
        session.scalars(
            select(Conversation)
            .where(Conversation.owner_id == actor.id)
            .order_by(Conversation.updated_at.desc(), Conversation.id)
            .limit(limit + 1)
            .offset(offset)
        )
    )
    has_more = len(conversations) > limit
    conversations = conversations[:limit]
    return {
        "items": [_conversation_summary(session, item) for item in conversations],
        "limit": limit,
        "offset": offset,
        "next_offset": offset + limit if has_more else None,
    }


def get_conversation(
    session: Session,
    actor: User,
    conversation_id: UUID,
) -> dict[str, object]:
    conversation = _require_owned_conversation(session, actor, conversation_id)
    return _conversation_summary(session, conversation)


def rename_conversation(
    session: Session,
    actor: User,
    conversation_id: UUID,
    payload: ConversationUpdateRequest,
) -> dict[str, object]:
    with session.begin():
        conversation = _require_owned_conversation(session, actor, conversation_id)
        old_title = conversation.title
        conversation.title = payload.title.strip()
        session.flush()
        record_audit_event(
            session,
            actor_id=actor.id,
            action="conversation.renamed",
            resource_type="conversation",
            resource_id=str(conversation.id),
            before_data={"title": old_title},
            after_data={"title": conversation.title},
        )
        result = _conversation_summary(session, conversation)
    return result


def list_messages(
    session: Session,
    actor: User,
    conversation_id: UUID,
    *,
    limit: int,
    offset: int,
) -> dict[str, object]:
    _require_owned_conversation(session, actor, conversation_id)
    messages = list(
        session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at, Message.id)
            .limit(limit + 1)
            .offset(offset)
        )
    )
    has_more = len(messages) > limit
    messages = messages[:limit]
    return {
        "items": [
            {
                "id": message.id,
                "role": message.role,
                "content": message.content,
                "metadata": message.message_metadata,
                "created_at": message.created_at,
            }
            for message in messages
        ],
        "limit": limit,
        "offset": offset,
        "next_offset": offset + limit if has_more else None,
        "investigation_workflow": "DURABLE_TEMPORAL",
    }


def add_user_message(
    session: Session,
    actor: User,
    conversation_id: UUID,
    payload: MessageCreateRequest,
) -> dict[str, object]:
    investigation_id = uuid4()
    workflow_id = f"business-investigation:{investigation_id}"
    with session.begin():
        conversation = _require_owned_conversation(session, actor, conversation_id)
        if payload.simulation_run_id is not None:
            run = session.get(SimulationRun, payload.simulation_run_id)
            if run is None or (actor.role != "ADMIN" and run.created_by != actor.id):
                raise ApiError(
                    404, "RESOURCE_NOT_FOUND", "The requested simulation run was not found."
                )

        content = payload.content.strip()
        investigation_query = _investigation_query(
            session, conversation.id, actor, payload, content
        )
        message_metadata: dict[str, object] = {
            "data_mode": payload.data_mode.value,
            "simulation_run_id": str(payload.simulation_run_id)
            if payload.simulation_run_id
            else None,
            "start_date": payload.start_date.isoformat() if payload.start_date else None,
            "end_date_exclusive": (
                payload.end_date_exclusive.isoformat() if payload.end_date_exclusive else None
            ),
            "investigation_workflow": "QUEUED",
            "investigation_id": str(investigation_id),
        }
        message = Message(
            conversation_id=conversation.id,
            role="USER",
            content=content,
            message_metadata=message_metadata,
        )
        request_id = current_request_id()
        session.add_all(
            [
                message,
                Investigation(
                    id=investigation_id,
                    conversation_id=conversation.id,
                    requested_by=actor.id,
                    query=investigation_query,
                    data_mode=payload.data_mode.value,
                    simulation_run_id=payload.simulation_run_id,
                    period_start=(
                        business_date_utc_bounds(
                            payload.start_date, payload.start_date + timedelta(days=1)
                        )[0]
                        if payload.start_date is not None
                        else None
                    ),
                    period_end=(
                        business_date_utc_bounds(
                            payload.end_date_exclusive,
                            payload.end_date_exclusive + timedelta(days=1),
                        )[0]
                        if payload.end_date_exclusive is not None
                        else None
                    ),
                    request_id=request_id if request_id != "-" else None,
                    status="QUEUED",
                    temporal_workflow_id=workflow_id,
                ),
                OutboxEvent(
                    event_type="INVESTIGATION_START",
                    aggregate_id=investigation_id,
                    payload={"investigation_id": str(investigation_id)},
                    dedupe_key=f"investigation-start:{investigation_id}",
                ),
            ]
        )
        session.flush()
        record_audit_event(
            session,
            actor_id=actor.id,
            action="conversation.message.saved",
            resource_type="conversation",
            resource_id=str(conversation.id),
            metadata={"message_id": str(message.id), "data_mode": payload.data_mode.value},
        )
        conversation.updated_at = message.created_at
        result = {
            "id": message.id,
            "role": message.role,
            "content": message.content,
            "metadata": message.message_metadata,
            "created_at": message.created_at,
            "investigation_workflow": "QUEUED",
        }
    return result
