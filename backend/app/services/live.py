"""Live updates without a long-running server (LIVE_TRANSPORT=poll; ARCHITECTURE §14).

- Every message the hub would push over the WebSocket is written to live_events (flush).
- Screens call GET /api/v1/live/poll?after=<last id> every few seconds and get the newer ones,
  plus a fresh heartbeat (system health), in the same envelope the WebSocket uses.
- The jobs a scheduler would run (node-status sweep, rain refresh, pruning) run when a poll finds
  them due (run_due_jobs). One poller at a time runs them, guarded by a database lock.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.models import LiveEvent, SettingKV
from app.services import model_service, node_status, rain, simulation
from app.services.pubsub import Hub
from app.timeutil import iso, utcnow

log = logging.getLogger("floodfront.live")

EVENT_LOCK = 72_731_001  # serialises event inserts, so ids become visible in order
JOBS_LOCK = 72_731_002  # one poller runs the due jobs
KEEP_EVENTS = timedelta(minutes=10)
PRUNE_EVERY_S = 60
MAX_MESSAGES = 500


async def flush(sessionmaker: async_sessionmaker[AsyncSession], hub: Hub) -> int:
    """Write the hub's pending messages to live_events. Returns how many were written."""
    pending = hub.take_pending()
    if not pending:
        return 0
    try:
        async with sessionmaker() as db:
            # Inserts hold one lock until commit, so a poller never sees id N+1 before id N commits
            # (it would skip N for good).
            await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": EVENT_LOCK})
            now = utcnow()
            await db.execute(insert(LiveEvent), [{"type": t, "message": m, "created_at": now} for t, m in pending])
            await db.commit()
    except Exception:
        log.exception("could not keep %d live messages", len(pending))
        return 0
    return len(pending)


def review_interval_s(settings: Settings) -> int:
    """The simulated storm changes by the minute, so its review runs every 2 minutes."""
    return min(settings.model_review_s, 120) if settings.simulation else settings.model_review_s


def _since(state: dict, key: str, now: datetime) -> float:
    raw = state.get(key)
    if not raw:
        return float("inf")
    try:
        return (now - datetime.fromisoformat(raw.replace("Z", "+00:00"))).total_seconds()
    except ValueError:
        return float("inf")


async def _claim_due_jobs(db: AsyncSession, settings: Settings, now: datetime) -> list[str]:
    got = await db.scalar(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": JOBS_LOCK})
    if not got:
        return []  # another poll is running them right now
    row = await db.get(SettingKV, "live_jobs")
    state = dict(row.value or {}) if row else {}
    due = []
    if _since(state, "sweep", now) >= settings.sweep_interval_s:
        due.append("sweep")
    if settings.open_meteo_url and _since(state, "rain", now) >= settings.rain_refresh_s:
        due.append("rain")
    if (settings.model_service_url and settings.model_service_token
            and _since(state, "model", now) >= review_interval_s(settings)):
        due.append("model")
    if settings.simulation and _since(state, "simulate", now) >= simulation.INTERVAL_S:
        due.append("simulate")
    if _since(state, "prune", now) >= PRUNE_EVERY_S:
        due.append("prune")
    if due:
        for job in due:
            state[job] = iso(now)
        if row is None:
            db.add(SettingKV(key="live_jobs", value=state, updated_at=now))
        else:
            row.value = state
            row.updated_at = now
    await db.commit()
    return due


async def run_due_jobs(sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, hub: Hub) -> list[str]:
    """Runs whichever scheduled jobs are due. A failed job waits for its next turn, like the scheduler."""
    now = utcnow()
    async with sessionmaker() as db:
        due = await _claim_due_jobs(db, settings, now)
    for job in due:
        try:
            if job == "sweep":
                await node_status.sweep(sessionmaker, hub, now)
            elif job == "rain":
                await rain.refresh(sessionmaker, settings, hub)
            elif job == "model":
                await model_service.run_review(sessionmaker, settings, hub)
            elif job == "simulate":
                await simulation.tick(sessionmaker, hub)
            elif job == "prune":
                async with sessionmaker() as db:
                    newest = await db.scalar(select(func.max(LiveEvent.id)))
                    if newest is not None:  # always keep the newest row: it carries the cursor
                        await db.execute(delete(LiveEvent).where(LiveEvent.created_at < now - KEEP_EVENTS,
                                                                 LiveEvent.id != newest))
                        await db.commit()
        except Exception:
            log.exception("live job %s failed", job)
    return due


async def messages_after(db: AsyncSession, after: int | None) -> tuple[list[tuple[str, str]], int, bool]:
    """(messages, cursor, reset). reset=True: messages were pruned or the table changed under the screen,
    so it refetches everything instead of trusting its cache."""
    newest = await db.scalar(select(func.max(LiveEvent.id))) or 0
    if after is None:
        return [], newest, False
    if after > newest:
        return [], newest, True
    oldest = await db.scalar(select(func.min(LiveEvent.id)))
    reset = oldest is not None and after < oldest - 1
    rows = (await db.execute(
        select(LiveEvent.id, LiveEvent.type, LiveEvent.message).where(LiveEvent.id > after)
        .order_by(LiveEvent.id).limit(MAX_MESSAGES)
    )).all()
    if len(rows) == MAX_MESSAGES:
        return [], newest, True  # too far behind: refetching is cheaper than replaying
    cursor = rows[-1].id if rows else after
    return [(r.type, r.message) for r in rows], cursor, reset
