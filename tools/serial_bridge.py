#!/usr/bin/env python3
"""Stage bridge: gateway ESP32 on USB serial -> FloodFront backend (BUILD_PROMPT §3, §6.2).

The gateway prints one JSON packet per line. Each line that starts with "{" is stamped with
`bridge_received_at` and POSTed to /api/v1/ingest/sensor; other lines are gateway logs and are
only echoed. Every 2 s the bridge also sends a heartbeat with the serial-port state, so the
dashboard shows "disconnected" within 10 s when the USB cable is pulled (N1, QUESTIONS.md Q27).

If the backend is down, up to 1,000 packets wait in memory and are sent when it comes back.
Packets the backend rejects (4xx) are printed with the reason and not retried.

Usage (the key comes from the environment, never from the command line):
    set FLOODFRONT_GATEWAY_KEY=ffgw_...            (PowerShell: $env:FLOODFRONT_GATEWAY_KEY="ffgw_...")
    python tools/serial_bridge.py --port COM5 --gateway-id FF-GW01
    python tools/serial_bridge.py --list-ports

Needs only the standard library and pyserial (pip install pyserial).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime, timezone
from typing import Any

VERSION = "0.1.0"
HEARTBEAT_EVERY_S = 2.0
MAX_BUFFER = 1000
HTTP_TIMEOUT_S = 3.0
REOPEN_EVERY_S = 2.0


def utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def prepare_packet(line: str, received_at: str) -> dict[str, Any] | None:
    """A JSON packet line -> dict with bridge_received_at; any other line -> None."""
    line = line.strip()
    if not line.startswith("{"):
        return None
    try:
        packet = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(packet, dict):
        return None
    packet.setdefault("bridge_received_at", received_at)
    return packet


class Backend:
    def __init__(self, url: str, key: str) -> None:
        self.base = url.rstrip("/")
        self.key = key

    def post(self, path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        """(status, json body). Status 0 means the backend could not be reached."""
        request = urllib.request.Request(
            self.base + path, data=json.dumps(body).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "X-Gateway-Key": self.key,
                     "User-Agent": f"floodfront-serial-bridge/{VERSION}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_S) as response:
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as err:
            try:
                return err.code, json.loads(err.read() or b"{}")
            except json.JSONDecodeError:
                return err.code, {"error": "http_error", "message": str(err)}
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as err:
            return 0, {"error": "unreachable", "message": str(err)}


def describe(status: int, body: dict[str, Any], packet: dict[str, Any]) -> str:
    who = f"{packet.get('node_id', '?')} boot {packet.get('boot_count', '?')} seq {packet.get('seq', '?')}"
    if status == 201:
        depth = body.get("depth_cm")
        shown = f"{depth} cm" if depth is not None else f"— ({body.get('depth_reason')})"
        extra = f", alerts opened {body['alerts_opened']}" if body.get("alerts_opened") else ""
        return f"stored  {who}: depth {shown}{extra}"
    if status == 200 and body.get("duplicate"):
        return f"duplicate {who} (already stored)"
    lines = [f"REJECTED {who}: HTTP {status} {body.get('error')}: {body.get('message')}"]
    for problem in body.get("problems", []):
        lines.append(f"    - {problem.get('field')}: {problem.get('problem')} (got {problem.get('got')!r})")
    return "\n".join(lines)


class Bridge:
    def __init__(self, backend: Backend, gateway_id: str) -> None:
        self.backend = backend
        self.gateway_id = gateway_id
        self.pending: deque[dict[str, Any]] = deque(maxlen=MAX_BUFFER)
        self.serial_state = "closed"
        self.detail: str | None = None
        self.backend_up = True
        self.dropped = 0

    def enqueue(self, packet: dict[str, Any]) -> None:
        if len(self.pending) == self.pending.maxlen:
            self.dropped += 1
        self.pending.append(packet)

    def flush(self) -> None:
        while self.pending:
            packet = self.pending[0]
            status, body = self.backend.post("/api/v1/ingest/sensor", packet)
            if status == 0 or status >= 500:
                if self.backend_up:
                    print(f"backend unreachable ({body.get('message')}); buffering, {len(self.pending)} waiting",
                          file=sys.stderr)
                self.backend_up = False
                return
            if not self.backend_up:
                print("backend reachable again; sending buffered packets", file=sys.stderr)
            self.backend_up = True
            self.pending.popleft()
            print(describe(status, body, packet), flush=True)

    def heartbeat(self) -> None:
        body = {"schema": "floodfront.heartbeat.v1", "gateway_id": self.gateway_id, "sender": "bridge",
                "serial_state": self.serial_state, "detail": self.detail, "version": VERSION}
        status, response = self.backend.post("/api/v1/ingest/heartbeat", body)
        if 400 <= status < 500:
            print(f"heartbeat rejected: HTTP {status} {response.get('error')}: {response.get('message')}", file=sys.stderr)


def open_serial(port: str, baud: int):
    import serial  # pyserial

    return serial.Serial(port=port, baudrate=baud, timeout=0.2)


def list_ports() -> None:
    from serial.tools import list_ports as lp

    ports = list(lp.comports())
    if not ports:
        print("No serial ports found. Is the gateway plugged in?")
    for p in ports:
        print(f"{p.device:10} {p.description}")


def run(args: argparse.Namespace, key: str) -> None:
    bridge = Bridge(Backend(args.url, key), args.gateway_id)
    port = None
    last_heartbeat = 0.0
    last_open_try = 0.0
    print(f"FloodFront serial bridge {VERSION}: {args.port} @ {args.baud} -> {args.url} as {args.gateway_id}")
    try:
        while True:
            now = time.monotonic()
            if port is None and now - last_open_try >= REOPEN_EVERY_S:
                last_open_try = now
                try:
                    port = open_serial(args.port, args.baud)
                    bridge.serial_state, bridge.detail = "open", None
                    print(f"serial port {args.port} open")
                except Exception as err:  # port missing or busy
                    if bridge.serial_state != "closed" or bridge.detail != str(err):
                        print(f"serial port {args.port} not available: {err}", file=sys.stderr)
                    bridge.serial_state, bridge.detail = "closed", str(err)[:300]
            if port is not None:
                try:
                    raw = port.readline()
                except Exception as err:  # cable pulled mid-read
                    print(f"serial read failed: {err}", file=sys.stderr)
                    bridge.serial_state, bridge.detail = "error", str(err)[:300]
                    try:
                        port.close()
                    finally:
                        port = None
                    raw = b""
                if raw:
                    line = raw.decode("utf-8", errors="replace")
                    packet = prepare_packet(line, utc_iso())
                    if packet is not None:
                        bridge.enqueue(packet)
                    elif line.strip():
                        print(f"gw: {line.rstrip()}")
            else:
                time.sleep(0.2)
            if bridge.pending:
                bridge.flush()
            if now - last_heartbeat >= HEARTBEAT_EVERY_S:
                last_heartbeat = now
                bridge.heartbeat()
    except KeyboardInterrupt:
        print(f"\nstopped; {len(bridge.pending)} packets were still waiting, {bridge.dropped} dropped (buffer full)")
    finally:
        if port is not None:
            port.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", help="serial port, e.g. COM5 or /dev/ttyUSB0")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="backend base URL")
    parser.add_argument("--gateway-id", help="the gateway ID registered in Settings > Gateways")
    parser.add_argument("--list-ports", action="store_true", help="list serial ports and exit")
    args = parser.parse_args(argv)
    if args.list_ports:
        list_ports()
        return
    if not args.port or not args.gateway_id:
        parser.error("--port and --gateway-id are required")
    key = os.environ.get("FLOODFRONT_GATEWAY_KEY", "").strip()
    if not key:
        parser.error("set FLOODFRONT_GATEWAY_KEY to the gateway key shown in Settings > Gateways")
    run(args, key)


if __name__ == "__main__":
    main()
