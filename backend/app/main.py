"""FloodFront backend. Run with a single worker (in-process pub/sub and scheduler):

    uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api import alerts, auth, gateways, hotspots, ingest, live, model, nodes, rules, situation, system, users, ws
from app.api.deps import ApiError
from app.config import Settings, get_settings
from app.db import make_engine, make_sessionmaker
from app.models import SettingKV
from app.services import live as live_service
from app.services.pubsub import Hub
from app.workers import jobs

log = logging.getLogger("floodfront")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    # camera=(self): the Cameras page can take a photo for the water and people check.
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=()",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
        "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    ),
}


def map_origins(settings: Settings) -> list[str]:
    """Origins of the configured basemap styles: the browser fetches style, tiles, fonts and sprites there."""
    from urllib.parse import urlparse

    out = []
    for url in (settings.map_style_url, settings.map_style_url_dark):
        if url:
            u = urlparse(url)
            if u.scheme == "https" and u.netloc and f"https://{u.netloc}" not in out:
                out.append(f"https://{u.netloc}")
    return out


def security_headers(settings: Settings) -> dict[str, str]:
    extra = " ".join(map_origins(settings))
    if not extra:
        return SECURITY_HEADERS
    csp = SECURITY_HEADERS["Content-Security-Policy"]
    csp = csp.replace("img-src 'self' data: blob:", f"img-src 'self' data: blob: {extra}")
    csp = csp.replace("connect-src 'self'", f"connect-src 'self' {extra}")
    return {**SECURITY_HEADERS, "Content-Security-Policy": csp}


def _validation_problems(exc: RequestValidationError) -> list[dict]:
    problems = []
    for err in exc.errors():
        loc = [str(p) for p in err.get("loc", []) if p not in ("body", "query", "path")]
        problems.append({"field": ".".join(loc) or "(body)", "problem": err.get("msg", "invalid")})
    return problems


def create_app(settings: Settings | None = None, engine: AsyncEngine | None = None) -> FastAPI:
    settings = settings or get_settings()
    if settings.dev_auto_login:
        log.warning("DEV_AUTO_LOGIN is on: visitors on this computer are signed in as %r without a password. "
                    "Local development only; never on a shared or real install.", settings.dev_auto_login)

    # Made here, not in the lifespan: a serverless host may never run the lifespan. Creating an engine
    # opens no connection.
    eng = engine or make_engine(settings.async_database_url, settings.db_schema, settings.db_pool)
    poll = settings.live_transport == "poll"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            async with app.state.sessionmaker() as db:
                row = await db.get(SettingKV, "mode")
                app.state.hub.mode = (row.value or {}).get("mode", "live") if row else "live"
        except Exception:
            log.warning("database unreachable at startup; continuing (N1)", exc_info=True)
        # Poll mode runs the jobs from polls (services/live.py), never from a scheduler.
        scheduler = jobs.start(app) if settings.run_scheduler and not poll else None
        try:
            yield
        finally:
            if scheduler is not None:
                scheduler.shutdown(wait=False)
            if engine is None:
                await eng.dispose()

    app = FastAPI(title="FloodFront", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
    app.state.settings = settings
    app.state.engine = eng
    app.state.sessionmaker = make_sessionmaker(eng)
    headers = security_headers(settings)
    app.state.hub = Hub(keep=poll)
    app.state.open_access_closed = False

    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        return JSONResponse(status_code=exc.status, content=exc.body())

    @app.exception_handler(RequestValidationError)
    async def _invalid_request(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"error": "invalid_request", "message": "Some fields are invalid.",
                                                      "problems": _validation_problems(exc)})

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        return JSONResponse(status_code=exc.status_code,
                            content={"error": "http_error", "message": str(exc.detail)}, headers=exc.headers)

    @app.middleware("http")
    async def _security_headers(request: Request, call_next):
        if not settings.open_access_user and not app.state.open_access_closed:
            # Once per instance, before any request is served (a serverless host may skip the lifespan).
            app.state.open_access_closed = True
            try:
                await auth.close_open_access(app.state.sessionmaker)
            except Exception:
                app.state.open_access_closed = False  # database down: try again on the next request
                log.warning("could not check for an open-access account", exc_info=True)
        response = await call_next(request)
        if poll and app.state.hub.pending:
            # Before the response goes out: a serverless instance may be frozen right after it.
            await live_service.flush(app.state.sessionmaker, app.state.hub)
        for key, value in headers.items():
            response.headers.setdefault(key, value)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    if settings.cors_origin_list:
        app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True,
                           allow_methods=["GET", "POST", "PATCH"], allow_headers=["Content-Type", "X-Gateway-Key"])

    for module in (auth, ingest, nodes, gateways, alerts, rules, users, system, hotspots, live, model, situation):
        app.include_router(module.router, prefix="/api/v1")
    app.include_router(ws.router)

    if settings.frontend_dist:
        _serve_frontend(app, Path(settings.frontend_dist))
    return app


def _serve_frontend(app: FastAPI, dist: Path) -> None:
    """Demo mode: the backend serves the built React app (one process plus the bridge on stage)."""
    index = dist / "index.html"
    if not index.is_file():
        log.warning("FRONTEND_DIST=%s has no index.html; not serving the frontend", dist)
        return
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith(("api/", "ws")):
            return JSONResponse(status_code=404, content={"error": "not_found", "message": "No such endpoint."})
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
