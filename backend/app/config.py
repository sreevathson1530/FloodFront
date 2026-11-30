"""Settings come only from environment variables (or a git-ignored .env file)."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    # postgresql+asyncpg://user:password@host:port/database
    database_url: str
    # Optional schema to use instead of public (tests use a throwaway schema per run).
    db_schema: str | None = None
    # Base URL of the AI team's model service (BUILD_PROMPT §7). Unset = "Model not connected".
    model_service_url: str | None = None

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

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
