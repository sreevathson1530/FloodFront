"""Accounts are created by an admin only (no self sign-up, no default passwords)."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import user_out
from fastapi import Request

from app.api.deps import ApiError, admin_user
from app.db import get_db
from app.models import User, UserSession
from app.schemas.api import UserCreate, UserPatch
from app.services import audit
from app.services.security import hash_password, password_problem
from app.timeutil import utcnow

def _accounts_on(request: Request) -> None:
    if request.app.state.settings.open_access_user:
        raise ApiError(404, "accounts_off", "This site opens without an account, so there are no user accounts to manage.")


router = APIRouter(tags=["users"], dependencies=[Depends(_accounts_on)])


@router.get("/users")
async def list_users(user: User = Depends(admin_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(User).order_by(User.username))).all()
    return {"users": [user_out(u) for u in rows]}


@router.post("/users", status_code=201)
async def create_user(body: UserCreate, user: User = Depends(admin_user), db: AsyncSession = Depends(get_db)):
    problem = password_problem(body.password)
    if problem:
        raise ApiError(422, "weak_password", problem)
    new = User(username=body.username, display_name=body.display_name.strip(), role=body.role, active=True,
               password_hash=await asyncio.to_thread(hash_password, body.password), created_by=user.id,
               created_at=utcnow())
    db.add(new)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise ApiError(409, "username_taken", f"The username {body.username} is taken.") from exc
    await audit.record(db, actor=user, entity_type="user", entity_id=new.id, action="created",
                       after={"username": new.username, "display_name": new.display_name, "role": new.role})
    await db.commit()
    return {"user": user_out(new)}


@router.patch("/users/{user_id}")
async def patch_user(user_id: int, body: UserPatch, user: User = Depends(admin_user), db: AsyncSession = Depends(get_db)):
    target = await db.scalar(select(User).where(User.id == user_id).with_for_update())
    if target is None:
        raise ApiError(404, "user_not_found", f"User {user_id} does not exist.")
    changes = body.model_dump(exclude_unset=True)
    if target.id == user.id and (changes.get("active") is False or changes.get("role", "admin") != "admin"):
        raise ApiError(409, "cannot_demote_self", "You can't deactivate your own account or remove your own admin role.")
    for name in ("display_name", "role", "active"):
        if name in changes and changes[name] is None:
            raise ApiError(422, "invalid_value", f"{name} can't be empty.")
    before = {"display_name": target.display_name, "role": target.role, "active": target.active}
    if "display_name" in changes:
        target.display_name = changes["display_name"].strip()
    if "role" in changes:
        target.role = changes["role"]
    if "active" in changes:
        target.active = changes["active"]
    password_changed = False
    if changes.get("password"):
        problem = password_problem(changes["password"])
        if problem:
            raise ApiError(422, "weak_password", problem)
        target.password_hash = await asyncio.to_thread(hash_password, changes["password"])
        password_changed = True
    if password_changed or "role" in changes or changes.get("active") is False:
        await db.execute(delete(UserSession).where(UserSession.user_id == target.id))  # sign them out everywhere
    after = {"display_name": target.display_name, "role": target.role, "active": target.active}
    b, a = audit.diff(before, after)
    if password_changed:
        a["password"] = "changed"
    if a:
        await audit.record(db, actor=user, entity_type="user", entity_id=target.id, action="updated", before=b, after=a)
    await db.commit()
    return {"user": user_out(target)}
