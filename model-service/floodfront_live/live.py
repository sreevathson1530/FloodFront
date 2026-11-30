"""Combine live weather and camera evidence for the local test bench."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import logging
from math import isfinite
from threading import Lock
from time import monotonic

from floodfront_risk import build_priorities
from floodfront_risk.engine import HOUR, RAIN_MAX_AGE, fresh
from floodfront_risk.flood_model import FloodRiskModel

from .weather import WEATHER_ERRORS, load_forecast, load_gauges, rainfall_inputs, utc_now

REFRESH_SECONDS = 90
RETRY_SECONDS = 12
MAX_FORECAST_LOCATIONS = 32
LOGGER = logging.getLogger(__name__)


def refresh_due(attempt, failed, requested_at=None):
    if requested_at is not None:
        return attempt < requested_at
    return monotonic() - attempt >= (RETRY_SECONDS if failed else REFRESH_SECONDS)


class LiveWeather:
    def __init__(self, flood_model_path=None):
        self.forecasts = {}
        self.gauge_history = {}
        self.gauge_report = None
        self.forecast_lock = Lock()
        self.gauge_lock = Lock()
        self.flood_model = FloodRiskModel.load(flood_model_path) if flood_model_path else None

    def get_forecast(self, latitude, longitude, requested_at=None):
        key = (latitude, longitude)
        with self.forecast_lock:
            cached = self.forecasts.get(key)
            if cached is None or refresh_due(cached[0], cached[2] is not None, requested_at):
                try:
                    result, error = load_forecast(*key), None
                except WEATHER_ERRORS as problem:
                    result = None
                    LOGGER.warning("Open-Meteo request failed: %s", problem)
                    error = "Open-Meteo is temporarily unavailable."
                if len(self.forecasts) >= MAX_FORECAST_LOCATIONS and key not in self.forecasts:
                    self.forecasts.pop(next(iter(self.forecasts)))
                cached = self.forecasts[key] = (monotonic(), result, error)
            return cached[1], cached[2]

    def get_gauges(self, station_id, requested_at=None):
        with self.gauge_lock:
            cached = self.gauge_report
            if cached is None or refresh_due(cached[0], cached[3] is not None, requested_at):
                try:
                    report, fetched_at = load_gauges()
                    start, end, stations = report
                    if end <= fetched_at:
                        self.gauge_history[(start, end)] = stations
                        cutoff = fetched_at - timedelta(hours=6)
                        self.gauge_history = {
                            key: rows for key, rows in self.gauge_history.items() if key[1] >= cutoff
                        }
                    error = None
                except WEATHER_ERRORS as problem:
                    report = fetched_at = None
                    LOGGER.warning("Telangana rainfall request failed: %s", problem)
                    error = "Telangana's gauge feed is temporarily unavailable."
                self.gauge_report = (monotonic(), report, fetched_at, error)
            _, report, fetched_at, error = self.gauge_report
            if report is None:
                return {"status": "unavailable", "stations": [], "message": error}, None
            start, end, stations = report
            selected = stations.get(station_id)
            previous_stations = self.gauge_history.get((start, end - HOUR), {})
            if end - HOUR == start:
                previous_total = 0
            elif station_id in previous_stations:
                previous_total = previous_stations[station_id]["total_mm"]
            else:
                previous_total = None

        valid = fresh(end, fetched_at, RAIN_MAX_AGE)
        observed = None
        if valid and selected is not None and previous_total is not None:
            difference = selected["total_mm"] - previous_total
            if difference >= 0:
                observed = {
                    "through": end.isoformat(), "available_at": fetched_at.isoformat(),
                    "last_60m_mm": round(difference, 3),
                }
        ordered = sorted(stations.values(), key=lambda row: (
            row["district"] != "Hyderabad", row["name"].casefold(), row["id"]
        ))
        return {
            "status": "current" if valid else "outside_freshness_window",
            "stations": [{"id": row["id"], "name": row["name"], "district": row["district"]} for row in ordered],
            "selected": selected, "period_start": start.isoformat(), "through": end.isoformat(),
            "fetched_at": fetched_at.isoformat(),
        }, observed

    def fetch_site(self, inputs, refresh=False):
        """Fetch rain for one site description. Returns (site, gauges, forecast_error, rain)."""
        latitude, longitude = float(inputs["latitude"]), float(inputs["longitude"])
        if not (isfinite(latitude) and -90 <= latitude <= 90 and isfinite(longitude) and -180 <= longitude <= 180):
            raise ValueError("Enter latitude from -90 to 90 and longitude from -180 to 180.")
        station = inputs.get("station_id")
        if station is not None and not isinstance(station, str):
            raise ValueError("station_id must be a string or null")
        requested_at = monotonic() if refresh else None
        with ThreadPoolExecutor(max_workers=2) as feeds:
            forecast_task = feeds.submit(self.get_forecast, latitude, longitude, requested_at)
            gauges_task = feeds.submit(self.get_gauges, station, requested_at)
            forecast, forecast_error = forecast_task.result()
            gauges, observed = gauges_task.result()
        return inputs, gauges, forecast_error, (forecast, observed)

    def site_record(self, inputs, fetched, as_of, default_id="local-site", default_name="Selected location"):
        _, gauges, forecast_error, (forecast, observed) = fetched
        rain = rainfall_inputs(*forecast, as_of) if forecast is not None else {}
        if observed is not None:
            rain["observed"] = observed
        hotspot = inputs.get("known_hotspot")
        if hotspot is not None and not isinstance(hotspot, bool):
            raise ValueError("known_hotspot must be true, false, or null")
        site_id = str(inputs.get("site_id") or default_id).strip()
        site_name = str(inputs.get("site_name") or default_name).strip()
        if not site_id or not site_name:
            raise ValueError("Enter a site ID and site name")
        site = {
            "id": site_id, "name": site_name, "rain": rain, "camera": inputs.get("camera"),
            "known_hotspot": hotspot,
        }
        return site, gauges, forecast_error, rain

    def model_status(self):
        return {
            "flood_model_status": (
                "no_historical_model_configured" if self.flood_model is None
                else "loaded_weak_label_demo_model" if self.flood_model.data_kind == "weak_historical"
                else "loaded_simulated_pipeline_model" if self.flood_model.data_kind == "simulated"
                else "loaded_historical_model"
            ),
            "flood_model_provenance": self.provenance_summary(),
        }

    def provenance_summary(self):
        """Short provenance for replies: the full event-ID list stays in the model file."""
        if self.flood_model is None:
            return None
        summary = {k: v for k, v in self.flood_model.provenance.items() if k != "training_event_ids"}
        if "training_event_ids" in self.flood_model.provenance:
            summary["training_events"] = len(self.flood_model.provenance["training_event_ids"])
        return summary

    def evaluate(self, inputs):
        fetched = self.fetch_site(inputs, refresh=inputs.get("refresh") is True)
        as_of = utc_now()
        site, gauges, forecast_error, rain = self.site_record(inputs, fetched, as_of)
        snapshot = {"mode": "live", "as_of": as_of.isoformat(), "sites": [site]}
        result = build_priorities(snapshot, flood_model=self.flood_model)
        result.update({
            "gauge": gauges, "forecast_error": forecast_error, "rain_input": rain,
            **self.model_status(),
        })
        return result
