"""Build a SIMULATED training CSV so the training pipeline can be shown end to end.

READ THIS FIRST. The flood labels in this file are made up by a simple rule
written below. They are NOT observations of any real road. A model trained on
this file only learns that rule back. Never quote its accuracy as Hyderabad
flood-prediction accuracy.

What is real and what is made up:
- REAL: the hourly rainfall sequences. They are telemetry readings from
  Telangana state rain gauges, 2021-2025 (telangana-hourly-2021-25.csv, the
  India-WRIS export saved on this laptop). None of these gauges is inside
  Hyderabad. Hours with no row in the export are treated as 0 mm.
- MADE UP: 12 sites ("sim-site-01" ...), their drainage capacity, which ones
  count as hotspots, the forecast error, and every flood/clear label.

Rule used to make labels (a crude "ponding bucket" per site):
    water = 0.5 * water_previous_hour + max(0, rain_this_hour - drainage_capacity)
    the road "floods" when water first reaches 10 mm in a storm.
Hotspot sites get lower drainage capacity (12-18 mm/h) than others (20-35 mm/h).
The next-hour forecast is the true next-hour rain times random noise, so the
forecast is imperfect, as in real life.

Every row has label_quality = "simulated". The trainer then saves the model
with data_kind "simulated", and the live page says
"SIMULATED-data pipeline model".

Run:
    python -m floodfront_risk.simulated.build_simulated_dataset --gauges <telangana-hourly-2021-25.csv>
"""

import argparse
import csv
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random

from floodfront_risk.flood_training import FIELDS

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "simulated_flood_examples.csv"
IST = timezone(timedelta(hours=5, minutes=30))
HOUR = timedelta(hours=1)
SEED = 20261130
SITES = 12
HOTSPOTS = 4
MIN_STORM_DAY_MM = 25.0
MAX_STORMS = 600
FLOOD_DEPTH_MM = 10.0
FIELDS_OUT = FIELDS + ("label_quality",)


def load_gauges(path):
    """Return {station: {hour_end_utc: rain_mm}} from the India-WRIS export."""
    series = defaultdict(dict)
    with Path(path).open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            try:
                local = datetime.strptime(row["Data Acquisition Time"], "%d-%m-%Y %H:%M").replace(tzinfo=IST)
                rain = float(row["Telemetry Hourly Rainfall (mm)"])
            except (KeyError, ValueError):
                continue
            if rain < 0 or rain > 200:
                continue  # drop impossible telemetry values
            # A reading stamped hh:mm covers the hour ending at the next full hour.
            end = local.replace(minute=0, second=0, microsecond=0)
            if local.minute:
                end += HOUR
            series[row["Station"]][end.astimezone(timezone.utc)] = rain  # duplicates overwrite
    return series


def storms(series):
    """One storm = one station's local day with at least MIN_STORM_DAY_MM of rain."""
    found = []
    for station, hours in series.items():
        by_day = defaultdict(float)
        for end, rain in hours.items():
            by_day[end.astimezone(IST).date()] += rain
        for day, total in by_day.items():
            if total >= MIN_STORM_DAY_MM:
                found.append((station, day))
    return sorted(found)


def iso(moment):
    return moment.astimezone(timezone.utc).isoformat()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gauges", required=True, help="telangana-hourly-2021-25.csv")
    parser.add_argument("--out", default=str(OUTPUT))
    args = parser.parse_args()

    generator = random.Random(SEED)
    sites = []
    for index in range(SITES):
        hotspot = index < HOTSPOTS
        capacity = generator.uniform(12, 18) if hotspot else generator.uniform(20, 35)
        sites.append({"id": f"sim-site-{index + 1:02d}", "hotspot": hotspot, "capacity": round(capacity, 1)})

    series = load_gauges(args.gauges)
    chosen = storms(series)
    generator.shuffle(chosen)
    chosen = sorted(chosen[:MAX_STORMS], key=lambda item: (item[1], item[0]))

    rows = []
    for number, (station, day) in enumerate(chosen):
        site = sites[number % SITES]
        hours = series[station]
        start = datetime(day.year, day.month, day.day, tzinfo=IST).astimezone(timezone.utc)
        rain = lambda end: hours.get(end, 0.0)  # noqa: E731 (missing hour = no rain)
        water, flooded = 0.0, False
        onset = None
        # Spin the bucket up over the 3 hours before the day starts.
        for step in range(-3, 0):
            water = 0.5 * water + max(0.0, rain(start + (step + 1) * HOUR) - site["capacity"])
        for step in range(24):
            hour_end = start + (step + 1) * HOUR
            water = 0.5 * water + max(0.0, rain(hour_end) - site["capacity"])
            if not flooded and water >= FLOOD_DEPTH_MM:
                flooded = True
                onset = hour_end - HOUR + timedelta(minutes=generator.randint(5, 55))
        event_id = f"sim-{station}-{day.isoformat()}"
        for step in range(22):
            # Hours are aligned to India time (UTC+5:30), so build times from `start`,
            # not with replace(minute=0) on a UTC time.
            rain_through = start + step * HOUR
            as_of = rain_through + timedelta(minutes=20)
            if onset is not None and onset <= as_of:
                break  # only "before onset" decision times are useful for onset prediction
            last_60 = rain(rain_through)
            last_180 = sum(rain(rain_through - k * HOUR) for k in range(3))
            true_next = (40 / 60) * rain(rain_through + HOUR) + (20 / 60) * rain(rain_through + 2 * HOUR)
            forecast = round(true_next * generator.lognormvariate(0, 0.5), 2)
            flood_next_hour = onset is not None and as_of < onset <= as_of + HOUR
            rows.append({
                "event_id": event_id, "site_id": site["id"], "as_of": iso(as_of),
                "flood_started_at": iso(onset) if flood_next_hour else "",
                "clear_through": "" if flood_next_hour else iso(as_of + HOUR),
                "rain_60m_from": iso(rain_through - HOUR), "rain_180m_from": iso(rain_through - 3 * HOUR),
                "rain_through": iso(rain_through), "rain_available_at": iso(rain_through + timedelta(minutes=5)),
                "last_60m_mm": last_60, "last_180m_mm": round(last_180, 3),
                "forecast_valid_from": iso(as_of), "forecast_valid_through": iso(as_of + HOUR),
                "forecast_issued_at": iso(as_of - timedelta(minutes=50)),
                "forecast_available_at": iso(as_of - timedelta(minutes=40)),
                "forecast_next_60m_mm": forecast,
                "known_hotspot": "true" if site["hotspot"] else "false",
                "rain_source": f"REAL Telangana SW gauge {station} (India-WRIS), moved to a SIMULATED site",
                "label_source": "SIMULATED by ponding-bucket rule; not an observation",
                "label_quality": "simulated",
            })
            if flood_next_hour:
                break

    with Path(args.out).open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=FIELDS_OUT)
        writer.writeheader()
        writer.writerows(rows)
    positives = sum(1 for row in rows if row["flood_started_at"])
    print(json.dumps({
        "output": args.out, "rows": len(rows), "simulated_flood_onsets": positives,
        "simulated_clear_hours": len(rows) - positives, "storm_days": len(chosen),
        "gauge_stations_used": len({station for station, _ in chosen}), "sites": sites,
    }, indent=2))


if __name__ == "__main__":
    main()
