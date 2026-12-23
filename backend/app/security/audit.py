"""Audit logging helper for security, approvals, and administrative changes."""
from __future__ import annotations

import json
from sqlalchemy.orm import Session

from ..core.database import now_iso
from ..models.entities import AuditLog


def record_audit(
    db: Session,
    actor_id: int | None,
    action: str,
    entity_type: str,
    entity_id: str | int = "",
    details: dict | None = None,
    ip_address: str = "",
) -> AuditLog:
    """Create an immutable audit log entry within the current transaction."""
    entry = AuditLog(
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        details_json=json.dumps(details or {}),
        ip_address=ip_address,
        created_at=now_iso(),
    )
    db.add(entry)
    return entry
