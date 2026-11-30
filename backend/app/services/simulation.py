"""Simulated storm for demos (SIMULATION=true). Off by default; never on for a real install.

When on, a scheduled tick plays a repeating 90-minute storm over Hyderabad through the same code a
real install uses, so every screen has values to show:

- six simulated sensor nodes ("SIM-01".."SIM-06", named "SIM · <hotspot>") on a gateway called
  SIMULATOR send packets every 30 s through ingest; depth, rise rate, time-to-unsafe and alerts come
  from the normal derivation and rules;
- the flooded sites get simulated camera results (origin "exercise:simulated"), which feed the risk review;
- the risk review sends each hotspot a simulated rain scenario to the AI team's model service, which
  ranks it with its real model; the review is stored with trigger "simulated".

Every screen shows a SIMULATED banner while this is on (GET /mode -> simulation: true).
The storm is a fixed curve of the clock (no randomness): the same moment always gives the same values.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import CameraCheck, Gateway, Hotspot, Node
from app.schemas.sensor import SensorPacketV1
from app.services import ingest
from app.services.security import new_gateway_key
from app.services.views import alert_view, node_view, packet_loss
from app.timeutil import iso, utcnow

log = logging.getLogger("floodfront.simulation")

GATEWAY_ID = "SIMULATOR"
INTERVAL_S = 30
CYCLE_S = 90 * 60
MOUNT_CM = 200.0
MM_PER_TIP = 0.2
PEAK_RAIN_MM_H = 36.0
CAMERA_EVERY = timedelta(minutes=2)
KEEP_CAMERA = timedelta(hours=6)
ORIGIN = "exercise:simulated"  # shows the EXERCISE tag wherever an origin badge is drawn

# The FloodFront node kit, as built: what every simulated node pretends to have fitted.
KIT = ["esp32_devkit_v1", "jsn_sr04t", "ds18b20", "ph_4502c", "sen0189", "sx1278", "oled_ssd1306", "leds",
       "buzzer", "mg995_servo", "psu_5v"]
DIVIDER = 1.5  # 1 kΩ over 2 kΩ: the 5 V outputs of the pH and turbidity boards down to the ESP32's 3.3 V
PH_CAL = {"ph7_mv": 2500.0, "ph4_mv": 3030.0}  # PH-4502C output in the pH 7.0 and 4.0 buffer sachets
CLEAR_MV = 4100.0  # SEN0189 output in clear water; it falls as the water gets muddier

# Hotspot name, peak water depth (cm). Each node is a sixth of a cycle apart, so some site is always
# flooding while another drains.
PLAN = [("Malakpet", 58.0), ("Jubilee Hills", 41.0), ("Saifabad", 33.0), ("Begumpet", 24.0),
        ("LB Nagar", 15.0), ("Uppal", 8.0)]


def _smooth(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def rain_rate(t: float) -> float:
    """mm/h at t seconds into the cycle: builds 5-20 min, heavy 20-40 min, eases off by 55 min."""
    m = t / 60
    if m < 5 or m >= 55:
        return 0.0
    if m < 20:
        return PEAK_RAIN_MM_H * _smooth((m - 5) / 15)
    if m < 40:
        return PEAK_RAIN_MM_H
    return PEAK_RAIN_MM_H * (1 - _smooth((m - 40) / 15))


def water_level(t: float) -> float:
    """0..1 at t seconds into the cycle: rises 15-50 min, peak to 62 min, drains by 85 min."""
    m = t / 60
    if m < 15 or m >= 85:
        return 0.0
    if m < 50:
        return _smooth((m - 15) / 35)
    if m < 62:
        return 1.0
    return 1 - _smooth((m - 62) / 23)


def rain_between(offset_s: float, start: datetime, end: datetime, scale: float = 1.0) -> float:
    """Rain (mm) that falls between two moments for a site with this phase, summed minute by minute."""
    total, step = 0.0, 60
    s = start.timestamp()
    while s < end.timestamp():
        total += scale * rain_rate((s + offset_s) % CYCLE_S) * step / 3600
        s += step
    return round(total, 1)


def phase(index: int, count: int) -> float:
    return index * CYCLE_S / max(1, count)


@dataclass
class SimNode:
    node_id: str
    hotspot: Hotspot
    peak_cm: float
    offset_s: float


async def _hotspots(db: AsyncSession) -> list[Hotspot]:
    return list((await db.scalars(select(Hotspot).order_by(Hotspot.hotspot_id))).all())


async def plan(db: AsyncSession) -> list[SimNode]:
    """Which hotspots get a SIM node, and each node's storm phase. Reads only."""
    spots = await _hotspots(db)
    by_name = {h.name: h for h in spots}
    chosen = [(by_name[name], peak) for name, peak in PLAN if name in by_name]
    if len(chosen) < len(PLAN):  # a different hotspot list: use the first ones instead
        taken = {h.hotspot_id for h, _ in chosen}
        rest = [h for h in spots if h.hotspot_id not in taken]
        chosen += [(h, peak) for h, (_, peak) in zip(rest, PLAN[len(chosen):])]
    return [SimNode(f"SIM-{i + 1:02d}", spot, peak, phase(i, len(chosen))) for i, (spot, peak) in enumerate(chosen)]


async def setup(db: AsyncSession) -> list[SimNode]:
    """Creates the SIMULATOR gateway and the SIM nodes if missing (safe to run twice at once)."""
    now = utcnow()
    _key, key_hash, prefix = new_gateway_key()  # nobody needs the key: the simulator is inside the server
    await db.execute(pg_insert(Gateway).values(
        gateway_id=GATEWAY_ID, name="SIMULATOR (simulated storm, not hardware)", key_hash=key_hash,
        key_prefix=prefix, created_at=now).on_conflict_do_nothing())
    sims = await plan(db)
    # Kept up to date on every run, so nodes made before the kit was described pick it up too.
    kit = {"ultrasonic_model": "JSN-SR04T", "min_range_cm": 25.0, "max_range_cm": 450.0, "rain_mm_per_tip": None,
           "low_battery_mv": None, "ph_divider_ratio": DIVIDER, "turbidity_divider_ratio": DIVIDER,
           "ph_calibration": PH_CAL, "hardware": KIT,
           "notes": "Simulated node for demos: the FloodFront kit, with a storm curve in place of real sensors."}
    for sim in sims:
        spot = sim.hotspot
        await db.execute(pg_insert(Node).values(
            node_id=sim.node_id, name=f"SIM · {spot.name}", lat=spot.lat, lon=spot.lon, hotspot_id=spot.hotspot_id,
            mount_height_cm=MOUNT_CM, sensor_offset_cm=0.0, status="never_seen", low_battery=False,
            created_at=now, updated_at=now, expected_interval_s=INTERVAL_S, **kit,
        ).on_conflict_do_update(index_elements=[Node.node_id], set_=kit))
    return sims


def packet(sim: SimNode, now: datetime) -> SensorPacketV1:
    clock = now.timestamp() + sim.offset_s
    t = clock % CYCLE_S
    wobble = 0.4 * math.sin(clock / 37.0) + 0.25 * math.sin(clock / 11.0)
    depth = max(0.0, sim.peak_cm * water_level(t) + (wobble if water_level(t) > 0 else 0.0))
    level = water_level(t)
    # Flood water: rain dilutes it (pH drifts down from 7.3) and it carries silt (turbidity voltage falls).
    ph = 7.3 - 0.5 * level + 0.03 * math.sin(clock / 53.0)
    ph_mv = PH_CAL["ph7_mv"] - (ph - 7.0) * (PH_CAL["ph4_mv"] - PH_CAL["ph7_mv"]) / 3.0
    turbidity_mv = CLEAR_MV - 1500.0 * level * min(1.0, sim.peak_cm / 40.0) + 15.0 * math.sin(clock / 29.0)
    return SensorPacketV1.model_validate({
        "schema": "floodfront.sensor.v1", "node_id": sim.node_id,
        "boot_count": int(clock // CYCLE_S), "seq": int(t // INTERVAL_S), "fw": "simulated",
        "readings": {
            "us_distance_cm": round(MOUNT_CM - depth, 1),
            "temp_c": round(27.5 - 3.0 * water_level(t) + 0.2 * math.sin(clock / 300.0), 2),
            "ph_pin_mv": round(ph_mv / DIVIDER, 1),
            "turbidity_pin_mv": round(turbidity_mv / DIVIDER, 1),
        },
        "link": {"rssi_dbm": round(-78 + 6 * math.sin(clock / 90.0), 1), "snr_db": 8.5, "gateway_id": GATEWAY_ID},
        "gateway_received_at": now.isoformat(),
    })


def camera_values(sim: SimNode, depth_cm: float) -> dict[str, Any]:
    """What a road camera at a flooded site would report: water share and people in the water."""
    share = min(0.85, depth_cm / 70.0)
    people = int(depth_cm // 9)
    return {"water_fraction": round(share, 4), "people_count": people + 1 if people else 0,
            "people_in_road_area": people}


async def tick(sessionmaker: async_sessionmaker[AsyncSession], hub: Any, now: datetime | None = None) -> int:
    """One round: every SIM node sends a packet; flooded sites get a camera result. Returns packets stored."""
    now = now or utcnow()
    stored = 0
    async with sessionmaker() as db:
        sims = await setup(db)
        await db.commit()
    for sim in sims:
        async with sessionmaker() as db:
            gw = await db.scalar(select(Gateway).where(Gateway.gateway_id == GATEWAY_ID))
            try:
                result = await ingest.ingest_packet(db, gw, packet(sim, now), now)
                await db.commit()
            except ingest.IngestError as err:
                await db.rollback()
                log.warning("simulated packet for %s refused: %s", sim.node_id, err)
                continue
            if result.duplicate or result.reading is None:
                continue
            stored += 1
            loss = (await packet_loss(db, utcnow(), [sim.node_id])).get(sim.node_id)
            hub.publish("reading", {"node": node_view(result.node, result.reading, loss),
                                    "server_received_at": iso(result.reading.server_received_at),
                                    "bridge_received_at": None})
            if result.status_changed:
                hub.publish("node_status", {"node_id": sim.node_id, "status": "online",
                                            "last_seen_at": iso(result.node.last_seen_at),
                                            "status_changed_at": iso(result.node.status_changed_at)})
            for outcome in result.outcomes:
                hub.publish("alert", {"kind": outcome.kind, "alert": alert_view(outcome.alert)})
            if result.cleared_alert_ids:
                hub.publish("alerts_cleared", {"ids": result.cleared_alert_ids})
            depth = result.reading.depth_cm or 0.0
            if depth >= 3.0:
                await _camera(db, hub, sim, depth, now)
    async with sessionmaker() as db, db.begin():
        await db.execute(delete(CameraCheck).where(CameraCheck.origin == ORIGIN,
                                                   CameraCheck.received_at < now - KEEP_CAMERA))
    return stored


async def _camera(db: AsyncSession, hub: Any, sim: SimNode, depth: float, now: datetime) -> None:
    last = await db.scalar(select(CameraCheck.received_at).where(
        CameraCheck.origin == ORIGIN, CameraCheck.hotspot_id == sim.hotspot.hotspot_id)
        .order_by(CameraCheck.received_at.desc()).limit(1))
    if last is not None and now - last < CAMERA_EVERY:
        return
    v = camera_values(sim, depth)
    row = CameraCheck(
        received_at=now, hotspot_id=sim.hotspot.hotspot_id, source="camera", captured_at=now, road_percent=60,
        model_version="simulated camera", status="ok", region="road_polygon", water_fraction=v["water_fraction"],
        image_width=1280, image_height=720, people_status="ok", people_model="simulated",
        people_count=v["people_count"], people_count_low=v["people_count"], people_count_high=v["people_count"],
        people_in_road_area=v["people_in_road_area"], created_by=None, origin=ORIGIN,
    )
    db.add(row)
    await db.commit()
    hub.publish("camera_check", {"id": row.id, "hotspot_id": row.hotspot_id})


async def scenario_rain(db: AsyncSession, now: datetime) -> dict[str, dict[str, float]]:
    """hotspot_id -> the rain the model service is given during the simulated storm. Sites with a SIM
    node get that node's storm phase (rain comes first, then the water); the others are spread out."""
    sites = {s.hotspot.hotspot_id: (s.offset_s, 1.0) for s in await plan(db)}
    others = [h for h in await _hotspots(db) if h.hotspot_id not in sites]
    for j, h in enumerate(others):
        # The storm is uneven: away from the flooded sites it is a light drizzle (up to about 0.25 mm an
        # hour), which spreads the model's ranking scores out instead of putting every site at the top.
        sites[h.hotspot_id] = (phase(j, len(others)) + CYCLE_S / 12, 0.012 * ((j * 7) % len(others)) / len(others))
    return {hid: _rain(offset, scale, now) for hid, (offset, scale) in sites.items()}


def _rain(offset: float, scale: float, now: datetime) -> dict[str, float]:
    return {
        "last_60m_mm": rain_between(offset, now - timedelta(hours=1), now, scale),
        "last_180m_mm": rain_between(offset, now - timedelta(hours=3), now, scale),
        "next_60m_mm": rain_between(offset, now, now + timedelta(hours=1), scale),
    }
