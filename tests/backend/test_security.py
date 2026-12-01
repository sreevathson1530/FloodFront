"""Security fixes: spreadsheet formulas in the audit CSV, sign-in lockouts, and what the live
connection sends (wall screens get no alert details; a signed-out session stops even on a busy stream)."""

from __future__ import annotations

import time

import pytest
from starlette.websockets import WebSocketDisconnect

from conftest import PASSWORD, add_user, login, requires_db, run

# --- audit CSV --------------------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["=HYPERLINK(\"http://x\",\"y\")", "+1", "-2+3", "@SUM(A1)", "\tx", "\rx"])
def test_a_note_that_starts_like_a_formula_is_exported_as_plain_text(text):
    from app.api.alerts import _csv_cell

    assert _csv_cell(text) == "'" + text


def test_ordinary_values_are_exported_unchanged():
    from app.api.alerts import _csv_cell

    for value in ("Water at the gauge", "FF-N01", "", 42, None, "2026-11-30T01:00:00Z"):
        assert _csv_cell(value) == value


# --- sign-in lockout ---------------------------------------------------------------------------------


@requires_db
def test_wrong_passwords_from_elsewhere_do_not_lock_this_person_out(client):
    from app.api import auth

    auth._failures.clear()
    add_user(client, "op1", "operator")
    now = time.monotonic()
    auth._failures["op1|192.0.2.50"].extend([now] * auth.MAX_FAILURES)  # someone else, another address
    login(client, "op1")  # still signs in from here


@requires_db
def test_five_wrong_passwords_from_one_address_lock_that_address(client):
    from app.api import auth

    auth._failures.clear()
    add_user(client, "op1", "operator")
    for _ in range(auth.MAX_FAILURES):
        r = client.post("/api/v1/auth/login", json={"username": "op1", "password": "wrong password!"})
        assert r.status_code == 401
    r = client.post("/api/v1/auth/login", json={"username": "op1", "password": PASSWORD})
    assert r.status_code == 429 and r.json()["error"] == "too_many_attempts"
    auth._failures.clear()


# --- live connection ---------------------------------------------------------------------------------


def _publish(client, type_: str, data: dict) -> None:
    async def go():
        client.app.state.hub.publish(type_, data)

    run(client, go)


@requires_db
def test_a_wall_screen_gets_readings_but_no_alert_details(client):
    add_user(client, "wall1", "wall")
    login(client, "wall1")
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "hello"
        _publish(client, "alert_event", {"note": "private note", "actor": "Approver"})
        msg = ws.receive_json()
        assert msg["type"] == "wall_changed" and msg["data"] == {}
        _publish(client, "reading", {"node": {"node_id": "FF-N01"}})
        assert ws.receive_json()["type"] == "reading"


@requires_db
def test_a_console_screen_gets_alert_details(admin):
    with admin.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "hello"
        _publish(admin, "alert_event", {"note": "a note"})
        msg = ws.receive_json()
        assert msg["type"] == "alert_event" and msg["data"]["note"] == "a note"


@requires_db
def test_signing_out_stops_the_live_stream_even_while_messages_keep_coming(admin, monkeypatch):
    from app.api import ws as ws_module

    monkeypatch.setattr(ws_module, "RECHECK_SESSION_S", 0.3)
    with admin.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "hello"
        admin.post("/api/v1/auth/logout")
        deadline = time.monotonic() + 5
        with pytest.raises(WebSocketDisconnect) as closed:
            while time.monotonic() < deadline:
                _publish(admin, "reading", {"node": {"node_id": "FF-N01"}})
                ws.receive_json()
                time.sleep(0.05)
        assert closed.value.code == 4401
