"""The AI team's model service: ranked risk review and photo checks (model-service/API_GUIDE.md).

Replies below are test fixtures shaped like the service's documented replies; app code never sees them.
"""

from __future__ import annotations

import base64
from datetime import timedelta

import httpx
import pytest

from conftest import requires_db, run
from test_rain_hotspots import HEADER, _import

CSV = HEADER + "HS-1,Malakpet,area,17.3734,78.4986,,,GHMC list http://x | OSM\n" \
             + "HS-2,Jubilee Hills,area,17.4326,78.4071,,,GHMC list http://y | OSM\n"


def _site(site_id: str, name: str, rank: int, priority: str = "monitor", score: float | None = 0.13) -> dict:
    return {
        "rank": rank, "site_id": site_id, "name": name, "priority": priority,
        "action": "Keep monitoring the site.", "reasons": ["Available rainfall inputs did not cross the watch threshold."],
        "rain": {"status": "monitor", "method": "rain_rules", "last_hour_rain_mm": None,
                 "estimated_last_hour_rain_mm": 0.4, "last_180m_rain_mm": None, "estimated_last_180m_rain_mm": 1.1,
                 "next_hour_rain_mm": 2.0, "model_score": None, "reasons": []},
        "camera": {"status": "unavailable", "water_fraction": None},
        "flood_risk_model": {"status": "below_review_threshold", "ranking_score": score,
                             "score_kind": "uncalibrated_logistic_ranking_score"},
    }


def _review(sites: list[dict]) -> dict:
    return {"mode": "live", "as_of": "2026-11-30T07:00:00+00:00", "valid_through": "2026-11-30T08:00:00+00:00",
            "review_required": True, "flood_model_status": "loaded_weak_label_demo_model",
            "flood_model_provenance": {"training_rows": 1306}, "thresholds_note": "A person must confirm every review.",
            "priorities": sites}


class _Hub:
    def __init__(self):
        self.published: list[str] = []

    def publish(self, type_, data):
        self.published.append(type_)


def _configured(app):
    app.state.settings.model_service_url = "http://models.test"
    app.state.settings.model_service_token = "t" * 32


async def _review_call(app, handler):
    from app.services import model_service

    hub = _Hub()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        row = await model_service.run_review(app.state.sessionmaker, app.state.settings, hub, client=c)
    return row.id, hub.published


async def _review_fails(app, handler):
    from app.services import model_service

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        with pytest.raises(model_service.ModelServiceError) as info:
            await model_service.run_review(app.state.sessionmaker, app.state.settings, _Hub(), client=c)
    return info.value.code


def test_site_keys_match_the_models_training_ids():
    from app.services.model_service import site_key

    assert site_key("Jubilee Hills") == "hyd-jubilee-hills"
    assert site_key("LB Nagar") == "hyd-lb-nagar"
    assert site_key("Masab Tank ") == "hyd-masab-tank"


@requires_db
def test_review_sends_every_hotspot_and_stores_the_ranking(admin):
    _configured(admin.app)
    run(admin, _import, admin.app, CSV)
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        assert request.url.path == "/v1/review"
        assert request.headers["authorization"] == "Bearer " + "t" * 32
        sent.update(json.loads(request.content))
        return httpx.Response(200, json=_review([_site("hyd-malakpet", "Malakpet", 1, score=0.2),
                                                 _site("hyd-jubilee-hills", "Jubilee Hills", 2, score=None)]))

    _, published = run(admin, _review_call, admin.app, handler)
    assert published == ["model_review"]
    by_id = {s["site_id"]: s for s in sent["sites"]}
    assert by_id["hyd-malakpet"]["known_hotspot"] is True  # on the GHMC list the model was trained with
    assert by_id["hyd-malakpet"]["latitude"] == 17.3734
    assert "camera" not in by_id["hyd-malakpet"]

    out = admin.get("/api/v1/model/review").json()
    review = out["review"]
    assert review["flood_model_status"] == "loaded_weak_label_demo_model"
    assert [p["hotspot_id"] for p in review["priorities"]] == ["HS-1", "HS-2"]
    assert review["priorities"][1]["flood_risk_model"]["ranking_score"] is None  # missing stays missing
    assert admin.get("/api/v1/health").json()["model"]["state"] == "connected"


@requires_db
def test_a_reply_that_breaks_the_contract_is_an_error_not_data(admin):
    _configured(admin.app)
    run(admin, _import, admin.app, CSV)

    def wrong(request: httpx.Request) -> httpx.Response:
        bad = _site("hyd-malakpet", "Malakpet", 1, score=1.7)  # a ranking score must be 0..1
        return httpx.Response(200, json=_review([bad, _site("hyd-jubilee-hills", "Jubilee Hills", 2)]))

    assert run(admin, _review_fails, admin.app, wrong) == "MODEL_BAD_REPLY"
    assert admin.get("/api/v1/model/review").json()["review"] is None
    health = admin.get("/api/v1/health").json()["model"]
    assert health["state"] == "error" and health["reason"] == "MODEL_BAD_REPLY"

    def refused(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "Missing or wrong access token"})

    assert run(admin, _review_fails, admin.app, refused) == "MODEL_AUTH_FAILED"


@requires_db
def test_without_a_model_service_the_screens_say_not_connected(admin):
    admin.app.state.settings.model_service_url = None  # whatever the local .env says
    run(admin, _import, admin.app, CSV)
    out = admin.get("/api/v1/model/review").json()
    assert out["configured"] is False and out["review"] is None
    assert admin.get("/api/v1/health").json()["model"]["reason"] == "MODEL_NOT_CONFIGURED"
    r = admin.post("/api/v1/model/review")
    assert r.status_code == 503 and r.json()["error"] == "MODEL_NOT_CONFIGURED"
    photo = base64.b64encode(b"\xff\xd8\xff" + b"0" * 64).decode()
    r = admin.post("/api/v1/camera-checks", json={"image_base64": photo, "source": "upload"})
    assert r.status_code == 503 and r.json()["error"] == "MODEL_NOT_CONFIGURED"


async def _check(app, handler, source, captured_at):
    from app.models import Hotspot, User
    from app.services import model_service

    async with app.state.sessionmaker() as db:
        spot = await db.get(Hotspot, "HS-1")
        user = await db.get(User, 1)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        row, _ = await model_service.check_frame(
            app.state.sessionmaker, app.state.settings, _Hub(), image_base64="AAAA", hotspot=spot, source=source,
            captured_at=captured_at, road_percent=60, actor=user, client=c)
    return row.id


@requires_db
def test_a_camera_photo_feeds_the_next_review_but_an_upload_does_not(admin):
    from app.timeutil import utcnow

    _configured(admin.app)
    run(admin, _import, admin.app, CSV)

    def frame(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "site_id": "hyd-malakpet",
            "camera": {"model_version": "roadway-segformer-b0-v2", "status": "review_water_candidate",
                       "region": "road_polygon", "water_fraction": 0.39, "width": 512, "height": 384,
                       "people_count": 2, "people_in_road_area": 1, "captured_at": "2026-11-30T07:00:00+00:00"},
            "people": {"status": "ok", "model": "yolo26n-coco-onnx", "people_count": 2, "people_count_low": 1,
                       "people_count_high": 3, "people_in_road_area": 1, "boxes": []},
            "overlay_jpeg_base64": "AAAA"})

    run(admin, _check, admin.app, frame, "upload", None)
    checks = admin.get("/api/v1/camera-checks").json()["checks"]
    assert checks[0]["captured_at"] is None and checks[0]["people"]["count"] == 2
    sent = {}

    def review(request: httpx.Request) -> httpx.Response:
        import json

        sent.update({s["site_id"]: s for s in json.loads(request.content)["sites"]})
        return httpx.Response(200, json=_review([_site("hyd-malakpet", "Malakpet", 1, "water_evidence"),
                                                 _site("hyd-jubilee-hills", "Jubilee Hills", 2)]))

    run(admin, _review_call, admin.app, review)
    assert "camera" not in sent["hyd-malakpet"]  # an upload's taken time is unknown

    run(admin, _check, admin.app, frame, "camera", utcnow() - timedelta(minutes=2))
    run(admin, _review_call, admin.app, review)
    camera = sent["hyd-malakpet"]["camera"]
    assert camera["water_fraction"] == 0.39 and camera["people_in_road_area"] == 1
    events = admin.get("/api/v1/audit").json()["events"]
    assert any(e["entity_type"] == "camera_check" for e in events)


@requires_db
def test_a_wall_screen_cannot_read_model_detail(client):
    from conftest import add_user, login

    add_user(client, "wall1", "wall")
    login(client, "wall1")
    assert client.get("/api/v1/model/review").status_code == 403
    assert client.get("/api/v1/camera-checks").status_code == 403
    assert client.get("/api/v1/model/card").status_code == 403



async def _card(app, handler):
    from app.services import model_service

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        try:
            return await model_service.model_card(app.state.settings, client=c)
        except model_service.ModelServiceError as error:
            return error.code


def test_the_accuracy_page_shows_the_ai_teams_reports_unchanged(admin):
    _configured(admin.app)
    report = {"water_test": {"model_version": "roadway-segformer-b0-v2",
                             "roadway_test_split": {"images": 66, "water_recall": 0.9517661901217069}}}

    def ok(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/model-card"
        return httpx.Response(200, json=report)

    assert run(admin, _card, admin.app, ok) == report  # the numbers are passed through, never recomputed
    assert run(admin, _card, admin.app, lambda r: httpx.Response(200, json={})) == "MODEL_BAD_REPLY"


async def _storm(app, at):
    from app.services import simulation

    hub = _Hub()
    stored = await simulation.tick(app.state.sessionmaker, hub, at)
    return stored, hub.published


def test_the_simulated_storm_fills_the_screens_through_the_real_pipeline(admin):
    from datetime import datetime, timezone

    from app.services import simulation

    run(admin, _import, admin.app, CSV)
    at = datetime.now(timezone.utc)
    stored, published = run(admin, _storm, admin.app, at)
    assert stored == 2 and "reading" in published  # one SIM node per hotspot in this test's list
    assert run(admin, _storm, admin.app, at)[0] == 0  # the same moment twice is a duplicate, not new data
    nodes = {n["node_id"]: n for n in admin.get("/api/v1/nodes").json()["nodes"]}
    assert nodes["SIM-01"]["name"].startswith("SIM") and nodes["SIM-01"]["status"] == "online"
    assert admin.get("/api/v1/mode").json()["simulation"] is False  # the banner follows the setting

    # The storm is a fixed curve: heavy rain mid-cycle, none at the start, water after the rain.
    assert simulation.rain_rate(30 * 60) == simulation.PEAK_RAIN_MM_H and simulation.rain_rate(0) == 0
    assert simulation.water_level(55 * 60) == 1.0 and simulation.water_level(5 * 60) == 0.0


def test_overlay_history_and_demo_resources(admin):
    from datetime import datetime, timezone

    run(admin, _import, admin.app, CSV)
    run(admin, _storm, admin.app, datetime.now(timezone.utc))
    h = admin.get("/api/v1/history?minutes=60").json()
    assert {n["node_id"] for n in h["nodes"]} == {"SIM-01", "SIM-02"} and len(h["hotspots"]) == 2
    assert all(n["points"] and n["lat"] is not None for n in h["nodes"])

    # No team register yet: outside the demo there are no units, and the page says why.
    off = admin.get("/api/v1/resources").json()
    assert off["teams"] == [] and off["reason"] == "NO_TEAMS"
    admin.app.state.settings.simulation = True
    try:
        on = admin.get("/api/v1/resources").json()
    finally:
        admin.app.state.settings.simulation = False
    assert on["teams"] and all(t["origin"].startswith("exercise") for t in on["teams"])


def test_km_is_a_great_circle_distance():
    from app.api.situation import km

    assert abs(km((17.3850, 78.4867), (17.4401, 78.3489)) - 15.8) < 0.5  # Abids to Gachibowli, about 16 km


def test_overlay_history_and_demo_resources(admin):
    from datetime import datetime, timezone

    run(admin, _import, admin.app, CSV)
    run(admin, _storm, admin.app, datetime.now(timezone.utc))
    h = admin.get("/api/v1/history?minutes=60").json()
    assert h["nodes"] and all(n["points"] and n["lat"] is not None for n in h["nodes"])
    assert len(h["hotspots"]) >= len(h["nodes"])

    # No team register yet: outside the demo there are no units, and the page says why.
    off = admin.get("/api/v1/resources").json()
    assert off["teams"] == [] and off["reason"] == "NO_TEAMS"
    admin.app.state.settings.simulation = True
    try:
        on = admin.get("/api/v1/resources").json()
    finally:
        admin.app.state.settings.simulation = False
    assert on["teams"] and all(t["origin"].startswith("exercise") for t in on["teams"])


def test_km_is_a_great_circle_distance():
    from app.api.situation import km

    assert abs(km((17.3850, 78.4867), (17.4401, 78.3489)) - 15.8) < 0.5  # Abids to Gachibowli, about 16 km


def test_simulated_nodes_carry_the_kit_and_report_ph(admin):
    from datetime import datetime, timezone

    run(admin, _import, admin.app, CSV)
    run(admin, _storm, admin.app, datetime.now(timezone.utc))
    n = admin.get("/api/v1/nodes/SIM-01").json()["node"]
    assert "jsn_sr04t" in n["hardware"] and "ph_4502c" in n["hardware"]
    assert n["values"]["ph"]["unit"] == "pH" and n["values"]["ph"]["value"] is not None
    assert n["values"]["battery"]["reason"] == "NO_SENSOR"  # mains powered: no battery to report
