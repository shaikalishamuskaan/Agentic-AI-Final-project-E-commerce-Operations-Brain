"""Authenticated private conversation endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.conversations.schemas import (
    ConversationCreateRequest,
    ConversationListResponse,
    ConversationResponse,
    ConversationUpdateRequest,
    MessageCreateRequest,
    MessageListResponse,
    MessageResponse,
)
from app.conversations.service import (
    add_user_message,
    create_conversation,
    get_conversation,
    list_conversations,
    list_messages,
    rename_conversation,
)
from app.database.models import User
from app.database.session import get_session

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.post("", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
def post_conversation(
    payload: ConversationCreateRequest,
    actor: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    return create_conversation(session, actor, payload)


@router.get("", response_model=ConversationListResponse)
def get_conversations(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    return list_conversations(session, actor, limit=limit, offset=offset)


@router.get("/{conversation_id}", response_model=ConversationResponse)
def get_conversation_detail(
    conversation_id: UUID,
    actor: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    return get_conversation(session, actor, conversation_id)


@router.patch("/{conversation_id}", response_model=ConversationResponse)
def patch_conversation(
    conversation_id: UUID,
    payload: ConversationUpdateRequest,
    actor: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    return rename_conversation(session, actor, conversation_id, payload)


@router.get("/{conversation_id}/messages", response_model=MessageListResponse)
def get_conversation_messages(
    conversation_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    return list_messages(
        session,
        actor,
        conversation_id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{conversation_id}/messages",
    response_model=MessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def post_conversation_message(
    conversation_id: UUID,
    payload: MessageCreateRequest,
    actor: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    return add_user_message(session, actor, conversation_id, payload)
