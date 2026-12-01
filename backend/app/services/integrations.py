"""Counters and recent errors for the System Health page (BUILD_PROMPT §5.2, item 10)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import IntegrationStatus
from app.timeutil import iso

SENSOR_INGEST = "sensor_ingest"
RAIN = "open_meteo_rain"
MODEL = "model_service"
LABELS = {SENSOR_INGEST: "Sensor ingest (gateways to backend)", RAIN: "Rain estimates (Open-Meteo)",
          MODEL: "AI model service"}
MAX_ERRORS = 50
MAX_UNKNOWN_NODES = 50


async def _locked_row(db: AsyncSession, key: str) -> IntegrationStatus:
    await db.execute(
        pg_insert(IntegrationStatus).values(key=key, label=LABELS.get(key, key)).on_conflict_do_nothing()
    )
    row = await db.scalar(select(IntegrationStatus).where(IntegrationStatus.key == key).with_for_update())
    assert row is not None
    return row


async def count_message(db: AsyncSession, now: datetime, *, duplicate: bool = False, key: str = SENSOR_INGEST) -> None:
    row = await _locked_row(db, key)
    if duplicate:
        row.duplicates += 1
    else:
        row.messages += 1
    row.last_message_at = now
    row.state = "connected"
    row.updated_at = now


async def count_rejected(
    db: AsyncSession,
    now: datetime,
    error: dict[str, Any],
    *,
    unknown_node_id: str | None = None,
    gateway_id: str | None = None,
    key: str = SENSOR_INGEST,
) -> None:
    row = await _locked_row(db, key)
    row.rejected += 1
    row.last_errors = ([{"at": iso(now), **error}] + list(row.last_errors or []))[:MAX_ERRORS]
    if unknown_node_id:
        seen = [dict(e) for e in (row.unknown_node_ids or [])]
        match = next((e for e in seen if e.get("node_id") == unknown_node_id), None)
        if match is None:
            match = {"node_id": unknown_node_id, "count": 0, "first_seen_at": iso(now)}
            seen.insert(0, match)
        match["count"] = int(match.get("count", 0)) + 1
        match["last_seen_at"] = iso(now)
        match["gateway_id"] = gateway_id
        seen.sort(key=lambda e: e.get("last_seen_at") or "", reverse=True)
        row.unknown_node_ids = seen[:MAX_UNKNOWN_NODES]
    row.updated_at = now


async def get_row(db: AsyncSession, key: str = SENSOR_INGEST) -> IntegrationStatus | None:
    return await db.get(IntegrationStatus, key)
