"""Immutable append-only audit log helper (BR-04)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import CurrentUser
from app.infrastructure.db.models import AuditLog


def append_audit_log(
    session: AsyncSession,
    *,
    actor: CurrentUser | None,
    action: str,
    entity_type: str,
    entity_id: str | uuid.UUID,
    old_values: dict[str, Any] | None = None,
    new_values: dict[str, Any] | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> AuditLog:
    """Append an immutable audit log record inside the caller's ACID transaction."""
    log = AuditLog(
        actor_id=actor.id if actor else None,
        actor_role=actor.primary_role if actor else "SYSTEM",
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        old_values=old_values,
        new_values=new_values,
        ip_address=ip_address,
        request_id=request_id,
    )
    session.add(log)
    return log
