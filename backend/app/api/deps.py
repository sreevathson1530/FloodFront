"""Auth dependencies and the API error shape: {"error": code, "message": text, "problems"?: [...]}."""

from __future__ import annotations

from typing import Any

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import ADMIN_ROLES, APPROVER_ROLES, CONSOLE_ROLES, ROLES, User, UserSession
from app.services.security import sha256_hex
from app.timeutil import utcnow

SESSION_COOKIE = "ff_session"


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, problems: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.problems = problems

    def body(self) -> dict[str, Any]:
        out: dict[str, Any] = {"error": self.code, "message": self.message}
        if self.problems:
            out["problems"] = self.problems
        return out


async def user_for_token(db: AsyncSession, token: str | None) -> User | None:
    if not token:
        return None
    session = await db.get(UserSession, sha256_hex(token))
    if session is None or session.expires_at <= utcnow():
        return None
    user = await db.get(User, session.user_id)
    if user is None or not user.active:
        return None
    return user


async def current_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise ApiError(401, "not_signed_in", "Sign in first.")
    user = await user_for_token(db, token)
    if user is None:
        raise ApiError(401, "session_expired", "Your session has ended. Sign in again.")
    return user


def require_roles(*roles: str):
    async def dependency(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise ApiError(403, "forbidden", f"This needs a {' or '.join(roles)} account.")
        return user

    return dependency


any_user = require_roles(*ROLES)
console_user = require_roles(*CONSOLE_ROLES)
approver_user = require_roles(*APPROVER_ROLES)
admin_user = require_roles(*ADMIN_ROLES)
