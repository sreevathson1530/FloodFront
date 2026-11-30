"""What the AI team's model service returns (model-service/API_GUIDE.md and BACKEND_HANDOFF.md).

Every reply is validated before anything is stored or shown: a reply that doesn't match is an
error on System Health, never a guessed value. Fields the dashboard doesn't use pass through.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PRIORITIES = ("water_evidence", "model_watch", "weather_watch", "check_inputs", "monitor")


class _Open(BaseModel):
    model_config = ConfigDict(extra="allow")


class Health(_Open):
    status: Literal["ok"]
    flood_model_status: str
    flood_model_provenance: dict | None = None
    people_counter: Literal["installed", "not_installed"]


class FrameCamera(_Open):
    model_version: str
    status: str
    region: str
    water_fraction: float = Field(ge=0, le=1)
    width: int | None = Field(default=None, ge=1)
    height: int | None = Field(default=None, ge=1)
    people_count: int | None = Field(default=None, ge=0)
    people_in_road_area: int | None = Field(default=None, ge=0)
    captured_at: str


class FramePeople(_Open):
    status: str
    model: str | None = None
    people_count: int | None = Field(default=None, ge=0)
    people_count_low: int | None = Field(default=None, ge=0)
    people_count_high: int | None = Field(default=None, ge=0)
    people_in_road_area: int | None = Field(default=None, ge=0)


class Frame(_Open):
    site_id: str
    camera: FrameCamera
    people: FramePeople
    overlay_jpeg_base64: str | None = None


class ReviewRain(_Open):
    status: str
    method: str
    last_hour_rain_mm: float | None = Field(default=None, ge=0)
    estimated_last_hour_rain_mm: float | None = Field(default=None, ge=0)
    last_180m_rain_mm: float | None = Field(default=None, ge=0)
    estimated_last_180m_rain_mm: float | None = Field(default=None, ge=0)
    next_hour_rain_mm: float | None = Field(default=None, ge=0)
    model_score: float | None = None


class ReviewFloodModel(_Open):
    status: str
    ranking_score: float | None = Field(default=None, ge=0, le=1)
    score_kind: str


class ReviewSite(_Open):
    rank: int = Field(ge=1)
    site_id: str
    name: str
    priority: Literal[PRIORITIES]  # type: ignore[valid-type]
    action: str
    reasons: list[str]
    rain: ReviewRain
    camera: dict
    flood_risk_model: ReviewFloodModel


class Review(_Open):
    as_of: str
    valid_through: str | None = None
    review_required: bool
    flood_model_status: str
    flood_model_provenance: dict | None = None
    thresholds_note: str | None = None
    priorities: list[ReviewSite]
