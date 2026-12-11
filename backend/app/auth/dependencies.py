"""FastAPI authentication and static role dependencies."""

from collections.abc import Callable
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.auth.security import decode_access_token
from app.config import Settings
from app.core.exceptions import ApiError
from app.core.permissions import UserRole, require_role
from app.core.request_context import user_id_context
from app.database.models import User
from app.database.session import get_session

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: Session = Depends(get_session),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise ApiError(
            401,
            "UNAUTHENTICATED",
            "Authentication is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    settings: Settings = request.app.state.settings
    claims = decode_access_token(credentials.credentials, settings)
    if claims is None or claims.get("type") != "access":
        raise ApiError(
            401,
            "INVALID_ACCESS_TOKEN",
            "The access token is invalid or expired.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        user_id = UUID(str(claims["sub"]))
    except (KeyError, ValueError):
        raise ApiError(
            401,
            "INVALID_ACCESS_TOKEN",
            "The access token is invalid or expired.",
        ) from None

    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise ApiError(401, "INVALID_ACCESS_TOKEN", "The access token is invalid or expired.")
    user_id_context.set(str(user.id))

    # End the authentication read transaction so endpoint services can own their write transaction.
    session.commit()
    return user


def require_roles(*roles: UserRole) -> Callable[..., User]:
    allowed = set(roles)

    def dependency(user: User = Depends(get_current_user)) -> User:
        require_role(user.role, allowed)
        return user

    return dependency


require_admin = require_roles(UserRole.ADMIN)
