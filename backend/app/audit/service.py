"""Write audit events inside the caller's transaction."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.core.request_context import current_request_id
from app.database.models.security import AuditEvent


def record_audit_event(
    session: Session,
    *,
    actor_id: UUID | None,
    action: str,
    resource_type: str,
    resource_id: str,
    before_data: dict[str, object] | None = None,
    after_data: dict[str, object] | None = None,
    metadata: dict[str, object] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        request_id=current_request_id(),
        before_data=before_data,
        after_data=after_data,
        event_metadata=metadata or {},
    )
    session.add(event)
    return event
