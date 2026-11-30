"""GET /api/v1/live/poll: live updates for screens when there is no WebSocket (LIVE_TRANSPORT=poll).

Returns {"cursor", "reset", "messages"}. Messages use the WebSocket envelope ({"type", "mode",
"server_now", "data"}), so screens handle both transports the same way. The last message is always
a fresh heartbeat. A wall screen gets the same filtering as on the WebSocket (api/ws.py).
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ApiError, any_user
from app.api.ws import WALL_PASSTHROUGH
from app.db import get_db
from app.models import SettingKV, User
from app.services import health
from app.services import live as live_service
from app.timeutil import utcnow

router = APIRouter()


@router.get("/live/poll")
async def poll(request: Request, after: int | None = Query(default=None, ge=0),
               user: User = Depends(any_user), db: AsyncSession = Depends(get_db)):
    app = request.app
    settings = app.state.settings
    if settings.live_transport != "poll":
        raise ApiError(404, "not_found", "This server sends live updates over the WebSocket (/ws).")
    hub = app.state.hub

    row = await db.get(SettingKV, "mode")
    hub.mode = (row.value or {}).get("mode", "live") if row else "live"
    await db.commit()  # end the read transaction: the jobs and the flush below use their own sessions

    await live_service.run_due_jobs(app.state.sessionmaker, settings, hub)
    await live_service.flush(app.state.sessionmaker, hub)

    pairs, cursor, reset = await live_service.messages_after(db, after)
    messages = []
    wall_changed = False
    for type_, text in pairs:
        if user.role == "wall" and type_ not in WALL_PASSTHROUGH:
            wall_changed = True
            continue
        messages.append(json.loads(text))
    if wall_changed:
        messages.append(json.loads(hub.message("wall_changed", {})))

    try:
        beat = await health.snapshot(db, settings, utcnow())
    except Exception:
        beat = health.db_down()
    messages.append(json.loads(hub.message("heartbeat", beat)))
    return {"cursor": cursor, "reset": reset, "messages": messages}
