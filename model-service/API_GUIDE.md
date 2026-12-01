# FloodFront model API: guide for the website team

FloodFront runs as a **model service**. Your website does the screens; your
backend sends data to this API and shows what comes back. The browser never
talks to the API directly. Only your backend does, using a secret token.

~~~
camera page (your site, HTTPS)
   -> your backend            (checks your users, keeps the token secret)
      -> FloodFront API       (water detector + rain + ranking)
      <- JSON results
   <- your dashboard shows water %, overlay, ranked sites
~~~

## Start the API

On the laptop that has this folder, double-click
`outputs\Run-FloodFront-API.cmd`. The window prints the **access token** (it is
also saved in `outputs\api-token.txt`) and the address
`http://127.0.0.1:8800`.

- **Backend on the same laptop (simplest for the hackathon):** call
  `http://127.0.0.1:8800`. Nothing else is needed.
- **Backend on another computer:** do not just open the port. Put HTTPS in front
  with a tunnel (for example Cloudflare Tunnel or Tailscale Funnel pointing at
  `127.0.0.1:8800`) and call the HTTPS address it gives you.
- Optional model: `Run-FloodFront-API.cmd --risk-model floodfront_risk\weak_data\news_weak_flood_model.json`
  (or the simulated one). Responses then name the model kind; show that label.

Every request needs this header:

~~~
Authorization: Bearer <token>
~~~

## 1. Health check

`GET /v1/health`

~~~json
{"status": "ok", "flood_model_status": "no_historical_model_configured", "flood_model_provenance": null}
~~~

## 2. Check one camera frame

`POST /v1/frame` with JSON:

| Field | Required | Meaning |
| --- | --- | --- |
| `site_id` | yes | Stable ID of the place, e.g. `hyd-ameerpet` |
| `captured_at` | yes | When the camera took the frame, ISO 8601 with timezone, within the last 15 minutes |
| `image_base64` | yes | JPEG/PNG/WebP bytes in base64, max 2 MB and 4 megapixels |
| `road_percent` | no | Use the bottom N% of the image as the road (10-100, default 60) |
| `road_polygon` | no | Instead of road_percent: list of `[x, y]` pixel points around the road |
| `include_overlay` | no | `true` (default) returns the blue overlay image |

Limit: 2 frames per second. A JPEG at about 960 px wide is plenty.

Response:

~~~json
{
  "site_id": "hyd-ameerpet",
  "camera": {
    "model_version": "roadway-segformer-b0-v2",
    "status": "review_water_candidate",
    "region": "road_polygon",
    "water_fraction": 0.3895,
    "captured_at": "2026-11-29T16:45:02+00:00"
  },
  "overlay_jpeg_base64": "/9j/4AAQ..."
}
~~~

Show the overlay with `<img src="data:image/jpeg;base64,...">`. Keep the
`camera` object: you send it back in the review call.

**People count (NEXTRAF YOLO26n).** When the people model is installed, the
response also has a `people` object, and `camera` gains `people_count` and
`people_in_road_area`. People are drawn as orange boxes on the overlay.

~~~json
"people": {
  "status": "ok", "model": "yolo26n-coco-onnx",
  "people_count": 3, "people_count_low": 2, "people_count_high": 4,
  "people_in_road_area": 2, "confidence_threshold": 0.4,
  "boxes": [[x1, y1, x2, y2, score], "..."]
}
~~~

`people_count_low` / `people_count_high` come from a stricter / looser threshold.
They show how sensitive the count is, not a statistical range. A person is "in
the road area" when the bottom of their box (their feet) is inside it. Without
the model: `"people": {"status": "not_installed", "people_count": null}`.
`GET /v1/health` reports `people_counter: installed | not_installed`.

## 3. Get the ranked review list

`POST /v1/review` with JSON:

~~~json
{
  "sites": [
    {"site_id": "hyd-ameerpet", "site_name": "Ameerpet", "latitude": 17.4487, "longitude": 78.4515,
     "known_hotspot": true, "camera": { "...": "camera object from /v1/frame" }},
    {"site_id": "hyd-shaikpet", "site_name": "Shaikpet", "latitude": 17.4035, "longitude": 78.4091,
     "known_hotspot": true}
  ]
}
~~~

`known_hotspot`: `true`/`false` only if checked against the official list,
otherwise `null`. `station_id` (Telangana gauge ID) is optional. Up to 50 sites.

Response (shortened):

~~~json
{
  "as_of": "2026-11-29T16:45:10+00:00",
  "review_required": true,
  "flood_model_status": "no_historical_model_configured",
  "priorities": [
    {"rank": 1, "site_id": "hyd-ameerpet", "priority": "water_evidence",
     "action": "Review the current road image and confirm conditions.",
     "reasons": ["The camera marked 39.0% of the selected area as water."],
     "rain": {"estimated_last_hour_rain_mm": 0.0, "next_hour_rain_mm": 0.0, "...": "..."},
     "flood_risk_model": {"status": "not_configured", "ranking_score": null}},
    {"rank": 2, "site_id": "hyd-shaikpet", "priority": "monitor", "...": "..."}
  ],
  "thresholds_note": "Prototype rules: ... A person must confirm every review."
}
~~~

`priority` values, most urgent first: `water_evidence`, `model_watch`,
`weather_watch`, `check_inputs`, `monitor`. Among `water_evidence` sites, the
ones with more people in the road area come first, then more water.

## Rules for the dashboard

- Show `thresholds_note` and say a person must confirm.
- Never show `ranking_score` as a percentage. It is a ranking score.
- If `flood_model_status` is `loaded_weak_label_demo_model` or
  `loaded_simulated_pipeline_model`, show that label next to any score.

## Errors

`401` wrong or missing token, `400` bad input (message in `error`), `413` too
large, `429` more than 2 frames per second.

## Example: Python backend

~~~python
import base64, requests
from datetime import datetime, timezone

API = "http://127.0.0.1:8800"
HEADERS = {"Authorization": "Bearer " + open("api-token.txt").read().strip()}

def check_frame(jpeg_bytes, site_id):
    body = {"site_id": site_id, "captured_at": datetime.now(timezone.utc).isoformat(),
            "image_base64": base64.b64encode(jpeg_bytes).decode(), "road_percent": 60}
    return requests.post(f"{API}/v1/frame", json=body, headers=HEADERS, timeout=30).json()

frame = check_frame(open("road.jpg", "rb").read(), "hyd-ameerpet")
review = requests.post(f"{API}/v1/review", headers=HEADERS, timeout=60, json={"sites": [
    {"site_id": "hyd-ameerpet", "latitude": 17.4487, "longitude": 78.4515,
     "known_hotspot": True, "camera": frame["camera"]},
]}).json()
print(review["priorities"][0]["priority"])
~~~

## Example: Node.js backend (Express)

~~~javascript
const API = "http://127.0.0.1:8800";
const headers = { "Content-Type": "application/json", Authorization: "Bearer " + process.env.FLOODFRONT_TOKEN };

app.post("/frame", express.json({ limit: "4mb" }), async (req, res) => {
  // req.body.image is the base64 JPEG your camera page sent (canvas.toDataURL, prefix removed)
  const r = await fetch(API + "/v1/frame", { method: "POST", headers, body: JSON.stringify({
    site_id: req.body.site_id, captured_at: new Date().toISOString(),
    image_base64: req.body.image, road_percent: 60 }) });
  res.status(r.status).json(await r.json());
});
~~~

Your camera page needs HTTPS (or localhost) for the browser to allow the camera.
