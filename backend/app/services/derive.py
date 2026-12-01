"""Derived sensor values (BUILD_PROMPT §6.4).

Pure functions: no database, no clock. Every null value comes with a reason code, and
anything doubtful is flagged rather than silently "fixed". Decisions where §6.4 is silent
are marked [Q23]/[Q24] and documented in docs/ARCHITECTURE.md §5.1.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from statistics import median

SPEED_OF_SOUND_DEFAULT_M_S = 343.0
DEFAULT_RISE_WINDOW_S = 600
MIN_RISE_POINTS = 3
SPIKE_HISTORY = 5
# Tolerance before the float switch and the ultrasonic are said to disagree.
FLOAT_MARGIN_CM = 2.0
CLOCK_SKEW_LIMIT = timedelta(minutes=5)
RAIN_WINDOWS_S = {"rain_mm_15": 15 * 60, "rain_mm_60": 60 * 60}

# Reason codes (value is null)
NO_SENSOR = "NO_SENSOR"
NOT_CALIBRATED = "NOT_CALIBRATED"
SENSOR_CEILING = "SENSOR_CEILING"
OUT_OF_RANGE = "OUT_OF_RANGE"
TOO_FEW_POINTS = "TOO_FEW_POINTS"
THRESHOLD_NOT_SET = "THRESHOLD_NOT_SET"
NOT_RISING = "NOT_RISING"
RAIN_NOT_CALIBRATED = "RAIN_NOT_CALIBRATED"

# Flags (the value may still be shown)
F_NO_TEMP = "NO_TEMP_CORRECTION"
F_CEILING = "CEILING"
F_OUT_OF_RANGE = "OUT_OF_RANGE"
F_SPIKE = "SPIKE"
F_DISAGREE = "SENSORS_DISAGREE"
F_CLOCK_SKEW = "CLOCK_SKEW"
F_RAIN_COUNTER = "RAIN_COUNTER_ERROR"
F_BOOT_BACKWARDS = "BOOT_COUNT_BACKWARDS"
F_LOW_BATTERY = "LOW_BATTERY"


@dataclass(frozen=True)
class NodeCalibration:
    mount_height_cm: float | None = None
    sensor_offset_cm: float | None = None
    min_range_cm: float | None = None
    max_range_cm: float | None = None
    out_of_range_tolerance_cm: float | None = None
    spike_limit_cm: float | None = None
    rise_window_s: int | None = None
    rain_mm_per_tip: float | None = None
    float_height_cm: float | None = None
    low_battery_mv: int | None = None


@dataclass(frozen=True)
class PacketValues:
    boot_count: int
    us_echo_us: float | None = None
    us_distance_cm: float | None = None
    temp_c: float | None = None
    rain_tips_total: int | None = None
    float_wet: bool | None = None
    battery_mv: int | None = None


@dataclass(frozen=True)
class PriorReading:
    """One earlier reading of the same node and origin, oldest first in a history list."""

    observed_at: datetime
    boot_count: int
    distance_cm: float | None
    depth_cm: float | None
    plotted: bool
    rain_tips_total: int | None
    rain_tips_delta: int | None


@dataclass
class Derived:
    distance_cm: float | None = None
    depth_cm: float | None = None
    depth_reason: str | None = None
    rise_cm_per_min: float | None = None
    rise_reason: str | None = None
    projected_min_to_unsafe: float | None = None
    projected_reason: str | None = None
    rain_tips_delta: int | None = None
    rain_mm_15: float | None = None
    rain_mm_60: float | None = None
    rain_reason: str | None = None
    flags: list[str] = field(default_factory=list)
    plotted: bool = False
    ceiling: bool = False
    sensors_disagree: bool = False
    low_battery: bool = False


def speed_of_sound(temp_c: float | None) -> tuple[float, bool]:
    """Speed of sound in air (m/s) and whether a temperature correction was applied."""
    if temp_c is None:
        return SPEED_OF_SOUND_DEFAULT_M_S, False
    return 331.3 + 0.606 * temp_c, True


def echo_to_distance_cm(echo_us: float, temp_c: float | None) -> tuple[float, bool]:
    """Round-trip echo time -> one-way distance: c * echo_us / 20 000."""
    c, corrected = speed_of_sound(temp_c)
    return c * echo_us / 20_000, corrected


def depth_from_distance(distance_cm: float, cal: NodeCalibration) -> tuple[float | None, str | None, list[str]]:
    """Depth = mount height - sensor offset - distance, clamped at 0.

    Ceiling: distance below the sensor's minimum range -> depth unknown (raises SENSOR_CEILING_REACHED).
    Out of range: beyond max range, or beyond mount height + tolerance -> invalid.
    sensor_offset_cm [Q24] = mount height - the sensor's own reading over the dry surface (null = 0).
    """
    if cal.min_range_cm is not None and distance_cm < cal.min_range_cm:
        return None, SENSOR_CEILING, [F_CEILING]
    if cal.max_range_cm is not None and distance_cm > cal.max_range_cm:
        return None, OUT_OF_RANGE, [F_OUT_OF_RANGE]
    if cal.mount_height_cm is None:
        return None, NOT_CALIBRATED, []
    if cal.out_of_range_tolerance_cm is not None and distance_cm > cal.mount_height_cm + cal.out_of_range_tolerance_cm:
        return None, OUT_OF_RANGE, [F_OUT_OF_RANGE]
    depth = cal.mount_height_cm - (cal.sensor_offset_cm or 0.0) - distance_cm
    return max(depth, 0.0), None, []


def is_spike(distance_cm: float, prior_distances: list[float], limit_cm: float | None) -> bool:
    """Differs from the median of the last 5 raw readings by more than the node's limit.

    [Q23] The median uses raw readings, flagged ones included, so a real step change is
    accepted after a few readings instead of being rejected forever.
    """
    if limit_cm is None or len(prior_distances) < SPIKE_HISTORY:
        return False
    return abs(distance_cm - median(prior_distances[-SPIKE_HISTORY:])) > limit_cm


def rise_rate_cm_per_min(points: list[tuple[datetime, float]], now: datetime, window_s: int) -> float | None:
    """Least-squares slope over the trailing window; needs >= 3 valid points."""
    start = now - timedelta(seconds=window_s)
    pts = [(t, d) for t, d in points if start <= t <= now]
    if len(pts) < MIN_RISE_POINTS:
        return None
    t0 = pts[0][0]
    xs = [(t - t0).total_seconds() / 60.0 for t, _ in pts]
    ys = [d for _, d in pts]
    n = len(xs)
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    sxx = sum((x - mean_x) ** 2 for x in xs)
    if sxx == 0:
        return None
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
    return sxy / sxx


def projected_minutes(
    depth_cm: float | None,
    depth_reason: str | None,
    rise_cm_per_min: float | None,
    unsafe_depth_cm: float | None,
) -> tuple[float | None, str | None]:
    """(unsafe depth - depth) / rise rate, only when rising and an unsafe depth is set."""
    if unsafe_depth_cm is None:
        return None, THRESHOLD_NOT_SET
    if depth_cm is None:
        return None, depth_reason or NO_SENSOR
    if rise_cm_per_min is None:
        return None, TOO_FEW_POINTS
    if rise_cm_per_min <= 0:
        return None, NOT_RISING
    return max((unsafe_depth_cm - depth_cm) / rise_cm_per_min, 0.0), None


def rain_delta(current_total: int | None, boot_count: int, prev: PriorReading | None) -> tuple[int | None, list[str]]:
    """Tips since the previous reading. The counter restarts at 0 on every boot."""
    if current_total is None or prev is None or prev.rain_tips_total is None:
        return None, []
    if boot_count > prev.boot_count:
        return current_total, []
    if boot_count < prev.boot_count:
        return None, [F_BOOT_BACKWARDS]
    if current_total < prev.rain_tips_total:
        return None, [F_RAIN_COUNTER]
    return current_total - prev.rain_tips_total, []


def rain_mm_in_window(deltas: list[tuple[datetime, int | None]], now: datetime, window_s: int, mm_per_tip: float) -> float:
    start = now - timedelta(seconds=window_s)
    tips = sum(d for t, d in deltas if d is not None and start < t <= now)
    return round(tips * mm_per_tip, 2)


def float_disagrees(float_wet: bool | None, depth_cm: float | None, float_height_cm: float | None) -> bool:
    if float_wet is None or depth_cm is None or float_height_cm is None:
        return False
    if float_wet:
        return depth_cm < float_height_cm - FLOAT_MARGIN_CM
    return depth_cm > float_height_cm + FLOAT_MARGIN_CM


def effective_time(gateway_time: datetime | None, server_time: datetime) -> tuple[datetime, list[str]]:
    """Use the gateway's time unless it is missing or more than 5 minutes off."""
    if gateway_time is None:
        return server_time, []
    if abs(gateway_time - server_time) > CLOCK_SKEW_LIMIT:
        return server_time, [F_CLOCK_SKEW]
    return gateway_time, []


def node_status(last_seen_at: datetime | None, expected_interval_s: int, now: datetime) -> str:
    """never_seen | online | stale (> 3x interval) | offline (> 10x interval)."""
    if last_seen_at is None:
        return "never_seen"
    age_s = (now - last_seen_at).total_seconds()
    if age_s > 10 * expected_interval_s:
        return "offline"
    if age_s > 3 * expected_interval_s:
        return "stale"
    return "online"


def packet_loss_pct(seqs: list[int]) -> float | None:
    """Share of missing sequence numbers within one boot; null with fewer than 2 packets."""
    unique = set(seqs)
    if len(unique) < 2:
        return None
    expected = max(unique) - min(unique) + 1
    return round(100.0 * (1 - len(unique) / expected), 1)


def derive(
    packet: PacketValues,
    cal: NodeCalibration,
    history: list[PriorReading],
    observed_at: datetime,
    unsafe_depth_cm: float | None,
) -> Derived:
    """All §6.4 values for one packet, given the node's calibration and earlier readings."""
    d = Derived()

    # Distance and depth
    distance: float | None = None
    if packet.us_echo_us is not None:
        distance, corrected = echo_to_distance_cm(packet.us_echo_us, packet.temp_c)
        if not corrected:
            d.flags.append(F_NO_TEMP)
    elif packet.us_distance_cm is not None:
        distance = packet.us_distance_cm
    if distance is None:
        d.depth_reason = NO_SENSOR
    else:
        d.distance_cm = round(distance, 2)
        depth, reason, flags = depth_from_distance(distance, cal)
        d.flags += flags
        d.ceiling = F_CEILING in flags
        d.depth_reason = reason
        d.depth_cm = round(depth, 2) if depth is not None else None

    # Spike filter: kept in raw data, flagged, not plotted
    prior_distances = [h.distance_cm for h in history if h.distance_cm is not None]
    if distance is not None and d.depth_cm is not None and is_spike(distance, prior_distances, cal.spike_limit_cm):
        d.flags.append(F_SPIKE)
    d.plotted = d.depth_cm is not None and F_SPIKE not in d.flags

    # Rise rate over valid (plotted) points
    window = cal.rise_window_s or DEFAULT_RISE_WINDOW_S
    points = [(h.observed_at, h.depth_cm) for h in history if h.plotted and h.depth_cm is not None]
    if d.plotted and d.depth_cm is not None:
        points.append((observed_at, d.depth_cm))
    rise = rise_rate_cm_per_min(points, observed_at, window)
    if rise is None:
        d.rise_reason = TOO_FEW_POINTS if d.depth_reason is None else d.depth_reason
    else:
        d.rise_cm_per_min = round(rise, 3)

    d.projected_min_to_unsafe, d.projected_reason = projected_minutes(
        d.depth_cm, d.depth_reason, d.rise_cm_per_min, unsafe_depth_cm
    )
    if d.projected_min_to_unsafe is not None:
        d.projected_min_to_unsafe = round(d.projected_min_to_unsafe, 1)

    # Rain: counter since boot -> mm in the last 15 and 60 minutes
    prev_rain = next((h for h in reversed(history) if h.rain_tips_total is not None), None)
    d.rain_tips_delta, rain_flags = rain_delta(packet.rain_tips_total, packet.boot_count, prev_rain)
    d.flags += rain_flags
    if packet.rain_tips_total is None:
        d.rain_reason = NO_SENSOR
    elif cal.rain_mm_per_tip is None:
        d.rain_reason = RAIN_NOT_CALIBRATED
    else:
        deltas = [(h.observed_at, h.rain_tips_delta) for h in history] + [(observed_at, d.rain_tips_delta)]
        d.rain_mm_15 = rain_mm_in_window(deltas, observed_at, RAIN_WINDOWS_S["rain_mm_15"], cal.rain_mm_per_tip)
        d.rain_mm_60 = rain_mm_in_window(deltas, observed_at, RAIN_WINDOWS_S["rain_mm_60"], cal.rain_mm_per_tip)

    # Cross-checks
    d.sensors_disagree = float_disagrees(packet.float_wet, d.depth_cm, cal.float_height_cm)
    if d.sensors_disagree:
        d.flags.append(F_DISAGREE)
    d.low_battery = (
        cal.low_battery_mv is not None and packet.battery_mv is not None and packet.battery_mv < cal.low_battery_mv
    )
    if d.low_battery:
        d.flags.append(F_LOW_BATTERY)
    return d
