"""Settings come only from environment variables (or a git-ignored .env file)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    # postgresql+asyncpg://user:password@host:port/database. A plain postgres:// URL with sslmode (as
    # Neon and other hosts give it) also works: see async_db_url().
    database_url: str
    # Hosted Postgres often gives a pooled URL (PgBouncer) and a direct one. The direct one is used when set,
    # because asyncpg's prepared statements need a session, not a transaction-pooled connection.
    database_url_unpooled: str | None = None
    # "queue": a connection pool (one long-running server). "null": a fresh connection per use, for
    # serverless hosts where an instance may be frozen between requests.
    db_pool: Literal["queue", "null"] = "queue"
    # Optional schema to use instead of public (tests use a throwaway schema per run).
    db_schema: str | None = None
    # Base URL of the AI team's model service (model-service/, contract in model-service/API_GUIDE.md).
    # Unset = "Model not connected" everywhere, and nothing else changes.
    model_service_url: str | None = None
    # The service's access token (its FLOODFRONT_API_TOKEN). Kept on the server; never sent to browsers.
    model_service_token: str | None = None
    # How often the ranked risk review runs for every hotspot.
    model_review_s: int = 600
    # Demo only: play a simulated storm through the real pipeline (app/services/simulation.py). Every
    # screen then shows a SIMULATED banner. Never set it on a real install.
    simulation: bool = False

    session_hours: int = 8
    wall_session_days: int = 30
    cookie_secure: bool = False
    # Comma-separated origins allowed to call the API from another origin. Empty = same origin only.
    cors_origins: str = ""
    # Product label shown in the header. The agency name is config, not code (QUESTIONS.md Q11).
    org_label: str = "designed for HYDRAA"
    # Serve the built frontend (frontend/dist) from the backend in demo mode.
    frontend_dist: str | None = None

    # LOCAL DEVELOPMENT ONLY. A username: a visitor on this computer who isn't signed in is signed in
    # as that existing account (sessions and the audit log work as usual). Requests from any other
    # machine, or with a non-local Host, still have to sign in. Never set it on a shared or real install.
    dev_auto_login: str | None = None

    # OPEN ACCESS (a public demo, decided by the team lead on 30 Nov 2026; ARCHITECTURE §14). A username:
    # every visitor, from anywhere, is signed in as this one shared account, created on first use with
    # full access and a password nobody knows. Sign-in and user accounts are switched off. Anyone with the
    # link can approve alerts, add sensors and gateways, and edit rules; the audit log names this account.
    open_access_user: str | None = None

    # Rain estimates per hotspot from Open-Meteo (free, no key; model output, labelled as such in the UI).
    # Empty = off, and the UI says the rain source is off. Needs internet access from the backend.
    open_meteo_url: str = "https://api.open-meteo.com/v1/forecast"
    rain_refresh_s: int = 900
    # Sent with requests to outside services. Generic on purpose: no names, emails or install details.
    outbound_user_agent: str = "flood-dashboard/0.1"

    # Basemap style for the hotspot map (MapLibre style JSON URL). Unset = no basemap: hotspots are drawn
    # on a plain background, fully offline. The offline PMTiles basemap is BUILD_PROMPT Phase 4.
    map_style_url: str | None = None
    map_style_url_dark: str | None = None

    sweep_interval_s: float = 2.0
    ws_heartbeat_s: float = 2.0
    run_scheduler: bool = True

    # How screens get live updates. "websocket" (default): one long-running server pushes every message
    # within 2 s. "poll": for serverless hosts (Vercel) that can't keep a socket and a scheduler alive.
    # Messages are kept in the live_events table, each screen asks for new ones every poll_interval_s,
    # and the scheduled jobs (node sweep, rain) run when a poll finds them due. See ARCHITECTURE §14.
    live_transport: Literal["websocket", "poll"] = "websocket"
    poll_interval_s: float = 4.0
    # Behind a proxy that sets the visitor's address in a header it controls (Vercel: x-real-ip), name it
    # here so the sign-in lockout counts per visitor. Never set it when clients can reach the app directly.
    client_ip_header: str | None = None

    @property
    def async_database_url(self) -> str:
        return async_db_url(self.database_url_unpooled or self.database_url)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


def async_db_url(url: str) -> str:
    """postgres://...?sslmode=require (libpq style) -> postgresql+asyncpg://...?ssl=require.

    asyncpg takes `ssl`, not libpq's `sslmode` or `channel_binding`, and rejects unknown parameters.
    """
    parts = urlsplit(url)
    scheme = parts.scheme
    if scheme in ("postgres", "postgresql"):
        scheme = "postgresql+asyncpg"
    query = []
    ssl = None
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        if key == "sslmode":
            ssl = None if value in ("disable", "allow") else ("require" if value in ("prefer", "require") else value)
        elif key == "channel_binding":
            continue
        else:
            query.append((key, value))
    if ssl and not any(k == "ssl" for k, _ in query):
        query.append(("ssl", ssl))
    return urlunsplit((scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
