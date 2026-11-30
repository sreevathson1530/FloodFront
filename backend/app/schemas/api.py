"""Request bodies for the console API. Unknown fields are rejected."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.schemas.sensor import ID_PATTERN

Role = Literal["wall", "operator", "approver", "admin"]
Severity = Literal["low", "moderate", "high", "critical"]
USERNAME_PATTERN = r"^[a-z0-9._-]{3,64}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginIn(Strict):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class UserCreate(Strict):
    username: str = Field(pattern=USERNAME_PATTERN)
    display_name: str = Field(min_length=1, max_length=128)
    role: Role
    password: str = Field(min_length=1, max_length=256)


class UserPatch(Strict):
    display_name: str | None = Field(default=None, min_length=1, max_length=128)
    role: Role | None = None
    active: bool | None = None
    password: str | None = Field(default=None, min_length=1, max_length=256)


class GatewayCreate(Strict):
    gateway_id: str = Field(pattern=ID_PATTERN)
    name: str = Field(min_length=1, max_length=128)


class _NodeFields(Strict):
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    hotspot_id: str | None = Field(default=None, pattern=ID_PATTERN)
    mount_height_cm: float | None = Field(default=None, gt=0, le=2000)
    sensor_offset_cm: float | None = Field(default=None, ge=-500, le=500)
    ultrasonic_model: str | None = Field(default=None, max_length=64)
    min_range_cm: float | None = Field(default=None, ge=0, le=2000)
    max_range_cm: float | None = Field(default=None, gt=0, le=2000)
    out_of_range_tolerance_cm: float | None = Field(default=None, ge=0, le=500)
    spike_limit_cm: float | None = Field(default=None, gt=0, le=1000)
    rise_window_s: int | None = Field(default=None, ge=30, le=86_400)
    rain_mm_per_tip: float | None = Field(default=None, gt=0, le=100)
    float_height_cm: float | None = Field(default=None, ge=0, le=2000)
    ph_divider_ratio: float | None = Field(default=None, gt=0, le=100)
    turbidity_divider_ratio: float | None = Field(default=None, gt=0, le=100)
    ph_calibration: dict[str, Any] | None = None
    turbidity_calibration: dict[str, Any] | None = None
    low_battery_mv: int | None = Field(default=None, gt=0, le=20_000)
    installed_at: AwareDatetime | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _ranges(self):
        if self.min_range_cm is not None and self.max_range_cm is not None and self.min_range_cm >= self.max_range_cm:
            raise ValueError("min_range_cm must be smaller than max_range_cm")
        if (self.lat is None) != (self.lon is None):
            raise ValueError("give both lat and lon, or neither")
        return self


class NodeCreate(_NodeFields):
    node_id: str = Field(pattern=ID_PATTERN)
    name: str = Field(min_length=1, max_length=128)
    expected_interval_s: int = Field(gt=0, le=86_400)


class NodePatch(_NodeFields):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    expected_interval_s: int | None = Field(default=None, gt=0, le=86_400)

    @model_validator(mode="after")
    def _required_stay_set(self):
        for name in ("name", "expected_interval_s"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} can't be empty")
        return self


class RulePatch(Strict):
    threshold: float | None = Field(default=None, ge=0, le=100_000)
    severity: Severity | None = None
    enabled: bool | None = None
    suppression_min: int | None = Field(default=None, ge=1, le=1440)


class AlertActionIn(Strict):
    note: str | None = Field(default=None, max_length=1000)
    reason: str | None = Field(default=None, max_length=1000)
