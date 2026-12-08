"""Static role and ownership policy shared by API routes and services."""

from enum import StrEnum
from uuid import UUID

from app.core.exceptions import ApiError


class UserRole(StrEnum):
    ADMIN = "ADMIN"
    OPS_MANAGER = "OPS_MANAGER"
    ANALYST = "ANALYST"


def require_role(actual_role: str, allowed_roles: set[UserRole]) -> None:
    if actual_role not in allowed_roles:
        raise ApiError(403, "FORBIDDEN", "You do not have permission to perform this action.")


def require_owner(actor_id: UUID, owner_id: UUID) -> None:
    if actor_id != owner_id:
        raise ApiError(404, "RESOURCE_NOT_FOUND", "The requested resource was not found.")
