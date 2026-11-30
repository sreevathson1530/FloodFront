"""Live updates by polling (LIVE_TRANSPORT=poll, serverless hosting; ARCHITECTURE §14)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app.config import async_db_url
from conftest import TEST_DATABASE_URL, add_user, login, requires_db, run
from test_api import NODE, make_packet, post, register

# --- the database URL a host gives -------------------------------------------------------------------


@pytest.mark.parametrize("given, expected", [
    ("postgres://u:p@ep-x.aws.neon.tech/db?sslmode=require&channel_binding=require",
     "postgresql+asyncpg://u:p@ep-x.aws.neon.tech/db?ssl=require"),
    ("postgresql://u:p@h:5432/db", "postgresql+asyncpg://u:p@h:5432/db"),
    ("postgresql+asyncpg://u:p@127.0.0.1:5432/db", "postgresql+asyncpg://u:p@127.0.0.1:5432/db"),
    ("postgresql://u:p@h/db?sslmode=disable&application_name=ff", "postgresql+asyncpg://u:p@h/db?application_name=ff"),
])
def test_libpq_urls_become_asyncpg_urls(given, expected):
    assert async_db_url(given) == expected


# --- polling -------------------------------------------------------------------------------------------


@pytest.fixture
def polled(db_schema: str) -> Iterator[TestClient]:
    from app.config import Settings
    from app.main import create_app

    settings = Settings(database_url=TEST_DATABASE_URL, db_schema=db_schema, live_transport="poll",
                        db_pool="null", open_meteo_url="", poll_interval_s=4, sweep_interval_s=0)
    with TestClient(create_app(settings), base_url="http://testserver") as c:
        add_user(c, "admin", "admin")
        login(c, "admin")
        yield c


def poll(client: TestClient, after: int | None = None) -> dict:
    r = client.get("/api/v1/live/poll", params={} if after is None else {"after": after})
    assert r.status_code == 200, r.text
    return r.json()


def types(body: dict) -> list[str]:
    return [m["type"] for m in body["messages"]]


@requires_db
def test_the_mode_endpoint_tells_screens_to_poll(polled):
    mode = polled.get("/api/v1/mode").json()
    assert mode["live_transport"] == "poll" and mode["poll_interval_s"] == 4


@requires_db
def test_a_packet_reaches_the_next_poll_in_the_websocket_envelope(polled):
    first = poll(polled)
    assert first["reset"] is False and types(first) == ["heartbeat"]

    key = register(polled)
    assert post(polled, key, make_packet(1, distance=95)).status_code == 201
    body = poll(polled, first["cursor"])
    assert body["reset"] is False
    reading = next(m for m in body["messages"] if m["type"] == "reading")
    assert reading["mode"] == "live" and reading["server_now"]
    assert reading["data"]["node"]["node_id"] == NODE
    assert reading["data"]["node"]["values"]["depth"]["value"] == pytest.approx(5.0, abs=0.01)
    assert types(body)[-1] == "heartbeat"

    again = poll(polled, body["cursor"])  # nothing new: just the heartbeat
    assert types(again) == ["heartbeat"] and again["cursor"] == body["cursor"]


@requires_db
def test_a_wall_screen_gets_only_what_it_may_see(polled):
    key = register(polled, min_range_cm=25)
    add_user(polled, "wall1", "wall")
    login(polled, "wall1")
    cursor = poll(polled)["cursor"]
    # too close to the sensor: a critical alert, whose details (notes, names) a wall may not read
    assert post(polled, key, make_packet(1, distance=10)).status_code == 201
    body = poll(polled, cursor)
    assert "reading" in types(body) and "wall_changed" in types(body) and "alert" not in types(body)

    login(polled, "admin")
    assert "alert" in types(poll(polled, cursor))


@requires_db
def test_polls_run_the_node_sweep_so_a_silent_node_goes_offline(polled):
    from app.models import Node

    key = register(polled)
    assert post(polled, key, make_packet(1, distance=95)).status_code == 201
    cursor = poll(polled)["cursor"]

    async def silence(app):
        async with app.state.sessionmaker() as db:
            await db.execute(update(Node).values(last_seen_at=Node.last_seen_at - timedelta(minutes=5)))
            await db.commit()

    run(polled, silence, polled.app)
    body = poll(polled, cursor)
    statuses = [m["data"]["status"] for m in body["messages"] if m["type"] == "node_status"]
    assert statuses == ["offline"]
    assert any(m["type"] == "alert" and m["data"]["alert"]["family"] == "node_offline" for m in body["messages"])


@requires_db
def test_a_screen_that_fell_behind_is_told_to_refetch(polled):
    from app.models import LiveEvent

    key = register(polled)
    for seq in (1, 2, 3):
        assert post(polled, key, make_packet(seq, distance=95)).status_code == 201

    async def prune_all_but_newest(app):
        async with app.state.sessionmaker() as db:
            newest = await db.scalar(select(func.max(LiveEvent.id)))
            from sqlalchemy import delete

            await db.execute(delete(LiveEvent).where(LiveEvent.id != newest))
            await db.commit()
            return newest

    newest = run(polled, prune_all_but_newest, polled.app)
    assert poll(polled, 1)["reset"] is True
    assert poll(polled, newest + 1000)["reset"] is True
    assert poll(polled, newest)["reset"] is False


@requires_db
def test_poll_needs_a_session_and_the_poll_transport(polled, client):
    polled.cookies.clear()
    assert polled.get("/api/v1/live/poll").status_code == 401
    add_user(client, "admin2", "admin")
    login(client, "admin2")
    assert client.get("/api/v1/live/poll").status_code == 404  # WebSocket server
