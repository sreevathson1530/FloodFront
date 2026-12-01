"""Sensor node registry, readings and raw packets."""

from __future__ import annotations

import math
from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ApiError, admin_user, console_user
from app.db import get_db
from app.models import Hotspot, Node, SensorPacketRaw, SensorReading, User
from app.schemas.api import NodeCreate, NodePatch
from app.services import audit
from app.services.views import (
    depth_thresholds, latest_readings, node_config, node_view, packet_loss, ph_value, turbidity_basis, turbidity_mv,
)
from app.timeutil import iso, utcnow

router = APIRouter(tags=["nodes"])

RAW_RANGE = timedelta(hours=6)  # §11: server-side downsampling above 6 h
MAX_RANGE = timedelta(days=31)
TARGET_BUCKETS = 600


async def _get_node(db: AsyncSession, node_id: str, *, lock: bool = False) -> Node:
    stmt = select(Node).where(Node.node_id == node_id)
    if lock:
        stmt = stmt.with_for_update()
    node = await db.scalar(stmt)
    if node is None:
        raise ApiError(404, "node_not_found", f"Node {node_id} is not registered.")
    return node


async def _check_hotspot(db: AsyncSession, hotspot_id: str | None) -> None:
    if hotspot_id is not None and await db.get(Hotspot, hotspot_id) is None:
        raise ApiError(422, "unknown_hotspot", f"Hotspot {hotspot_id} isn't imported yet (hotspot import is Phase 2).")


@router.get("/nodes")
async def list_nodes(user: User = Depends(console_user), db: AsyncSession = Depends(get_db)):
    now = utcnow()
    rows = await latest_readings(db)
    loss = await packet_loss(db, now)
    return {"nodes": [node_view(n, r, loss.get(n.node_id)) for n, r in rows], "server_now": iso(now)}


@router.post("/nodes", status_code=201)
async def create_node(body: NodeCreate, user: User = Depends(admin_user), db: AsyncSession = Depends(get_db)):
    await _check_hotspot(db, body.hotspot_id)
    now = utcnow()
    node = Node(**body.model_dump(), status="never_seen", created_at=now, updated_at=now)
    db.add(node)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise ApiError(409, "node_exists", f"Node {body.node_id} is already registered.") from exc
    await audit.record(db, actor=user, entity_type="node", entity_id=node.node_id, action="created",
                       after={"node_id": node.node_id, **node_config(node)})
    await db.commit()
    return {"node": node_view(node, None, None, detail=True)}


@router.get("/nodes/{node_id}")
async def get_node(node_id: str, user: User = Depends(console_user), db: AsyncSession = Depends(get_db)):
    rows = await latest_readings(db, [node_id])
    if not rows:
        raise ApiError(404, "node_not_found", f"Node {node_id} is not registered.")
    node, reading = rows[0]
    loss = (await packet_loss(db, utcnow(), [node_id])).get(node_id)
    return {"node": node_view(node, reading, loss, detail=True), "thresholds": await depth_thresholds(db)}


@router.patch("/nodes/{node_id}")
async def patch_node(node_id: str, body: NodePatch, user: User = Depends(admin_user), db: AsyncSession = Depends(get_db)):
    node = await _get_node(db, node_id, lock=True)
    changes = body.model_dump(exclude_unset=True)
    if "hotspot_id" in changes:
        await _check_hotspot(db, changes["hotspot_id"])
    merged = {**node_config(node), **changes}
    lo, hi = merged.get("min_range_cm"), merged.get("max_range_cm")
    if lo is not None and hi is not None and lo >= hi:
        raise ApiError(422, "invalid_ranges", "min_range_cm must be smaller than max_range_cm.")
    before = node_config(node)
    for key, value in changes.items():
        setattr(node, key, value)
    node.updated_at = utcnow()
    b, a = audit.diff(before, node_config(node))
    if a:
        await audit.record(db, actor=user, entity_type="node", entity_id=node.node_id, action="updated", before=b, after=a)
    await db.commit()
    rows = await latest_readings(db, [node_id])
    return {"node": node_view(rows[0][0], rows[0][1], None, detail=True)}


@router.get("/nodes/{node_id}/readings")
async def node_readings(
    node_id: str,
    start: AwareDatetime | None = Query(default=None, alias="from"),
    end: AwareDatetime | None = Query(default=None, alias="to"),
    user: User = Depends(console_user),
    db: AsyncSession = Depends(get_db),
):
    node = await _get_node(db, node_id)
    end = end or utcnow()
    start = start or end - timedelta(hours=1)
    if end <= start:
        raise ApiError(422, "invalid_range", "'from' must be before 'to'.")
    if end - start > MAX_RANGE:
        raise ApiError(422, "range_too_long", "Ask for at most 31 days at a time.")
    span = end - start
    base = (SensorReading.node_id == node_id, SensorReading.origin == "live",
            SensorReading.observed_at >= start, SensorReading.observed_at <= end)
    out = {
        "node_id": node_id, "from": iso(start), "to": iso(end), "thresholds": await depth_thresholds(db),
        # what the turbidity numbers are: the sensor's output voltage, or the ESP32 pin voltage when no ratio is set
        "turbidity": {"basis": turbidity_basis(node), "divider_ratio": node.turbidity_divider_ratio},
    }
    if span <= RAW_RANGE:
        rows = (await db.scalars(select(SensorReading).where(*base).order_by(SensorReading.observed_at).limit(20_000))).all()
        out["mode"] = "raw"
        out["points"] = [
            {"t": iso(r.observed_at), "depth_cm": r.depth_cm, "depth_reason": r.depth_reason, "plotted": r.plotted,
             "rise_cm_per_min": r.rise_cm_per_min, "projected_min_to_unsafe": r.projected_min_to_unsafe,
             "temp_c": r.temp_c, "turbidity_mv": turbidity_mv(node, r.turbidity_pin_mv), "battery_mv": r.battery_mv,
             "ph": ph_value(node, r.ph_pin_mv)[0],
             "rain_mm_15": r.rain_mm_15, "flags": list(r.flags or [])}
            for r in rows
        ]
        return out
    bucket_s = max(60, math.ceil(span.total_seconds() / TARGET_BUCKETS))
    bucket = func.date_bin(text(f"interval '{int(bucket_s)} seconds'"), SensorReading.observed_at,
                           text("timestamptz '2000-01-01 00:00:00+00'")).label("bucket")
    stmt = (
        select(
            bucket,
            func.min(SensorReading.depth_cm).filter(SensorReading.plotted).label("min"),
            func.max(SensorReading.depth_cm).filter(SensorReading.plotted).label("max"),
            func.avg(SensorReading.depth_cm).filter(SensorReading.plotted).label("mean"),
            func.count().label("n"),
            # temperature and turbidity do not depend on the depth checks, so every reading counts
            func.avg(SensorReading.temp_c).label("temp_mean"),
            func.avg(SensorReading.turbidity_pin_mv).label("turbidity_pin_mean"),
            func.avg(SensorReading.ph_pin_mv).label("ph_pin_mean"),
        )
        .where(*base)
        .group_by(bucket)
        .order_by(bucket)
    )
    rows = (await db.execute(stmt)).all()
    out["mode"] = "buckets"
    out["bucket_s"] = bucket_s
    out["points"] = [
        {"t": iso(b), "min": mn, "max": mx, "mean": round(me, 2) if me is not None else None, "n": n,
         "temp_mean": round(tm, 2) if tm is not None else None, "turbidity_mean": turbidity_mv(node, tb),
         # pH is a straight line in millivolts, so the mean of the millivolts converts to the mean pH
         "ph_mean": ph_value(node, ph)[0]}
        for b, mn, mx, me, n, tm, tb, ph in rows
    ]
    return out


@router.get("/nodes/{node_id}/packets")
async def node_packets(
    node_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    user: User = Depends(console_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_node(db, node_id)
    rows = (await db.scalars(
        select(SensorPacketRaw).where(SensorPacketRaw.node_id == node_id)
        .order_by(SensorPacketRaw.server_received_at.desc(), SensorPacketRaw.id.desc()).limit(limit)
    )).all()
    return {"packets": [
        {"id": p.id, "origin": p.origin, "boot_count": p.boot_count, "seq": p.seq, "gateway_id": p.gateway_id,
         "fw": p.fw, "payload": p.payload, "gateway_received_at": iso(p.gateway_received_at),
         "bridge_received_at": iso(p.bridge_received_at), "server_received_at": iso(p.server_received_at),
         "observed_at": iso(p.observed_at)}
        for p in rows
    ]}
