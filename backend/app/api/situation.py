"""Flood overlay, replay history and response resources.

- GET /history: every node's stored readings over the last few hours (depth and rise), with its
  hotspot, for the Flood overlay time slider and the Replay page. Stored data only.
- GET /resources: response teams and pumps. FloodFront has no team register yet, so this lists the
  demo teams only while the simulated storm runs (SIMULATION=true), tagged EXERCISE; otherwise none.
"""

from __future__ import annotations

import math
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import console_user
from app.db import get_db
from app.models import ACTIVE_ALERT_STATUSES, Alert, CameraCheck, Hotspot, ModelReview, Node, SensorReading, User
from app.services.views import depth_thresholds, latest_readings
from app.timeutil import iso, utcnow

router = APIRouter(tags=["situation"])

STEP_S = 60  # one point per node per minute is plenty for a slider and a chart


@router.get("/history")
async def history(minutes: int = Query(180, ge=10, le=720), user: User = Depends(console_user),
                  db: AsyncSession = Depends(get_db)):
    now = utcnow()
    since = now - timedelta(minutes=minutes)
    nodes = (await db.scalars(select(Node).order_by(Node.node_id))).all()
    spots = {h.hotspot_id: h for h in (await db.scalars(select(Hotspot))).all()}
    rows = (await db.execute(
        select(SensorReading.node_id, SensorReading.observed_at, SensorReading.depth_cm, SensorReading.rise_cm_per_min)
        .where(SensorReading.origin == "live", SensorReading.observed_at >= since)
        .order_by(SensorReading.node_id, SensorReading.observed_at))).all()
    series: dict[str, dict[int, list]] = {}
    for node_id, at, depth, rise in rows:
        bucket = int(at.timestamp() // STEP_S) * STEP_S
        series.setdefault(node_id, {})[bucket] = [bucket, depth, rise]  # the last reading in each minute
    out = []
    for n in nodes:
        points = list(series.get(n.node_id, {}).values())
        if not points:
            continue
        spot = spots.get(n.hotspot_id) if n.hotspot_id else None
        out.append({
            "node_id": n.node_id, "name": n.name, "hotspot_id": n.hotspot_id,
            "hotspot_name": spot.name if spot else None,
            "lat": n.lat if n.lat is not None else (spot.lat if spot else None),
            "lon": n.lon if n.lon is not None else (spot.lon if spot else None),
            "expected_interval_s": n.expected_interval_s,
            "points": [{"t": p[0], "depth_cm": p[1], "rise_cm_per_min": p[2]} for p in points],
        })
    hotspots = [{"hotspot_id": h.hotspot_id, "name": h.name, "lat": h.lat, "lon": h.lon} for h in spots.values()]
    review = await db.scalar(select(ModelReview).order_by(ModelReview.received_at.desc()).limit(1))
    priority = {p.get("hotspot_id"): p.get("priority") for p in (review.priorities if review else [])}
    cams = (await db.scalars(select(CameraCheck).where(
        CameraCheck.hotspot_id.is_not(None), CameraCheck.source == "camera",
        CameraCheck.captured_at >= now - timedelta(minutes=15)).order_by(CameraCheck.captured_at.desc()))).all()
    camera: dict[str, dict] = {}
    for c in cams:
        camera.setdefault(c.hotspot_id, {"water_fraction": c.water_fraction, "people_in_road_area": c.people_in_road_area,
                                         "captured_at": iso(c.captured_at), "origin": c.origin})
    for h in hotspots:
        h["priority"] = priority.get(h["hotspot_id"])
        h["camera"] = camera.get(h["hotspot_id"])
    return {"server_now": iso(now), "since": iso(since), "step_s": STEP_S, "nodes": out, "hotspots": hotspots,
            "review_as_of": iso(review.as_of) if review else None, "thresholds": await depth_thresholds(db)}


# --- Resources --------------------------------------------------------------------------------------

# Demo teams (simulation only): id, name, kind, base hotspot name. Bases fall back to the first
# hotspots when a name is not in the imported list.
DEMO_TEAMS = [
    ("DRF-1", "Response team 1", "response_team", "Khairatabad"),
    ("DRF-2", "Response team 2", "response_team", "Abids"),
    ("DRF-3", "Response team 3", "response_team", "Gachibowli"),
    ("DRF-4", "Response team 4", "response_team", "Uppal"),
    ("PMP-1", "Dewatering pump 1", "pump", "Panjagutta"),
    ("PMP-2", "Dewatering pump 2", "pump", "Mahankali"),
    ("PMP-3", "Dewatering pump 3", "pump", "Miyapur"),
    ("BOAT-1", "Rescue boat 1", "boat", "Marredpally"),
]
SPEED_KMH = 20.0


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def _needs(depth: float | None, severity: str | None) -> list[str]:
    """Which kinds of unit an alert calls for, in order of preference."""
    if depth is not None and depth >= 45:
        return ["boat", "response_team"]
    if severity in ("critical", "high"):
        return ["response_team", "pump"]
    return ["pump", "response_team"]


@router.get("/resources")
async def resources(request: Request, user: User = Depends(console_user), db: AsyncSession = Depends(get_db)):
    now = utcnow()
    if not request.app.state.settings.simulation:
        return {"server_now": iso(now), "teams": [], "assignments": [], "reason": "NO_TEAMS"}
    spots = (await db.scalars(select(Hotspot).order_by(Hotspot.hotspot_id))).all()
    by_name = {h.name: h for h in spots}
    spare = iter([h for h in spots if h.name not in {t[3] for t in DEMO_TEAMS}])
    teams: list[dict[str, Any]] = []
    for team_id, name, kind, base in DEMO_TEAMS:
        spot = by_name.get(base) or next(spare, None)
        if spot is None:
            continue
        teams.append({"team_id": team_id, "name": name, "kind": kind, "base": spot.name,
                      "lat": spot.lat, "lon": spot.lon, "status": "available", "assignment": None,
                      "origin": "exercise:simulated"})

    depth_by_node = {n.node_id: (r.depth_cm if r else None) for n, r in await latest_readings(db)}
    nodes = {n.node_id: n for n in (await db.scalars(select(Node))).all()}
    alerts = (await db.scalars(select(Alert).where(Alert.status.in_(ACTIVE_ALERT_STATUSES), Alert.origin == "live")
                               .order_by(Alert.opened_at))).all()
    rank = {"critical": 0, "high": 1, "moderate": 2, "low": 3}
    alerts = sorted(alerts, key=lambda a: (rank.get(a.severity or "", 9), a.opened_at))
    assignments = []
    for a in alerts:
        node = nodes.get(a.node_id) if a.node_id else None
        spot = next((h for h in spots if h.hotspot_id == (a.hotspot_id or (node.hotspot_id if node else None))), None)
        where = (node.lat, node.lon) if node and node.lat is not None else (spot.lat, spot.lon) if spot else None
        if where is None:
            continue
        depth = depth_by_node.get(a.node_id) if a.node_id else None
        chosen = None
        for kind in _needs(depth, a.severity):
            free = [t for t in teams if t["status"] == "available" and t["kind"] == kind]
            if free:
                chosen = min(free, key=lambda t: km((t["lat"], t["lon"]), where))
                break
        entry = {"alert_id": a.id, "title": a.title, "severity": a.severity, "status": a.status,
                 "place": spot.name if spot else (node.name if node else None), "depth_cm": depth,
                 "team_id": None, "team_name": None, "distance_km": None, "eta_min": None}
        if chosen is not None:
            d = km((chosen["lat"], chosen["lon"]), where)
            chosen["status"] = "assigned"
            chosen["assignment"] = {"alert_id": a.id, "place": entry["place"], "distance_km": round(d, 1),
                                    "eta_min": max(1, round(d / SPEED_KMH * 60))}
            entry.update(team_id=chosen["team_id"], team_name=chosen["name"], distance_km=round(d, 1),
                         eta_min=chosen["assignment"]["eta_min"])
        assignments.append(entry)
    return {"server_now": iso(now), "teams": teams, "assignments": assignments, "reason": None,
            "speed_kmh": SPEED_KMH}
