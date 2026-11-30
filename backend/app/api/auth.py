from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict, deque
from datetime import timedelta

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SESSION_COOKIE, ApiError, user_for_token
from app.db import get_db
from app.models import User, UserSession
from app.schemas.api import LoginIn
from app.services import audit
from app.services.security import burn_verify_time, hash_password, needs_rehash, new_session_token, sha256_hex, verify_password
from app.timeutil import iso, utcnow

router = APIRouter(tags=["auth"])
log = logging.getLogger("floodfront")

MAX_FAILURES = 5
FAILURE_WINDOW_S = 300
_failures: dict[str, deque[float]] = defaultdict(deque)


def _recent_failures(username: str) -> deque[float]:
    window = _failures[username]
    cutoff = time.monotonic() - FAILURE_WINDOW_S
    while window and window[0] < cutoff:
        window.popleft()
    return window


def user_out(user: User) -> dict:
    return {"id": user.id, "username": user.username, "display_name": user.display_name, "role": user.role,
            "active": user.active, "created_at": iso(user.created_at)}


@router.post("/auth/login")
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    settings = request.app.state.settings
    username = body.username.strip().lower()
    failures = _recent_failures(username)
    if len(failures) >= MAX_FAILURES:
        wait = int(FAILURE_WINDOW_S - (time.monotonic() - failures[0])) + 1
        raise ApiError(429, "too_many_attempts", f"Too many failed sign-ins for this account. Try again in {wait} s.")

    user = await db.scalar(select(User).where(User.username == username))
    if user is not None and user.active:
        ok = await asyncio.to_thread(verify_password, user.password_hash, body.password)
    else:
        await asyncio.to_thread(burn_verify_time, body.password)
        ok = False
    if not ok:
        failures.append(time.monotonic())
        raise ApiError(401, "bad_credentials", "Wrong username or password.")
    failures.clear()

    if needs_rehash(user.password_hash):
        user.password_hash = await asyncio.to_thread(hash_password, body.password)
    expires_at = await _start_session(db, request, response, user, "signed_in")
    return {"user": user_out(user), "expires_at": iso(expires_at)}


async def _start_session(db: AsyncSession, request: Request, response: Response, user: User, action: str):
    """Creates a session for `user`, records `action` in the audit log and sets the cookie."""
    settings = request.app.state.settings
    now = utcnow()
    hours = settings.wall_session_days * 24 if user.role == "wall" else settings.session_hours
    token = new_session_token()
    expires_at = now + timedelta(hours=hours)
    db.add(UserSession(id=sha256_hex(token), user_id=user.id, created_at=now, last_seen_at=now,
                       expires_at=expires_at, user_agent=(request.headers.get("user-agent") or "")[:300]))
    await db.execute(delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at <= now))
    await audit.record(db, actor=user, entity_type="user", entity_id=user.id, action=action)
    await db.commit()
    response.set_cookie(SESSION_COOKIE, token, max_age=hours * 3600, httponly=True, samesite="strict",
                        secure=settings.cookie_secure, path="/")
    return expires_at


_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def _from_this_computer(request: Request) -> bool:
    """The connection and the address typed in the browser are both local (DEV_AUTO_LOGIN only)."""
    client = request.client.host if request.client else ""
    host = (request.headers.get("host") or "").strip()
    host = host[1:host.find("]")] if host.startswith("[") else host.rsplit(":", 1)[0]
    forwarded = request.headers.get("x-forwarded-for")
    return client in _LOOPBACK and host.lower() in _LOOPBACK and not forwarded


@router.post("/auth/logout")
async def logout(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await db.execute(delete(UserSession).where(UserSession.id == sha256_hex(token)))
        await db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"signed_out": True}


@router.get("/auth/me")
async def me(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    settings = request.app.state.settings
    token = request.cookies.get(SESSION_COOKIE)
    user = await user_for_token(db, token)
    if user is not None:
        session = await db.get(UserSession, sha256_hex(token or ""))
        return {"user": user_out(user), "expires_at": iso(session.expires_at) if session else None,
                "org_label": settings.org_label}

    if settings.dev_auto_login and _from_this_computer(request):
        auto = await db.scalar(select(User).where(User.username == settings.dev_auto_login.strip().lower()))
        if auto is not None and auto.active:
            expires_at = await _start_session(db, request, response, auto, "signed_in_automatically")
            return {"user": user_out(auto), "expires_at": iso(expires_at), "org_label": settings.org_label}
        log.warning("DEV_AUTO_LOGIN=%s: no active account with that username", settings.dev_auto_login)

    if not token:
        raise ApiError(401, "not_signed_in", "Sign in first.")
    raise ApiError(401, "session_expired", "Your session has ended. Sign in again.")
