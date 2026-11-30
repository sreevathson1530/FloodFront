"""Hosted entry point for the FloodFront model API (uvicorn app:app, or a Vercel Python service).

Same endpoints, token check, limits and replies as `python -m floodfront_api` (the laptop launcher),
because it reuses that module's request logic unchanged; only the socket server is replaced.

Environment:
    FLOODFRONT_API_TOKEN   required, at least 16 characters; the dashboard backend sends it as a Bearer token
    FLOODFRONT_RISK_MODEL  flood-risk model JSON, relative to this folder. Default: the weak-label news
                           model. Set it empty to run without a flood-risk model.
"""

import json
import os
from hmac import compare_digest
from http import HTTPStatus
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from floodfront_api.__main__ import MAX_BODY, MODEL_DIR, ApiError, FloodFrontApi
from floodfront_camera.people import PeopleCounter
from floodfront_live.live import LiveWeather

ROOT = Path(__file__).resolve().parent
DEFAULT_RISK_MODEL = "floodfront_risk/weak_data/news_weak_flood_model.json"


class Engine:
    """FloodFrontApi's request handling without its HTTP server."""

    frame = FloodFrontApi.frame
    review = FloodFrontApi.review
    detector_for_use = FloodFrontApi.detector_for_use

    def __init__(self, risk_model: str | None):
        self.weather = LiveWeather(str(ROOT / risk_model) if risk_model else None)
        self.detector = None
        self.detector_lock = Lock()
        self.people = PeopleCounter(MODEL_DIR / "people")
        self.last_frame = 0.0
        self.rate_lock = Lock()


TOKEN = os.environ.get("FLOODFRONT_API_TOKEN", "")
engine = Engine(os.environ.get("FLOODFRONT_RISK_MODEL", DEFAULT_RISK_MODEL) or None)
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def reply(payload, status=HTTPStatus.OK):
    return JSONResponse(payload, status_code=int(status),
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


def authorized(request: Request) -> bool:
    header = request.headers.get("authorization", "")
    return len(TOKEN) >= 16 and header.startswith("Bearer ") and compare_digest(header[7:].encode(), TOKEN.encode())


@app.get("/v1/health")
async def health(request: Request):
    if not authorized(request):
        return reply({"error": "Missing or wrong access token"}, HTTPStatus.UNAUTHORIZED)
    return reply({"status": "ok", **engine.weather.model_status(),
                  "people_counter": "installed" if engine.people.available() else "not_installed"})


REPORTS = {
    "water_test": "outputs/camera-test-report.json",
    "hyderabad_photos": "outputs/hyderabad-photo-test.json",
    "water_model": "floodfront_camera/model/model_info.json",
    "people_model": "floodfront_camera/model/people/people_info.json",
}


def _report(path: str):
    try:
        return json.loads((ROOT / path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


@app.get("/v1/model-card")
async def model_card(request: Request):
    """The AI team's own test reports, as they wrote them, for the dashboard's Model accuracy page."""
    if not authorized(request):
        return reply({"error": "Missing or wrong access token"}, HTTPStatus.UNAUTHORIZED)
    out = {key: _report(path) for key, path in REPORTS.items()}
    if out["water_model"]:
        out["water_model"] = {k: out["water_model"].get(k) for k in ("version", "threshold", "input_width", "input_height")}
    if out["water_test"]:
        out["water_test"].get("roadway_test_split", {}).pop("worst_images", None)
    risk = os.environ.get("FLOODFRONT_RISK_MODEL", DEFAULT_RISK_MODEL)
    training = _report(risk.replace("_flood_model.json", "_training_report.json")) if risk else None
    out["flood_risk_test"] = None if training is None else {
        k: training.get(k) for k in ("data_kind", "training_rows", "training_flood_onsets", "test_rows",
                                     "test_flood_onsets", "unseen_test_site_ids", "label_quality_counts",
                                     "holdout", "warnings", "site_generalization_note")
    }
    return reply(out)


@app.post("/v1/frame")
@app.post("/v1/review")
async def post(request: Request):
    if not authorized(request):
        return reply({"error": "Missing or wrong access token"}, HTTPStatus.UNAUTHORIZED)
    path = request.url.path
    try:
        body = await request.body()
        if len(body) > MAX_BODY[path]:
            raise ApiError("Request body is too large", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        if not body:
            raise ApiError("Request body is empty")
        if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            raise ApiError("Send JSON with Content-Type: application/json")
        payload = json.loads(body)
        if not isinstance(payload, dict):
            raise ApiError("Expected a JSON object")
        handler = engine.frame if path == "/v1/frame" else engine.review
        return reply(await run_in_threadpool(handler, payload))
    except ApiError as error:
        return reply({"error": str(error)}, error.status)
    except (ValueError, KeyError, TypeError) as error:
        return reply({"error": str(error)}, HTTPStatus.BAD_REQUEST)
    except (ImportError, OSError, RuntimeError):
        return reply({"error": "Internal error in the model service."}, HTTPStatus.INTERNAL_SERVER_ERROR)
