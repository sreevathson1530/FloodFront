"""SQLAlchemy models. The schema itself is created by the hand-written Alembic migrations.

Timestamps get Python-side defaults so values are known without a refresh (async sessions
must not lazy-load). Measurement tables carry `origin`: live | replay:<id> | manual:<user> | exercise:<user>.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.timeutil import utcnow

ROLES = ("wall", "operator", "approver", "admin")
CONSOLE_ROLES = ("operator", "approver", "admin")
APPROVER_ROLES = ("approver", "admin")
ADMIN_ROLES = ("admin",)
SEVERITIES = ("low", "moderate", "high", "critical")
SEVERITY_RANK = {s: i + 1 for i, s in enumerate(SEVERITIES)}
ALERT_STATUSES = ("open", "acknowledged", "approved", "issued", "resolved", "dismissed")
ACTIVE_ALERT_STATUSES = ("open", "acknowledged", "approved", "issued")
CLOSED_ALERT_STATUSES = ("resolved", "dismissed")
NODE_STATUSES = ("never_seen", "online", "stale", "offline")

TS = DateTime(timezone=True)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(128))
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(16))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), default=None)


class UserSession(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256 of the cookie token
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(TS)
    last_seen_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    user_agent: Mapped[str | None] = mapped_column(Text, default=None)


class Gateway(Base):
    __tablename__ = "gateways"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    gateway_id: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    key_prefix: Mapped[str] = mapped_column(String(12))
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(TS, default=None)
    last_seen_at: Mapped[datetime | None] = mapped_column(TS, default=None)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(TS, default=None)
    heartbeat_sender: Mapped[str | None] = mapped_column(String(16), default=None)
    heartbeat_serial_state: Mapped[str | None] = mapped_column(String(16), default=None)
    heartbeat_detail: Mapped[str | None] = mapped_column(Text, default=None)


class Hotspot(Base):
    """Imported in Phase 2. `source` is required: no hotspot without a citation."""

    __tablename__ = "hotspots"

    hotspot_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    type: Mapped[str | None] = mapped_column(String(48), default=None)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    police_station: Mapped[str | None] = mapped_column(String(160), default=None)
    zone: Mapped[str | None] = mapped_column(String(160), default=None)
    source: Mapped[str] = mapped_column(Text)
    vulnerability: Mapped[float | None] = mapped_column(Float, default=None)
    imported_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    imported_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), default=None)


class LiveEvent(Base):
    """A live message kept for polling screens (LIVE_TRANSPORT=poll). Pruned after a few minutes."""

    __tablename__ = "live_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    type: Mapped[str] = mapped_column(String(32))
    message: Mapped[str] = mapped_column(Text)


class RainEstimate(Base):
    """Latest outside rain estimate for a hotspot (model output, not a gauge). Replaced on each refresh."""

    __tablename__ = "rain_estimates"

    hotspot_id: Mapped[str] = mapped_column(ForeignKey("hotspots.hotspot_id", ondelete="CASCADE"), primary_key=True)
    source: Mapped[str] = mapped_column(Text)
    grid_lat: Mapped[float | None] = mapped_column(Float, default=None)
    grid_lon: Mapped[float | None] = mapped_column(Float, default=None)
    model_time: Mapped[datetime | None] = mapped_column(TS, default=None)
    fetched_at: Mapped[datetime] = mapped_column(TS)
    mm_15: Mapped[float | None] = mapped_column(Float, default=None)
    mm_60: Mapped[float | None] = mapped_column(Float, default=None)
    mm_24h: Mapped[float | None] = mapped_column(Float, default=None)
    mm_7d: Mapped[float | None] = mapped_column(Float, default=None)
    # [[iso hour end, mm], ...] for the last 7 days, hourly; mm is null where the source had no value.
    series_7d: Mapped[list[Any]] = mapped_column(JSONB, default=list)


class Node(Base):
    """Sensor node registry (BUILD_PROMPT §6.3). Nothing is pre-filled."""

    __tablename__ = "nodes"

    node_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    lat: Mapped[float | None] = mapped_column(Float, default=None)
    lon: Mapped[float | None] = mapped_column(Float, default=None)
    hotspot_id: Mapped[str | None] = mapped_column(ForeignKey("hotspots.hotspot_id"), default=None)
    mount_height_cm: Mapped[float | None] = mapped_column(Float, default=None)
    sensor_offset_cm: Mapped[float | None] = mapped_column(Float, default=None)
    ultrasonic_model: Mapped[str | None] = mapped_column(String(64), default=None)
    min_range_cm: Mapped[float | None] = mapped_column(Float, default=None)
    max_range_cm: Mapped[float | None] = mapped_column(Float, default=None)
    out_of_range_tolerance_cm: Mapped[float | None] = mapped_column(Float, default=None)
    expected_interval_s: Mapped[int] = mapped_column(Integer)
    spike_limit_cm: Mapped[float | None] = mapped_column(Float, default=None)
    rise_window_s: Mapped[int | None] = mapped_column(Integer, default=None)
    rain_mm_per_tip: Mapped[float | None] = mapped_column(Float, default=None)
    float_height_cm: Mapped[float | None] = mapped_column(Float, default=None)
    ph_divider_ratio: Mapped[float | None] = mapped_column(Float, default=None)
    turbidity_divider_ratio: Mapped[float | None] = mapped_column(Float, default=None)
    ph_calibration: Mapped[dict[str, Any] | None] = mapped_column(JSONB, default=None)
    turbidity_calibration: Mapped[dict[str, Any] | None] = mapped_column(JSONB, default=None)
    low_battery_mv: Mapped[int | None] = mapped_column(Integer, default=None)
    # parts of the node kit fitted to this node (keys such as "jsn_sr04t"); null = not recorded
    hardware: Mapped[list[str] | None] = mapped_column(ARRAY(String(32)), default=None)
    installed_at: Mapped[datetime | None] = mapped_column(TS, default=None)
    notes: Mapped[str | None] = mapped_column(Text, default=None)
    status: Mapped[str] = mapped_column(String(16), default="never_seen")
    status_changed_at: Mapped[datetime | None] = mapped_column(TS, default=None)
    last_seen_at: Mapped[datetime | None] = mapped_column(TS, default=None)
    low_battery: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class SensorPacketRaw(Base):
    __tablename__ = "sensor_packets_raw"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    origin: Mapped[str] = mapped_column(String(64), default="live")
    node_id: Mapped[str] = mapped_column(ForeignKey("nodes.node_id"))
    boot_count: Mapped[int] = mapped_column(BigInteger)
    seq: Mapped[int] = mapped_column(BigInteger)
    gateway_id: Mapped[str | None] = mapped_column(String(32), default=None)
    fw: Mapped[str | None] = mapped_column(String(32), default=None)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    gateway_received_at: Mapped[datetime | None] = mapped_column(TS, default=None)
    bridge_received_at: Mapped[datetime | None] = mapped_column(TS, default=None)
    server_received_at: Mapped[datetime] = mapped_column(TS)
    observed_at: Mapped[datetime] = mapped_column(TS)


class SensorReading(Base):
    """Derived values for one packet (BUILD_PROMPT §6.4). A null value always has a *_reason."""

    __tablename__ = "sensor_readings"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    raw_id: Mapped[int | None] = mapped_column(ForeignKey("sensor_packets_raw.id", ondelete="SET NULL"))
    origin: Mapped[str] = mapped_column(String(64))
    node_id: Mapped[str] = mapped_column(ForeignKey("nodes.node_id"))
    boot_count: Mapped[int] = mapped_column(BigInteger)
    seq: Mapped[int] = mapped_column(BigInteger)
    observed_at: Mapped[datetime] = mapped_column(TS)
    server_received_at: Mapped[datetime] = mapped_column(TS)
    distance_cm: Mapped[float | None] = mapped_column(Float, default=None)
    depth_cm: Mapped[float | None] = mapped_column(Float, default=None)
    depth_reason: Mapped[str | None] = mapped_column(String(32), default=None)
    rise_cm_per_min: Mapped[float | None] = mapped_column(Float, default=None)
    rise_reason: Mapped[str | None] = mapped_column(String(32), default=None)
    projected_min_to_unsafe: Mapped[float | None] = mapped_column(Float, default=None)
    projected_reason: Mapped[str | None] = mapped_column(String(32), default=None)
    unsafe_depth_cm: Mapped[float | None] = mapped_column(Float, default=None)
    temp_c: Mapped[float | None] = mapped_column(Float, default=None)
    rain_tips_total: Mapped[int | None] = mapped_column(BigInteger, default=None)
    rain_tips_delta: Mapped[int | None] = mapped_column(BigInteger, default=None)
    rain_mm_15: Mapped[float | None] = mapped_column(Float, default=None)
    rain_mm_60: Mapped[float | None] = mapped_column(Float, default=None)
    rain_reason: Mapped[str | None] = mapped_column(String(32), default=None)
    float_wet: Mapped[bool | None] = mapped_column(Boolean, default=None)
    battery_mv: Mapped[int | None] = mapped_column(Integer, default=None)
    # millivolts at the ESP32 pin, as sent (§6.2); the divider ratio is applied when read (views.turbidity_mv)
    turbidity_pin_mv: Mapped[float | None] = mapped_column(Float, default=None)
    # PH-4502C output at the ESP32 pin, millivolts; converted to pH when read (views.ph_value)
    ph_pin_mv: Mapped[float | None] = mapped_column(Float, default=None)
    rssi_dbm: Mapped[float | None] = mapped_column(Float, default=None)
    snr_db: Mapped[float | None] = mapped_column(Float, default=None)
    flags: Mapped[list[str]] = mapped_column(ARRAY(String(32)), default=list)
    plotted: Mapped[bool] = mapped_column(Boolean)


class AlertRule(Base):
    """A numeric rule has a unit; it can only be enabled with a threshold and a severity (Q22)."""

    __tablename__ = "alert_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rule_type: Mapped[str] = mapped_column(String(48))
    rule_key: Mapped[str] = mapped_column(String(48), default="")
    label: Mapped[str] = mapped_column(String(160))
    unit: Mapped[str | None] = mapped_column(String(16), default=None)
    threshold: Mapped[float | None] = mapped_column(Float, default=None)
    severity: Mapped[str | None] = mapped_column(String(16), default=None)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    preset_source: Mapped[str | None] = mapped_column(Text, default=None)
    suppression_min: Mapped[int] = mapped_column(Integer, default=15)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), default=None)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow)

    @property
    def numeric(self) -> bool:
        return self.unit is not None


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    rule_id: Mapped[int] = mapped_column(ForeignKey("alert_rules.id"))
    rule_type: Mapped[str] = mapped_column(String(48))
    rule_key: Mapped[str] = mapped_column(String(48))
    family: Mapped[str] = mapped_column(String(48))
    subject_key: Mapped[str] = mapped_column(String(128))
    title: Mapped[str] = mapped_column(Text)
    severity: Mapped[str | None] = mapped_column(String(16), default=None)
    status: Mapped[str] = mapped_column(String(16), default="open")
    origin: Mapped[str] = mapped_column(String(64))
    node_id: Mapped[str | None] = mapped_column(ForeignKey("nodes.node_id"), default=None)
    hotspot_id: Mapped[str | None] = mapped_column(ForeignKey("hotspots.hotspot_id"), default=None)
    camera_id: Mapped[str | None] = mapped_column(String(32), default=None)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    preset_source: Mapped[str | None] = mapped_column(Text, default=None)
    # server_received_at of the packet that crossed the threshold (start of the "threshold -> alert" timer)
    crossed_at: Mapped[datetime] = mapped_column(TS)
    opened_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    last_notified_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    last_triggered_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    trigger_count: Mapped[int] = mapped_column(Integer, default=1)
    cleared_at: Mapped[datetime | None] = mapped_column(TS, default=None)
    escalated_at: Mapped[datetime | None] = mapped_column(TS, default=None)
    supersedes_id: Mapped[int | None] = mapped_column(ForeignKey("alerts.id"), default=None)
    acknowledged_at: Mapped[datetime | None] = mapped_column(TS, default=None)
    acknowledged_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), default=None)
    approved_at: Mapped[datetime | None] = mapped_column(TS, default=None)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), default=None)
    issued_at: Mapped[datetime | None] = mapped_column(TS, default=None)
    issued_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), default=None)
    closed_at: Mapped[datetime | None] = mapped_column(TS, default=None)
    closed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), default=None)
    dismissed_reason: Mapped[str | None] = mapped_column(Text, default=None)


class AlertEvent(Base):
    """The append-only audit log (BUILD_PROMPT §8 `alert_events`). A database trigger rejects
    UPDATE, DELETE and TRUNCATE. Besides alert transitions it records settings changes,
    with `entity_type` saying what changed."""

    __tablename__ = "alert_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), default=None)
    actor_label: Mapped[str] = mapped_column(String(64))
    entity_type: Mapped[str] = mapped_column(String(24))
    entity_id: Mapped[str] = mapped_column(String(64))
    alert_id: Mapped[int | None] = mapped_column(ForeignKey("alerts.id"), default=None)
    action: Mapped[str] = mapped_column(String(48))
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB, default=None)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB, default=None)
    note: Mapped[str | None] = mapped_column(Text, default=None)


class IntegrationStatus(Base):
    __tablename__ = "integration_status"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    label: Mapped[str] = mapped_column(String(128))
    state: Mapped[str] = mapped_column(String(16), default="never_connected")
    last_message_at: Mapped[datetime | None] = mapped_column(TS, default=None)
    messages: Mapped[int] = mapped_column(BigInteger, default=0)
    duplicates: Mapped[int] = mapped_column(BigInteger, default=0)
    rejected: Mapped[int] = mapped_column(BigInteger, default=0)
    last_errors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    unknown_node_ids: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class SettingKV(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), default=None)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class ModelReview(Base):
    """One ranked review from the AI team's model service (/v1/review), for every hotspot at once."""

    __tablename__ = "model_reviews"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    received_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    as_of: Mapped[datetime] = mapped_column(TS)
    valid_through: Mapped[datetime | None] = mapped_column(TS, default=None)
    trigger: Mapped[str] = mapped_column(String(16))  # schedule | manual
    flood_model_status: Mapped[str | None] = mapped_column(String(64), default=None)
    flood_model_provenance: Mapped[dict[str, Any] | None] = mapped_column(JSONB, default=None)
    thresholds_note: Mapped[str | None] = mapped_column(Text, default=None)
    # The model's own per-site results, with our hotspot_id added: [{hotspot_id, rank, priority, ...}]
    priorities: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)


class CameraCheck(Base):
    """Numbers from one photo sent to the model service (/v1/frame). The photo itself is never stored."""

    __tablename__ = "camera_checks"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    received_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    hotspot_id: Mapped[str | None] = mapped_column(ForeignKey("hotspots.hotspot_id", ondelete="SET NULL"), default=None)
    source: Mapped[str] = mapped_column(String(16))  # camera (taken in the page) | upload (taken time unknown)
    captured_at: Mapped[datetime | None] = mapped_column(TS, default=None)
    road_percent: Mapped[int] = mapped_column(Integer)
    model_version: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(64))
    region: Mapped[str] = mapped_column(String(32))
    water_fraction: Mapped[float] = mapped_column(Float)
    image_width: Mapped[int | None] = mapped_column(Integer, default=None)
    image_height: Mapped[int | None] = mapped_column(Integer, default=None)
    people_status: Mapped[str] = mapped_column(String(32))
    people_model: Mapped[str | None] = mapped_column(String(128), default=None)
    people_count: Mapped[int | None] = mapped_column(Integer, default=None)
    people_count_low: Mapped[int | None] = mapped_column(Integer, default=None)
    people_count_high: Mapped[int | None] = mapped_column(Integer, default=None)
    people_in_road_area: Mapped[int | None] = mapped_column(Integer, default=None)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    origin: Mapped[str] = mapped_column(String(64))
