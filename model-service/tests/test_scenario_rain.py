"""app.py's simulated rain scenario (dashboard demo mode) replaces live rain for that site only."""

import os
from datetime import datetime, timezone

os.environ.setdefault("FLOODFRONT_API_TOKEN", "t" * 32)

import importlib.util
from pathlib import Path

import pytest

# Load model-service/app.py by path: the repo's root pytest.ini puts backend/ (also a package named
# "app") on the path.
_spec = importlib.util.spec_from_file_location("model_service_app", Path(__file__).resolve().parents[1] / "app.py")
_app = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_app)
ScenarioWeather = _app.ScenarioWeather

AS_OF = datetime(2026, 11, 30, 8, 20, tzinfo=timezone.utc)


def test_a_scenario_site_is_ranked_from_the_given_rain():
    w = ScenarioWeather(None)
    site = {"site_id": "hyd-x", "site_name": "X", "latitude": 17.4, "longitude": 78.4,
            "scenario_rain": {"last_60m_mm": 21.0, "last_180m_mm": 30.0, "next_60m_mm": 9.5}}
    record, _, _, rain = w.site_record(site, w.fetch_site(site), AS_OF, "hyd-x", "X")
    assert record["rain"]["estimated_recent"]["last_60m_mm"] == 21.0
    assert record["rain"]["forecast"]["rain_mm"] == 9.5
    assert rain["source"] == "simulated scenario"


def test_a_bad_scenario_is_refused():
    w = ScenarioWeather(None)
    site = {"site_id": "hyd-x", "latitude": 17.4, "longitude": 78.4, "scenario_rain": {"last_60m_mm": -1}}
    with pytest.raises(ValueError):
        w.site_record(site, w.fetch_site(site), AS_OF)
