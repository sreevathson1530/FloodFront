"""Client for the AI team's model service (model-service/ in this repo; contract in its API_GUIDE.md).

The dashboard reaches the models only through MODEL_SERVICE_URL, with the service's token. Unset or
unreachable means "Model not connected" on the model screens; nothing else changes (N1).

- run_review: every hotspot -> /v1/review -> one stored ModelReview (rain inputs, flood-risk ranking
  score, priority and reasons, exactly as the model service returned them).
- check_frame: one photo -> /v1/frame -> water fraction, people counts and an overlay image. Only the
  numbers are stored (CameraCheck); the photo and the overlay are not.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.models import CameraCheck, Hotspot, ModelReview, User
from app.schemas import model_api
from app.services import audit, integrations
from app.timeutil import iso, utcnow

log = logging.getLogger("floodfront.model")

KEEP_REVIEWS = timedelta(days=7)
CAMERA_FRESH = timedelta(minutes=14)  # the model service accepts camera results up to 15 minutes old
MAX_SITES = 50
TIMEOUTS = {"/v1/health": 10.0, "/v1/frame": 60.0, "/v1/review": 90.0, "/v1/model-card": 15.0}

# The flood-risk model's "known_hotspot" input means "on GHMC's list 'Major Water Logging Places (116)'".
# These are the places the AI team checked against that list when they trained the model
# (model-service/floodfront_risk/weak_data: news_events_2020_2026.json "listed_on_ghmc_116" and
# LISTED_ON_GHMC_116 in build_weak_dataset.py). Any other hotspot is sent as not listed, as in training.
GHMC_116_LISTED = frozenset({
    "Malakpet", "Champapet", "Saifabad", "Khairatabad", "Mehdipatnam", "Masab Tank", "Srinagar Colony",
    "KBR Park", "Vidyanagar", "Chandrayangutta", "Tank Bund", "Jubilee Hills", "Ameerpet", "Shaikpet",
})


class ModelServiceError(Exception):
    """A model-service call that gave no usable answer. `code` is a reason code the UI explains."""

    def __init__(self, code: str, message: str, status: int = 503):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def site_key(name: str) -> str:
    """The model's site ID for a place name, as in its training data ("Jubilee Hills" -> "hyd-jubilee-hills").
    Sites it was trained on get their learned adjustment; others use the shared model."""
    return "hyd-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


async def _call(settings: Settings, path: str, payload: dict[str, Any] | None = None,
                client: httpx.AsyncClient | None = None) -> Any:
    if not settings.model_service_url:
        raise ModelServiceError("MODEL_NOT_CONFIGURED", "MODEL_SERVICE_URL is not set.")
    if not settings.model_service_token:
        raise ModelServiceError("MODEL_NOT_CONFIGURED", "MODEL_SERVICE_TOKEN is not set.")
    url = settings.model_service_url.rstrip("/") + path
    headers = {"Authorization": f"Bearer {settings.model_service_token}", "User-Agent": settings.outbound_user_agent}
    own = client is None
    client = client or httpx.AsyncClient(timeout=TIMEOUTS[path])
    try:
        if payload is None:
            r = await client.get(url, headers=headers)
        else:
            r = await client.post(url, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise ModelServiceError("MODEL_TIMEOUT", f"The model service did not answer in {TIMEOUTS[path]:g} s.") from exc
    except httpx.HTTPError as exc:
        raise ModelServiceError("MODEL_UNREACHABLE", f"Can't reach the model service ({type(exc).__name__}).") from exc
    finally:
        if own:
            await client.aclose()
    try:
        body = r.json()
    except ValueError:
        body = None
    if r.status_code == 401:
        raise ModelServiceError("MODEL_AUTH_FAILED", "The model service refused the access token.")
    if r.status_code != 200:
        message = body.get("error") if isinstance(body, dict) else None
        status = 422 if r.status_code in (400, 413) else 429 if r.status_code == 429 else 502
        raise ModelServiceError("MODEL_REJECTED", message or f"The model service answered HTTP {r.status_code}.", status)
    if body is None:
        raise ModelServiceError("MODEL_BAD_REPLY", "The model service sent a reply that isn't JSON.", 502)
    return body


def _validate(schema: type[BaseModel], body: Any) -> Any:
    try:
        return schema.model_validate(body)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first.get("loc", []))
        raise ModelServiceError("MODEL_BAD_REPLY", f"The model service's reply doesn't match its contract: "
                                                   f"{where} {first.get('msg', '')}".strip(), 502) from exc


async def _note(sessionmaker: async_sessionmaker[AsyncSession], error: ModelServiceError | None) -> None:
    now = utcnow()
    async with sessionmaker() as db, db.begin():
        if error is None:
            await integrations.count_message(db, now, key=integrations.MODEL)
        else:
            await integrations.count_rejected(db, now, {"code": error.code, "message": error.message[:300]},
                                              key=integrations.MODEL)


async def health(settings: Settings, client: httpx.AsyncClient | None = None) -> model_api.Health:
    return _validate(model_api.Health, await _call(settings, "/v1/health", client=client))


async def model_card(settings: Settings, client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    """The AI team's own test reports (accuracy of each model), passed through as they wrote them."""
    body = await _call(settings, "/v1/model-card", client=client)
    if not isinstance(body, dict) or not any(body.get(k) for k in ("water_test", "flood_risk_test")):
        raise ModelServiceError("MODEL_BAD_REPLY", "The model service sent no test reports.", 502)
    return body


def _camera_input(check: CameraCheck) -> dict[str, Any]:
    out: dict[str, Any] = {
        "model_version": check.model_version, "status": check.status, "region": check.region,
        "water_fraction": check.water_fraction, "captured_at": iso(check.captured_at),
    }
    if check.people_count is not None:
        out["people_count"] = check.people_count
    if check.people_in_road_area is not None:
        out["people_in_road_area"] = check.people_in_road_area
    return out


async def run_review(sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, hub: Any, *,
                     trigger: str = "schedule", actor: User | None = None,
                     client: httpx.AsyncClient | None = None) -> ModelReview:
    """Ask the model service to rank every hotspot now, and store what it returned."""
    now = utcnow()
    async with sessionmaker() as db:
        spots = (await db.scalars(select(Hotspot).order_by(Hotspot.hotspot_id))).all()
        checks = (await db.scalars(
            select(CameraCheck).where(CameraCheck.source == "camera", CameraCheck.hotspot_id.is_not(None),
                                      CameraCheck.captured_at >= now - CAMERA_FRESH)
            .order_by(CameraCheck.captured_at.desc()))).all()
    latest: dict[str, CameraCheck] = {}
    for c in checks:
        latest.setdefault(c.hotspot_id, c)  # type: ignore[arg-type]
    if not spots:
        raise ModelServiceError("NO_HOTSPOTS", "No hotspots are imported yet.", 409)
    if len(spots) > MAX_SITES:
        raise ModelServiceError("MODEL_TOO_MANY_SITES", f"The model service ranks at most {MAX_SITES} sites at once.", 409)
    keys = {site_key(h.name): h for h in spots}
    if len(keys) != len(spots):
        raise ModelServiceError("MODEL_DUPLICATE_SITES", "Two hotspots have the same name.", 409)
    scenario: dict[str, dict[str, float]] = {}
    if settings.simulation:
        from app.services import simulation  # demo only

        async with sessionmaker() as db:
            scenario = await simulation.scenario_rain(db, now)
            await db.commit()
        trigger = "simulated"
    sites = []
    for key, h in keys.items():
        site: dict[str, Any] = {"site_id": key, "site_name": h.name, "latitude": h.lat, "longitude": h.lon,
                                "known_hotspot": h.name in GHMC_116_LISTED}
        if h.hotspot_id in scenario:
            site["scenario_rain"] = scenario[h.hotspot_id]
        if h.hotspot_id in latest:
            site["camera"] = _camera_input(latest[h.hotspot_id])
        sites.append(site)
    try:
        body = await _call(settings, "/v1/review", {"sites": sites}, client=client)
        review = _validate(model_api.Review, body)
        if {p.site_id for p in review.priorities} != set(keys):
            raise ModelServiceError("MODEL_BAD_REPLY", "The model service's review doesn't cover the sites it was sent.", 502)
    except ModelServiceError as error:
        await _note(sessionmaker, error)
        raise
    priorities = []
    for p in body["priorities"]:
        h = keys[p["site_id"]]
        priorities.append({**p, "hotspot_id": h.hotspot_id, "name": h.name, "known_hotspot": h.name in GHMC_116_LISTED})
    async with sessionmaker() as db, db.begin():
        row = ModelReview(
            received_at=utcnow(), as_of=datetime.fromisoformat(review.as_of),
            valid_through=datetime.fromisoformat(review.valid_through) if review.valid_through else None,
            trigger=trigger, flood_model_status=review.flood_model_status,
            flood_model_provenance=review.flood_model_provenance, thresholds_note=review.thresholds_note,
            priorities=priorities,
        )
        db.add(row)
        await db.execute(delete(ModelReview).where(ModelReview.received_at < now - KEEP_REVIEWS))
        await integrations.count_message(db, utcnow(), key=integrations.MODEL)
        if actor is not None:
            await db.flush()
            await audit.record(db, actor=actor, entity_type="model_review", entity_id=row.id, action="run",
                               note=f"Ranked {len(priorities)} hotspots ({review.flood_model_status}).")
    hub.publish("model_review", {"id": row.id, "as_of": review.as_of})
    return row


async def check_frame(sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, hub: Any, *,
                      image_base64: str, hotspot: Hotspot | None, source: str, captured_at: datetime | None,
                      road_percent: int, actor: User, client: httpx.AsyncClient | None = None) -> tuple[CameraCheck, dict]:
    """Send one photo to the model service. Returns the stored numbers and the model's full reply."""
    received = utcnow()
    payload = {
        "site_id": site_key(hotspot.name) if hotspot else "unassigned",
        # An uploaded photo's taken time is unknown: the service gets the time it arrived, and the photo
        # is stored without a taken time and never used in the risk review.
        "captured_at": iso(captured_at or received),
        "image_base64": image_base64, "road_percent": road_percent, "include_overlay": True,
    }
    try:
        body = await _call(settings, "/v1/frame", payload, client=client)
        frame = _validate(model_api.Frame, body)
    except ModelServiceError as error:
        if error.code != "MODEL_REJECTED":  # a bad photo is the user's problem, not the service's
            await _note(sessionmaker, error)
        raise
    cam, people = frame.camera, frame.people
    async with sessionmaker() as db, db.begin():
        row = CameraCheck(
            received_at=received, hotspot_id=hotspot.hotspot_id if hotspot else None, source=source,
            captured_at=captured_at, road_percent=road_percent, model_version=cam.model_version,
            status=cam.status, region=cam.region, water_fraction=cam.water_fraction,
            image_width=cam.width, image_height=cam.height, people_status=people.status, people_model=people.model,
            people_count=people.people_count, people_count_low=people.people_count_low,
            people_count_high=people.people_count_high, people_in_road_area=people.people_in_road_area,
            created_by=actor.id, origin=f"manual:{actor.id}",
        )
        db.add(row)
        await integrations.count_message(db, utcnow(), key=integrations.MODEL)
        await db.flush()
        await audit.record(db, actor=actor, entity_type="camera_check", entity_id=row.id, action="created",
                           after={"hotspot_id": row.hotspot_id, "source": source, "water_fraction": row.water_fraction,
                                  "people_count": row.people_count, "model_version": row.model_version})
    hub.publish("camera_check", {"id": row.id, "hotspot_id": row.hotspot_id})
    return row, body
