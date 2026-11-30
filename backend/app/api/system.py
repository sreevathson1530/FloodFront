"""System Health, server time, global mode and the wall's headline numbers."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import __version__
from app.api.deps import any_user, console_user
from app.db import get_db
from datetime import timedelta

from app.models import ACTIVE_ALERT_STATUSES, Alert, CameraCheck, Hotspot, ModelReview, SettingKV, User
from app.services import health
from app.services.views import depth_thresholds, envelope, gauge_top_cm, latest_readings, node_values
from app.timeutil import iso, utcnow

router = APIRouter(tags=["system"])


@router.get("/healthz", include_in_schema=False)
async def healthz():
    """Liveness only: no data, no auth."""
    return {"ok": True}


@router.get("/server-time")
async def server_time(user: User = Depends(any_user)):
    return {"server_now": iso(utcnow())}


@router.get("/mode")
async def get_mode(request: Request, user: User = Depends(any_user), db: AsyncSession = Depends(get_db)):
    row = await db.get(SettingKV, "mode")
    mode = (row.value or {}).get("mode", "live") if row else "live"
    settings = request.app.state.settings
    return {"mode": mode, "dataset": None, "replay_available": False, "simulation": settings.simulation,
            "live_transport": settings.live_transport, "poll_interval_s": settings.poll_interval_s}


@router.get("/health")
async def system_health(request: Request, user: User = Depends(console_user), db: AsyncSession = Depends(get_db)):
    now = utcnow()
    snap = await health.snapshot(db, request.app.state.settings, now, detail=True)
    settings = request.app.state.settings
    snap["backend"] = {"version": __version__, "websocket_clients": request.app.state.hub.client_count,
                       "live_transport": settings.live_transport, "poll_interval_s": settings.poll_interval_s}
    snap["server_now"] = iso(now)
    return snap


@router.get("/wall/summary")
async def wall_summary(user: User = Depends(any_user), db: AsyncSession = Depends(get_db)):
    """At most four headline numbers (§5.1). Each one is a value envelope with a reason when null."""
    now = utcnow()
    rows = await latest_readings(db)
    total = len(rows)
    online = sum(1 for n, _ in rows if n.status == "online")

    if total == 0:
        nodes_online = envelope(None, None, "NO_NODES", "live", None, None, total=None)
    else:
        nodes_online = envelope(online, None, None, "live", now, None, total=total)

    fresh = [(n, r) for n, r in rows
             if r is not None and (now - r.server_received_at).total_seconds() <= 3 * n.expected_interval_s]
    with_depth = [(n, r) for n, r in fresh if r.depth_cm is not None]
    if total == 0:
        max_depth = envelope(None, "cm", "NO_NODES", "live", None, None)
    elif not any(r is not None for _, r in rows):
        max_depth = envelope(None, "cm", "NEVER_SEEN", "live", None, None)
    elif not fresh:
        max_depth = envelope(None, "cm", "NO_FRESH_READING", "live", None, None)
    elif not with_depth:
        max_depth = envelope(None, "cm", fresh[0][1].depth_reason, "live", None, None)
    else:
        n, r = max(with_depth, key=lambda pair: pair[1].depth_cm)
        max_depth = envelope(r.depth_cm, "cm", None, r.origin, r.observed_at, n.expected_interval_s,
                             node_id=n.node_id, node_name=n.name)

    if total == 0:
        critical = envelope(None, None, "NOTHING_MONITORED", "live", None, None)
    else:
        count = await db.scalar(select(func.count()).select_from(Alert).where(
            Alert.status.in_(ACTIVE_ALERT_STATUSES), Alert.severity == "critical", Alert.origin == "live"))
        critical = envelope(count or 0, None, None, "live", now, None)

    hotspots = await db.scalar(select(func.count()).select_from(Hotspot)) or 0
    in_water, nearby = await _people(db, now)
    priority = await _priority(db)
    # Until the map exists (Phase 2) the wall lists the nodes the map would mark.
    nodes = []
    for n, r in rows:
        values = node_values(n, r, None)
        nodes.append({
            "node_id": n.node_id, "name": n.name, "status": n.status, "last_seen_at": iso(n.last_seen_at),
            "expected_interval_s": n.expected_interval_s, "calibrated": n.mount_height_cm is not None,
            "gauge_top_cm": gauge_top_cm(n), "flags": list(r.flags or []) if r else [],
            "values": {k: values[k] for k in ("depth", "rise", "projected")},
        })
    return {
        "server_now": iso(now),
        "nodes": nodes,
        "thresholds": await depth_thresholds(db),
        "people_in_water": {"confirmed": in_water, "unverified": nearby, "note": "cameras may overlap"},
        "max_depth_now": max_depth,
        "critical_alerts": critical,
        "nodes_online": nodes_online,
        "priority_hotspots": {"items": priority,
                              "reason": None if priority else "NO_HOTSPOTS" if hotspots == 0 else "MODEL_NOT_CONNECTED"},
        "map": {"reason": "NO_HOTSPOTS" if hotspots == 0 else None, "hotspots": hotspots},
    }


CAMERA_FRESH = timedelta(minutes=15)


async def _people(db: AsyncSession, now):
    """Latest camera result per hotspot from the last 15 minutes: people in the water on the road, and
    the others in view. Simulated camera results carry the EXERCISE origin so the tile is tagged."""
    rows = (await db.scalars(select(CameraCheck).where(
        CameraCheck.source == "camera", CameraCheck.hotspot_id.is_not(None),
        CameraCheck.captured_at >= now - CAMERA_FRESH, CameraCheck.people_count.is_not(None))
        .order_by(CameraCheck.captured_at.desc()))).all()
    latest: dict[str, CameraCheck] = {}
    for c in rows:
        latest.setdefault(c.hotspot_id, c)  # type: ignore[arg-type]
    if not latest:
        none = envelope(None, None, "NO_CAMERAS", "live", None, None)
        return none, none
    checks = list(latest.values())
    origin = next((c.origin for c in checks if c.origin.startswith("exercise")), "live")
    newest = max(c.captured_at for c in checks)
    road = sum(c.people_in_road_area or 0 for c in checks)
    seen = sum(c.people_count or 0 for c in checks)
    return (envelope(road, None, None, origin, newest, 120, cameras=len(checks)),
            envelope(max(0, seen - road), None, None, origin, newest, 120, cameras=len(checks)))


async def _priority(db: AsyncSession) -> list[dict]:
    """The top of the latest risk review, for the wall (a ranking for review, not a warning)."""
    review = await db.scalar(select(ModelReview).order_by(ModelReview.received_at.desc()).limit(1))
    if review is None:
        return []
    out = []
    for p in (review.priorities or [])[:5]:
        rain = p.get("rain") or {}
        last = rain.get("last_hour_rain_mm")
        out.append({
            "rank": p.get("rank"), "hotspot_id": p.get("hotspot_id"), "name": p.get("name"),
            "priority": p.get("priority"), "action": p.get("action"),
            "ranking_score": (p.get("flood_risk_model") or {}).get("ranking_score"),
            "last_hour_mm": last if last is not None else rain.get("estimated_last_hour_rain_mm"),
            "next_hour_mm": rain.get("next_hour_rain_mm"),
            "as_of": iso(review.as_of), "simulated": review.trigger == "simulated",
        })
    return out
