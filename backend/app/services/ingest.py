"""Sensor packet ingest (BUILD_PROMPT §6.2, ARCHITECTURE §4.1).

Checks run in this order: gateway key -> JSON schema -> node registered -> duplicate.
Each failure has a code and a message the hardware team can act on.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Gateway, Node, SensorPacketRaw, SensorReading
from app.schemas.sensor import HeartbeatV1, SensorPacketV1, readable_errors
from app.services import integrations, rules as rules_mod
from app.services.derive import NodeCalibration, PacketValues, PriorReading, derive, effective_time
from app.services.security import sha256_hex
from app.timeutil import utcnow

MAX_BODY_BYTES = 16_384
HISTORY_WINDOW = timedelta(minutes=60)  # covers the 60-min rain sum and the default 10-min rise window


class IngestError(Exception):
    def __init__(
        self, status: int, code: str, message: str, *,
        problems: list[dict[str, Any]] | None = None, node_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.problems = problems
        self.node_id = node_id

    def body(self) -> dict[str, Any]:
        out: dict[str, Any] = {"error": self.code, "message": self.message}
        if self.problems:
            out["problems"] = self.problems
        return out


@dataclass
class IngestResult:
    duplicate: bool
    node: Node
    reading: SensorReading | None = None
    status_changed: bool = False
    outcomes: list[rules_mod.Outcome] = field(default_factory=list)
    cleared_alert_ids: list[int] = field(default_factory=list)


async def authenticate_gateway(db: AsyncSession, key: str | None) -> Gateway:
    if not key or not key.strip():
        raise IngestError(401, "missing_gateway_key", "Send the gateway key in the X-Gateway-Key header.")
    gateway = await db.scalar(select(Gateway).where(Gateway.key_hash == sha256_hex(key.strip())))
    if gateway is None:
        raise IngestError(
            401, "unknown_gateway_key",
            "This gateway key is not registered. Create the gateway in Settings > Gateways and use the key shown there.",
        )
    if gateway.revoked_at is not None:
        raise IngestError(401, "revoked_gateway_key", f"The key for gateway {gateway.gateway_id} was revoked. Use its new key.")
    return gateway


def parse_json(body: bytes) -> Any:
    if len(body) > MAX_BODY_BYTES:
        raise IngestError(413, "body_too_large", f"One packet must be under {MAX_BODY_BYTES} bytes.")
    try:
        return json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise IngestError(400, "invalid_json", f"The body is not valid JSON ({exc}). Send one JSON object per packet.") from exc


def parse_packet(body: bytes) -> SensorPacketV1:
    data = parse_json(body)
    if not isinstance(data, dict):
        raise IngestError(400, "invalid_json", "Send one JSON object per packet, not a list or a bare value.")
    try:
        return SensorPacketV1.model_validate(data)
    except ValidationError as exc:
        node_id = data.get("node_id") if isinstance(data.get("node_id"), str) else None
        raise IngestError(
            422, "invalid_packet", "The packet does not match floodfront.sensor.v1 (BUILD_PROMPT §6.2).",
            problems=readable_errors(exc), node_id=node_id,
        ) from exc


def parse_heartbeat(body: bytes) -> HeartbeatV1:
    data = parse_json(body)
    try:
        return HeartbeatV1.model_validate(data)
    except ValidationError as exc:
        raise IngestError(422, "invalid_heartbeat", "The heartbeat does not match floodfront.heartbeat.v1.",
                          problems=readable_errors(exc)) from exc


def calibration(node: Node) -> NodeCalibration:
    return NodeCalibration(
        mount_height_cm=node.mount_height_cm,
        sensor_offset_cm=node.sensor_offset_cm,
        min_range_cm=node.min_range_cm,
        max_range_cm=node.max_range_cm,
        out_of_range_tolerance_cm=node.out_of_range_tolerance_cm,
        spike_limit_cm=node.spike_limit_cm,
        rise_window_s=node.rise_window_s,
        rain_mm_per_tip=node.rain_mm_per_tip,
        float_height_cm=node.float_height_cm,
        low_battery_mv=node.low_battery_mv,
    )


async def history_for(db: AsyncSession, node_id: str, origin: str, observed_at: datetime) -> list[PriorReading]:
    rows = await db.scalars(
        select(SensorReading)
        .where(
            SensorReading.node_id == node_id,
            SensorReading.origin == origin,
            SensorReading.observed_at >= observed_at - HISTORY_WINDOW,
            SensorReading.observed_at <= observed_at,
        )
        .order_by(SensorReading.observed_at, SensorReading.id)
    )
    return [
        PriorReading(
            observed_at=r.observed_at, boot_count=r.boot_count, distance_cm=r.distance_cm, depth_cm=r.depth_cm,
            plotted=r.plotted, rain_tips_total=r.rain_tips_total, rain_tips_delta=r.rain_tips_delta,
        )
        for r in rows
    ]


async def ingest_packet(
    db: AsyncSession, gateway: Gateway, pkt: SensorPacketV1, server_received_at: datetime, origin: str = "live",
) -> IngestResult:
    node = await db.scalar(select(Node).where(Node.node_id == pkt.node_id).with_for_update())
    if node is None:
        raise IngestError(
            422, "unknown_node",
            f"Node {pkt.node_id} is not registered. Add it in Settings > Nodes (IDs are case-sensitive).",
            node_id=pkt.node_id,
        )
    if pkt.link and pkt.link.gateway_id and pkt.link.gateway_id != gateway.gateway_id:
        raise IngestError(
            422, "gateway_mismatch",
            f"link.gateway_id is {pkt.link.gateway_id}, but the key belongs to gateway {gateway.gateway_id}.",
            node_id=pkt.node_id,
        )

    observed_at, time_flags = effective_time(pkt.gateway_received_at, server_received_at)
    raw_id = await db.scalar(
        pg_insert(SensorPacketRaw)
        .values(
            origin=origin, node_id=node.node_id, boot_count=pkt.boot_count, seq=pkt.seq,
            gateway_id=gateway.gateway_id, fw=pkt.fw, payload=pkt.model_dump(mode="json", by_alias=True),
            gateway_received_at=pkt.gateway_received_at, bridge_received_at=pkt.bridge_received_at,
            server_received_at=server_received_at, observed_at=observed_at,
        )
        .on_conflict_do_nothing(constraint="uq_packet_key")
        .returning(SensorPacketRaw.id)
    )
    gateway.last_seen_at = server_received_at
    if raw_id is None:
        await integrations.count_message(db, server_received_at, duplicate=True)
        return IngestResult(duplicate=True, node=node)

    rules = await rules_mod.load_rules(db)
    unsafe = rules_mod.unsafe_depth_cm(rules)
    rd = pkt.readings
    out = derive(
        PacketValues(
            boot_count=pkt.boot_count, us_echo_us=rd.us_echo_us, us_distance_cm=rd.us_distance_cm, temp_c=rd.temp_c,
            rain_tips_total=rd.rain_tips_total, float_wet=rd.float_wet, battery_mv=rd.battery_mv,
        ),
        calibration(node),
        await history_for(db, node.node_id, origin, observed_at),
        observed_at,
        unsafe,
    )
    reading = SensorReading(
        raw_id=raw_id, origin=origin, node_id=node.node_id, boot_count=pkt.boot_count, seq=pkt.seq,
        observed_at=observed_at, server_received_at=server_received_at,
        distance_cm=out.distance_cm, depth_cm=out.depth_cm, depth_reason=out.depth_reason,
        rise_cm_per_min=out.rise_cm_per_min, rise_reason=out.rise_reason,
        projected_min_to_unsafe=out.projected_min_to_unsafe, projected_reason=out.projected_reason,
        unsafe_depth_cm=unsafe, temp_c=rd.temp_c, rain_tips_total=rd.rain_tips_total,
        rain_tips_delta=out.rain_tips_delta, rain_mm_15=out.rain_mm_15, rain_mm_60=out.rain_mm_60,
        rain_reason=out.rain_reason, float_wet=rd.float_wet, battery_mv=rd.battery_mv,
        turbidity_pin_mv=rd.turbidity_pin_mv, ph_pin_mv=rd.ph_pin_mv,
        rssi_dbm=pkt.link.rssi_dbm if pkt.link else None, snr_db=pkt.link.snr_db if pkt.link else None,
        flags=time_flags + out.flags, plotted=out.plotted,
    )
    db.add(reading)
    await db.flush()

    previous_status = node.status
    if node.last_seen_at is None or server_received_at > node.last_seen_at:
        node.last_seen_at = server_received_at
    node.status = "online"
    node.low_battery = out.low_battery
    status_changed = previous_status != "online"
    if status_changed:
        node.status_changed_at = server_received_at
    await integrations.count_message(db, server_received_at)

    result = IngestResult(duplicate=False, node=node, reading=reading, status_changed=status_changed)
    if origin == "live":
        now = utcnow()
        result.outcomes, result.cleared_alert_ids = await rules_mod.evaluate_reading(db, node, reading, rules, now)
        if previous_status in ("offline", "stale"):
            result.cleared_alert_ids += await rules_mod.mark_cleared(db, "node_offline", f"node:{node.node_id}", origin, now)
    return result


async def record_heartbeat(db: AsyncSession, gateway: Gateway, hb: HeartbeatV1, now: datetime) -> None:
    if hb.gateway_id != gateway.gateway_id:
        raise IngestError(422, "gateway_mismatch", f"gateway_id is {hb.gateway_id}, but the key belongs to gateway {gateway.gateway_id}.")
    gateway.last_heartbeat_at = now
    gateway.heartbeat_sender = hb.sender
    gateway.heartbeat_serial_state = hb.serial_state
    gateway.heartbeat_detail = hb.detail


async def record_rejection(db: AsyncSession, err: IngestError, now: datetime, gateway_id: str | None) -> None:
    entry: dict[str, Any] = {"code": err.code, "message": err.message, "status": err.status}
    if err.problems:
        entry["problems"] = err.problems[:10]
    if gateway_id:
        entry["gateway_id"] = gateway_id
    if err.node_id:
        entry["node_id"] = err.node_id
    await integrations.count_rejected(
        db, now, entry, unknown_node_id=err.node_id if err.code == "unknown_node" else None, gateway_id=gateway_id,
    )

