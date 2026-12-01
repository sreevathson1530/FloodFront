"""API views of nodes, readings and alerts. Every displayable number goes out as a value
envelope (ARCHITECTURE §3.1): value + unit + reason + origin + observed_at + expected interval.
A null value always carries a reason code; the UI maps codes to text.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import Alert, AlertRule, Node, SensorPacketRaw, SensorReading, User
from app.services.derive import NO_SENSOR, NOT_CALIBRATED, OUT_OF_RANGE, TOO_FEW_POINTS, packet_loss_pct
from app.timeutil import iso

NEVER_SEEN = "NEVER_SEEN"
NOT_REPORTED = "NOT_REPORTED"
LOSS_WINDOW = timedelta(hours=1)
LOSS_PACKETS = 200

NODE_FIELDS = (
    "name", "lat", "lon", "hotspot_id", "mount_height_cm", "sensor_offset_cm", "ultrasonic_model", "min_range_cm",
    "max_range_cm", "out_of_range_tolerance_cm", "expected_interval_s", "spike_limit_cm", "rise_window_s",
    "rain_mm_per_tip", "float_height_cm", "ph_divider_ratio", "turbidity_divider_ratio", "ph_calibration",
    "turbidity_calibration", "low_battery_mv", "installed_at", "notes",
)


def envelope(
    value: Any, unit: str | None, reason: str | None, origin: str | None, observed_at: datetime | None,
    expected_interval_s: int | None, **extra: Any,
) -> dict[str, Any]:
    if value is None and reason is None:
        reason = NO_SENSOR  # never let a bare null through
    return {
        "value": value, "unit": unit, "reason": None if value is not None else reason, "origin": origin,
        "observed_at": iso(observed_at), "expected_interval_s": expected_interval_s, **extra,
    }


def _or(value: Any, reason: str) -> str | None:
    return None if value is not None else reason


def turbidity_basis(node: Node) -> str:
    """'sensor' when the divider ratio is set (the value is the sensor's own output voltage),
    'pin' when it is not (the value is the voltage at the ESP32 pin, as sent)."""
    return "sensor" if node.turbidity_divider_ratio else "pin"


def turbidity_mv(node: Node, pin_mv: float | None) -> float | None:
    """§6.2: `*_pin_mv` is measured at the ESP32 pin and the server applies the divider ratio.
    No conversion to NTU: the calibration format is not in the contract yet (QUESTIONS.md)."""
    if pin_mv is None:
        return None
    return round(pin_mv * (node.turbidity_divider_ratio or 1.0), 1)


def ph_value(node: Node, pin_mv: float | None) -> tuple[float | None, str | None]:
    """pH from the PH-4502C: the pin voltage times the divider ratio, then the straight line through
    the node's two buffer readings, {"ph7_mv": ..., "ph4_mv": ...} (sensor output, millivolts)."""
    if pin_mv is None:
        return None, NO_SENSOR
    cal = node.ph_calibration or {}
    p7, p4 = cal.get("ph7_mv"), cal.get("ph4_mv")
    if not isinstance(p7, (int, float)) or not isinstance(p4, (int, float)) or p7 == p4:
        return None, NOT_CALIBRATED
    mv = pin_mv * (node.ph_divider_ratio or 1.0)
    ph = 7.0 - 3.0 * (mv - p7) / (p4 - p7)  # the buffers fix the line: p7 -> 7.0, p4 -> 4.0
    return (round(ph, 2), None) if 0.0 <= ph <= 14.0 else (None, OUT_OF_RANGE)


def node_values(node: Node, r: SensorReading | None, loss: float | None) -> dict[str, Any]:
    interval = node.expected_interval_s
    if r is None:
        units = {"depth": "cm", "rise": "cm/min", "projected": "min", "distance": "cm", "temp": "°C",
                 "turbidity": "mV", "ph": "pH", "rain_15": "mm", "rain_60": "mm", "battery": "mV", "rssi": "dBm", "snr": "dB",
                 "packet_loss": "%"}
        values = {k: envelope(None, u, NEVER_SEEN, "live", None, interval) for k, u in units.items()}
        values["turbidity"]["basis"] = turbidity_basis(node)
        return values

    def env(value: Any, unit: str | None, reason: str | None, **extra: Any) -> dict[str, Any]:
        return envelope(value, unit, reason, r.origin, r.observed_at, interval, **extra)

    turbidity = turbidity_mv(node, r.turbidity_pin_mv)
    ph, ph_reason = ph_value(node, r.ph_pin_mv)
    return {
        "depth": env(r.depth_cm, "cm", r.depth_reason),
        "rise": env(r.rise_cm_per_min, "cm/min", r.rise_reason),
        "projected": env(r.projected_min_to_unsafe, "min", r.projected_reason),
        "distance": env(r.distance_cm, "cm", _or(r.distance_cm, NO_SENSOR)),
        "temp": env(r.temp_c, "°C", _or(r.temp_c, NO_SENSOR)),
        "turbidity": env(turbidity, "mV", _or(turbidity, NO_SENSOR), basis=turbidity_basis(node)),
        "ph": env(ph, "pH", ph_reason),
        "rain_15": env(r.rain_mm_15, "mm", r.rain_reason),
        "rain_60": env(r.rain_mm_60, "mm", r.rain_reason),
        "battery": env(r.battery_mv, "mV", _or(r.battery_mv, NO_SENSOR)),
        "rssi": env(r.rssi_dbm, "dBm", _or(r.rssi_dbm, NOT_REPORTED)),
        "snr": env(r.snr_db, "dB", _or(r.snr_db, NOT_REPORTED)),
        "packet_loss": env(loss, "%", _or(loss, TOO_FEW_POINTS)),
    }


def node_config(node: Node) -> dict[str, Any]:
    out = {k: getattr(node, k) for k in NODE_FIELDS}
    out["installed_at"] = iso(node.installed_at)
    return out


def reading_view(r: SensorReading, node: Node) -> dict[str, Any]:
    return {
        "id": r.id, "node_id": r.node_id, "origin": r.origin, "boot_count": r.boot_count, "seq": r.seq,
        "observed_at": iso(r.observed_at), "server_received_at": iso(r.server_received_at),
        "distance_cm": r.distance_cm, "depth_cm": r.depth_cm, "depth_reason": r.depth_reason,
        "rise_cm_per_min": r.rise_cm_per_min, "rise_reason": r.rise_reason,
        "projected_min_to_unsafe": r.projected_min_to_unsafe, "projected_reason": r.projected_reason,
        "unsafe_depth_cm": r.unsafe_depth_cm, "temp_c": r.temp_c, "rain_mm_15": r.rain_mm_15,
        "rain_mm_60": r.rain_mm_60, "rain_reason": r.rain_reason, "float_wet": r.float_wet,
        "battery_mv": r.battery_mv, "rssi_dbm": r.rssi_dbm, "snr_db": r.snr_db,
        "turbidity_pin_mv": r.turbidity_pin_mv, "turbidity_mv": turbidity_mv(node, r.turbidity_pin_mv),
        "ph_pin_mv": r.ph_pin_mv, "ph": ph_value(node, r.ph_pin_mv)[0],
        "flags": list(r.flags or []), "plotted": r.plotted,
    }


def gauge_top_cm(node: Node) -> float | None:
    """The deepest water the ultrasonic can still measure: the sensor face minus its dead zone."""
    if node.mount_height_cm is None:
        return None
    top = node.mount_height_cm - (node.sensor_offset_cm or 0) - (node.min_range_cm or 0)
    return round(top, 1) if top > 0 else None


async def depth_thresholds(db: AsyncSession) -> list[dict[str, Any]]:
    """Depth rules that have a threshold, for gauge and chart lines (drawn only when set)."""
    rules = (await db.scalars(select(AlertRule).order_by(AlertRule.sort, AlertRule.id))).all()
    return [
        {"rule_key": r.rule_key, "label": r.label, "threshold": r.threshold, "severity": r.severity,
         "enabled": r.enabled, "preset_source": r.preset_source}
        for r in rules if r.rule_type == "depth_above_cm" and r.threshold is not None
    ]


def node_view(node: Node, r: SensorReading | None, loss: float | None, *, detail: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "node_id": node.node_id,
        "name": node.name,
        "status": node.status,
        "status_changed_at": iso(node.status_changed_at),
        "last_seen_at": iso(node.last_seen_at),
        "expected_interval_s": node.expected_interval_s,
        "hotspot_id": node.hotspot_id,
        "calibrated": node.mount_height_cm is not None,
        "gauge_top_cm": gauge_top_cm(node),
        "low_battery": node.low_battery,
        "hardware": list(node.hardware) if node.hardware is not None else None,
        "flags": list(r.flags or []) if r else [],
        "values": node_values(node, r, loss),
        "latest_reading": reading_view(r, node) if r else None,
    }
    if detail:
        out["config"] = node_config(node)
        out["created_at"] = iso(node.created_at)
        out["updated_at"] = iso(node.updated_at)
    return out


async def latest_readings(db: AsyncSession, node_ids: list[str] | None = None, origin: str = "live"):
    """[(Node, SensorReading | None)] using one lateral query (index on node_id, origin, observed_at)."""
    latest = (
        select(SensorReading)
        .where(SensorReading.node_id == Node.node_id, SensorReading.origin == origin)
        .order_by(SensorReading.observed_at.desc(), SensorReading.id.desc())
        .limit(1)
        .lateral()
    )
    reading = aliased(SensorReading, latest)
    stmt = select(Node, reading).outerjoin(latest, true()).order_by(Node.node_id)
    if node_ids is not None:
        stmt = stmt.where(Node.node_id.in_(node_ids))
    return list((await db.execute(stmt)).all())


async def packet_loss(db: AsyncSession, now: datetime, node_ids: list[str] | None = None) -> dict[str, float | None]:
    rn = func.row_number().over(
        partition_by=SensorPacketRaw.node_id, order_by=SensorPacketRaw.server_received_at.desc()
    ).label("rn")
    inner = select(SensorPacketRaw.node_id, SensorPacketRaw.boot_count, SensorPacketRaw.seq, rn).where(
        SensorPacketRaw.origin == "live", SensorPacketRaw.server_received_at >= now - LOSS_WINDOW
    )
    if node_ids is not None:
        inner = inner.where(SensorPacketRaw.node_id.in_(node_ids))
    sub = inner.subquery()
    rows = (await db.execute(select(sub.c.node_id, sub.c.boot_count, sub.c.seq).where(sub.c.rn <= LOSS_PACKETS))).all()
    by_node: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for node_id, boot, seq in rows:
        by_node[node_id].append((boot, seq))
    out: dict[str, float | None] = {}
    for node_id, pairs in by_node.items():
        boot = max(b for b, _ in pairs)
        out[node_id] = packet_loss_pct([s for b, s in pairs if b == boot])
    return out


async def user_labels(db: AsyncSession, ids: set[int]) -> dict[int, str]:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    rows = (await db.execute(select(User.id, User.display_name, User.username).where(User.id.in_(ids)))).all()
    return {i: f"{name} ({username})" for i, name, username in rows}


def alert_view(a: Alert, labels: dict[int, str] | None = None, rule: AlertRule | None = None) -> dict[str, Any]:
    labels = labels or {}
    return {
        "id": a.id, "title": a.title, "severity": a.severity, "status": a.status, "origin": a.origin,
        "family": a.family, "rule_type": a.rule_type, "rule_key": a.rule_key, "rule_label": rule.label if rule else None,
        "subject_key": a.subject_key, "node_id": a.node_id, "hotspot_id": a.hotspot_id, "camera_id": a.camera_id,
        "evidence": a.evidence, "preset_source": a.preset_source,
        "crossed_at": iso(a.crossed_at), "opened_at": iso(a.opened_at), "last_triggered_at": iso(a.last_triggered_at),
        "trigger_count": a.trigger_count, "cleared_at": iso(a.cleared_at), "escalated_at": iso(a.escalated_at),
        "supersedes_id": a.supersedes_id,
        "acknowledged_at": iso(a.acknowledged_at), "acknowledged_by": labels.get(a.acknowledged_by),
        "approved_at": iso(a.approved_at), "approved_by": labels.get(a.approved_by),
        "issued_at": iso(a.issued_at), "issued_by": labels.get(a.issued_by),
        "closed_at": iso(a.closed_at), "closed_by": labels.get(a.closed_by),
        "dismissed_reason": a.dismissed_reason,
    }


def alert_user_ids(alerts: list[Alert]) -> set[int]:
    ids: set[int] = set()
    for a in alerts:
        ids |= {a.acknowledged_by, a.approved_by, a.issued_by, a.closed_by}
    return ids
