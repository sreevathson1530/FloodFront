"""Gateways and their keys. A key is shown once, when created or rotated; only its hash is kept."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ApiError, admin_user
from app.db import get_db
from app.models import Gateway, Node, User
from app.schemas.api import GatewayCreate
from app.services import audit
from app.services.health import DEFAULT_INTERVAL_S, gateway_view
from app.services.security import new_gateway_key
from app.timeutil import iso, utcnow

router = APIRouter(tags=["gateways"])


async def _min_interval(db: AsyncSession) -> int:
    return (await db.scalar(select(func.min(Node.expected_interval_s)))) or DEFAULT_INTERVAL_S


def _view(gw: Gateway, now, min_interval: int) -> dict:
    return {**gateway_view(gw, now, min_interval), "key_prefix": gw.key_prefix, "created_at": iso(gw.created_at),
            "revoked_at": iso(gw.revoked_at)}


async def _get(db: AsyncSession, gateway_id: str) -> Gateway:
    gw = await db.scalar(select(Gateway).where(Gateway.gateway_id == gateway_id).with_for_update())
    if gw is None:
        raise ApiError(404, "gateway_not_found", f"Gateway {gateway_id} does not exist.")
    return gw


@router.get("/gateways")
async def list_gateways(user: User = Depends(admin_user), db: AsyncSession = Depends(get_db)):
    now = utcnow()
    mi = await _min_interval(db)
    rows = (await db.scalars(select(Gateway).order_by(Gateway.gateway_id))).all()
    return {"gateways": [_view(g, now, mi) for g in rows]}


@router.post("/gateways", status_code=201)
async def create_gateway(body: GatewayCreate, user: User = Depends(admin_user), db: AsyncSession = Depends(get_db)):
    key, key_hash, prefix = new_gateway_key()
    gw = Gateway(gateway_id=body.gateway_id, name=body.name, key_hash=key_hash, key_prefix=prefix, created_at=utcnow())
    db.add(gw)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise ApiError(409, "gateway_exists", f"Gateway {body.gateway_id} already exists.") from exc
    await audit.record(db, actor=user, entity_type="gateway", entity_id=gw.gateway_id, action="created",
                       after={"gateway_id": gw.gateway_id, "name": gw.name, "key_prefix": prefix})
    await db.commit()
    return {"gateway": _view(gw, utcnow(), await _min_interval(db)), "key": key,
            "key_note": "Copy this key now. It is shown only once; FloodFront stores only its hash."}


@router.post("/gateways/{gateway_id}/rotate-key")
async def rotate_key(gateway_id: str, user: User = Depends(admin_user), db: AsyncSession = Depends(get_db)):
    gw = await _get(db, gateway_id)
    key, key_hash, prefix = new_gateway_key()
    before = {"key_prefix": gw.key_prefix, "revoked_at": gw.revoked_at}
    gw.key_hash, gw.key_prefix, gw.revoked_at = key_hash, prefix, None
    await audit.record(db, actor=user, entity_type="gateway", entity_id=gw.gateway_id, action="key_rotated",
                       before=before, after={"key_prefix": prefix})
    await db.commit()
    return {"gateway": _view(gw, utcnow(), await _min_interval(db)), "key": key,
            "key_note": "Copy this key now. The old key stopped working."}


@router.post("/gateways/{gateway_id}/revoke")
async def revoke(gateway_id: str, user: User = Depends(admin_user), db: AsyncSession = Depends(get_db)):
    gw = await _get(db, gateway_id)
    if gw.revoked_at is None:
        gw.revoked_at = utcnow()
        await audit.record(db, actor=user, entity_type="gateway", entity_id=gw.gateway_id, action="revoked",
                           after={"revoked_at": gw.revoked_at})
        await db.commit()
    return {"gateway": _view(gw, utcnow(), await _min_interval(db))}
