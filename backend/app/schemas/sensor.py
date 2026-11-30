"""Gateway -> backend contract (BUILD_PROMPT §6.2): one JSON object per packet.

Every reading is optional and nullable: an absent sensor is null, never 0.
Unknown fields are rejected so firmware mistakes surface as readable errors.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

ID_PATTERN = r"^[A-Za-z0-9_-]{1,32}$"
SCHEMA_V1 = "floodfront.sensor.v1"
HEARTBEAT_V1 = "floodfront.heartbeat.v1"


class Readings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Median round-trip echo time of >= 5 pings, microseconds. 0 means "no echo": send null instead.
    us_echo_us: float | None = Field(default=None, gt=0, le=60_000)
    # Accepted when a node sends distance instead of echo time.
    us_distance_cm: float | None = Field(default=None, ge=0, le=2_000)
    # DS18B20 in air. 85.0 is the sensor's power-on value and -127 means "disconnected": send null.
    temp_c: float | None = Field(default=None, ge=-40, lt=85)
    # Tipping-bucket counter since boot.
    rain_tips_total: int | None = Field(default=None, ge=0)
    float_wet: bool | None = None
    battery_mv: int | None = Field(default=None, ge=0, le=20_000)
    # Millivolts at the ESP32 pin; the server applies the divider ratio.
    ph_pin_mv: float | None = Field(default=None, ge=0, le=3_600)
    turbidity_pin_mv: float | None = Field(default=None, ge=0, le=3_600)


class Link(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rssi_dbm: float | None = Field(default=None, ge=-200, le=50)
    snr_db: float | None = Field(default=None, ge=-50, le=50)
    gateway_id: str | None = Field(default=None, pattern=ID_PATTERN)


class SensorPacketV1(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_: Literal["floodfront.sensor.v1"] = Field(alias="schema")
    node_id: str = Field(pattern=ID_PATTERN)
    boot_count: int = Field(ge=0)
    seq: int = Field(ge=0)
    # Gateway firmware version (the §6.1 CSV carries no node firmware version; QUESTIONS.md Q25).
    fw: str | None = Field(default=None, max_length=32)
    readings: Readings
    link: Link | None = None
    # Stamped by the gateway when it has NTP, else null.
    gateway_received_at: AwareDatetime | None = None
    # Optional FloodFront extension stamped by tools/serial_bridge.py (QUESTIONS.md Q27b).
    bridge_received_at: AwareDatetime | None = None


class HeartbeatV1(BaseModel):
    """Optional heartbeat from serial_bridge.py or a Wi-Fi gateway (QUESTIONS.md Q27a)."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_: Literal["floodfront.heartbeat.v1"] = Field(alias="schema")
    gateway_id: str = Field(pattern=ID_PATTERN)
    sender: Literal["bridge", "gateway"]
    serial_state: Literal["open", "closed", "error"] | None = None
    detail: str | None = Field(default=None, max_length=300)
    version: str | None = Field(default=None, max_length=32)


_PROBLEM_TEXT = {
    "extra_forbidden": "unknown field (not part of the contract)",
    "missing": "required field is missing",
    "timezone_aware": "needs a timezone, e.g. 2026-11-29T15:30:00Z",
}


def _short(value: Any) -> Any:
    text = repr(value)
    return value if len(text) <= 80 else text[:77] + "..."


def readable_errors(exc: ValidationError) -> list[dict[str, Any]]:
    """Turn Pydantic errors into problems the hardware team can act on."""
    problems: list[dict[str, Any]] = []
    for err in exc.errors(include_url=False):
        field = ".".join(str(p) for p in err["loc"]) or "(body)"
        kind = err["type"]
        problem = _PROBLEM_TEXT.get(kind, err["msg"])
        if kind == "literal_error" and field == "schema":
            problem = 'must be "floodfront.sensor.v1"' if "sensor" in str(err.get("ctx", "")) else err["msg"]
        entry: dict[str, Any] = {"field": field, "problem": problem}
        if kind != "missing":
            entry["got"] = _short(err.get("input"))
        problems.append(entry)
    return problems
