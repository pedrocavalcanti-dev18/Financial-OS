from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import AuditLog


def record_audit(
    db: Session,
    *,
    action: str,
    actor_user_id: UUID | None = None,
    actor_email: str | None = None,
    actor_name: str | None = None,
    workspace_id: UUID | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    result: str = "success",
    metadata: dict[str, Any] | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AuditLog:
    safe_result = result if result in ("success", "failure") else "success"
    entry = AuditLog(
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        actor_name=actor_name[:160] if actor_name else None,
        workspace_id=workspace_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        result=safe_result,
        metadata_=metadata,
        ip_address=ip_address,
        user_agent=user_agent[:512] if user_agent else None,
    )
    db.add(entry)
    return entry
