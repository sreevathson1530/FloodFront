"""In-process fan-out to WebSocket clients (one uvicorn worker; see ARCHITECTURE §1).

Every message is {"type", "mode", "server_now", "data"}. A client that can't keep up is
dropped; it reconnects and refetches over REST, so it never silently misses data.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from app.services.jsonutil import json_default
from app.timeutil import iso, utcnow

QUEUE_SIZE = 1000
CLOSE = None  # sentinel telling a client's sender loop to close


class Hub:
    def __init__(self, keep: bool = False) -> None:
        self._queues: set[asyncio.Queue[str | None]] = set()
        self.mode: str = "live"
        # keep=True (LIVE_TRANSPORT=poll): messages also wait here until services.live.flush() writes
        # them to live_events, where polling screens read them.
        self.keep = keep
        self.pending: list[tuple[str, str]] = []

    @property
    def client_count(self) -> int:
        return len(self._queues)

    def take_pending(self) -> list[tuple[str, str]]:
        taken, self.pending = self.pending, []
        return taken

    def subscribe(self) -> asyncio.Queue[str | None]:
        queue: asyncio.Queue[str | None] = asyncio.Queue(maxsize=QUEUE_SIZE)
        self._queues.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[str | None]) -> None:
        self._queues.discard(queue)

    def message(self, type_: str, data: Any) -> str:
        return json.dumps(
            {"type": type_, "mode": self.mode, "server_now": iso(utcnow()), "data": data},
            default=json_default,
            separators=(",", ":"),
        )

    def publish(self, type_: str, data: Any) -> None:
        text = self.message(type_, data)
        if self.keep:
            self.pending.append((type_, text))
        for queue in list(self._queues):
            try:
                queue.put_nowait(text)
            except asyncio.QueueFull:
                self._queues.discard(queue)
                try:
                    queue.get_nowait()
                    queue.put_nowait(CLOSE)
                except (asyncio.QueueEmpty, asyncio.QueueFull):
                    pass
