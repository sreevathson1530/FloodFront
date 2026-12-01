"""Rain estimates per hotspot from Open-Meteo (https://open-meteo.com, free, no key, CC BY 4.0).

These are weather-model estimates for the grid cell around each hotspot, never gauge readings: the
API and the UI label them that way. Missing is not zero: a value the source didn't give stays null,
and a sum over a window with any missing value is null too.

Open-Meteo conventions used here (all times UTC):
- `minutely_15.precipitation` at time T is the rain in the 15 minutes before T.
- `current` is the latest 15-minute interval, ending at `current.time`.
- `hourly.precipitation` at time T is the rain in the hour before T.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.models import Hotspot, RainEstimate
from app.services import integrations
from app.timeutil import utcnow

log = logging.getLogger("floodfront.rain")

SOURCE = "Open-Meteo weather model estimate (open-meteo.com, CC BY 4.0)"
BATCH = 50  # locations per request


def _ts(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


def _sum(values: list[float | None]) -> float | None:
    if not values or any(v is None for v in values):
        return None
    return round(sum(values), 2)  # type: ignore[arg-type]


def summarise(location: dict[str, Any]) -> dict[str, Any]:
    """One location from the Open-Meteo response -> the stored estimate (pure, unit-tested)."""
    current = location.get("current") or {}
    now_t = current.get("time")
    m15 = location.get("minutely_15") or {}
    quarter = [(t, v) for t, v in zip(m15.get("time") or [], m15.get("precipitation") or []) if now_t is None or t <= now_t]
    if now_t is not None and (not quarter or quarter[-1][0] != now_t):
        quarter.append((now_t, current.get("precipitation")))
    hourly = location.get("hourly") or {}
    hours = list(zip(hourly.get("time") or [], hourly.get("precipitation") or []))
    last = [v for _, v in quarter]
    return {
        "grid_lat": location.get("latitude"),
        "grid_lon": location.get("longitude"),
        "model_time": _ts(now_t),
        "mm_15": last[-1] if last else None,
        "mm_60": _sum(last[-4:]) if len(last) >= 4 else None,
        "mm_24h": _sum(last[-96:]) if len(last) >= 96 else None,
        "mm_7d": _sum([v for _, v in hours]) if len(hours) >= 168 else None,
        "series_7d": [[t + "Z", v] for t, v in hours],
    }


def request_params(points: list[tuple[float, float]]) -> dict[str, str]:
    return {
        "latitude": ",".join(f"{lat:.5f}" for lat, _ in points),
        "longitude": ",".join(f"{lon:.5f}" for _, lon in points),
        "current": "precipitation",
        "minutely_15": "precipitation",
        "past_minutely_15": "96",
        "forecast_minutely_15": "0",
        "hourly": "precipitation",
        "past_hours": "168",
        "forecast_hours": "0",
        "timezone": "GMT",
    }


async def _store(db: AsyncSession, hotspot_id: str, data: dict[str, Any], now: datetime) -> None:
    values = {"hotspot_id": hotspot_id, "source": SOURCE, "fetched_at": now, **data}
    stmt = pg_insert(RainEstimate).values(**values)
    await db.execute(stmt.on_conflict_do_update(index_elements=["hotspot_id"],
                                                set_={k: stmt.excluded[k] for k in values if k != "hotspot_id"}))


async def refresh(sessionmaker: async_sessionmaker, settings: Settings, hub: Any,
                  client: httpx.AsyncClient | None = None) -> int:
    """Fetch estimates for every hotspot. Returns how many were stored."""
    if not settings.open_meteo_url:
        return 0
    async with sessionmaker() as db:
        spots = (await db.execute(select(Hotspot.hotspot_id, Hotspot.lat, Hotspot.lon)
                                  .order_by(Hotspot.hotspot_id))).all()
    if not spots:
        return 0
    stored = 0
    own = client is None
    client = client or httpx.AsyncClient(timeout=30, headers={"User-Agent": settings.outbound_user_agent})
    try:
        for i in range(0, len(spots), BATCH):
            batch = spots[i:i + BATCH]
            now = utcnow()
            try:
                r = await client.get(settings.open_meteo_url, params=request_params([(s.lat, s.lon) for s in batch]))
                body = r.json()
                if r.status_code != 200:
                    raise ValueError(f"HTTP {r.status_code}: {body.get('reason') if isinstance(body, dict) else ''}")
                locations = body if isinstance(body, list) else [body]
                if len(locations) != len(batch):
                    raise ValueError(f"asked for {len(batch)} locations, got {len(locations)}")
            except Exception as exc:  # network, HTTP or format problem: record it, keep the last good values
                log.warning("Open-Meteo refresh failed: %s", exc)
                async with sessionmaker() as db, db.begin():
                    await integrations.count_rejected(db, now, {"code": "rain_fetch_failed", "message": str(exc)[:300]},
                                                      key=integrations.RAIN)
                continue
            async with sessionmaker() as db, db.begin():
                for spot, loc in zip(batch, locations):
                    await _store(db, spot.hotspot_id, summarise(loc), now)
                await integrations.count_message(db, now, key=integrations.RAIN)
            stored += len(batch)
    finally:
        if own:
            await client.aclose()
    if stored:
        hub.publish("rain", {"stored": stored})
    return stored
