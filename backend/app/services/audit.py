"""Writes to the append-only audit log (`alert_events`)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AlertEvent, User
from app.services.jsonutil import to_json
from app.timeutil import utcnow


async def record(
    db: AsyncSession,
    *,
    actor: User | None,
    entity_type: str,
    entity_id: str | int,
    action: str,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    note: str | None = None,
    alert_id: int | None = None,
    actor_label: str | None = None,
) -> AlertEvent:
    event = AlertEvent(
        at=utcnow(),
        actor_user_id=actor.id if actor else None,
        actor_label=actor_label or (actor.username if actor else "system"),
        entity_type=entity_type,
        entity_id=str(entity_id),
        alert_id=alert_id,
        action=action,
        before=to_json(before) if before is not None else None,
        after=to_json(after) if after is not None else None,
        note=note,
    )
    db.add(event)
    return event


def diff(before: dict[str, Any], after: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Only the fields that changed, as (before, after)."""
    keys = [k for k in after if before.get(k) != after.get(k)]
    return {k: before.get(k) for k in keys}, {k: after.get(k) for k in keys}
