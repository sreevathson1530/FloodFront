"""Scheduled jobs (ARCHITECTURE §5.4). Phase 1 runs the node-status sweep and the WebSocket heartbeat."""

from __future__ import annotations

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI

from app.services import health, model_service, node_status, rain, simulation
from app.services.live import review_interval_s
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


async def refresh_rain(app: FastAPI) -> None:
    try:
        await rain.refresh(app.state.sessionmaker, app.state.settings, app.state.hub)
    except Exception:
        log.exception("rain refresh failed")


async def run_model_review(app: FastAPI) -> None:
    try:
        await model_service.run_review(app.state.sessionmaker, app.state.settings, app.state.hub)
    except model_service.ModelServiceError as exc:
        log.warning("model review failed: %s %s", exc.code, exc.message)
    except Exception:
        log.exception("model review failed")


async def run_simulation(app: FastAPI) -> None:
    try:
        await simulation.tick(app.state.sessionmaker, app.state.hub)
    except Exception:
        log.exception("simulation tick failed")


def start(app: FastAPI) -> AsyncIOScheduler:
    settings = app.state.settings
    scheduler = AsyncIOScheduler(timezone="UTC")
    common = {"max_instances": 1, "coalesce": True, "misfire_grace_time": 5}
    scheduler.add_job(run_sweep, "interval", seconds=settings.sweep_interval_s, args=[app], id="node-sweep", **common)
    scheduler.add_job(send_heartbeat, "interval", seconds=settings.ws_heartbeat_s, args=[app], id="ws-heartbeat", **common)
    if settings.open_meteo_url:
        scheduler.add_job(refresh_rain, "interval", seconds=settings.rain_refresh_s, args=[app], id="rain",
                          next_run_time=utcnow(), max_instances=1, coalesce=True, misfire_grace_time=60)
    if settings.model_service_url and settings.model_service_token:
        scheduler.add_job(run_model_review, "interval", seconds=review_interval_s(settings), args=[app], id="model-review",
                          next_run_time=utcnow(), max_instances=1, coalesce=True, misfire_grace_time=60)
    if settings.simulation:
        scheduler.add_job(run_simulation, "interval", seconds=simulation.INTERVAL_S, args=[app], id="simulation",
                          next_run_time=utcnow(), **common)
    scheduler.start()
    return scheduler
