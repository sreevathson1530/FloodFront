"""Hotspot import (source required) and Open-Meteo rain estimates (missing is not zero)."""

from __future__ import annotations

from datetime import datetime, timedelta

import httpx
import pytest

from conftest import requires_db, run

HEADER = "id,name,type,lat,lon,police_station,zone,source\n"


def _hourly(n: int, value: float | None = 0.0) -> dict:
    return {"time": [f"2026-11-{23 + i // 24:02d}T{i % 24:02d}:00" for i in range(n)], "precipitation": [value] * n}


def _quarter(values: list[float | None]) -> dict:
    """15-minute values ending at 06:00, the quarter before "current" (06:15)."""
    end = datetime(2026, 11, 30, 6, 0)
    times = [(end - timedelta(minutes=15 * (len(values) - 1 - i))).strftime("%Y-%m-%dT%H:%M") for i in range(len(values))]
    return {"time": times, "precipitation": values}


def _location(quarter: list[float | None], current: float | None, hours: dict | None = None) -> dict:
    return {
        "latitude": 17.45, "longitude": 78.35,
        "current": {"time": "2026-11-30T06:15", "interval": 900, "precipitation": current},
        "minutely_15": _quarter(quarter),
        "hourly": hours or _hourly(168),
    }


# --- rain arithmetic --------------------------------------------------------------------------------


def test_rain_sums_the_last_hour_and_day_including_the_current_quarter():
    from app.services.rain import summarise

    out = summarise(_location([0.0] * 93 + [0.5, 1.0, 0.25], current=2.0, hours=_hourly(168, 0.1)))
    assert out["mm_15"] == 2.0
    assert out["mm_60"] == 3.75  # 0.5 + 1.0 + 0.25 + 2.0
    assert out["mm_24h"] == 3.75
    assert out["mm_7d"] == pytest.approx(16.8)
    assert len(out["series_7d"]) == 168 and out["series_7d"][0][0].endswith("Z")
    assert out["model_time"].isoformat().startswith("2026-11-30T06:15")


def test_a_missing_value_makes_the_sum_missing_not_zero():
    from app.services.rain import summarise

    out = summarise(_location([0.0] * 95 + [None], current=0.0, hours=_hourly(168, None)))
    assert out["mm_15"] == 0.0
    assert out["mm_60"] is None
    assert out["mm_24h"] is None
    assert out["mm_7d"] is None


def test_too_short_a_series_gives_no_daily_or_weekly_total():
    from app.services.rain import summarise

    out = summarise(_location([0.0] * 10, current=0.0, hours=_hourly(20)))
    assert out["mm_60"] == 0.0
    assert out["mm_24h"] is None and out["mm_7d"] is None


# --- hotspot CSV ---------------------------------------------------------------------------------------


def test_a_hotspot_without_a_source_is_refused():
    from app.services.hotspot_import import ImportProblem, parse

    with pytest.raises(ImportProblem) as err:
        parse(HEADER + "HS-1,Uppal,area,17.4,78.56,,,\n")
    assert any("source is empty" in p for p in err.value.problems)


@pytest.mark.parametrize("row, problem", [
    ("HS-1,Uppal,area,ninety,78.56,,,Somewhere\n", "lat 'ninety' is not a number"),
    ("HS-1,Uppal,area,95,78.56,,,Somewhere\n", "outside -90..90"),
    ("HS 1,Uppal,area,17.4,78.56,,,Somewhere\n", "id 'HS 1'"),
])
def test_bad_rows_are_named(row, problem):
    from app.services.hotspot_import import ImportProblem, parse

    with pytest.raises(ImportProblem) as err:
        parse(HEADER + row)
    assert any(problem in p for p in err.value.problems)


def test_unknown_columns_and_duplicate_ids_are_refused():
    from app.services.hotspot_import import ImportProblem, parse

    with pytest.raises(ImportProblem):
        parse("id,name,lat,lon,source,risk\nHS-1,A,17,78,S,9\n")
    with pytest.raises(ImportProblem) as err:
        parse(HEADER + "HS-1,A,,17,78,,,S\nHS-1,B,,17,78,,,S\n")
    assert any("appears twice" in p for p in err.value.problems)


def test_the_shipped_hotspot_file_is_valid_and_every_row_is_cited():
    from pathlib import Path

    from app.services.hotspot_import import parse

    path = Path(__file__).resolve().parents[2] / "data" / "hotspots" / "hyderabad-waterlogging-areas.csv"
    rows = parse(path.read_text(encoding="utf-8"))
    assert len(rows) >= 10
    for r in rows:
        assert "http" in r["source"] and "OpenStreetMap" in r["source"]
        assert 17.0 < r["lat"] < 17.8 and 78.0 < r["lon"] < 79.0  # Hyderabad


# --- end to end -----------------------------------------------------------------------------------------


async def _import(app, text: str):
    from app.services import hotspot_import

    async with app.state.sessionmaker() as db:
        result = await hotspot_import.apply(db, hotspot_import.parse(text), actor=None, actor_label="test",
                                            file_name="test.csv")
        await db.commit()
        return result


async def _refresh(app, handler):
    from app.services import rain

    class Hub:
        published: list = []

        def publish(self, type_, data):
            self.published.append(type_)

    hub = Hub()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        stored = await rain.refresh(app.state.sessionmaker, app.state.settings, hub, client=c)
    return stored, hub.published


CSV = HEADER + "HS-1,Uppal,area,17.4025,78.5612,,MMC,Telangana Today 2026 http://x | OSM\n" \
             + "HS-2,Abids,area,17.3894,78.4771,,,GHMC 2019 http://y | OSM\n"


@requires_db
def test_import_then_rain_shows_on_the_hotspot_list(admin):
    result = run(admin, _import, admin.app, CSV)
    assert (result.added, result.updated, result.unchanged) == (2, 0, 0)
    assert run(admin, _import, admin.app, CSV).unchanged == 2

    listed = admin.get("/api/v1/hotspots").json()
    assert [h["hotspot_id"] for h in listed["hotspots"]] == ["HS-1", "HS-2"]
    first = listed["hotspots"][0]["rain"]["mm_60"]
    assert first["value"] is None and first["reason"] == "RAIN_NOT_FETCHED_YET"

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(request.url.params)
        loc = _location([0.0] * 95 + [0.4], current=1.2, hours=_hourly(168, 0.0))
        return httpx.Response(200, json=[loc, loc])

    stored, published = run(admin, _refresh, admin.app, handler)
    assert stored == 2 and published == ["rain"]
    assert seen["latitude"] == "17.40250,17.38940" and seen["past_hours"] == "168"

    listed = admin.get("/api/v1/hotspots").json()
    rain = listed["hotspots"][0]["rain"]
    assert rain["mm_15"]["value"] == 1.2 and rain["mm_15"]["origin"] == "model:open-meteo"
    assert rain["mm_15"]["observed_at"].startswith("2026-11-30T06:15")
    assert rain["mm_60"]["value"] == 1.6
    assert listed["rain_source"]["last_fetched_at"] is not None
    assert admin.get("/api/v1/health").json()["rain"]["state"] == "connected"
    summary = admin.get("/api/v1/wall/summary").json()
    assert summary["map"] == {"reason": None, "hotspots": 2}


@requires_db
def test_a_failed_fetch_keeps_the_last_values_and_is_reported(admin):
    run(admin, _import, admin.app, CSV)

    def down(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": True, "reason": "busy"})

    stored, published = run(admin, _refresh, admin.app, down)
    assert stored == 0 and published == []
    listed = admin.get("/api/v1/hotspots").json()
    assert listed["hotspots"][0]["rain"]["mm_60"]["reason"] == "RAIN_SOURCE_ERROR"
    assert "HTTP 503" in listed["rain_source"]["last_error"]["message"]


@requires_db
def test_a_wall_screen_can_read_the_hotspot_map(client):
    from conftest import add_user, login

    add_user(client, "wall1", "wall")
    login(client, "wall1")
    assert client.get("/api/v1/hotspots").status_code == 200


# --- basemap host in the security policy ------------------------------------------------------------


def test_the_security_policy_allows_only_the_configured_map_host():
    from app.config import Settings
    from app.main import SECURITY_HEADERS, security_headers

    plain = Settings(database_url="postgresql+asyncpg://x/y", map_style_url=None, map_style_url_dark=None)
    assert security_headers(plain) == SECURITY_HEADERS
    with_map = Settings(database_url="postgresql+asyncpg://x/y",
                        map_style_url="https://tiles.example.org/styles/light",
                        map_style_url_dark="http://insecure.example.org/dark")
    csp = security_headers(with_map)["Content-Security-Policy"]
    assert "connect-src 'self' https://tiles.example.org;" in csp
    assert "img-src 'self' data: blob: https://tiles.example.org;" in csp
    assert "insecure.example.org" not in csp  # plain http is never allowed
