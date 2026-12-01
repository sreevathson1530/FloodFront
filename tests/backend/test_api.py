"""Phase 1 acceptance (BUILD_PROMPT §15) against a real PostgreSQL schema.

- a fresh install shows only empty states
- a posted packet makes the node live in <= 2 s (measured on the WebSocket)
- invalid packets get readable errors
- duplicates are dropped and counted; alerts follow the lifecycle and every step is audited
"""

from __future__ import annotations

import json
import time
from datetime import timedelta

import pytest
from sqlalchemy import text

from app.services import health, node_status
from app.timeutil import iso, utcnow
from conftest import add_user, login, requires_db, run

pytestmark = requires_db

GW = "FF-GW01"
NODE = "FF-N01"


def make_packet(seq: int, *, distance=None, echo_us=None, temp=27.6, boot=1, at=None, node=NODE, **readings):
    return {
        "schema": "floodfront.sensor.v1", "node_id": node, "boot_count": boot, "seq": seq, "fw": "0.1.0",
        "readings": {"us_echo_us": echo_us, "us_distance_cm": distance, "temp_c": temp, **readings},
        "link": {"rssi_dbm": -97, "snr_db": 7.5, "gateway_id": GW},
        "gateway_received_at": iso(at) if at else None,
    }


def post(client, key, payload, raw: bytes | None = None):
    headers = {"Content-Type": "application/json"}
    if key is not None:
        headers["X-Gateway-Key"] = key
    return client.post("/api/v1/ingest/sensor", content=raw if raw is not None else json.dumps(payload), headers=headers)


def register(admin, **node_fields) -> str:
    r = admin.post("/api/v1/gateways", json={"gateway_id": GW, "name": "Stage gateway"})
    assert r.status_code == 201, r.text
    key = r.json()["key"]
    body = {"node_id": NODE, "name": "Bench node", "expected_interval_s": 2, "mount_height_cm": 100, **node_fields}
    r = admin.post("/api/v1/nodes", json=body)
    assert r.status_code == 201, r.text
    return key


def rules_by_key(client):
    return {(r["rule_type"], r["rule_key"]): r for r in client.get("/api/v1/rules").json()["rules"]}


def active_alerts(client):
    return client.get("/api/v1/alerts", params={"scope": "active"}).json()["alerts"]


# --- fresh install ----------------------------------------------------------------------------

def test_fresh_install_shows_only_empty_states(admin):
    assert admin.get("/api/v1/nodes").json()["nodes"] == []
    assert admin.get("/api/v1/alerts").json()["alerts"] == []
    assert admin.get("/api/v1/gateways").json()["gateways"] == []
    assert admin.get("/api/v1/audit", params={"entity_type": "alert"}).json()["events"] == []

    wall = admin.get("/api/v1/wall/summary").json()
    for key in ("max_depth_now", "critical_alerts", "nodes_online"):
        assert wall[key]["value"] is None and wall[key]["reason"], key
    assert wall["people_in_water"]["confirmed"]["value"] is None
    assert wall["people_in_water"]["confirmed"]["reason"] == "NO_CAMERAS"
    assert wall["priority_hotspots"] == {"items": [], "reason": "NO_HOTSPOTS"}
    assert wall["nodes"] == [] and wall["thresholds"] == []

    h = admin.get("/api/v1/health").json()
    assert h["db"]["state"] == "connected"
    assert h["sensors"]["state"] == "never_connected"
    assert h["gateways"] == []
    assert h["model"]["state"] == "never_connected"
    assert h["sensor_ingest"]["messages"] == 0 and h["sensor_ingest"]["unknown_node_ids"] == []

    rules = rules_by_key(admin)
    for key in ("people_unsafe", "small_car_unsafe", "large_vehicle_unsafe"):
        rule = rules[("depth_above_cm", key)]
        assert rule["threshold"] is None and rule["enabled"] is False and rule["state"] == "THRESHOLD_NOT_SET"
    assert rules[("projected_time_to_unsafe_below_min", "")]["enabled"] is False
    assert rules[("sensor_ceiling_reached", "")]["enabled"] is True
    assert rules[("sensor_ceiling_reached", "")]["severity"] == "critical"
    assert rules[("node_offline", "")]["enabled"] is True
    assert rules[("node_offline", "")]["severity"] is None

    users = admin.get("/api/v1/users").json()["users"]
    assert [u["username"] for u in users] == ["admin"]
    assert admin.get("/api/v1/mode").json()["mode"] == "live"


# --- ingest: live in <= 2 s, readable errors, duplicates -----------------------------------------

def test_posted_packet_reaches_the_websocket_within_2_s(admin):
    key = register(admin)
    with admin.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "hello"
        started = time.perf_counter()
        r = post(admin, key, make_packet(1, echo_us=5000, temp=25.0))
        assert r.status_code == 201, r.text
        while True:
            msg = ws.receive_json()
            if msg["type"] == "reading":
                break
        elapsed = time.perf_counter() - started
    assert elapsed < 2.0
    node = msg["data"]["node"]
    assert msg["mode"] == "live" and msg["server_now"]
    assert node["status"] == "online"
    expected_distance = (331.3 + 0.606 * 25.0) * 5000 / 20_000
    assert node["values"]["depth"]["value"] == pytest.approx(100 - expected_distance, abs=0.01)
    assert node["values"]["depth"]["origin"] == "live"
    assert node["values"]["rise"]["value"] is None and node["values"]["rise"]["reason"] == "TOO_FEW_POINTS"
    assert node["values"]["projected"]["reason"] == "THRESHOLD_NOT_SET"
    listed = admin.get("/api/v1/nodes").json()["nodes"]
    assert listed[0]["status"] == "online" and listed[0]["last_seen_at"]


def test_invalid_packets_get_readable_errors(admin):
    key = register(admin)

    r = post(admin, None, make_packet(1, distance=50))
    assert r.status_code == 401 and r.json()["error"] == "missing_gateway_key"
    assert "X-Gateway-Key" in r.json()["message"]

    r = post(admin, "ffgw_not-a-real-key", make_packet(1, distance=50))
    assert r.status_code == 401 and r.json()["error"] == "unknown_gateway_key"

    r = post(admin, key, None, raw=b"v1,FF-N01,12,1042,10612,27.6,3,0,3920,,")
    assert r.status_code == 400 and r.json()["error"] == "invalid_json"

    bad = make_packet(1, distance=50)
    bad["foo"] = 1
    bad["readings"]["temp_c"] = 85.0
    del bad["seq"]
    r = post(admin, key, bad)
    assert r.status_code == 422
    body = r.json()
    assert body["error"] == "invalid_packet"
    problems = {p["field"]: p for p in body["problems"]}
    assert problems["foo"]["problem"].startswith("unknown field")
    assert "readings.temp_c" in problems and problems["readings.temp_c"]["got"] == 85.0
    assert problems["seq"]["problem"] == "required field is missing"

    r = post(admin, key, make_packet(1, distance=50, node="FF-N99"))
    assert r.status_code == 422 and r.json()["error"] == "unknown_node"
    assert "FF-N99" in r.json()["message"]

    ingest = admin.get("/api/v1/health").json()["sensor_ingest"]
    assert ingest["rejected"] == 5 and ingest["messages"] == 0
    assert [u["node_id"] for u in ingest["unknown_node_ids"]] == ["FF-N99"]
    assert ingest["last_errors"][0]["code"] == "unknown_node"


def test_duplicates_are_dropped_and_counted(admin):
    key = register(admin)
    first = post(admin, key, make_packet(7, distance=90))
    assert first.status_code == 201
    again = post(admin, key, make_packet(7, distance=90))
    assert again.status_code == 200 and again.json() == {"stored": False, "duplicate": True, "node_id": NODE}
    after_reboot = post(admin, key, make_packet(7, distance=90, boot=2))
    assert after_reboot.status_code == 201

    points = admin.get(f"/api/v1/nodes/{NODE}/readings").json()["points"]
    assert len(points) == 2
    ingest = admin.get("/api/v1/health").json()["sensor_ingest"]
    assert ingest["messages"] == 2 and ingest["duplicates"] == 1
    assert len(admin.get(f"/api/v1/nodes/{NODE}/packets").json()["packets"]) == 2


def test_turbidity_is_kept_and_the_divider_ratio_applied_when_read(admin):
    key = register(admin)  # no divider ratio yet
    assert post(admin, key, make_packet(1, distance=90, turbidity_pin_mv=1500)).status_code == 201
    assert post(admin, key, make_packet(2, distance=89)).status_code == 201  # this packet has no turbidity

    data = admin.get(f"/api/v1/nodes/{NODE}/readings").json()
    assert data["turbidity"] == {"basis": "pin", "divider_ratio": None}
    assert [p["turbidity_mv"] for p in data["points"]] == [1500, None]  # missing stays missing, never 0
    node = admin.get(f"/api/v1/nodes/{NODE}").json()["node"]
    assert node["values"]["turbidity"]["value"] is None and node["values"]["turbidity"]["reason"] == "NO_SENSOR"
    assert node["latest_reading"]["turbidity_pin_mv"] is None

    assert admin.patch(f"/api/v1/nodes/{NODE}", json={"turbidity_divider_ratio": 1.5}).status_code == 200
    with admin.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "hello"
        assert post(admin, key, make_packet(3, distance=88, turbidity_pin_mv=1000)).status_code == 201
        while (msg := ws.receive_json())["type"] != "reading":
            pass
    pushed = msg["data"]["node"]
    assert pushed["latest_reading"]["turbidity_pin_mv"] == 1000 and pushed["latest_reading"]["turbidity_mv"] == 1500
    assert pushed["values"]["turbidity"]["value"] == 1500 and pushed["values"]["turbidity"]["basis"] == "sensor"

    data = admin.get(f"/api/v1/nodes/{NODE}/readings").json()
    assert data["turbidity"] == {"basis": "sensor", "divider_ratio": 1.5}
    assert [p["turbidity_mv"] for p in data["points"]] == [2250, None, 1500]  # one ratio for the whole history


def test_long_ranges_average_temperature_and_turbidity(admin):
    key = register(admin)
    assert post(admin, key, make_packet(1, distance=90, temp=25.0, turbidity_pin_mv=1000)).status_code == 201
    assert post(admin, key, make_packet(2, distance=90, temp=27.0, turbidity_pin_mv=2000)).status_code == 201
    data = admin.get(f"/api/v1/nodes/{NODE}/readings", params={"from": iso(utcnow() - timedelta(hours=7))}).json()
    assert data["mode"] == "buckets"
    assert sum(p["n"] for p in data["points"]) == 2
    # both packets usually share one bucket; if they straddle a bucket edge each bucket holds one
    assert sorted(p["temp_mean"] for p in data["points"]) in ([26.0], [25.0, 27.0])
    assert sorted(p["turbidity_mean"] for p in data["points"]) in ([1500], [1000, 2000])


def test_gateway_key_must_match_link_gateway(admin):
    key = register(admin)
    pkt = make_packet(1, distance=50)
    pkt["link"]["gateway_id"] = "FF-GW02"
    r = post(admin, key, pkt)
    assert r.status_code == 422 and r.json()["error"] == "gateway_mismatch"


def test_heartbeat_marks_the_bridge_connected_then_stale(admin):
    key = register(admin)
    hb = {"schema": "floodfront.heartbeat.v1", "gateway_id": GW, "sender": "bridge", "serial_state": "open"}
    r = admin.post("/api/v1/ingest/heartbeat", json=hb, headers={"X-Gateway-Key": key})
    assert r.status_code == 200, r.text
    gw = admin.get("/api/v1/health").json()["gateways"][0]
    assert gw["state"] == "connected" and gw["serial_state"] == "open"

    async def later_state(app):
        async with app.state.sessionmaker() as db:
            from sqlalchemy import select

            from app.models import Gateway
            g = await db.scalar(select(Gateway))
            return health.gateway_state(g, utcnow() + timedelta(seconds=8), 2)

    assert run(admin, later_state, admin.app) == "stale"  # shows "disconnected" within 10 s (N1)


# --- alerts ---------------------------------------------------------------------------------------

def rising(admin, key, depths, start_seq=1, spacing_s=2):
    """Post packets whose gateway timestamps are spaced like a real 2 s stage interval."""
    t0 = utcnow() - timedelta(seconds=spacing_s * len(depths) + 5)
    results = []
    for i, depth in enumerate(depths):
        r = post(admin, key, make_packet(start_seq + i, distance=100 - depth, at=t0 + timedelta(seconds=spacing_s * i)))
        assert r.status_code == 201, r.text
        results.append(r.json())
    return results


def test_rising_water_alert_lifecycle_and_audit(admin):
    key = register(admin)
    assert admin.post("/api/v1/rules/interim-preset").status_code == 200
    rules = rules_by_key(admin)
    assert rules[("depth_above_cm", "people_unsafe")]["threshold"] == 15
    assert rules[("depth_above_cm", "people_unsafe")]["preset_source"].startswith("Interim: US NWS")

    results = rising(admin, key, [2, 4, 6, 8, 10, 12, 14, 16])
    opened = [r["alerts_opened"] for r in results]
    assert opened[0] == [] and opened[1] == []          # rise rate needs 3 readings
    assert len(opened[2]) == 1                          # projected time < 15 min at the 3rd reading
    assert all(o == [] for o in opened[3:7])            # updated, not repeated (N4)
    assert len(opened[7]) == 1                          # depth 16 >= 15 cm opens the depth alert

    alerts = {a["family"]: a for a in active_alerts(admin)}
    projected, depth = alerts["projected_time"], alerts["depth"]
    assert projected["severity"] == "moderate" and "unsafe depth" in projected["title"]
    assert projected["preset_source"].startswith("Interim: US NWS")
    assert depth["severity"] == "moderate" and depth["evidence"]["depth_cm"] == 16
    assert depth["crossed_at"]  # start of the "threshold -> alert" timer

    # A deeper class is a severity rise: a new alert, at once, superseding the active one.
    deeper = rising(admin, key, [31], start_seq=20)
    assert len(deeper[0]["alerts_opened"]) == 1
    high = next(a for a in active_alerts(admin) if a["severity"] == "high")
    assert high["supersedes_id"] == depth["id"]

    add_user(admin, "oper", "operator")
    add_user(admin, "boss", "approver")
    login(admin, "oper")
    r = admin.post(f"/api/v1/alerts/{high['id']}/approve")
    assert r.status_code == 403 and r.json()["error"] == "forbidden"  # operators can't approve
    assert admin.post(f"/api/v1/alerts/{high['id']}/acknowledge").json()["alert"]["status"] == "acknowledged"
    login(admin, "boss")
    r = admin.post(f"/api/v1/alerts/{projected['id']}/approve")
    assert r.status_code == 409 and r.json()["error"] == "invalid_transition"  # must be acknowledged first
    for action, status in (("approve", "approved"), ("issue", "issued"), ("resolve", "resolved")):
        r = admin.post(f"/api/v1/alerts/{high['id']}/{action}")
        assert r.status_code == 200 and r.json()["alert"]["status"] == status
    assert admin.post(f"/api/v1/alerts/{projected['id']}/dismiss", json={}).status_code == 422  # reason required
    assert admin.post(f"/api/v1/alerts/{projected['id']}/dismiss", json={"reason": "bench test"}).status_code == 200

    detail = admin.get(f"/api/v1/alerts/{high['id']}").json()
    assert [e["action"] for e in detail["events"]] == ["opened", "acknowledge", "approve", "issue", "resolve"]
    assert [e["actor"] for e in detail["events"]] == ["system", "oper", "boss", "boss", "boss"]
    assert detail["events"][1]["before"] == {"status": "open"} and detail["events"][1]["after"] == {"status": "acknowledged"}
    assert detail["alert"]["acknowledged_by"].endswith("(oper)") and detail["alert"]["approved_by"].endswith("(boss)")
    csv_text = admin.get("/api/v1/audit", params={"format": "csv"}).text
    assert csv_text.splitlines()[0].startswith("id,at_utc,actor")
    assert "interim_preset_applied" in csv_text

    async def try_to_rewrite_history(app):
        outcomes = []
        for sql in ("UPDATE alert_events SET note = 'edited'", "DELETE FROM alert_events", "TRUNCATE alert_events"):
            async with app.state.sessionmaker() as db:
                try:
                    await db.execute(text(sql))
                    await db.commit()
                    outcomes.append("allowed")
                except Exception as exc:  # noqa: BLE001
                    outcomes.append("append-only" if "append-only" in str(exc) else repr(exc))
        return outcomes

    assert run(admin, try_to_rewrite_history, admin.app) == ["append-only"] * 3


def test_suppression_window_and_severity_rise(admin):
    key = register(admin)
    admin.post("/api/v1/rules/interim-preset")
    first = rising(admin, key, [20, 20, 20])
    assert len(first[0]["alerts_opened"]) == 1 and first[1]["alerts_opened"] == [] and first[2]["alerts_opened"] == []
    alert = active_alerts(admin)[0]
    assert alert["family"] == "depth" and alert["trigger_count"] == 3

    add_user(admin, "boss", "approver")
    login(admin, "boss")
    assert admin.post(f"/api/v1/alerts/{alert['id']}/dismiss", json={"reason": "bench test"}).status_code == 200

    again = rising(admin, key, [20], start_seq=10)
    assert again[0]["alerts_opened"] == []          # same severity inside 15 min: suppressed (N4)
    assert active_alerts(admin) == []
    worse = rising(admin, key, [35], start_seq=11)
    assert len(worse[0]["alerts_opened"]) == 1      # severity rose: alert at once


def test_sensor_ceiling_is_critical_and_on_by_default(admin):
    key = register(admin, min_range_cm=25)
    r = post(admin, key, make_packet(1, distance=10))
    assert r.status_code == 201
    assert r.json()["depth_cm"] is None and r.json()["depth_reason"] == "SENSOR_CEILING"
    alerts = active_alerts(admin)
    assert len(alerts) == 1 and alerts[0]["family"] == "ceiling" and alerts[0]["severity"] == "critical"
    node = admin.get(f"/api/v1/nodes/{NODE}").json()["node"]
    assert node["values"]["depth"] == {**node["values"]["depth"], "value": None, "reason": "SENSOR_CEILING"}
    assert admin.get("/api/v1/wall/summary").json()["critical_alerts"]["value"] == 1


def test_node_goes_stale_then_offline_and_raises_offline_alert(admin):
    key = register(admin)
    assert post(admin, key, make_packet(1, distance=95)).status_code == 201
    app = admin.app
    now = utcnow()
    stale = run(admin, node_status.sweep, app.state.sessionmaker, app.state.hub, now + timedelta(seconds=7))
    assert [c["status"] for c in stale] == ["stale"]
    offline = run(admin, node_status.sweep, app.state.sessionmaker, app.state.hub, now + timedelta(seconds=21))
    assert [c["status"] for c in offline] == ["offline"]
    alerts = active_alerts(admin)
    assert len(alerts) == 1 and alerts[0]["family"] == "node_offline" and alerts[0]["severity"] is None
    assert admin.get(f"/api/v1/nodes/{NODE}").json()["node"]["status"] == "offline"

    assert post(admin, key, make_packet(2, distance=95)).status_code == 201
    assert active_alerts(admin)[0]["cleared_at"] is not None  # back online: condition cleared, humans close it


# --- auth, roles, settings ----------------------------------------------------------------------------

def test_roles_sessions_and_no_self_signup(client):
    add_user(client, "wall1", "wall")
    add_user(client, "op1", "operator")
    assert client.get("/api/v1/nodes").status_code == 401

    r = client.post("/api/v1/auth/login", json={"username": "op1", "password": "wrong password!"})
    assert r.status_code == 401 and r.json()["error"] == "bad_credentials"

    login(client, "wall1")
    assert client.get("/api/v1/wall/summary").status_code == 200
    assert client.get("/api/v1/nodes").status_code == 403

    login(client, "op1")
    me = client.get("/api/v1/auth/me").json()
    assert me["user"]["role"] == "operator" and me["org_label"] == "designed for HYDRAA"
    assert client.get("/api/v1/nodes").status_code == 200
    assert client.post("/api/v1/nodes", json={"node_id": "X1", "name": "x", "expected_interval_s": 60}).status_code == 403
    assert client.post("/api/v1/users", json={"username": "eve", "display_name": "Eve", "role": "admin",
                                              "password": "a long enough pass"}).status_code == 403
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/nodes").status_code == 401


def test_admin_creates_accounts_with_strong_passwords(admin):
    weak = admin.post("/api/v1/users", json={"username": "op2", "display_name": "Op", "role": "operator", "password": "short"})
    assert weak.status_code == 422 and weak.json()["error"] == "weak_password"
    ok = admin.post("/api/v1/users", json={"username": "op2", "display_name": "Op", "role": "operator",
                                           "password": "a long enough pass"})
    assert ok.status_code == 201
    me = admin.get("/api/v1/auth/me").json()["user"]
    r = admin.patch(f"/api/v1/users/{me['id']}", json={"active": False})
    assert r.status_code == 409


def test_numeric_rule_needs_threshold_and_severity(admin):
    people = rules_by_key(admin)[("depth_above_cm", "people_unsafe")]
    r = admin.patch(f"/api/v1/rules/{people['id']}", json={"enabled": True})
    assert r.status_code == 422 and r.json()["error"] == "rule_incomplete"
    r = admin.patch(f"/api/v1/rules/{people['id']}", json={"threshold": 20, "severity": "high", "enabled": True})
    assert r.status_code == 200 and r.json()["rule"]["state"] == "ON"
    admin.post("/api/v1/rules/interim-preset")
    assert rules_by_key(admin)[("depth_above_cm", "people_unsafe")]["preset_source"].startswith("Interim")
    r = admin.patch(f"/api/v1/rules/{people['id']}", json={"threshold": 18})
    assert r.json()["rule"]["preset_source"] is None  # edited by hand: no longer the interim preset


def test_node_registry_validation(admin):
    r = admin.post("/api/v1/nodes", json={"node_id": "bad id!", "name": "x", "expected_interval_s": 60})
    assert r.status_code == 422 and r.json()["error"] == "invalid_request"
    r = admin.post("/api/v1/nodes", json={"node_id": "FF-N02", "name": "x", "expected_interval_s": 60,
                                          "min_range_cm": 50, "max_range_cm": 20})
    assert r.status_code == 422
    r = admin.post("/api/v1/nodes", json={"node_id": "FF-N02", "name": "x", "expected_interval_s": 60})
    assert r.status_code == 201
    node = r.json()["node"]
    assert node["calibrated"] is False and node["values"]["depth"]["reason"] == "NEVER_SEEN"
    assert admin.post("/api/v1/nodes", json={"node_id": "FF-N02", "name": "x", "expected_interval_s": 60}).status_code == 409
    r = admin.patch("/api/v1/nodes/FF-N02", json={"mount_height_cm": 120.5, "notes": "bench"})
    assert r.status_code == 200 and r.json()["node"]["config"]["mount_height_cm"] == 120.5
    events = admin.get("/api/v1/audit", params={"entity_type": "node", "entity_id": "FF-N02"}).json()["events"]
    assert [e["action"] for e in events] == ["updated", "created"]
    assert events[0]["after"] == {"mount_height_cm": 120.5, "notes": "bench"}


def test_wall_lists_nodes_until_the_map_exists(admin):
    key = register(admin, min_range_cm=20)
    admin.post("/api/v1/rules/interim-preset")
    assert post(admin, key, make_packet(1, distance=90)).status_code == 201
    add_user(admin, "wall1", "wall")
    login(admin, "wall1")
    wall = admin.get("/api/v1/wall/summary").json()
    node = wall["nodes"][0]
    assert node["node_id"] == NODE and node["status"] == "online"
    assert node["gauge_top_cm"] == 80  # 100 cm mount, no offset, 20 cm dead zone
    assert node["values"]["depth"]["value"] == 10 and node["values"]["depth"]["origin"] == "live"
    assert set(node["values"]) == {"depth", "rise", "projected"}
    assert [t["threshold"] for t in wall["thresholds"]] == [15, 30, 45]
    assert wall["max_depth_now"]["value"] == 10 and wall["max_depth_now"]["node_id"] == NODE
    assert wall["nodes_online"]["value"] == 1 and wall["nodes_online"]["total"] == 1
    assert wall["critical_alerts"]["value"] == 0
