"""Phase 1 acceptance check against a running server (BUILD_PROMPT §15).

It runs in a throwaway database schema, so the real data is never touched:

    # 1. a new schema with the migrations and a one-off admin (the password goes to OUT, never printed)
    backend/.venv/Scripts/python tests/acceptance/live_check.py setup --out OUT
    # 2. a second server on that schema (the command is printed by step 1)
    # 3. empty states, a packet posted with curl timed to the WebSocket push, and the error messages
    backend/.venv/Scripts/python tests/acceptance/live_check.py check --out OUT
    # 4. optional: a scripted rise of water for the live chart, one packet every 2 s
    backend/.venv/Scripts/python tests/acceptance/live_check.py stream --out OUT --count 90
    # 5. drop the schema
    backend/.venv/Scripts/python tests/acceptance/live_check.py teardown --out OUT

Every packet sent here is a scripted test packet with fixed values (no randomness), sent only to
the throwaway schema. App code never imports this file.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "backend"
sys.path.insert(0, str(BACKEND))

GW = "FF-GW-ACCEPT"
NODE = "FF-N-ACCEPT"
USERNAME = "acceptance-admin"
SCHEMA_PREFIX = "accept_"


def _state_file(out: Path) -> Path:
    return out / "state.json"


def _load(out: Path) -> dict:
    return json.loads(_state_file(out).read_text(encoding="utf-8"))


def _save(out: Path, state: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    _state_file(out).write_text(json.dumps(state, indent=2), encoding="utf-8")


def _cli(args: list[str], schema: str, stdin: str | None = None) -> None:
    env = {**os.environ, "DB_SCHEMA": schema}
    subprocess.run([sys.executable, "-m", "app.cli", *args], cwd=BACKEND, env=env, input=stdin, text=True, check=True)


async def _sql(statement: str) -> None:
    from sqlalchemy import text

    from app.config import Settings
    from app.db import make_engine

    engine = make_engine(Settings().database_url)
    try:
        async with engine.begin() as conn:
            await conn.execute(text(statement))
    finally:
        await engine.dispose()


async def _missing_tables(schema: str) -> list[str]:
    """Tables the app needs that are not inside `schema` (so queries would fall through to public)."""
    from sqlalchemy import text

    from app.config import Settings
    from app.db import make_engine
    from app.models import Base

    engine = make_engine(Settings().database_url)
    try:
        async with engine.connect() as conn:
            rows = await conn.execute(
                text("select table_name from information_schema.tables where table_schema = :s"), {"s": schema})
            have = {r[0] for r in rows}
    finally:
        await engine.dispose()
    return sorted(set(Base.metadata.tables) - have)


def _assert_own_tables(schema: str) -> None:
    """Refuse to go on unless every table lives in the throwaway schema: never touch the real data."""
    missing = asyncio.run(_missing_tables(schema))
    if missing:
        asyncio.run(_sql(f'DROP SCHEMA "{schema}" CASCADE'))
        raise SystemExit(f"Stopped: these tables were not created in {schema}, so the check would have used "
                         f"the real database: {', '.join(missing)}")


def setup(out: Path, port: int) -> None:
    schema = SCHEMA_PREFIX + secrets.token_hex(4)
    asyncio.run(_sql(f'CREATE SCHEMA "{schema}"'))
    _cli(["migrate"], schema)
    _assert_own_tables(schema)
    password = secrets.token_urlsafe(18)
    _cli(["create-admin", "--username", USERNAME, "--display-name", "Acceptance check", "--password-stdin"], schema, password + "\n")
    _save(out, {"schema": schema, "username": USERNAME, "password": password, "base": f"http://127.0.0.1:{port}", "seq": 0})
    dist = REPO / "frontend" / "dist"
    print(f"Schema {schema} is ready; the admin password is in {_state_file(out)}.")
    print("Start a second server on it, from backend/:")
    print(f"  DB_SCHEMA={schema} FRONTEND_DIST={dist} .venv/Scripts/python -m uvicorn app.main:create_app --factory --port {port}")


def _client(state: dict):
    import httpx

    client = httpx.Client(base_url=state["base"], timeout=10)
    r = client.post("/api/v1/auth/login", json={"username": state["username"], "password": state["password"]})
    r.raise_for_status()
    return client


def _curl(state: dict, body: str, key: str | None) -> tuple[int, dict]:
    """POST one packet with curl, exactly as the hardware team would."""
    args = ["curl", "-s", "-X", "POST", f"{state['base']}/api/v1/ingest/sensor", "-H", "Content-Type: application/json",
            "--data-binary", "@-", "-w", "\n%{http_code}"]
    if key is not None:
        args += ["-H", f"X-Gateway-Key: {key}"]
    done = subprocess.run(args, input=body, capture_output=True, text=True, check=True)
    text, _, code = done.stdout.rpartition("\n")
    return int(code), json.loads(text) if text.strip() else {}


def _packet(seq: int, *, distance: float | None = None, echo_us: int | None = None, temp: float | None = None,
            turbidity_pin_mv: int | None = None, rain_tips: int | None = None, float_wet: bool | None = None,
            battery_mv: int | None = None, node: str = NODE) -> dict:
    return {
        "schema": "floodfront.sensor.v1", "node_id": node, "boot_count": 1, "seq": seq, "fw": "0.1.0",
        "readings": {"us_echo_us": echo_us, "us_distance_cm": distance, "temp_c": temp, "rain_tips_total": rain_tips,
                     "float_wet": float_wet, "battery_mv": battery_mv, "ph_pin_mv": None, "turbidity_pin_mv": turbidity_pin_mv},
        "link": {"rssi_dbm": -71, "snr_db": 9.5, "gateway_id": GW},
        "gateway_received_at": None,
    }


async def _time_to_websocket(state: dict, cookie: str, key: str, packet: dict) -> tuple[float, dict]:
    import websockets

    url = state["base"].replace("http", "ws", 1) + "/ws"
    async with websockets.connect(url, additional_headers={"Cookie": f"ff_session={cookie}"}) as ws:
        hello = json.loads(await ws.recv())
        assert hello["type"] == "hello", hello
        started = time.perf_counter()
        code, body = await asyncio.to_thread(_curl, state, json.dumps(packet), key)
        assert code == 201, (code, body)
        while True:
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
            if msg["type"] == "reading" and msg["data"]["node"]["node_id"] == packet["node_id"]:
                return time.perf_counter() - started, msg["data"]["node"]


def check(out: Path) -> None:
    state = _load(out)
    _assert_own_tables(state["schema"])
    if shutil.which("curl") is None:
        raise SystemExit("curl is not on PATH.")
    c = _client(state)
    try:
        print("1. Fresh install shows only empty states")
        assert c.get("/api/v1/nodes").json()["nodes"] == []
        assert c.get("/api/v1/alerts").json()["alerts"] == []
        wall = c.get("/api/v1/wall/summary").json()
        for k in ("max_depth_now", "critical_alerts", "nodes_online"):
            assert wall[k]["value"] is None and wall[k]["reason"], k
            print(f"   wall {k}: no value, reason {wall[k]['reason']}")

        r = c.post("/api/v1/gateways", json={"gateway_id": GW, "name": "Acceptance gateway"})
        r.raise_for_status()
        key = r.json()["key"]
        r = c.post("/api/v1/nodes", json={
            "node_id": NODE, "name": "Acceptance bench node", "expected_interval_s": 2, "mount_height_cm": 100,
            "sensor_offset_cm": 0, "min_range_cm": 20, "max_range_cm": 450, "turbidity_divider_ratio": 1.5,
            "rain_mm_per_tip": 0.2,
        })
        r.raise_for_status()
        c.post("/api/v1/rules/interim-preset").raise_for_status()  # threshold lines for the chart, this schema only
        state["key"] = key
        cookie = c.cookies.get("ff_session")
    finally:
        c.close()

    print("2. A packet posted with curl reaches the live screens")
    state["seq"] = 1
    elapsed, node = asyncio.run(_time_to_websocket(state, cookie, key, _packet(1, distance=100.0, temp=27.0, turbidity_pin_mv=2800,
                                                                            rain_tips=0, float_wet=False, battery_mv=3920)))
    print(f"   curl POST -> WebSocket 'reading' for {node['node_id']}: {elapsed * 1000:.0f} ms "
          f"({'PASS' if elapsed <= 2 else 'FAIL'}, limit 2 s); status {node['status']}, "
          f"depth {node['values']['depth']['value']} cm")
    _save(out, state)

    print("3. Invalid packets get readable errors")
    good = _packet(2, distance=99.0)
    bad = _packet(2, distance=99.0)
    bad["foo"] = 1
    bad["readings"]["temp_c"] = 85.0
    del bad["seq"]
    cases = [
        ("no gateway key", json.dumps(good), None),
        ("wrong gateway key", json.dumps(good), "ffgw_not-a-real-key"),
        ("a CSV line instead of JSON", "v1,FF-N01,12,1042,10612,27.6,3,0,3920,,", key),
        ("unknown field, temperature out of range, seq missing", json.dumps(bad), key),
        ("node not registered", json.dumps(_packet(2, distance=99.0, node="FF-N99")), key),
    ]
    for name, body, k in cases:
        code, reply = _curl(state, body, k)
        print(f"   {name}: HTTP {code} {reply.get('error')}: {reply.get('message')}")
        for p in reply.get("problems", []):
            print(f"      - {p['field']}: {p['problem']}")


def stream(out: Path, count: int, every: float, start_step: int = 0) -> None:
    """Dry for a while, then water rising to about 30 cm and holding, as on the stage bench.

    Fixed values: the depth climbs 0.5 cm per packet, the air cools a little and the turbidity
    sensor's pin voltage falls as the water gets muddier.
    """
    state = _load(out)
    _assert_own_tables(state["schema"])
    key = state["key"]
    start = state["seq"] + 1
    for n in range(count):
        seq = start + n
        i = start_step + n  # step in the scripted profile, so a second run can continue where the first stopped
        depth = 0.0 if i < 15 else min(30.0, (i - 15) * 0.5)
        temp = round(27.0 - 0.01 * i, 2)
        c = 331.3 + 0.606 * temp  # speed of sound used by the server (§6.4)
        echo_us = round((100.0 - depth) * 20_000 / c)
        turbidity = round(2800 - 30 * depth)
        packet = _packet(seq, echo_us=echo_us, temp=temp, turbidity_pin_mv=turbidity, rain_tips=i // 5,
                         float_wet=depth > 10, battery_mv=3920 - i // 10)
        code, reply = _curl(state, json.dumps(packet), key)
        if code != 201:
            print(f"packet {seq}: HTTP {code} {reply}", flush=True)
        if n % 10 == 0 or n == count - 1:
            print(f"packet {seq}: depth {depth:.1f} cm, temp {temp} °C, turbidity pin {turbidity} mV", flush=True)
        state["seq"] = seq
        _save(out, state)
        time.sleep(every)


def teardown(out: Path) -> None:
    state = _load(out)
    schema = state["schema"]
    if not schema.startswith(SCHEMA_PREFIX):
        raise SystemExit(f"Refusing to drop {schema}: not an acceptance schema.")
    asyncio.run(_sql(f'DROP SCHEMA "{schema}" CASCADE'))
    print(f"Dropped schema {schema}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("setup", "check", "stream", "teardown"):
        p = sub.add_parser(name)
        p.add_argument("--out", type=Path, required=True, help="folder for the state file (keep it outside the repo)")
        if name == "setup":
            p.add_argument("--port", type=int, default=8001)
        if name == "stream":
            p.add_argument("--count", type=int, default=90)
            p.add_argument("--every", type=float, default=2.0)
            p.add_argument("--start-step", type=int, default=0, help="continue the scripted profile from this step")
    args = parser.parse_args()
    if args.command == "setup":
        setup(args.out, args.port)
    elif args.command == "check":
        check(args.out)
    elif args.command == "stream":
        stream(args.out, args.count, args.every, args.start_step)
    else:
        teardown(args.out)


if __name__ == "__main__":
    main()
