"""FloodFront model API: JSON in, JSON out, no webpage.

A teammate's website backend calls this service. It never serves a page and
does not send CORS headers, so browsers cannot call it directly. Only a
server (the website's backend) that knows the access token can.

Start it (token required):
    set FLOODFRONT_API_TOKEN=some-long-random-secret
    python -m floodfront_api --port 8800

Endpoints (all need the header "Authorization: Bearer <token>"):
    GET  /v1/health  -> model status
    POST /v1/frame   -> water fraction (+ optional overlay) for one camera image
    POST /v1/review  -> rain for each site and the ranked review list

See API_GUIDE.md for request and response examples.
"""

import argparse
import base64
import binascii
from datetime import datetime, timedelta, timezone
from hmac import compare_digest
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import ipaddress
import json
import os
from pathlib import Path
import sys
from threading import Lock
from time import monotonic

from floodfront_camera.people import PeopleCounter
from floodfront_live.__main__ import add_people, draw_people
from floodfront_live.live import LiveWeather
from floodfront_live.weather import utc_now
from floodfront_risk import build_priorities
from floodfront_risk.engine import CAMERA_MAX_AGE, timestamp

ROOT = Path(__file__).resolve().parent.parent
MODEL_DIR = ROOT / "floodfront_camera" / "model"
MAX_BODY = {"/v1/frame": 4 * 1024 * 1024, "/v1/review": 256 * 1024}
DRAIN_LIMIT = 16 * 1024 * 1024  # larger bodies are not read; the connection is closed
MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_PIXELS = 4_000_000
MAX_SITES = 50
FRAMES_PER_SECOND = 2.0


class ApiError(ValueError):
    def __init__(self, message, status=HTTPStatus.BAD_REQUEST):
        super().__init__(message)
        self.status = status


class FloodFrontApi(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, token, flood_model_path=None):
        super().__init__(address, Handler)
        self.token = token
        self.weather = LiveWeather(flood_model_path)
        self.detector = None
        self.detector_lock = Lock()
        self.people = PeopleCounter(MODEL_DIR / "people")
        self.last_frame = 0.0
        self.rate_lock = Lock()

    def detector_for_use(self):
        from floodfront_camera.vision import WaterDetector
        if self.detector is None:
            self.detector = WaterDetector(MODEL_DIR)
        return self.detector

    def frame(self, payload):
        from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError

        with self.rate_lock:
            now = monotonic()
            if now - self.last_frame < 1 / FRAMES_PER_SECOND:
                raise ApiError("Too many frames; send at most 2 per second.", HTTPStatus.TOO_MANY_REQUESTS)
            self.last_frame = now

        site_id = payload.get("site_id")
        if not isinstance(site_id, str) or not site_id.strip():
            raise ApiError("site_id is required")
        captured_at = payload.get("captured_at")
        captured = timestamp(captured_at, "captured_at")
        now = datetime.now(timezone.utc)
        if captured > now + timedelta(minutes=1) or captured < now - CAMERA_MAX_AGE:
            raise ApiError("captured_at must be within the last 15 minutes, with a timezone")
        try:
            data = base64.b64decode(payload.get("image_base64") or "", validate=True)
        except (binascii.Error, TypeError) as error:
            raise ApiError("image_base64 must be base64 text") from error
        if not data or len(data) > MAX_IMAGE_BYTES:
            raise ApiError("Image must be between 1 byte and 2 MB", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        try:
            with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as source:
                if source.width * source.height > MAX_PIXELS:
                    raise ApiError("Image must be under 4 megapixels", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                image = ImageOps.exif_transpose(source).convert("RGB")
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as error:
            raise ApiError("Send a readable JPEG, PNG, or WebP image") from error

        width, height = image.size
        polygon = payload.get("road_polygon")
        if polygon is None:
            percent = payload.get("road_percent", 60)
            if isinstance(percent, bool) or not isinstance(percent, (int, float)) or not 10 <= percent <= 100:
                raise ApiError("road_percent must be a number from 10 to 100")
            top = int(height * (100 - percent) / 100)
            polygon = [(0, top), (width - 1, top), (width - 1, height - 1), (0, height - 1)]
        elif (not isinstance(polygon, list) or not 3 <= len(polygon) <= 64 or any(
                not isinstance(p, list) or len(p) != 2 or any(
                    isinstance(v, bool) or not isinstance(v, (int, float)) for v in p) for p in polygon)):
            raise ApiError("road_polygon must be a list of 3-64 [x, y] pixel pairs")

        with self.detector_lock:
            camera, mask = self.detector_for_use().predict(image, road_polygon=polygon)
            people = self.people.count(image, road_polygon=polygon)
        add_people(camera, people)
        camera["captured_at"] = captured.isoformat()
        result = {"site_id": site_id.strip(), "camera": camera, "people": people}
        if payload.get("include_overlay", True):
            pixels = image.copy()
            pixels.paste(Image.blend(image, Image.new("RGB", image.size, (23, 184, 249)), 0.58), mask=mask)
            draw = ImageDraw.Draw(pixels)
            draw.polygon([tuple(p) for p in polygon], outline=(255, 218, 122))
            draw_people(draw, people, width)
            pixels.thumbnail((1100, 750))
            with BytesIO() as buffer:
                pixels.save(buffer, format="JPEG", quality=85)
                result["overlay_jpeg_base64"] = base64.b64encode(buffer.getvalue()).decode("ascii")
        return result

    def review(self, payload):
        sites = payload.get("sites")
        if not isinstance(sites, list) or not 1 <= len(sites) <= MAX_SITES:
            raise ApiError(f"sites must be a list of 1 to {MAX_SITES} site objects")
        ids = [site.get("site_id") if isinstance(site, dict) else None for site in sites]
        if any(not isinstance(i, str) or not i.strip() for i in ids) or len(set(ids)) != len(ids):
            raise ApiError("Each site needs a unique, nonempty site_id")
        fetched = [self.weather.fetch_site(site, refresh=payload.get("refresh") is True) for site in sites]
        as_of = utc_now()
        records, extras = [], {}
        for site, got in zip(sites, fetched):
            record, gauges, forecast_error, rain = self.weather.site_record(site, got, as_of, site["site_id"], site["site_id"])
            records.append(record)
            extras[record["id"]] = {"rain_input": rain, "forecast_error": forecast_error,
                                    "gauge_status": gauges.get("status"), "gauge_selected": gauges.get("selected")}
        result = build_priorities({"mode": "live", "as_of": as_of.isoformat(), "sites": records},
                                  flood_model=self.weather.flood_model)
        for review in result["priorities"]:
            review.update(extras[review["site_id"]])
        result.update(self.weather.model_status())
        result["thresholds_note"] = (
            "Prototype rules: rain over 20 mm in the last or next hour, or water on at least 2% of the road area. "
            "Not validated against Hyderabad flood records. A person must confirm every review."
        )
        return result


class Handler(BaseHTTPRequestHandler):
    server_version = "FloodFrontAPI"
    sys_version = ""

    def log_message(self, format, *args):
        sys.stderr.write("%s %s\n" % (self.log_date_time_string(), format % args))

    def reply(self, payload, status=HTTPStatus.OK):
        body = json.dumps(payload).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            pass

    def authorized(self):
        header = self.headers.get("Authorization", "")
        return header.startswith("Bearer ") and compare_digest(header[7:].encode(), self.server.token.encode())

    def do_GET(self):
        if not self.authorized():
            self.reply({"error": "Missing or wrong access token"}, HTTPStatus.UNAUTHORIZED)
        elif self.path == "/v1/health":
            self.reply({"status": "ok", **self.server.weather.model_status(),
                        "people_counter": "installed" if self.server.people.available() else "not_installed"})
        else:
            self.reply({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def discard_body(self, length):
        """Read and drop a request body we will not use, so the client reliably
        receives our error reply instead of a reset connection."""
        if length > DRAIN_LIMIT:
            self.close_connection = True
            return
        remaining = length
        while remaining > 0:
            chunk = self.rfile.read(min(65536, remaining))
            if not chunk:
                break
            remaining -= len(chunk)

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.close_connection = True
            self.reply({"error": "Invalid Content-Length"}, HTTPStatus.BAD_REQUEST)
            return
        if not self.authorized():
            self.discard_body(length)
            self.reply({"error": "Missing or wrong access token"}, HTTPStatus.UNAUTHORIZED)
            return
        if self.path not in MAX_BODY:
            self.discard_body(length)
            self.reply({"error": "Not found"}, HTTPStatus.NOT_FOUND)
            return
        try:
            if length > MAX_BODY[self.path]:
                self.discard_body(length)
                raise ApiError("Request body is too large", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            if length <= 0:
                raise ApiError("Request body is empty")
            body = self.rfile.read(length)
            if self.headers.get_content_type() != "application/json":
                raise ApiError("Send JSON with Content-Type: application/json")
            payload = json.loads(body)
            if not isinstance(payload, dict):
                raise ApiError("Expected a JSON object")
            if self.path == "/v1/frame":
                self.reply(self.server.frame(payload))
            else:
                self.reply(self.server.review(payload))
        except ApiError as error:
            self.reply({"error": str(error)}, error.status)
        except (ValueError, KeyError, TypeError) as error:
            self.reply({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except (ImportError, OSError, RuntimeError) as error:
            print(f"FloodFront API error: {error}", file=sys.stderr)
            self.reply({"error": "Internal error; check the API window."}, HTTPStatus.INTERNAL_SERVER_ERROR)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1",
                        help="127.0.0.1 (default) when the website backend runs on this laptop")
    parser.add_argument("--port", type=int, default=8800)
    parser.add_argument("--risk-model", help="Optional flood-risk model JSON")
    args = parser.parse_args()
    token = os.environ.get("FLOODFRONT_API_TOKEN", "")
    if len(token) < 16:
        parser.exit(1, "Set FLOODFRONT_API_TOKEN to a secret of at least 16 characters first.\n")
    try:
        loopback = ipaddress.ip_address(args.host).is_loopback
    except ValueError:
        loopback = args.host == "localhost"
    if not loopback:
        print("WARNING: listening beyond this laptop over plain HTTP. Put HTTPS (a tunnel or reverse proxy) "
              "in front before using it across a network.", file=sys.stderr)
    server = FloodFrontApi((args.host, args.port), token, args.risk_model)
    print(f"FloodFront API ready at http://{args.host}:{server.server_address[1]} (Ctrl+C to stop)", flush=True)
    with server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
