"""POST /api/v1/ingest/sensor and /api/v1/ingest/heartbeat (gateway key auth)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.services import ingest
from app.services.ingest import IngestError
from app.services.views import alert_view, node_view, packet_loss
from app.timeutil import iso, utcnow

router = APIRouter(tags=["ingest"])


async def _reject(db: AsyncSession, err: IngestError, now, gateway_id: str | None) -> JSONResponse:
    # Capture plain values before rollback: rollback expires ORM objects.
    await db.rollback()
    try:
        await ingest.record_rejection(db, err, now, gateway_id)
        await db.commit()
    except Exception:  # bookkeeping must never hide the real error from the sender
        await db.rollback()
    return JSONResponse(status_code=err.status, content=err.body())


@router.post("/ingest/sensor", status_code=201)
async def ingest_sensor(
    request: Request,
    db: AsyncSession = Depends(get_db),
    x_gateway_key: str | None = Header(default=None),
):
    received = utcnow()
    body = await request.body()
    gateway_id: str | None = None
    try:
        gateway = await ingest.authenticate_gateway(db, x_gateway_key)
        gateway_id = gateway.gateway_id
        packet = ingest.parse_packet(body)
        result = await ingest.ingest_packet(db, gateway, packet, received)
        node_id = result.node.node_id
        await db.commit()
    except IngestError as err:
        return await _reject(db, err, received, gateway_id)

    if result.duplicate:
        return JSONResponse(status_code=200, content={"stored": False, "duplicate": True, "node_id": node_id})

    hub = request.app.state.hub
    reading = result.reading
    assert reading is not None
    loss = (await packet_loss(db, utcnow(), [node_id])).get(node_id)
    hub.publish("reading", {"node": node_view(result.node, reading, loss),
                            "server_received_at": iso(reading.server_received_at),
                            "bridge_received_at": iso(packet.bridge_received_at)})
    if result.status_changed:
        hub.publish("node_status", {"node_id": node_id, "status": "online",
                                    "last_seen_at": iso(result.node.last_seen_at),
                                    "status_changed_at": iso(result.node.status_changed_at)})
    opened = []
    for outcome in result.outcomes:
        hub.publish("alert", {"kind": outcome.kind, "alert": alert_view(outcome.alert)})
        if outcome.kind == "opened":
            opened.append(outcome.alert.id)
    if result.cleared_alert_ids:
        hub.publish("alerts_cleared", {"ids": result.cleared_alert_ids})
    return {
        "stored": True, "duplicate": False, "node_id": node_id, "reading_id": reading.id,
        "observed_at": iso(reading.observed_at), "depth_cm": reading.depth_cm, "depth_reason": reading.depth_reason,
        "flags": list(reading.flags or []), "alerts_opened": opened,
    }


@router.post("/ingest/heartbeat")
async def ingest_heartbeat(
    request: Request,
    db: AsyncSession = Depends(get_db),
    x_gateway_key: str | None = Header(default=None),
):
    now = utcnow()
    body = await request.body()
    gateway_id: str | None = None
    try:
        gateway = await ingest.authenticate_gateway(db, x_gateway_key)
        gateway_id = gateway.gateway_id
        heartbeat = ingest.parse_heartbeat(body)
        await ingest.record_heartbeat(db, gateway, heartbeat, now)
        await db.commit()
    except IngestError as err:
        return await _reject(db, err, now, gateway_id)
    return {"ok": True, "server_now": iso(now)}
