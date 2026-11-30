"""Scheduled jobs (ARCHITECTURE §5.4). Phase 1 runs the node-status sweep and the WebSocket heartbeat."""

from __future__ import annotations

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI

from app.services import health, node_status
from app.timeutil import utcnow

log = logging.getLogger("floodfront.jobs")


async def run_sweep(app: FastAPI) -> None:
    try:
        await node_status.sweep(app.state.sessionmaker, app.state.hub)
    except Exception:
        log.exception("node-status sweep failed")


async def send_heartbeat(app: FastAPI) -> None:
    """Every 2 s, even when the database is down: clients rely on it to detect a dead backend (N1)."""
    try:
        async with app.state.sessionmaker() as db:
            data = await health.snapshot(db, app.state.settings, utcnow())
    except Exception:
        log.warning("heartbeat: database unreachable", exc_info=True)
        data = health.db_down()
    app.state.hub.publish("heartbeat", data)


def start(app: FastAPI) -> AsyncIOScheduler:
    settings = app.state.settings
    scheduler = AsyncIOScheduler(timezone="UTC")
    common = {"max_instances": 1, "coalesce": True, "misfire_grace_time": 5}
    scheduler.add_job(run_sweep, "interval", seconds=settings.sweep_interval_s, args=[app], id="node-sweep", **common)
    scheduler.add_job(send_heartbeat, "interval", seconds=settings.ws_heartbeat_s, args=[app], id="ws-heartbeat", **common)
    scheduler.start()
    return scheduler
