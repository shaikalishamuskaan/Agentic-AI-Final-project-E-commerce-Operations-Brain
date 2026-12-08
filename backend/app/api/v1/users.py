"""ADMIN-only user management endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import require_admin
from app.auth.schemas import (
    CurrentUserResponse,
    UserCreateRequest,
    UserListResponse,
    UserUpdateRequest,
)
from app.database.models import User
from app.database.session import get_session
from app.users.service import create_user, get_user, list_users, update_user

router = APIRouter(prefix="/users", tags=["users"])


@router.post("", response_model=CurrentUserResponse, status_code=status.HTTP_201_CREATED)
def create_managed_user(
    payload: UserCreateRequest,
    actor: User = Depends(require_admin),
    session: Session = Depends(get_session),
) -> User:
    return create_user(session, actor, payload)


@router.get("", response_model=UserListResponse)
def get_users(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(require_admin),
    session: Session = Depends(get_session),
) -> UserListResponse:
    items, next_offset = list_users(session, limit=limit, offset=offset)
    return UserListResponse(
        items=[CurrentUserResponse.model_validate(item) for item in items],
        limit=limit,
        offset=offset,
        next_offset=next_offset,
    )


@router.get("/{user_id}", response_model=CurrentUserResponse)
def get_user_detail(
    user_id: UUID,
    _: User = Depends(require_admin),
    session: Session = Depends(get_session),
) -> User:
    return get_user(session, user_id)


@router.patch("/{user_id}", response_model=CurrentUserResponse)
def patch_user(
    user_id: UUID,
    payload: UserUpdateRequest,
    actor: User = Depends(require_admin),
    session: Session = Depends(get_session),
) -> User:
    return update_user(session, actor, user_id, payload)
