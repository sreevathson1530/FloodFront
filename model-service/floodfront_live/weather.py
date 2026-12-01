"""Fetch live rainfall sources and preserve their measurement periods."""

import json
import re
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from floodfront_risk.engine import HOUR, nonnegative

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
TELANGANA_GAUGES = "https://tgdps.telangana.gov.in/liveghmcrain.jsp"
INDIA = timezone(timedelta(hours=5, minutes=30))
# The report writes times as "08:30Hrs" or sometimes just "23Hrs" (no minutes).
REPORT_PERIOD = re.compile(
    r"(\d{2}/\d{2}/\d{4})\s+(\d{1,2}(?::\d{2})?)\s*Hrs\s+to\s+"
    r"(\d{2}/\d{2}/\d{4})\s+(\d{1,2}(?::\d{2})?)\s*Hrs", re.IGNORECASE
)


def _clock(value):
    return value if ":" in value else f"{int(value):02d}:00"
WEATHER_ERRORS = (OSError, ValueError, KeyError, TypeError)


def utc_now():
    return datetime.now(timezone.utc)


def fetch(url):
    request = Request(url, headers={"User-Agent": "FloodFront live demo"})
    with urlopen(request, timeout=8) as response:
        body = response.read(4_000_001)
        if len(body) > 4_000_000:
            raise ValueError("Weather response is too large.")
        return body.decode(response.headers.get_content_charset() or "utf-8", errors="replace")


def load_forecast(latitude, longitude):
    query = urlencode({
        "latitude": latitude, "longitude": longitude, "hourly": "precipitation",
        "past_hours": 4, "forecast_hours": 3, "timeformat": "unixtime", "timezone": "GMT",
    })
    data = json.loads(fetch(f"{OPEN_METEO}?{query}"))
    if data["hourly_units"]["precipitation"] != "mm":
        raise ValueError("Expected hourly precipitation in millimetres.")
    hours = data["hourly"]["time"]
    values = data["hourly"]["precipitation"]
    if len(hours) != len(values) or len(set(hours)) != len(hours):
        raise ValueError("Expected unique hourly precipitation values.")
    amounts = {
        datetime.fromtimestamp(end, timezone.utc): nonnegative(value, "precipitation")
        for end, value in zip(hours, values) if value is not None
    }
    return amounts, utc_now()


def hourly_window(amounts, start, end):
    seconds = 0
    total = 0
    for hour_end, amount in amounts.items():
        overlap = (min(hour_end, end) - max(hour_end - HOUR, start)).total_seconds()
        if overlap > 0:
            seconds += overlap
            total += amount * overlap / HOUR.total_seconds()
    if abs(seconds - (end - start).total_seconds()) < 0.001:
        return round(total, 3)
    return None


def rainfall_inputs(amounts, fetched_at, as_of):
    rain = {}
    forecast_end = as_of + HOUR
    next_hour = hourly_window(amounts, as_of, forecast_end)
    if next_hour is not None:
        rain["forecast"] = {
            "fetched_at": fetched_at.isoformat(), "valid_from": as_of.isoformat(),
            "valid_through": forecast_end.isoformat(), "rain_mm": next_hour,
        }
    previous_end = as_of.replace(minute=0, second=0, microsecond=0)
    previous_hour = hourly_window(amounts, previous_end - HOUR, previous_end)
    if previous_hour is not None:
        previous_three_hours = hourly_window(amounts, previous_end - 3 * HOUR, previous_end)
        rain["estimated_recent"] = {
            "fetched_at": fetched_at.isoformat(), "through": previous_end.isoformat(),
            "last_60m_mm": previous_hour, "last_180m_mm": previous_three_hours,
        }
    return rain


class GaugePage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.cells = []
        self.cell = None
        self.period = None
        self.in_station_table = False
        self.rainfall_title = False

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.cells = []
            self.cell = None
        elif tag == "td":
            self.cell = []

    def handle_data(self, data):
        if "Today's Rainfall (mm)" in data:
            self.rainfall_title = True
        if self.rainfall_title and self.period is None:
            self.period = REPORT_PERIOD.search(data)
        if self.cell is not None:
            self.cell.append(data.strip())

    def handle_endtag(self, tag):
        if tag == "td" and self.cell is not None:
            self.cells.append(" ".join(piece for piece in self.cell if piece))
            self.cell = None
        elif tag == "tr":
            if self.cells[1:5] == ["Aws Id", "District", "Mandal", "Location"]:
                self.in_station_table = True
            elif self.in_station_table and len(self.cells) == 7:
                number, station_id, district, _, location, _, amount = self.cells
                if number.isdigit() and station_id.isdigit() and location:
                    try:
                        total_mm = nonnegative(amount, "station rainfall")
                    except ValueError:
                        return
                    self.rows.append({
                        "id": station_id, "name": location, "district": district, "total_mm": total_mm,
                    })
        elif tag == "table":
            self.in_station_table = False


def parse_gauges(html):
    page = GaugePage()
    page.feed(html)
    if page.period is None or not page.rows:
        raise ValueError("The station page did not include a rainfall period and gauge readings.")
    start_date, start_time, end_date, end_time = page.period.groups()
    start = datetime.strptime(f"{start_date} {_clock(start_time)}", "%d/%m/%Y %H:%M").replace(tzinfo=INDIA)
    end = datetime.strptime(f"{end_date} {_clock(end_time)}", "%d/%m/%Y %H:%M").replace(tzinfo=INDIA)
    if end < start:
        raise ValueError("The station reporting period is reversed.")
    return start, end, {row["id"]: row for row in page.rows}


def load_gauges():
    return parse_gauges(fetch(TELANGANA_GAUGES)), utc_now()
