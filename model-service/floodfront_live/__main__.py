"""Run the FloodFront test bench on this laptop."""

import argparse
import base64
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import sys
from threading import Lock, Timer
from urllib.parse import parse_qs, urlsplit
import webbrowser

from .live import LiveWeather
from .weather import utc_now

ROOT = Path(__file__).resolve().parent
MODEL_DIR = ROOT.parent / "floodfront_camera" / "model"
MAX_FRAME_BYTES = 8 * 1024 * 1024
MAX_FRAME_PIXELS = 8_000_000


class FrameInputError(ValueError):
    pass


class LiveDemo(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, handler, flood_model_path=None):
        super().__init__(address, handler)
        self.weather = LiveWeather(flood_model_path)
        self.detector = None
        self.detector_lock = Lock()
        from floodfront_camera.people import PeopleCounter
        self.people = PeopleCounter(MODEL_DIR / "people")

    def analyze_image(self, data, percent):
        from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError
        from floodfront_camera.vision import WaterDetector

        try:
            with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as source:
                if source.width * source.height > MAX_FRAME_PIXELS:
                    raise FrameInputError("Choose an image under 8 megapixels.")
                image = ImageOps.exif_transpose(source).convert("RGB")
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as error:
            raise FrameInputError("Choose a readable JPEG, PNG, or WebP image.") from error

        width, height = image.size
        top = int(height * (100 - percent) / 100)
        polygon = [(0, top), (width - 1, top), (width - 1, height - 1), (0, height - 1)]
        with self.detector_lock:
            if self.detector is None:
                self.detector = WaterDetector(MODEL_DIR)
            evidence, mask = self.detector.predict(image, road_polygon=polygon)
            people = self.people.count(image, road_polygon=polygon)
        add_people(evidence, people)

        pixels = image.copy()
        blue = Image.new("RGB", image.size, (23, 184, 249))
        pixels.paste(Image.blend(image, blue, 0.58), mask=mask)
        draw = ImageDraw.Draw(pixels)
        draw.line([(0, top), (width - 1, top)], fill=(255, 218, 122), width=2)
        draw_people(draw, people, width)
        pixels.thumbnail((1100, 750))
        with BytesIO() as buffer:
            pixels.save(buffer, format="JPEG", quality=85)
            overlay = base64.b64encode(buffer.getvalue()).decode("ascii")
        return {"camera": evidence, "people": people, "overlay": "data:image/jpeg;base64," + overlay}


def add_people(evidence, people):
    """Copy the person counts into the camera evidence the review engine reads."""
    if people.get("status") == "ok":
        evidence["people_count"] = people["people_count"]
        if "people_in_road_area" in people:
            evidence["people_in_road_area"] = people["people_in_road_area"]


def draw_people(draw, people, width):
    if people.get("status") != "ok":
        return
    line = max(2, width // 400)
    for x1, y1, x2, y2, _score in people["boxes"]:
        draw.rectangle([x1, y1, x2, y2], outline=(255, 140, 0), width=line)


class Routes(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        if args[1:2] not in {("200",), ("304",)}:
            super().log_message(format, *args)

    def local_request(self):
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        host = self.headers.get("Host")
        origin = self.headers.get("Origin")
        return host in hosts and (origin is None or origin == f"http://{host}")

    def send_bytes(self, payload, kind, status=HTTPStatus.OK):
        try:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(payload)
        except ConnectionError:
            pass

    def send_json(self, payload, status=HTTPStatus.OK):
        self.send_bytes(json.dumps(payload).encode("utf-8"), "application/json", status)

    def do_GET(self):
        if not self.local_request():
            self.send_json({"error": "Use the local FloodFront address."}, HTTPStatus.FORBIDDEN)
        elif self.path == "/":
            self.send_bytes((ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/health":
            self.send_json({"status": "ok"})
        else:
            self.send_json({"error": "Page unavailable."}, HTTPStatus.NOT_FOUND)

    def do_POST(self):
        if not self.local_request():
            self.send_json({"error": "Use the local FloodFront address."}, HTTPStatus.FORBIDDEN)
            return
        route = urlsplit(self.path)
        limits = {"/api/live": 16_000, "/api/frame": MAX_FRAME_BYTES}
        if route.path not in limits:
            self.send_json({"error": "Page unavailable."}, HTTPStatus.NOT_FOUND)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= limits[route.path]:
                raise ValueError("The input is empty or too large.")
            received_at = utc_now().isoformat()
            data = self.rfile.read(length)
            if len(data) != length:
                raise ValueError("The input ended early.")
            if route.path == "/api/live":
                if self.headers.get_content_type() != "application/json":
                    raise ValueError("Send the live inputs as JSON.")
                inputs = json.loads(data)
                if not isinstance(inputs, dict):
                    raise ValueError("Expected a JSON object.")
                self.send_json(self.server.weather.evaluate(inputs))
            else:
                percent = int(parse_qs(route.query).get("road_percent", ["60"])[0])
                if not 10 <= percent <= 100:
                    raise ValueError("Select a road area between 10 and 100 percent.")
                result = self.server.analyze_image(data, percent)
                result["camera"]["captured_at"] = received_at
                self.send_json(result)
        except (ValueError, KeyError, TypeError) as error:
            self.send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except ConnectionError:
            return
        except (ImportError, OSError, RuntimeError) as error:
            print(f"FloodFront could not process a request: {error}", file=sys.stderr)
            self.send_json(
                {"error": "FloodFront could not load a local dependency. Check the launcher window."},
                HTTPStatus.INTERNAL_SERVER_ERROR,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument(
        "--risk-model", help="Optional JSON model trained from verified flood outcomes",
    )
    args = parser.parse_args()
    try:
        server = LiveDemo(("127.0.0.1", args.port), Routes, args.risk_model)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Could not start FloodFront on port {args.port}: {error}\n")
    url = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"FloodFront is ready at {url}. Keep this window open. Press Ctrl+C to stop.", flush=True)
    if not args.no_browser:
        opener = Timer(0.3, webbrowser.open, args=(url,))
        opener.daemon = True
        opener.start()
    with server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
