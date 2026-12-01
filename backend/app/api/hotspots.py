"""Hotspots with their latest outside rain estimate (read-only; import is the CLI or Settings)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import any_user
from app.db import get_db
from app.models import Hotspot, RainEstimate, User
from app.services import integrations
from app.services.rain import SOURCE
from app.services.views import envelope
from app.timeutil import iso, utcnow

router = APIRouter(tags=["hotspots"])

ORIGIN = "model:open-meteo"


def _rain(est: RainEstimate | None, reason: str, refresh_s: int) -> dict[str, Any]:
    if est is None:
        none = {k: envelope(None, "mm", reason, ORIGIN, None, refresh_s) for k in ("mm_15", "mm_60", "mm_24h", "mm_7d")}
        return {**none, "series_7d": [], "fetched_at": None, "grid": None}
    out: dict[str, Any] = {}
    for key in ("mm_15", "mm_60", "mm_24h", "mm_7d"):
        observed = est.model_time
        if key == "mm_7d" and est.series_7d:
            observed = None  # set below from the last hourly point
        # the 7-day total is summed from hourly values: it is as fresh as the last full hour
        interval = 3600 if key == "mm_7d" else refresh_s
        out[key] = envelope(getattr(est, key), "mm", "RAIN_VALUE_MISSING", ORIGIN, observed, interval)
    if est.series_7d:
        out["mm_7d"]["observed_at"] = est.series_7d[-1][0]
    out["series_7d"] = est.series_7d
    out["fetched_at"] = iso(est.fetched_at)
    out["grid"] = {"lat": est.grid_lat, "lon": est.grid_lon}
    return out


@router.get("/hotspots")
async def list_hotspots(request: Request, user: User = Depends(any_user), db: AsyncSession = Depends(get_db)):
    settings = request.app.state.settings
    pairs = (await db.execute(select(Hotspot, RainEstimate)
                              .outerjoin(RainEstimate, RainEstimate.hotspot_id == Hotspot.hotspot_id)
                              .order_by(Hotspot.hotspot_id))).all()
    status = await integrations.get_row(db, integrations.RAIN)
    if not settings.open_meteo_url:
        reason = "RAIN_SOURCE_OFF"
    elif status is not None and status.last_errors and status.last_message_at is None:
        reason = "RAIN_SOURCE_ERROR"
    else:
        reason = "RAIN_NOT_FETCHED_YET"
    return {
        "server_now": iso(utcnow()),
        # Default view is config, not data (BUILD_PROMPT §4).
        "map": {"style_url": settings.map_style_url, "style_url_dark": settings.map_style_url_dark,
                "center": [78.4867, 17.385], "zoom": 11},
        "rain_source": {
            "name": SOURCE,
            "url": "https://open-meteo.com",
            "enabled": bool(settings.open_meteo_url),
            "refresh_s": settings.rain_refresh_s,
            "last_fetched_at": iso(status.last_message_at) if status else None,
            "last_error": (status.last_errors or [None])[0] if status else None,
        },
        "hotspots": [
            {
                "hotspot_id": h.hotspot_id, "name": h.name, "type": h.type, "lat": h.lat, "lon": h.lon,
                "police_station": h.police_station, "zone": h.zone, "source": h.source,
                "imported_at": iso(h.imported_at),
                "rain": _rain(est, reason, settings.rain_refresh_s),
            }
            for h, est in pairs
        ],
    }
