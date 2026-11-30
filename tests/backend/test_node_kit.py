"""The node kit: pH from the PH-4502C's two-buffer calibration, and what a simulated node sends."""

from datetime import datetime, timezone
from types import SimpleNamespace

from app.services import simulation
from app.services.views import ph_value


def node(**kw):
    return SimpleNamespace(**{"ph_calibration": {"ph7_mv": 2500.0, "ph4_mv": 3030.0}, "ph_divider_ratio": 1.5, **kw})


def test_ph_follows_the_two_buffer_line():
    assert ph_value(node(), 2500.0 / 1.5) == (7.0, None)
    assert ph_value(node(), 3030.0 / 1.5) == (4.0, None)
    assert ph_value(node(), (2500.0 - 176.67) / 1.5)[0] == 8.0


def test_ph_says_why_it_is_missing():
    assert ph_value(node(), None) == (None, "NO_SENSOR")
    assert ph_value(node(ph_calibration=None), 1700.0) == (None, "NOT_CALIBRATED")
    assert ph_value(node(), 100.0) == (None, "OUT_OF_RANGE")  # far past pH 14: a wiring fault, not water


def test_a_simulated_node_sends_only_what_the_kit_measures():
    sim = simulation.SimNode("SIM-01", SimpleNamespace(name="Malakpet"), 58.0, 0)
    r = simulation.packet(sim, datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc)).readings
    assert r.us_distance_cm is not None and r.temp_c is not None
    assert r.ph_pin_mv is not None and r.turbidity_pin_mv is not None
    assert r.rain_tips_total is None and r.battery_mv is None and r.float_wet is None  # no gauge, battery or float
    assert 6.0 < ph_value(node(), r.ph_pin_mv)[0] < 8.0
