"""Build the WEAK-LABEL Hyderabad training CSV for the hackathon demo.

What this file does, in plain words:
- Flood rows ("positives") come from 23 public, time-stamped, geolocated
  waterlogging reports for June-September 2026 collected by the Hyderabad
  Urban Observatory (mostly Traffic Police and public posts). None of them is
  marked confirmed. The report time is used as the flood time. That is an
  assumption: water may have started earlier.
- Clear rows ("negatives") are PROXY clear hours: hours at the same places
  with zero modeled rain in the previous 3 hours and the next hour, and no
  report at that place within 24 hours. Nobody watched those roads. A dry
  hour is just very unlikely to flood a road.
- Rainfall is real archived Open-Meteo model rainfall for each place
  (historical-forecast API). It is a weather-model estimate, not a gauge.
  Its forecast issue time is approximate.

Every row says this in label_quality, rain_source and label_source. The
trainer marks a model trained on this file as "weak_historical", and the live
page shows that. Do not describe it as a verified or validated flood model.

Run (needs internet the first time; the rainfall is cached afterwards):
    python -m floodfront_risk.weak_data.build_weak_dataset
"""

import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from floodfront_risk.flood_training import FIELDS
from floodfront_risk.engine import HOUR

HERE = Path(__file__).resolve().parent
REPORTS = HERE / "urban_observatory_flood_reports_2026.geojson"
RAIN_CACHE = HERE / "open_meteo_hourly_2026_cache.json"
OUTPUT = HERE / "weak_flood_examples.csv"
API = "https://historical-forecast-api.open-meteo.com/v1/forecast"
START, END = "2026-06-01", "2026-09-30"
PROXY_CLEAR_PER_SITE = 40
EVENT_GAP = timedelta(hours=12)

# Checked by hand against the text of the GHMC / Hyderabad Traffic Police list
# "Major Water Logging Places (116) in GHMC area" (ghmc_waterlogging_points_extracted.txt).
# True only when a listed waterlogging LOCATION (not an alternative route) names
# the area. That list covers Hyderabad Traffic Police limits only, so "false"
# for Cyberabad areas (Kukatpally, Serilingampally, ...) means "not on this
# list", not "known to be safe".
LISTED_ON_GHMC_116 = {"Jubilee Hills", "Ameerpet", "Shaikpet"}

FIELDS_OUT = FIELDS + ("label_quality", "report_url")


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def iso(moment):
    return moment.astimezone(timezone.utc).isoformat()


def load_reports():
    data = json.loads(REPORTS.read_text(encoding="utf-8"))
    reports = []
    for feature in data["features"]:
        props = feature["properties"]
        longitude, latitude = feature["geometry"]["coordinates"]
        observed = datetime.fromisoformat(props["observed_at"].replace("Z", "+00:00"))
        reports.append({
            "site_id": "hyd-" + slug(props["ward"]), "ward": props["ward"], "zone": props["zone"],
            "latitude": latitude, "longitude": longitude, "observed_at": observed,
            "url": props.get("note") or f"urbanobservatory.in flood report {props['id']}",
        })
    return sorted(reports, key=lambda report: report["observed_at"])


def site_table(reports):
    sites = {}
    for report in reports:
        site = sites.setdefault(report["site_id"], {"ward": report["ward"], "points": []})
        site["points"].append((report["latitude"], report["longitude"]))
    for site in sites.values():
        site["latitude"] = round(sum(p[0] for p in site["points"]) / len(site["points"]), 4)
        site["longitude"] = round(sum(p[1] for p in site["points"]) / len(site["points"]), 4)
    return sites


def fetch_rain(sites):
    if RAIN_CACHE.exists():
        cached = json.loads(RAIN_CACHE.read_text(encoding="utf-8"))
        if set(cached["sites"]) == set(sites):
            return {site: {int(k): v for k, v in hours.items()} for site, hours in cached["sites"].items()}
    names = sorted(sites)
    query = urlencode({
        "latitude": ",".join(str(sites[n]["latitude"]) for n in names),
        "longitude": ",".join(str(sites[n]["longitude"]) for n in names),
        "hourly": "precipitation", "start_date": START, "end_date": END,
        "timezone": "GMT", "timeformat": "unixtime",
    })
    request = Request(f"{API}?{query}", headers={"User-Agent": "FloodFront hackathon dataset builder"})
    with urlopen(request, timeout=60) as response:
        payload = json.loads(response.read())
    if isinstance(payload, dict):
        payload = [payload]
    result = {}
    for name, block in zip(names, payload):
        if block["hourly_units"]["precipitation"] != "mm":
            raise ValueError("Expected millimetres")
        # Open-Meteo precipitation at time T is the total for the hour ENDING at T.
        result[name] = {int(t): v for t, v in zip(block["hourly"]["time"], block["hourly"]["precipitation"]) if v is not None}
    RAIN_CACHE.write_text(json.dumps({
        "source": API, "start": START, "end": END,
        "note": "Open-Meteo historical forecast archive, hourly precipitation (mm) for the hour ending at each unix time.",
        "sites": result,
    }) + "\n", encoding="utf-8")
    return result


def window(hours, start, end):
    """Rain between start and end, weighting hour bins by overlap (same rule as the live app)."""
    total, covered = 0.0, 0.0
    t = int((start - timedelta(hours=1)).timestamp()) // 3600 * 3600
    while t <= int(end.timestamp()) + 3600:
        hour_end = datetime.fromtimestamp(t, timezone.utc)
        overlap = (min(hour_end, end) - max(hour_end - HOUR, start)).total_seconds()
        if overlap > 0:
            if t not in hours:
                return None
            total += hours[t] * overlap / 3600
            covered += overlap
        t += 3600
    return round(total, 3) if abs(covered - (end - start).total_seconds()) < 1 else None


def make_row(event_id, site_id, as_of, hours, hotspot, flood_at, label_quality, label_source, url):
    rain_through = as_of.replace(minute=0, second=0, microsecond=0)
    if as_of - rain_through < timedelta(minutes=15):
        rain_through -= HOUR  # the latest hour is not "available" yet
    last_60 = window(hours, rain_through - HOUR, rain_through)
    last_180 = window(hours, rain_through - 3 * HOUR, rain_through)
    forecast = window(hours, as_of, as_of + HOUR)
    if None in (last_60, last_180, forecast):
        return None
    return {
        "event_id": event_id, "site_id": site_id, "as_of": iso(as_of),
        "flood_started_at": iso(flood_at) if flood_at else "",
        "clear_through": "" if flood_at else iso(as_of + HOUR),
        "rain_60m_from": iso(rain_through - HOUR), "rain_180m_from": iso(rain_through - 3 * HOUR),
        "rain_through": iso(rain_through), "rain_available_at": iso(rain_through + timedelta(minutes=15)),
        "last_60m_mm": last_60, "last_180m_mm": max(last_180, last_60),
        "forecast_valid_from": iso(as_of), "forecast_valid_through": iso(as_of + HOUR),
        # The archive does not say when each value was issued; assume about an hour before.
        "forecast_issued_at": iso(as_of - HOUR), "forecast_available_at": iso(as_of - timedelta(minutes=45)),
        "forecast_next_60m_mm": forecast,
        "known_hotspot": "true" if hotspot else "false",
        "rain_source": "Open-Meteo historical-forecast archive (model estimate; forecast issue time approximate)",
        "label_source": label_source, "label_quality": label_quality, "report_url": url,
    }


def main():
    reports = load_reports()
    sites = site_table(reports)
    rain = fetch_rain(sites)

    # Group reports into rain events: a gap of more than 12 hours starts a new event.
    events, last = [], None
    for report in reports:
        if last is None or report["observed_at"] - last > EVENT_GAP:
            events.append([])
        events[-1].append(report)
        last = report["observed_at"]

    rows, positive_keys = [], set()
    for event in events:
        event_id = "storm-" + event[0]["observed_at"].astimezone(timezone(timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d")
        for report in event:
            if (event_id, report["site_id"]) in positive_keys:
                continue  # keep only the first report per place per storm (the closest thing to onset)
            positive_keys.add((event_id, report["site_id"]))
            as_of = report["observed_at"] - timedelta(minutes=30)
            row = make_row(event_id, report["site_id"], as_of, rain[report["site_id"]],
                           sites[report["site_id"]]["ward"] in LISTED_ON_GHMC_116, report["observed_at"],
                           "social_or_news_report_unconfirmed",
                           "Hyderabad Urban Observatory flood report (unconfirmed); report time used as flood time",
                           report["url"])
            if row:
                rows.append(row)

    generator = random.Random(20261129)
    report_times = {}
    for report in reports:
        report_times.setdefault(report["site_id"], []).append(report["observed_at"])
    for site_id in sorted(sites):
        hours = rain[site_id]
        candidates = []
        for t in sorted(hours):
            as_of = datetime.fromtimestamp(t, timezone.utc) + timedelta(minutes=30)
            if any(abs(as_of - seen) < timedelta(hours=24) for seen in report_times[site_id]):
                continue
            candidates.append(as_of)
        generator.shuffle(candidates)
        added = 0
        for as_of in candidates:
            row = make_row(
                "dry-" + as_of.strftime("%Y-%m-%d"), site_id, as_of, hours,
                sites[site_id]["ward"] in LISTED_ON_GHMC_116, None, "proxy_clear_dry_hour",
                "PROXY: no modeled rain for 3 h before and 1 h after; not a monitored-clear record", "",
            )
            if row and row["last_180m_mm"] == 0 and row["forecast_next_60m_mm"] == 0:
                rows.append(row)
                added += 1
            if added == PROXY_CLEAR_PER_SITE:
                break

    rows.sort(key=lambda row: (row["as_of"], row["site_id"]))
    with OUTPUT.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=FIELDS_OUT)
        writer.writeheader()
        writer.writerows(rows)
    positives = sum(1 for row in rows if row["flood_started_at"])
    print(json.dumps({
        "output": str(OUTPUT), "rows": len(rows), "flood_report_rows": positives,
        "proxy_clear_rows": len(rows) - positives, "sites": len(sites), "storm_events": len(events),
    }, indent=2))


if __name__ == "__main__":
    main()
