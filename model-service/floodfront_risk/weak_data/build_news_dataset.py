"""Build the combined WEAK-LABEL dataset: 2020-2025 news reports + 2026 Urban Observatory reports.

Plain words:
- Flood rows come from two weak sources, both unverified:
  1. news_events_2020_2026.json: waterlogging reported in news articles. The
     time is APPROXIMATE (usually only "evening" or "early morning").
  2. The 2026 Hyderabad Urban Observatory reports (see build_weak_dataset.py).
- Clear rows are PROXY dry hours at the same places in the same years (no
  modeled rain for 3 h before and 1 h after, no report within 24 h).
- Place names are turned into coordinates with OpenStreetMap Nominatim
  (cached in news_places_geocoded.json). These are locality centres, not exact spots.
- Rain is archived Open-Meteo model rainfall (historical-forecast API), cached.

Run:
    python -m floodfront_risk.weak_data.build_news_dataset
"""

import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from floodfront_risk.engine import HOUR
from floodfront_risk.weak_data.build_weak_dataset import (
    API, FIELDS_OUT as UO_FIELDS, LISTED_ON_GHMC_116, PROXY_CLEAR_PER_SITE, EVENT_GAP,
    load_reports, make_row, site_table, slug, window,
)

HERE = Path(__file__).resolve().parent
EVENTS = HERE / "news_events_2020_2026.json"
GEOCODE_CACHE = HERE / "news_places_geocoded.json"
RAIN_CACHE = HERE / "open_meteo_news_cache.json"
OUTPUT = HERE / "news_weak_flood_examples.csv"
DIAGNOSTIC = HERE / "news_rain_check.json"
IST = timezone(timedelta(hours=5, minutes=30))
HMDA_BOX = (78.00, 16.96, 79.05, 17.90)  # lon_min, lat_min, lon_max, lat_max
FIELDS_OUT = UO_FIELDS + ("time_precision",)
USER_AGENT = "FloodFront hackathon dataset builder (student project)"


def geocode(places):
    cache = json.loads(GEOCODE_CACHE.read_text(encoding="utf-8")) if GEOCODE_CACHE.exists() else {}
    for place in sorted(places):
        if place in cache:
            continue
        query = urlencode({"q": f"{place}, Hyderabad, Telangana, India", "format": "json", "limit": 1})
        with urlopen(Request(f"https://nominatim.openstreetmap.org/search?{query}",
                             headers={"User-Agent": USER_AGENT}), timeout=30) as response:
            found = json.loads(response.read())
        time.sleep(1.1)  # Nominatim asks for at most one request per second
        if found:
            lat, lon = float(found[0]["lat"]), float(found[0]["lon"])
            inside = HMDA_BOX[0] <= lon <= HMDA_BOX[2] and HMDA_BOX[1] <= lat <= HMDA_BOX[3]
            cache[place] = {"latitude": round(lat, 4), "longitude": round(lon, 4),
                            "display_name": found[0].get("display_name"), "inside_hyderabad_box": inside}
        else:
            cache[place] = None
        GEOCODE_CACHE.write_text(json.dumps(cache, indent=2) + "\n", encoding="utf-8")
    return cache


def fetch_rain(sites_by_year):
    """sites_by_year: {year: {site_id: (lat, lon)}} -> {site_id: {year: {unix_hour_end: mm}}}."""
    cache = json.loads(RAIN_CACHE.read_text(encoding="utf-8")) if RAIN_CACHE.exists() else {}
    for year, sites in sorted(sites_by_year.items()):
        missing = sorted(s for s in sites if f"{s}|{year}" not in cache)
        for start in range(0, len(missing), 20):
            names = missing[start:start + 20]
            query = urlencode({
                "latitude": ",".join(str(sites[n][0]) for n in names),
                "longitude": ",".join(str(sites[n][1]) for n in names),
                # April-November covers pre-monsoon storms (e.g. 4 May 2022) and the monsoon.
                "hourly": "precipitation", "start_date": f"{year}-04-01", "end_date": f"{year}-11-30",
                "timezone": "GMT", "timeformat": "unixtime",
            })
            with urlopen(Request(f"{API}?{query}", headers={"User-Agent": USER_AGENT}), timeout=120) as response:
                payload = json.loads(response.read())
            if isinstance(payload, dict):
                payload = [payload]
            for name, block in zip(names, payload):
                cache[f"{name}|{year}"] = {
                    str(t): v for t, v in zip(block["hourly"]["time"], block["hourly"]["precipitation"]) if v is not None
                }
            RAIN_CACHE.write_text(json.dumps(cache) + "\n", encoding="utf-8")
    rain = {}
    for key, hours in cache.items():
        site, year = key.split("|")
        rain.setdefault(site, {}).update({int(t): v for t, v in hours.items()})
    return rain


def main():
    data = json.loads(EVENTS.read_text(encoding="utf-8"))
    listed = set(data["listed_on_ghmc_116"]) | LISTED_ON_GHMC_116
    reports = load_reports()
    uo_sites = site_table(reports)

    # Sites: reuse Urban Observatory sites with the same name, else geocode the news place.
    places = {place for event in data["events"] for place in event["places"]}
    geo = geocode(places)
    sites, skipped_places = {}, []
    for site_id, info in uo_sites.items():
        sites[site_id] = {"name": info["ward"], "lat": info["latitude"], "lon": info["longitude"],
                          "listed": info["ward"] in listed}
    for place in sorted(places):
        site_id = "hyd-" + slug(place)
        if site_id in sites:
            continue
        found = geo.get(place)
        if not found or not found["inside_hyderabad_box"]:
            skipped_places.append(place)
            continue
        sites[site_id] = {"name": place, "lat": found["latitude"], "lon": found["longitude"], "listed": place in listed}

    # Positives: (site_id, flood time, event_id, label_quality, precision, url)
    positives = []
    uo_storm_dates = {}
    last = None
    for report in reports:
        if last is None or report["observed_at"] - last > EVENT_GAP:
            current = "storm-" + report["observed_at"].astimezone(IST).strftime("%Y-%m-%d")
        last = report["observed_at"]
        uo_storm_dates.setdefault(report["observed_at"].astimezone(IST).strftime("%Y-%m-%d"), current)
        positives.append((report["site_id"], report["observed_at"], current,
                          "social_or_news_report_unconfirmed", "report_timestamp", report["url"]))
    for event in data["events"]:
        when = datetime.fromisoformat(f"{event['date']}T{event['local_time']}:00").replace(tzinfo=IST)
        event_id = uo_storm_dates.get(event["date"], "news-" + event["date"])
        for place in event["places"]:
            site_id = "hyd-" + slug(place)
            if site_id in sites:
                positives.append((site_id, when.astimezone(timezone.utc), event_id,
                                  "news_report_approximate_time", event["time_precision"], event["source"]))

    years_needed = {}
    for site_id, when, *_ in positives:
        years_needed.setdefault(when.year, {})[site_id] = (sites[site_id]["lat"], sites[site_id]["lon"])
    rain = fetch_rain(years_needed)

    rows, seen, diagnostics = [], set(), []
    first_per_event_site = set()
    for site_id, when, event_id, quality, precision, url in sorted(positives, key=lambda p: p[1]):
        if (event_id, site_id) in first_per_event_site:
            continue
        first_per_event_site.add((event_id, site_id))
        as_of = when - timedelta(minutes=30)
        label_source = ("Hyderabad Urban Observatory flood report (unconfirmed); report time used as flood time"
                        if quality == "social_or_news_report_unconfirmed"
                        else "News report of waterlogging (unverified); APPROXIMATE time from the article")
        row = make_row(event_id, site_id, as_of, rain[site_id], sites[site_id]["listed"], when, quality, label_source, url)
        if row is None or (site_id, row["as_of"]) in seen:
            continue
        row["time_precision"] = precision
        seen.add((site_id, row["as_of"]))
        rows.append(row)
        window_rain = [rain[site_id].get(int((when + timedelta(hours=k)).timestamp()) // 3600 * 3600, 0.0)
                       for k in range(-3, 4)]
        diagnostics.append({
            "site_id": site_id, "flood_time_utc": when.isoformat(), "label_quality": quality,
            "max_modeled_hourly_rain_mm_within_3h": max(window_rain),
            "modeled_rain_mm_6h_around": round(sum(window_rain), 1),
            "rule_20mm_would_fire": max(float(row["last_60m_mm"]), float(row["forecast_next_60m_mm"])) > 20,
        })

    generator = random.Random(20261129)
    flood_times = {}
    for site_id, when, *_ in positives:
        flood_times.setdefault(site_id, []).append(when)
    for year, year_sites in sorted(years_needed.items()):
        for site_id in sorted(year_sites):
            hours = rain[site_id]
            candidates = [
                datetime.fromtimestamp(t, timezone.utc) + timedelta(minutes=30)
                for t in sorted(hours) if datetime.fromtimestamp(t, timezone.utc).year == year
            ]
            candidates = [c for c in candidates if all(abs(c - f) >= timedelta(hours=24) for f in flood_times[site_id])]
            generator.shuffle(candidates)
            added = 0
            for as_of in candidates:
                row = make_row("dry-" + as_of.strftime("%Y-%m-%d"), site_id, as_of, hours, sites[site_id]["listed"],
                               None, "proxy_clear_dry_hour",
                               "PROXY: no modeled rain for 3 h before and 1 h after; not a monitored-clear record", "")
                if row and row["last_180m_mm"] == 0 and row["forecast_next_60m_mm"] == 0 and (site_id, row["as_of"]) not in seen:
                    row["time_precision"] = "not_applicable"
                    seen.add((site_id, row["as_of"]))
                    rows.append(row)
                    added += 1
                if added == PROXY_CLEAR_PER_SITE:
                    break

    rows.sort(key=lambda row: (row["as_of"], row["site_id"]))
    with OUTPUT.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=FIELDS_OUT)
        writer.writeheader()
        writer.writerows(rows)
    flood_rows = [d for d in diagnostics]
    summary = {
        "output": str(OUTPUT), "rows": len(rows),
        "flood_rows": len(flood_rows),
        "flood_rows_news_2020_2026": sum(d["label_quality"] == "news_report_approximate_time" for d in flood_rows),
        "flood_rows_urban_observatory_2026": sum(d["label_quality"] == "social_or_news_report_unconfirmed" for d in flood_rows),
        "proxy_clear_rows": len(rows) - len(flood_rows), "sites": len({r["site_id"] for r in rows}),
        "places_not_geocoded_inside_hyderabad": skipped_places,
        "flood_rows_where_20mm_rule_fires": sum(d["rule_20mm_would_fire"] for d in flood_rows),
        "flood_rows_with_5mm_or_more_modeled_in_any_hour_within_3h": sum(
            d["max_modeled_hourly_rain_mm_within_3h"] >= 5 for d in flood_rows),
    }
    DIAGNOSTIC.write_text(json.dumps({"summary": summary, "flood_rows": diagnostics}, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
