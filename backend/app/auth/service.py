"""Application services for login, refresh rotation and logout."""

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.security import (
    TokenConfigurationError,
    create_access_token,
    hash_refresh_token,
    new_refresh_token,
    require_signing_key,
    verify_password,
)
from app.config import Settings
from app.core.exceptions import ApiError
from app.database.models import User
from app.database.models.security import RefreshToken

BEARER_CHALLENGE = {"WWW-Authenticate": "Bearer"}


@dataclass(frozen=True)
class IssuedTokens:
    access_token: str
    access_expires_at: datetime
    refresh_token: str
    csrf_token: str


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _signing_key_or_error(settings: Settings) -> None:
    try:
        require_signing_key(settings)
    except TokenConfigurationError as error:
        raise ApiError(
            503,
            "AUTH_NOT_CONFIGURED",
            "Authentication is not configured.",
        ) from error


def _new_refresh_record(
    user_id: UUID,
    settings: Settings,
    now: datetime,
) -> tuple[str, RefreshToken]:
    raw_token = new_refresh_token()
    record = RefreshToken(
        user_id=user_id,
        token_hash=hash_refresh_token(raw_token),
        jti=uuid4(),
        expires_at=now + timedelta(days=settings.refresh_token_days),
    )
    return raw_token, record


def _issue_for_user(
    session: Session,
    user: User,
    settings: Settings,
    now: datetime,
    *,
    refresh_record: RefreshToken | None = None,
    refresh_token: str | None = None,
) -> IssuedTokens:
    access_token, expires_at = create_access_token(user.id, user.role, settings)
    if refresh_record is None or refresh_token is None:
        refresh_token, refresh_record = _new_refresh_record(user.id, settings, now)
    session.add(refresh_record)
    session.flush()
    return IssuedTokens(
        access_token=access_token,
        access_expires_at=expires_at,
        refresh_token=refresh_token,
        csrf_token=secrets.token_urlsafe(32),
    )


def authenticate(
    session: Session,
    settings: Settings,
    email: str,
    password: str,
) -> IssuedTokens:
    _signing_key_or_error(settings)
    now = datetime.now(UTC)
    try:
        with session.begin():
            user = session.scalar(select(User).where(User.email == normalize_email(email)))
            if (
                user is None
                or not user.is_active
                or not verify_password(password, user.password_hash)
            ):
                raise ApiError(
                    401,
                    "INVALID_CREDENTIALS",
                    "Email or password is incorrect.",
                    headers=BEARER_CHALLENGE,
                )

            user.last_login_at = now
            issued = _issue_for_user(session, user, settings, now)
            record_audit_event(
                session,
                actor_id=user.id,
                action="AUTH_LOGIN",
                resource_type="user",
                resource_id=str(user.id),
            )
        return issued
    except ApiError:
        raise


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def rotate_refresh_token(session: Session, settings: Settings, raw_token: str) -> IssuedTokens:
    _signing_key_or_error(settings)
    now = datetime.now(UTC)
    token_hash = hash_refresh_token(raw_token)
    failure: ApiError | None = None
    issued: IssuedTokens | None = None

    with session.begin():
        refresh = session.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
        )
        if refresh is None:
            failure = ApiError(401, "INVALID_REFRESH_TOKEN", "The refresh session is invalid.")
        elif refresh.revoked_at is not None or refresh.replaced_by_id is not None:
            session.execute(
                update(RefreshToken)
                .where(RefreshToken.user_id == refresh.user_id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=now)
            )
            record_audit_event(
                session,
                actor_id=refresh.user_id,
                action="AUTH_REFRESH_REUSE_DETECTED",
                resource_type="user",
                resource_id=str(refresh.user_id),
            )
            failure = ApiError(401, "INVALID_REFRESH_TOKEN", "The refresh session is invalid.")
        elif _as_utc(refresh.expires_at) <= now:
            refresh.revoked_at = now
            failure = ApiError(401, "EXPIRED_REFRESH_TOKEN", "The refresh session has expired.")
        else:
            user = session.scalar(select(User).where(User.id == refresh.user_id).with_for_update())
            if user is None or not user.is_active:
                refresh.revoked_at = now
                failure = ApiError(401, "INVALID_REFRESH_TOKEN", "The refresh session is invalid.")
            else:
                next_raw, next_record = _new_refresh_record(user.id, settings, now)
                issued = _issue_for_user(
                    session,
                    user,
                    settings,
                    now,
                    refresh_record=next_record,
                    refresh_token=next_raw,
                )
                refresh.revoked_at = now
                refresh.replaced_by_id = next_record.id
                record_audit_event(
                    session,
                    actor_id=user.id,
                    action="AUTH_REFRESH_ROTATED",
                    resource_type="refresh_token",
                    resource_id=str(refresh.id),
                    metadata={"replacement_id": str(next_record.id)},
                )

    if failure is not None:
        raise failure
    assert issued is not None
    return issued


def revoke_refresh_token(
    session: Session,
    user_id: UUID,
    raw_token: str | None,
) -> None:
    now = datetime.now(UTC)
    with session.begin():
        if raw_token:
            refresh = session.scalar(
                select(RefreshToken)
                .where(
                    RefreshToken.user_id == user_id,
                    RefreshToken.token_hash == hash_refresh_token(raw_token),
                    RefreshToken.revoked_at.is_(None),
                )
                .with_for_update()
            )
            if refresh is not None:
                refresh.revoked_at = now
        record_audit_event(
            session,
            actor_id=user_id,
            action="AUTH_LOGOUT",
            resource_type="user",
            resource_id=str(user_id),
        )
