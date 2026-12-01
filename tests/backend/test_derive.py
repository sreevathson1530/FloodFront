"""Unit tests for BUILD_PROMPT §6.4 derived values (app/services/derive.py)."""

from datetime import datetime, timedelta, timezone

import pytest

from app.services import derive as d

T0 = datetime(2026, 11, 29, 15, 30, tzinfo=timezone.utc)


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def prior(seconds, depth, *, distance=None, plotted=True, boot=1, tips=None, delta=None):
    return d.PriorReading(
        observed_at=at(seconds),
        boot_count=boot,
        distance_cm=distance if distance is not None else (200 - depth if depth is not None else None),
        depth_cm=depth,
        plotted=plotted,
        rain_tips_total=tips,
        rain_tips_delta=delta,
    )


# --- speed of sound and distance -------------------------------------------------------------

def test_speed_of_sound_with_temperature():
    c, corrected = d.speed_of_sound(27.6)
    assert c == pytest.approx(331.3 + 0.606 * 27.6)
    assert corrected is True


def test_speed_of_sound_without_temperature_uses_343_and_says_so():
    assert d.speed_of_sound(None) == (343.0, False)


def test_echo_to_distance_uses_round_trip_formula():
    distance, corrected = d.echo_to_distance_cm(10_612, 27.6)
    assert distance == pytest.approx((331.3 + 0.606 * 27.6) * 10_612 / 20_000)
    assert corrected


def test_missing_temperature_is_flagged_not_hidden():
    out = d.derive(d.PacketValues(boot_count=1, us_echo_us=5_000), d.NodeCalibration(mount_height_cm=200), [], T0, None)
    assert out.distance_cm == pytest.approx(343.0 * 5_000 / 20_000, abs=0.01)
    assert d.F_NO_TEMP in out.flags


# --- depth, ceiling, out of range -----------------------------------------------------------

def test_depth_is_mount_height_minus_offset_minus_distance():
    cal = d.NodeCalibration(mount_height_cm=200, sensor_offset_cm=3)
    assert d.depth_from_distance(150, cal) == (47, None, [])


def test_depth_is_clamped_at_zero():
    assert d.depth_from_distance(204, d.NodeCalibration(mount_height_cm=200)) == (0.0, None, [])


def test_depth_without_mount_height_is_null_not_calibrated():
    assert d.depth_from_distance(150, d.NodeCalibration()) == (None, d.NOT_CALIBRATED, [])


def test_sensor_ceiling_makes_depth_unknown():
    cal = d.NodeCalibration(mount_height_cm=200, min_range_cm=20)
    depth, reason, flags = d.depth_from_distance(15, cal)
    assert depth is None and reason == d.SENSOR_CEILING and flags == [d.F_CEILING]


def test_ceiling_is_checked_before_calibration():
    depth, reason, _ = d.depth_from_distance(15, d.NodeCalibration(min_range_cm=20))
    assert depth is None and reason == d.SENSOR_CEILING


def test_beyond_max_range_is_out_of_range():
    cal = d.NodeCalibration(mount_height_cm=200, max_range_cm=450)
    assert d.depth_from_distance(460, cal)[1] == d.OUT_OF_RANGE


def test_beyond_mount_height_plus_tolerance_is_out_of_range():
    cal = d.NodeCalibration(mount_height_cm=200, out_of_range_tolerance_cm=5)
    assert d.depth_from_distance(204, cal)[0] == 0.0
    assert d.depth_from_distance(206, cal) == (None, d.OUT_OF_RANGE, [d.F_OUT_OF_RANGE])


def test_out_of_range_reading_is_not_plotted():
    cal = d.NodeCalibration(mount_height_cm=200, out_of_range_tolerance_cm=5)
    out = d.derive(d.PacketValues(boot_count=1, us_distance_cm=300), cal, [], T0, None)
    assert out.depth_cm is None and out.depth_reason == d.OUT_OF_RANGE and not out.plotted


def test_ceiling_reading_sets_ceiling_and_is_not_plotted():
    cal = d.NodeCalibration(mount_height_cm=200, min_range_cm=20)
    out = d.derive(d.PacketValues(boot_count=1, us_distance_cm=10), cal, [], T0, 15)
    assert out.ceiling and out.depth_cm is None and not out.plotted
    assert out.projected_reason == d.SENSOR_CEILING


def test_no_ultrasonic_reading_is_null_no_sensor():
    out = d.derive(d.PacketValues(boot_count=1), d.NodeCalibration(mount_height_cm=200), [], T0, 15)
    assert out.depth_cm is None and out.depth_reason == d.NO_SENSOR
    assert out.rise_cm_per_min is None and out.projected_min_to_unsafe is None


# --- spike filter -----------------------------------------------------------------------------

def test_spike_needs_a_limit_and_five_prior_readings():
    assert d.is_spike(150, [100] * 5, None) is False
    assert d.is_spike(150, [100] * 4, 10) is False


def test_spike_against_median_of_last_five():
    assert d.is_spike(130, [100] * 5, 10) is True
    assert d.is_spike(108, [100] * 5, 10) is False


def test_real_step_change_is_accepted_after_three_flagged_readings():
    """[Q23] The median uses raw readings, so a sustained step stops being a 'spike'."""
    cal = d.NodeCalibration(mount_height_cm=200, spike_limit_cm=10)
    history = [prior(i * 2, 0, distance=200) for i in range(5)]
    flagged = []
    for i in range(5, 10):
        out = d.derive(d.PacketValues(boot_count=1, us_distance_cm=170), cal, history, at(i * 2), None)
        flagged.append(d.F_SPIKE in out.flags)
        history.append(prior(i * 2, out.depth_cm, distance=170, plotted=out.plotted))
    assert flagged == [True, True, True, False, False]


def test_spike_is_kept_but_not_plotted():
    cal = d.NodeCalibration(mount_height_cm=200, spike_limit_cm=10)
    history = [prior(i * 2, 0, distance=200) for i in range(5)]
    out = d.derive(d.PacketValues(boot_count=1, us_distance_cm=120), cal, history, at(12), None)
    assert out.depth_cm == 80 and d.F_SPIKE in out.flags and out.plotted is False


# --- rise rate --------------------------------------------------------------------------------

def test_rise_rate_is_least_squares_slope_in_cm_per_min():
    pts = [(at(0), 10.0), (at(60), 12.0), (at(120), 14.0)]
    assert d.rise_rate_cm_per_min(pts, at(120), 600) == pytest.approx(2.0)


def test_rise_rate_fits_noisy_points():
    pts = [(at(0), 10.0), (at(60), 13.0), (at(120), 14.0)]
    assert d.rise_rate_cm_per_min(pts, at(120), 600) == pytest.approx(2.0)


def test_rise_rate_needs_three_points():
    assert d.rise_rate_cm_per_min([(at(0), 10.0), (at(60), 12.0)], at(60), 600) is None


def test_rise_rate_ignores_points_outside_the_window():
    pts = [(at(-700), 0.0), (at(0), 10.0), (at(60), 12.0)]
    assert d.rise_rate_cm_per_min(pts, at(60), 600) is None


def test_rise_rate_uses_only_plotted_readings():
    cal = d.NodeCalibration(mount_height_cm=200)
    history = [prior(0, 10), prior(60, 99, plotted=False), prior(120, 14)]
    out = d.derive(d.PacketValues(boot_count=1, us_distance_cm=184), cal, history, at(180), None)
    assert out.rise_cm_per_min == pytest.approx(2.0)


def test_rise_rate_window_comes_from_the_node():
    cal = d.NodeCalibration(mount_height_cm=200, rise_window_s=30)
    history = [prior(0, 10), prior(60, 12), prior(120, 14)]
    out = d.derive(d.PacketValues(boot_count=1, us_distance_cm=184), cal, history, at(180), None)
    assert out.rise_cm_per_min is None and out.rise_reason == d.TOO_FEW_POINTS


# --- projected time to unsafe depth -------------------------------------------------------------

def test_projected_minutes_to_unsafe_depth():
    assert d.projected_minutes(10, None, 2.0, 15) == (2.5, None)


def test_projected_is_zero_once_at_or_above_unsafe_depth():
    assert d.projected_minutes(18, None, 2.0, 15) == (0.0, None)


def test_projected_needs_a_rising_level():
    assert d.projected_minutes(10, None, 0.0, 15) == (None, d.NOT_RISING)
    assert d.projected_minutes(10, None, -1.0, 15) == (None, d.NOT_RISING)


def test_projected_needs_an_unsafe_depth():
    assert d.projected_minutes(10, None, 2.0, None) == (None, d.THRESHOLD_NOT_SET)


def test_projected_needs_a_rise_rate():
    assert d.projected_minutes(10, None, None, 15) == (None, d.TOO_FEW_POINTS)


def test_projected_passes_on_the_depth_reason():
    assert d.projected_minutes(None, d.NOT_CALIBRATED, None, 15) == (None, d.NOT_CALIBRATED)


def test_derive_end_to_end_rising_water():
    cal = d.NodeCalibration(mount_height_cm=200)
    history = [prior(0, 4), prior(60, 6), prior(120, 8)]
    out = d.derive(d.PacketValues(boot_count=1, us_distance_cm=190), cal, history, at(180), 15)
    assert out.depth_cm == 10
    assert out.rise_cm_per_min == pytest.approx(2.0)
    assert out.projected_min_to_unsafe == pytest.approx(2.5)


# --- rain counter -------------------------------------------------------------------------------

def test_rain_delta_within_one_boot():
    assert d.rain_delta(5, 1, prior(0, 0, tips=3)) == (2, [])


def test_rain_counter_reset_on_reboot_counts_from_zero():
    assert d.rain_delta(2, 13, prior(0, 0, boot=12, tips=50)) == (2, [])


def test_rain_counter_going_down_without_reboot_is_flagged_and_unused():
    assert d.rain_delta(1, 12, prior(0, 0, boot=12, tips=50)) == (None, [d.F_RAIN_COUNTER])


def test_boot_count_going_backwards_is_flagged():
    assert d.rain_delta(1, 11, prior(0, 0, boot=12, tips=50)) == (None, [d.F_BOOT_BACKWARDS])


def test_first_rain_reading_has_no_delta():
    assert d.rain_delta(7, 1, None) == (None, [])


def test_rain_mm_over_15_and_60_minutes():
    cal = d.NodeCalibration(mount_height_cm=200, rain_mm_per_tip=0.2)
    history = [
        prior(-50 * 60, 0, tips=10, delta=None),
        prior(-40 * 60, 0, tips=20, delta=10),
        prior(-10 * 60, 0, tips=25, delta=5),
    ]
    out = d.derive(d.PacketValues(boot_count=1, rain_tips_total=27), cal, history, T0, None)
    assert out.rain_tips_delta == 2
    assert out.rain_mm_15 == pytest.approx((5 + 2) * 0.2)
    assert out.rain_mm_60 == pytest.approx((10 + 5 + 2) * 0.2)


def test_rain_without_calibration_is_null_with_reason():
    out = d.derive(d.PacketValues(boot_count=1, rain_tips_total=3), d.NodeCalibration(), [], T0, None)
    assert out.rain_mm_15 is None and out.rain_reason == d.RAIN_NOT_CALIBRATED


def test_no_rain_gauge_is_null_no_sensor():
    out = d.derive(d.PacketValues(boot_count=1), d.NodeCalibration(rain_mm_per_tip=0.2), [], T0, None)
    assert out.rain_mm_15 is None and out.rain_reason == d.NO_SENSOR


# --- cross-checks, status, time ----------------------------------------------------------------

def test_float_switch_disagreement():
    assert d.float_disagrees(True, 5, 20) is True
    assert d.float_disagrees(False, 30, 20) is True
    assert d.float_disagrees(True, 21, 20) is False
    assert d.float_disagrees(None, 30, 20) is False
    assert d.float_disagrees(True, 5, None) is False


def test_low_battery_only_when_threshold_set():
    cal_off = d.NodeCalibration(mount_height_cm=200)
    cal_on = d.NodeCalibration(mount_height_cm=200, low_battery_mv=3500)
    pkt = d.PacketValues(boot_count=1, battery_mv=3400)
    assert d.derive(pkt, cal_off, [], T0, None).low_battery is False
    assert d.derive(pkt, cal_on, [], T0, None).low_battery is True


@pytest.mark.parametrize(
    ("age_s", "expected"),
    [(None, "never_seen"), (0, "online"), (180, "online"), (181, "stale"), (600, "stale"), (601, "offline")],
)
def test_node_status_stale_after_3x_offline_after_10x(age_s, expected):
    last = None if age_s is None else T0 - timedelta(seconds=age_s)
    assert d.node_status(last, 60, T0) == expected


def test_gateway_time_used_when_close_to_server_time():
    assert d.effective_time(T0 - timedelta(minutes=4), T0) == (T0 - timedelta(minutes=4), [])


def test_gateway_time_off_by_more_than_5_min_falls_back_to_server_time():
    assert d.effective_time(T0 - timedelta(minutes=6), T0) == (T0, [d.F_CLOCK_SKEW])


def test_missing_gateway_time_uses_server_time():
    assert d.effective_time(None, T0) == (T0, [])


def test_packet_loss():
    assert d.packet_loss_pct([1]) is None
    assert d.packet_loss_pct([1, 2, 3, 4]) == 0.0
    assert d.packet_loss_pct([1, 2, 4, 5]) == 20.0
