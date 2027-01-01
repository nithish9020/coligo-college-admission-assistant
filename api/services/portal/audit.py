from datetime import date, datetime
from enum import Enum
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from api.core.access import AccessScope
from api.models import AuditEvent, User


def plain(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def apply_changes(obj: Any, updates: dict[str, Any]) -> dict[str, Any]:
    """Set the fields that differ; return {field: [before, after]}."""
    changes: dict[str, Any] = {}
    for name, value in updates.items():
        before = getattr(obj, name)
        if before != value:
            changes[name] = [plain(before), plain(value)]
            setattr(obj, name, value)
    return changes


def record(
    db: AsyncSession,
    actor: AccessScope | User,
    action: str,
    target_type: str,
    target_id: int | None,
    target_name: str | None,
    college_id: int | None,
    changes: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> None:
    """Add an audit row to the current transaction (the caller commits)."""
    if isinstance(actor, AccessScope):
        actor_id, name, ip_address = actor.user_id, actor.user_name, actor.ip_address
    else:
        actor_id, name = actor.id, actor.name
    db.add(
        AuditEvent(
            college_id=college_id,
            actor_id=actor_id,
            actor_name=name,
            actor_role=actor.role.value,
            action=action,
            target_type=target_type,
            target_id=target_id,
            target_name=target_name,
            changes=changes or None,
            ip_address=ip_address,
        )
    )
