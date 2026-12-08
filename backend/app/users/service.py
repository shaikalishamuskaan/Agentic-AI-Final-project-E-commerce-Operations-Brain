"""User management and safe audit snapshots."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.schemas import UserCreateRequest, UserUpdateRequest
from app.auth.security import hash_password
from app.core.exceptions import ApiError
from app.database.models import User


def safe_user_data(user: User) -> dict[str, object]:
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "role": user.role,
        "is_active": user.is_active,
    }


def create_user(session: Session, actor: User, payload: UserCreateRequest) -> User:
    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password.get_secret_value()),
        display_name=payload.display_name,
        role=payload.role.value,
    )
    try:
        with session.begin():
            session.add(user)
            session.flush()
            record_audit_event(
                session,
                actor_id=actor.id,
                action="USER_CREATED",
                resource_type="user",
                resource_id=str(user.id),
                after_data=safe_user_data(user),
            )
    except IntegrityError as error:
        raise ApiError(
            409,
            "EMAIL_ALREADY_EXISTS",
            "A user with this email already exists.",
        ) from error
    return user


def bootstrap_first_admin(session: Session, email: str, password: str, display_name: str) -> User:
    normalized_email = email.strip().lower()
    if normalized_email.count("@") != 1:
        raise ValueError("A valid bootstrap email is required.")
    with session.begin():
        existing_user_id = session.scalar(select(User.id).limit(1))
        if existing_user_id is not None:
            raise RuntimeError("Bootstrap is allowed only for an empty users table.")
        user = User(
            email=normalized_email,
            password_hash=hash_password(password),
            display_name=display_name.strip(),
            role="ADMIN",
        )
        session.add(user)
        session.flush()
        record_audit_event(
            session,
            actor_id=None,
            action="ADMIN_BOOTSTRAPPED",
            resource_type="user",
            resource_id=str(user.id),
            after_data=safe_user_data(user),
        )
    return user


def get_user(session: Session, user_id: UUID) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise ApiError(404, "USER_NOT_FOUND", "The requested user was not found.")
    return user


def list_users(session: Session, *, limit: int, offset: int) -> tuple[list[User], int | None]:
    rows = list(
        session.scalars(
            select(User).order_by(User.created_at, User.id).offset(offset).limit(limit + 1)
        )
    )
    next_offset = offset + limit if len(rows) > limit else None
    return rows[:limit], next_offset


def update_user(
    session: Session,
    actor: User,
    user_id: UUID,
    payload: UserUpdateRequest,
) -> User:
    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        raise ApiError(422, "VALIDATION_ERROR", "At least one user field must be provided.")

    with session.begin():
        user = session.scalar(select(User).where(User.id == user_id).with_for_update())
        if user is None:
            raise ApiError(404, "USER_NOT_FOUND", "The requested user was not found.")
        before = safe_user_data(user)
        for field, value in fields.items():
            setattr(user, field, value.value if hasattr(value, "value") else value)
        session.flush()
        after = safe_user_data(user)
        record_audit_event(
            session,
            actor_id=actor.id,
            action="USER_UPDATED",
            resource_type="user",
            resource_id=str(user.id),
            before_data=before,
            after_data=after,
        )
    return user
