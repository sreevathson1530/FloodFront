"""Integration states for System Health and the WebSocket heartbeat.

States follow BUILD_PROMPT §5.2: never_connected | connected | stale | error.
The bridge/gateway heartbeat (Q27a) is what lets "disconnected" show within 10 s (N1).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.models import CameraCheck, Gateway, Node
from app.services import integrations
from app.timeutil import iso

HEARTBEAT_FRESH_S = 6  # three missed 2 s heartbeats
DEFAULT_INTERVAL_S = 60


def gateway_state(gw: Gateway, now: datetime, min_interval_s: int) -> str:
    if gw.revoked_at is not None:
        return "error"
    if gw.last_heartbeat_at is None and gw.last_seen_at is None:
        return "never_connected"
    if gw.last_heartbeat_at is not None:
        if (now - gw.last_heartbeat_at).total_seconds() <= HEARTBEAT_FRESH_S:
            return "error" if gw.heartbeat_serial_state in ("closed", "error") else "connected"
        return "stale"
    if gw.last_seen_at is not None and (now - gw.last_seen_at).total_seconds() <= 3 * min_interval_s:
        return "connected"
    return "stale"


def gateway_view(gw: Gateway, now: datetime, min_interval_s: int) -> dict[str, Any]:
    return {
        "gateway_id": gw.gateway_id, "name": gw.name, "state": gateway_state(gw, now, min_interval_s),
        "revoked": gw.revoked_at is not None, "last_seen_at": iso(gw.last_seen_at),
        "last_heartbeat_at": iso(gw.last_heartbeat_at), "heartbeat_sender": gw.heartbeat_sender,
        "serial_state": gw.heartbeat_serial_state, "detail": gw.heartbeat_detail,
    }


def ingest_state(row: Any, now: datetime, min_interval_s: int) -> str:
    if row is None or (row.messages == 0 and row.rejected == 0 and row.duplicates == 0):
        return "never_connected"
    last_error_at = row.last_errors[0]["at"] if row.last_errors else None
    last_msg = iso(row.last_message_at)
    if last_error_at and (last_msg is None or last_error_at > last_msg):
        return "error"
    if row.last_message_at and (now - row.last_message_at).total_seconds() <= 3 * min_interval_s:
        return "connected"
    return "stale"


async def model_status(db: AsyncSession, settings: Settings, now: datetime) -> dict[str, Any]:
    """From the last calls to the model service (reviews and photo checks), not a call per heartbeat."""
    if not (settings.model_service_url and settings.model_service_token):
        return {"state": "never_connected", "reason": "MODEL_NOT_CONFIGURED"}
    row = await integrations.get_row(db, integrations.MODEL)
    state = ingest_state(row, now, settings.model_review_s)
    out: dict[str, Any] = {"state": state, "last_message_at": iso(row.last_message_at) if row else None,
                           "last_errors": (row.last_errors or [])[:5] if row else []}
    if state == "never_connected":
        out["reason"] = "MODEL_NOT_CALLED_YET"
    elif state == "error":
        out["reason"] = (row.last_errors[0].get("code") if row and row.last_errors else None) or "MODEL_ERROR"
    return out


async def snapshot(db: AsyncSession, settings: Settings, now: datetime, *, detail: bool = False) -> dict[str, Any]:
    await db.execute(text("SELECT 1"))
    intervals = (await db.execute(select(func.min(Node.expected_interval_s), func.count(Node.node_id)))).one()
    # Traffic is expected at the pace of the nodes that are reporting; an offline node's short interval
    # must not make a healthy feed look stale.
    reporting = await db.scalar(select(func.min(Node.expected_interval_s)).where(Node.status == "online"))
    min_interval = reporting or intervals[0] or DEFAULT_INTERVAL_S
    node_total = intervals[1] or 0
    online = await db.scalar(select(func.count()).select_from(Node).where(Node.status == "online")) or 0
    gateways = (await db.scalars(select(Gateway).order_by(Gateway.gateway_id))).all()
    row = await integrations.get_row(db)
    gw_views = [gateway_view(g, now, min_interval) for g in gateways]
    sensors_state = ingest_state(row, now, min_interval)
    out: dict[str, Any] = {
        "db": {"state": "connected"},
        "sensors": {"state": sensors_state, "last_message_at": iso(row.last_message_at) if row else None},
        "gateways": gw_views,
        "model": await model_status(db, settings, now),
        "cameras": await camera_status(db, now),
        "nodes": {"online": online, "total": node_total},
        "rain": await rain_status(db, settings, now),
    }
    if detail:
        out["sensor_ingest"] = {
            "state": sensors_state,
            "last_message_at": iso(row.last_message_at) if row else None,
            "messages": row.messages if row else 0,
            "duplicates": row.duplicates if row else 0,
            "rejected": row.rejected if row else 0,
            "last_errors": row.last_errors if row else [],
            "unknown_node_ids": row.unknown_node_ids if row else [],
        }
    return out


async def camera_status(db: AsyncSession, now: datetime) -> dict[str, Any]:
    """Camera results reach FloodFront as photo checks: connected while one arrived in the last 15 minutes."""
    last = await db.scalar(select(func.max(CameraCheck.received_at)).where(CameraCheck.source == "camera"))
    if last is None:
        return {"state": "never_connected", "reason": "NO_CAMERAS"}
    return {"state": "connected" if (now - last).total_seconds() <= 900 else "stale", "last_message_at": iso(last)}


async def rain_status(db: AsyncSession, settings: Settings, now: datetime) -> dict[str, Any]:
    if not settings.open_meteo_url:
        return {"state": "never_connected", "reason": "RAIN_SOURCE_OFF"}
    row = await integrations.get_row(db, integrations.RAIN)
    return {
        "state": ingest_state(row, now, settings.rain_refresh_s),
        "last_message_at": iso(row.last_message_at) if row else None,
        "last_errors": (row.last_errors or [])[:5] if row else [],
    }


def db_down() -> dict[str, Any]:
    unknown = {"state": "error", "reason": "DATABASE_UNREACHABLE"}
    return {"db": {"state": "error"}, "sensors": unknown, "gateways": [], "model": unknown, "cameras": unknown,
            "nodes": {"online": None, "total": None}, "rain": unknown}
