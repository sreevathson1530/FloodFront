"""WebSocket /ws: same-origin, session cookie. Messages: {"type", "mode", "server_now", "data"}."""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from urllib.parse import urlparse

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.api.auth import user_out
from app.api.deps import SESSION_COOKIE, user_for_token
from app.services.pubsub import CLOSE

router = APIRouter()

RECHECK_SESSION_S = 30
# A wall screen gets the messages it draws from as they are. Anything else (alert details with notes and
# names, audit events, rule edits) becomes a bare "wall_changed", and the wall refetches its own summary,
# which is all the wall role may read over the REST API.
WALL_PASSTHROUGH = {"heartbeat", "reading", "node_status", "rain"}


def _origin_allowed(ws: WebSocket) -> bool:
    origin = ws.headers.get("origin")
    if origin is None:
        return True  # non-browser clients (tests, tools) send no Origin
    host = ws.headers.get("host", "")
    allowed = set(ws.app.state.settings.cors_origin_list)
    return urlparse(origin).netloc == host or origin in allowed


async def _current_user(ws: WebSocket, token: str | None):
    async with ws.app.state.sessionmaker() as db:
        return await user_for_token(db, token)


@router.websocket("/ws")
async def websocket(ws: WebSocket) -> None:
    token = ws.cookies.get(SESSION_COOKIE)
    if not _origin_allowed(ws):
        await ws.close(code=4403)
        return
    user = await _current_user(ws, token)
    if user is None:
        await ws.close(code=4401)
        return
    await ws.accept()
    hub = ws.app.state.hub
    queue = hub.subscribe()
    try:
        await ws.send_text(hub.message("hello", {"user": user_out(user)}))

        is_wall = user.role == "wall"

        async def sender() -> None:
            # Re-check the session on a clock, not only when the stream is quiet: a busy stream must
            # still stop within RECHECK_SESSION_S of a sign-out, an expiry or a deactivated account.
            next_check = time.monotonic() + RECHECK_SESSION_S
            while True:
                wait = max(0.0, next_check - time.monotonic())
                try:
                    text = await asyncio.wait_for(queue.get(), timeout=wait)
                except asyncio.TimeoutError:
                    text = None
                if time.monotonic() >= next_check:
                    if await _current_user(ws, token) is None:
                        await ws.close(code=4401)
                        return
                    next_check = time.monotonic() + RECHECK_SESSION_S
                if text is None:
                    continue
                if text is CLOSE:
                    await ws.close(code=4408)  # too slow; the client reconnects and refetches
                    return
                if is_wall and json.loads(text).get("type") not in WALL_PASSTHROUGH:
                    text = hub.message("wall_changed", {})
                await ws.send_text(text)

        async def receiver() -> None:
            while True:
                await ws.receive_text()  # clients don't send anything we act on

        tasks = [asyncio.create_task(sender()), asyncio.create_task(receiver())]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        for task in pending:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        for task in done:
            with contextlib.suppress(WebSocketDisconnect, RuntimeError):
                task.result()
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        hub.unsubscribe(queue)
