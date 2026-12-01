"""Model results: the ranked risk review for every hotspot, and photo checks (water + people)."""

from __future__ import annotations

import base64
import binascii
from datetime import datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# Console accounts only: a wall screen is a lower-trust kiosk and gets no model detail or error text.
from app.api.deps import ApiError, console_user
from app.db import get_db
from app.models import CameraCheck, Hotspot, ModelReview, User
from app.services import integrations, model_service
from app.services.model_service import ModelServiceError
from app.timeutil import iso, utcnow

router = APIRouter(tags=["model"])

MAX_IMAGE_B64 = 2_800_000  # the model service takes images up to 2 MB


def _raise(error: ModelServiceError) -> None:
    raise ApiError(error.status, error.code, error.message) from error


def review_view(row: ModelReview | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "id": row.id, "received_at": iso(row.received_at), "as_of": iso(row.as_of),
        "valid_through": iso(row.valid_through), "trigger": row.trigger,
        "flood_model_status": row.flood_model_status, "flood_model_provenance": row.flood_model_provenance,
        "thresholds_note": row.thresholds_note, "priorities": row.priorities,
    }


def check_view(c: CameraCheck, name: str | None) -> dict[str, Any]:
    return {
        "id": c.id, "received_at": iso(c.received_at), "hotspot_id": c.hotspot_id, "hotspot_name": name,
        "source": c.source, "captured_at": iso(c.captured_at), "road_percent": c.road_percent,
        "model_version": c.model_version, "status": c.status, "region": c.region,
        "water_fraction": c.water_fraction, "image_size": [c.image_width, c.image_height] if c.image_width else None,
        "people": {"status": c.people_status, "model": c.people_model, "count": c.people_count,
                   "count_low": c.people_count_low, "count_high": c.people_count_high,
                   "in_road_area": c.people_in_road_area},
        "origin": c.origin,
    }


@router.get("/model/review")
async def latest_review(request: Request, user: User = Depends(console_user), db: AsyncSession = Depends(get_db)):
    settings = request.app.state.settings
    row = await db.scalar(select(ModelReview).order_by(ModelReview.received_at.desc()).limit(1))
    status = await integrations.get_row(db, integrations.MODEL)
    return {
        "server_now": iso(utcnow()),
        "configured": bool(settings.model_service_url and settings.model_service_token),
        "refresh_s": settings.model_review_s,
        "last_error": (status.last_errors or [None])[0] if status else None,
        "review": review_view(row),
    }


@router.post("/model/review")
async def run_review(request: Request, user: User = Depends(console_user)):
    app = request.app
    try:
        row = await model_service.run_review(app.state.sessionmaker, app.state.settings, app.state.hub,
                                             trigger="manual", actor=user)
    except ModelServiceError as error:
        _raise(error)
    return {"review": review_view(row)}


@router.get("/model/health")
async def model_health(request: Request, user: User = Depends(console_user)):
    try:
        h = await model_service.health(request.app.state.settings)
    except ModelServiceError as error:
        _raise(error)
    return {"checked_at": iso(utcnow()), **h.model_dump()}


@router.get("/model/card")
async def model_card(request: Request, user: User = Depends(console_user)):
    """How well each model did in the AI team's own tests (their report files, unchanged)."""
    try:
        card = await model_service.model_card(request.app.state.settings)
    except ModelServiceError as error:
        _raise(error)
    return {"fetched_at": iso(utcnow()), **card}


class CameraCheckIn(BaseModel):
    image_base64: str = Field(min_length=16, max_length=MAX_IMAGE_B64)
    hotspot_id: str | None = Field(default=None, max_length=32)
    # camera: taken in the page just now (its time is known). upload: a file, taken time unknown.
    source: Literal["camera", "upload"]
    captured_at: datetime | None = None
    road_percent: int = Field(default=60, ge=10, le=100)


@router.post("/camera-checks")
async def create_check(body: CameraCheckIn, request: Request, user: User = Depends(console_user),
                       db: AsyncSession = Depends(get_db)):
    try:
        base64.b64decode(body.image_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ApiError(422, "invalid_image", "The photo must be base64 JPEG, PNG or WebP data.") from exc
    hotspot = None
    if body.hotspot_id:
        hotspot = await db.get(Hotspot, body.hotspot_id)
        if hotspot is None:
            raise ApiError(404, "not_found", f"No hotspot {body.hotspot_id}.")
    captured_at = None
    if body.source == "camera":
        now = utcnow()
        if body.captured_at is None or body.captured_at.tzinfo is None:
            raise ApiError(422, "invalid_request", "A camera photo needs captured_at with a timezone.")
        if not now - timedelta(minutes=14) <= body.captured_at <= now + timedelta(minutes=1):
            raise ApiError(422, "stale_photo", "The camera photo must be from the last 14 minutes.")
        captured_at = body.captured_at
    app = request.app
    try:
        row, reply = await model_service.check_frame(
            app.state.sessionmaker, app.state.settings, app.state.hub, image_base64=body.image_base64,
            hotspot=hotspot, source=body.source, captured_at=captured_at, road_percent=body.road_percent, actor=user)
    except ModelServiceError as error:
        _raise(error)
    return {
        "check": check_view(row, hotspot.name if hotspot else None),
        # Shown once and not stored: the photo with water in blue and people boxed in orange.
        "overlay_jpeg_base64": reply.get("overlay_jpeg_base64"),
        "people_boxes": (reply.get("people") or {}).get("boxes", []),
    }


@router.get("/camera-checks")
async def list_checks(limit: int = Query(30, ge=1, le=200), user: User = Depends(console_user),
                      db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(CameraCheck, Hotspot.name)
                             .outerjoin(Hotspot, Hotspot.hotspot_id == CameraCheck.hotspot_id)
                             .order_by(CameraCheck.received_at.desc()).limit(limit))).all()
    return {"server_now": iso(utcnow()), "checks": [check_view(c, name) for c, name in rows]}
