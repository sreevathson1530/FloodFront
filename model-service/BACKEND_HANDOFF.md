# FloodFront backend handoff

This file is for the developer (and their AI assistant) who connects a website
to FloodFront. Read it top to bottom once. Everything here was checked against
the code in this folder on 2026-11-30: 48 unit tests, 63-67 end-to-end API checks
(with and without the optional models), every launcher, and a clean install
from requirements.txt all passed.

---

## 1. What FloodFront is

FloodFront is a **model service** for Hyderabad road-flood monitoring. Your
website is the frontend. FloodFront has no user interface of its own except a
stand-alone test page.

It does four things:

| Part | What it does | How good it is |
| --- | --- | --- |
| **Camera water detector** | Marks every water pixel in a road photo and reports the fraction of the chosen road area that is water | Trained. On 66 held-out public flood photos: water IoU 91.8%, precision 96.3%, recall 95.2%. Flagged water in 17 of 22 real 2026 Hyderabad report photos; all 5 misses were dark night-time videos. No false water on 9 dry roads. About 0.2 s per frame on a laptop CPU |
| **Rainfall watch** | Fetches live rain for each site (Open-Meteo model estimate + forecast, optional Telangana gauge) | Rule-based: more than 20 mm in the last or next hour. **Prototype threshold, not validated** |
| **People counter (NEXTRAF)** | Counts people in each frame and how many stand in the road area (feet inside it) | Pretrained YOLO26n (COCO), converted to ONNX. Gave the same counts as the teammate's NEXTRAF model on 25/25 frames. About 30-50 ms per frame. People-count accuracy itself has **not** been measured |
| **Review ranking** | Combines camera + rain (+ an optional score model) and returns the sites in "check first" order. Sites with people standing in road water come first | Rules, explained in every result's `reasons` |

**What it does NOT do (never claim these in the UI):**

- It does **not** predict Hyderabad floods with known accuracy. No verified
  flood-start records exist yet. Optional "next-hour" models are weak-label or
  simulated demos only (section 8).
- The water numbers above are **pixel** scores on public photos, not
  flood-prediction accuracy.
- Weather-model rain missed every one of 57 reported Hyderabad floods from
  2020-2026 (it never crossed 20 mm). That is why the camera leads.
- People counts are a detector's estimate: crowds are undercounted, and small
  or distant people and night images are weak spots (section 9).
- A person must confirm every review. The API says so in `thresholds_note`.

---

## 2. Folder map

```
BACKEND_HANDOFF.md      <- this file (start here)
API_GUIDE.md            short human guide to the same API
README.md               project overview, test page, data and model notes
INTEGRATION.md          security plan for cameras on other machines
HANDOFF.md              using the Python library directly (no HTTP)
requirements.txt        numpy, Pillow, onnxruntime (pinned)
floodfront_api/         THE MODEL API (token-protected JSON, no webpage)
floodfront_camera/      water model (ONNX + model_info.json + NVIDIA licence),
                        people model in model/people/ (YOLO26n ONNX + people_info.json + licence notes)
floodfront_risk/        ranking rules, optional next-hour model + training code, demo datasets
floodfront_live/        stand-alone test page (127.0.0.1:8765) + weather fetchers
tests/                  48 automatic tests (python -m unittest discover -s tests)
outputs/                Windows launchers (.cmd), demo script, test reports, study notes
tools/camera_eval.py    re-runs the camera benchmark (needs the public dataset ZIP)
```

---

## 3. Setup (once)

Requires **Python 3.12** and internet access for live rain. Windows example:

```powershell
cd FloodFront
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

macOS/Linux: `python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt`.
Both models run on the CPU with the same three libraries; there's no PyTorch.
The package is about 24 MB zipped, and the Python libraries add about 120 MB.
Measured on a laptop with a 1.4-megapixel photo: water model about 0.15 s plus
people model about 0.05 s per frame. The water model alone peaked at about
450 MB of memory; expect a little more with both loaded.

---

## 4. Start the API

**Windows, easiest:** double-click `outputs\Run-FloodFront-API.cmd`. On first
run it creates a secret token in `outputs\api-token.txt`, prints it, and
listens on `http://127.0.0.1:8800`.

**Any OS:**

```bash
export FLOODFRONT_API_TOKEN="a-long-random-secret-at-least-16-chars"   # PowerShell: $env:FLOODFRONT_API_TOKEN="..."
python -m floodfront_api --port 8800
# optional: --risk-model floodfront_risk/weak_data/news_weak_flood_model.json
```

The API refuses to start without a token of at least 16 characters.

**Where it can run:**

- **Same machine as your backend (recommended for the hackathon):** call
  `http://127.0.0.1:8800`.
- **Different machine:** keep it on 127.0.0.1 and put an HTTPS tunnel or
  reverse proxy in front (for example Cloudflare Tunnel or Tailscale Funnel).
  Then call the HTTPS address. `--host 0.0.0.0` works but sends the token in
  plain HTTP, so only use it with HTTPS in front.

---

## 5. How a website uses it

```
camera page (browser, HTTPS)  --frame-->  your backend  --POST /v1/frame-->  FloodFront
dashboard (browser)  <--JSON--  your backend  <--POST /v1/review--  FloodFront
```

1. Your camera page captures a JPEG (canvas `toBlob`/`toDataURL`, about 960 px
   wide, every 2-5 seconds) and sends it to **your** backend. Browsers only
   allow camera access on HTTPS or localhost pages.
2. Your backend calls `POST /v1/frame` and stores the returned `camera` object
   per site (keep only the latest; it is valid for 15 minutes).
3. Every 30-90 seconds, or when the dashboard asks, your backend calls
   `POST /v1/review` with all sites and their latest `camera` objects.
4. Your dashboard shows `priorities` in order, with `reasons`, the overlay image
   and `thresholds_note`.

**Never** call FloodFront from browser JavaScript and never put the token in the
frontend. The API sends no CORS headers on purpose.

---

## 6. Endpoint reference

Every request needs `Authorization: Bearer <token>`. POST bodies are JSON with
`Content-Type: application/json`.

### GET /v1/health

```json
{"status": "ok", "flood_model_status": "no_historical_model_configured",
 "flood_model_provenance": null, "people_counter": "installed"}
```

### POST /v1/frame: one camera image

Request:

| Field | Type | Required | Rule |
| --- | --- | --- | --- |
| `site_id` | string | yes | Stable ID, e.g. `hyd-ameerpet`. Use the same ID in `/v1/review` |
| `captured_at` | string | yes | ISO 8601 **with timezone**, not in the future, at most 15 minutes old |
| `image_base64` | string | yes | Base64 of a JPEG/PNG/WebP file (no `data:` prefix), at most 2 MB and 4 megapixels |
| `road_percent` | number | no | 10-100, default 60. The bottom N% of the image is treated as the road |
| `road_polygon` | array | no | Instead of `road_percent`: 3-64 `[x, y]` pixel points around the road |
| `include_overlay` | bool | no | Default `true`; `false` skips the overlay to save bandwidth |

Response 200 (real output for a 2026 Madhapur flood photo):

```json
{
  "site_id": "hyd-madhapur",
  "camera": {
    "model_version": "roadway-segformer-b0-v2",
    "status": "review_water_candidate",
    "region": "road_polygon",
    "water_fraction": 0.619653,
    "water_pixels": 162121,
    "region_pixels": 261632,
    "width": 511,
    "height": 852,
    "people_count": 3,
    "people_in_road_area": 3,
    "captured_at": "2026-11-29T18:32:51.403657+00:00"
  },
  "people": {
    "status": "ok",
    "model": "yolo26n-coco-onnx",
    "people_count": 3,
    "people_count_low": 3,
    "people_count_high": 4,
    "people_in_road_area": 3,
    "confidence_threshold": 0.4,
    "boxes": [[360.2, 399.9, 474.7, 634.3, 0.871], [226.1, 422.1, 302.4, 564.9, 0.748], [317.6, 404.0, 374.2, 538.1, 0.71]]
  },
  "overlay_jpeg_base64": "/9j/4AAQSkZJRgABAQAA..."
}
```

- `water_fraction`: 0-1, the share of the road area marked as water. The
  review flags a site at **0.02 (2%) or more**.
- `camera.status`: `review_water_candidate` if any water pixel was found, else
  `no_water_pixels_detected`.
- `overlay_jpeg_base64`: JPEG with water in blue, the road area outlined in
  yellow and people in orange boxes, shrunk to fit within 1100 x 750 pixels.
  Show it with `<img src="data:image/jpeg;base64,...">`.
- `people.people_count`: people detected at confidence 0.4 or more.
  `people_count_low` / `people_count_high` recount at 0.6 / 0.2. This shows how
  sensitive the count is; it is not a statistical range.
- `people.people_in_road_area`: people whose box bottom (feet) is inside the
  road area. `boxes` are `[x1, y1, x2, y2, score]` in original image pixels.
- If the people model files are missing, `people` is
  `{"status": "not_installed", "people_count": null}` and the water part is unchanged.
- Pass the whole `camera` object unchanged into `/v1/review`.

### POST /v1/review: rank sites

Request:

```json
{
  "sites": [
    {"site_id": "hyd-ameerpet", "site_name": "Ameerpet", "latitude": 17.4487, "longitude": 78.4515,
     "known_hotspot": true, "station_id": null, "camera": { "...": "camera object from /v1/frame" }},
    {"site_id": "hyd-shaikpet", "site_name": "Shaikpet", "latitude": 17.4058, "longitude": 78.4007,
     "known_hotspot": true}
  ],
  "refresh": false
}
```

| Site field | Required | Meaning |
| --- | --- | --- |
| `site_id` | yes | Unique per request |
| `latitude`, `longitude` | yes | Decimal degrees, used for live rain |
| `site_name` | no | Display name (defaults to `site_id`) |
| `known_hotspot` | no | `true`/`false` only after checking the official GHMC/HYDRAA list, otherwise `null` |
| `station_id` | no | Telangana gauge ID (string, the "Aws Id" in the TGDPS report at tgdps.telangana.gov.in/liveghmcrain.jsp) for measured rain. The report only lists stations with readings, so `gauge_selected` can be `null` at times; rain then comes from Open-Meteo |
| `camera` | no | Latest `camera` object from `/v1/frame` (omit if none in the last 15 minutes) |

Up to 50 sites. `refresh: true` forces new weather data (it is otherwise cached
for 90 seconds per location). Rain fetching takes 1-3 seconds per new location.

Response 200 (real output, one site shortened):

```json
{
  "mode": "live",
  "as_of": "2026-11-29T18:15:58.905856+00:00",
  "valid_through": "2026-11-29T19:15:58.905856+00:00",
  "review_required": true,
  "priorities": [
    {
      "rank": 1,
      "site_id": "hyd-ameerpet",
      "name": "Ameerpet",
      "priority": "water_evidence",
      "action": "Review the current road image and confirm conditions.",
      "reasons": ["The camera marked 39.0% of the selected area as water.",
                  "Available rainfall inputs did not cross the watch threshold."],
      "camera": {"status": "water_for_review", "water_fraction": 0.3895,
                 "captured_at": "2026-11-29T18:15:57.238628+00:00"},
      "rain": {"status": "monitor", "method": "rain_rules",
               "last_hour_rain_mm": null, "estimated_last_hour_rain_mm": 0.0,
               "last_180m_rain_mm": null, "estimated_last_180m_rain_mm": 0.0,
               "next_hour_rain_mm": 0.0, "model_score": null, "reasons": ["..."]},
      "flood_risk_model": {"status": "not_configured", "ranking_score": null,
                           "score_kind": "uncalibrated_logistic_ranking_score"},
      "rain_input": {"forecast": {"valid_from": "...", "valid_through": "...", "rain_mm": 0.0, "fetched_at": "..."},
                     "estimated_recent": {"through": "...", "last_60m_mm": 0.0, "last_180m_mm": 0.0, "fetched_at": "..."}},
      "forecast_error": null,
      "gauge_status": "current",
      "gauge_selected": null
    }
  ],
  "flood_model_status": "no_historical_model_configured",
  "flood_model_provenance": null,
  "thresholds_note": "Prototype rules: rain over 20 mm in the last or next hour, or water on at least 2% of the road area. Not validated against Hyderabad flood records. A person must confirm every review."
}
```

**`priority` values, most urgent first:**

| Value | Show as | When |
| --- | --- | --- |
| `water_evidence` | Review camera evidence | Fresh frame with water on at least 2% of the road area |
| `model_watch` | Model review | A loaded next-hour model scored 0.5 or more |
| `weather_watch` | Rainfall watch | More than 20 mm in the last or next hour |
| `check_inputs` | Check inputs | Rain data missing, or camera without a road area |
| `monitor` | Keep monitoring | Nothing crossed a threshold |

Ties are broken by people in the road area (if counted), then water fraction,
then model score, then rain.

`camera.status` in a review can be `water_for_review`,
`below_review_threshold`, `needs_road_region`, `stale_or_future` (older than 15
minutes) or `unavailable`. `rain.status` can be `elevated`, `monitor` or
`insufficient_data`. `flood_risk_model.status` can be `not_configured`,
`insufficient_data` (lists `missing_inputs`), `flag_for_review` or
`below_review_threshold`.

### Errors

Every error is `{"error": "<plain message>"}`.

| Code | Meaning |
| --- | --- |
| 400 | Bad input (missing field, stale `captured_at`, unreadable image, bad polygon, duplicate `site_id`, not JSON) |
| 401 | Missing or wrong token |
| 404 | Unknown path |
| 413 | Body over 4 MB (`/v1/frame`) or 256 KB (`/v1/review`), or image over 2 MB / 4 megapixels |
| 429 | More than 2 frames per second (all cameras share this limit) |
| 500 | Internal problem; the API window shows the cause |

---

## 7. Copy-paste clients

**Python backend:**

```python
import base64, requests
from datetime import datetime, timezone

API = "http://127.0.0.1:8800"
HEADERS = {"Authorization": "Bearer " + open("outputs/api-token.txt").read().strip()}

def check_frame(jpeg_bytes, site_id):
    body = {"site_id": site_id, "captured_at": datetime.now(timezone.utc).isoformat(),
            "image_base64": base64.b64encode(jpeg_bytes).decode(), "road_percent": 60}
    r = requests.post(f"{API}/v1/frame", json=body, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()

def review(sites):
    r = requests.post(f"{API}/v1/review", json={"sites": sites}, headers=HEADERS, timeout=90)
    r.raise_for_status()
    return r.json()
```

**Node.js (Express) backend:**

```javascript
const API = "http://127.0.0.1:8800";
const headers = { "Content-Type": "application/json", Authorization: "Bearer " + process.env.FLOODFRONT_TOKEN };
const latestCamera = {};   // site_id -> camera object

app.post("/frame", express.json({ limit: "4mb" }), async (req, res) => {
  const r = await fetch(API + "/v1/frame", { method: "POST", headers, body: JSON.stringify({
    site_id: req.body.site_id, captured_at: new Date().toISOString(),
    image_base64: req.body.image.replace(/^data:image\/\w+;base64,/, ""), road_percent: 60 }) });
  const data = await r.json();
  if (r.ok) latestCamera[req.body.site_id] = data.camera;
  res.status(r.status).json(data);
});

app.get("/review", async (_req, res) => {
  const sites = SITES.map(s => ({ ...s, camera: latestCamera[s.site_id] }));
  const r = await fetch(API + "/v1/review", { method: "POST", headers, body: JSON.stringify({ sites }) });
  res.status(r.status).json(await r.json());
});
```

A ready list of 18 real 2026 Hyderabad waterlogging spots (IDs, coordinates and
hotspot flag) is the `PRESETS` array in `floodfront_live/index.html`.

---

## 8. Optional next-hour models (demo only)

No model is loaded by default. If you start with `--risk-model`, show the
`flood_model_status` label next to any score, and **never** show
`ranking_score` as a percentage.

| File | `flood_model_status` | Trained on | Honest meaning |
| --- | --- | --- | --- |
| `floodfront_risk/weak_data/news_weak_flood_model.json` | `loaded_weak_label_demo_model` | 57 unverified news/social flood reports (2020-2026) + proxy dry hours | Flagged 15 of 24 held-out 2026 floods vs 0 for the rain rule, but its false-alarm rate in rainy hours is unknown |
| `floodfront_risk/simulated/simulated_flood_model.json` | `loaded_simulated_pipeline_model` | Real Telangana gauge rain + flood labels made by a rule | Only proves the training pipeline works |

---

## 9. People counting (NEXTRAF)

- The teammate project NEXTRAF counts people with Ultralytics **YOLO26n**
  (pretrained on COCO, not retrained). NEXTRAF ships it as ExecuTorch `.pte`
  files, which need PyTorch. FloodFront uses the **same model exported to ONNX**
  (`floodfront_camera/model/people/yolo26n_640.onnx`, 9.5 MB), so no PyTorch is needed.
- The two were checked against each other: identical person counts on all 25
  NEXTRAF frames, with a largest raw output difference of 0.015. The ONNX
  version took about 27 ms per inference versus about 98 ms for the `.pte`.
- Code: `floodfront_camera/people.py`. It uses NEXTRAF's settings: 640 px
  letterbox, confidence 0.4, a +/-0.2 band, and the person class only.
- Ranking: among `water_evidence` sites, more `people_in_road_area` comes
  first, and the reasons say "N people are visible in that road area; check
  them first."
- Accuracy of the counts has not been measured (NEXTRAF's hand counts were
  empty). Known limits: crowds are undercounted, small/distant people are
  missed, and night/rain are untested. On 22 real 2026 Hyderabad flood photos
  the boxes landed on the visible people in spot checks.
- **Licence:** the YOLO26n weights are **AGPL-3.0** (Ultralytics). This is fine
  for the hackathon. If the API is offered to others over a network, the full
  service source must be shared under AGPL, or the model replaced or licensed.
  See `floodfront_camera/model/people/LICENSE-NOTE.txt`.

---

## 10. Rules for the assistant doing the integration

- Do not modify `floodfront_camera/model/*` or the thresholds unless asked. If
  thresholds change, update `thresholds_note` and the docs.
- Do not expose the API to the internet without HTTPS and the token. Do not
  add CORS for `*`. Do not log or store frames by default.
- Do not invent flood labels or present demo-model scores as accuracy.
- Use one stable `site_id` per place everywhere (frames, reviews, training).
- Send the frame's real capture time, not the upload time.
- If anything fails, read the `error` message first. It says what to fix.
- Run `python -m unittest discover -s tests` after any change.

## 11. Credits and licences

- Water model: fine-tuned from NVIDIA SegFormer-B0
  (`floodfront_camera/NVIDIA-SEGFORMER-LICENSE.txt`, research/evaluation use)
  on the Image Dataset for Roadway Flooding (Sazara, Cetin, Iftekharuddin,
  DOI 10.17632/t395bwcvbw.1, CC BY 4.0). Keep these with the model.
- People model: Ultralytics YOLO26n (AGPL-3.0); counting approach from NEXTRAF
  (MIT, Anvarsh and Sree Vathson).
- Rain: Open-Meteo API, Telangana Development Planning Society gauge report.
- Weak-label data: Hyderabad Urban Observatory reports and the news articles
  linked in `floodfront_risk/weak_data/news_events_2020_2026.json`; GHMC
  waterlogging list for hotspot flags.
