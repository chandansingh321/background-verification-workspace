"""Compliance and security audit logging service."""

from typing import Any
import uuid

from sqlalchemy.orm import Session

from agent.core.logging import sanitize_mapping
from agent.models.report import AuditLog


def record_audit_log(
    db: Session,
    *,
    action: str,
    resource_type: str,
    status: str = "success",
    actor_user_id: uuid.UUID | None = None,
    candidate_id: uuid.UUID | None = None,
    resource_id: str | None = None,
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
    commit: bool = False,
) -> AuditLog:
    """Persist an immutable sanitized audit event."""
    entry = AuditLog(
        actor_user_id=actor_user_id,
        candidate_id=candidate_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        status=status,
        details=sanitize_mapping(details or {}),
        ip_address=ip_address,
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    else:
        db.flush()
    return entry
