# FloodFront: architecture

> **Phase 0 output: a plan only, no code.** Written 29 Nov 2026 from `docs/BUILD_PROMPT.md` (v2), which stays the source of truth.
> `docs/QUESTIONS.md` didn't exist yet, so it was created alongside this file as an unanswered list. Every [OPEN] item is still open.
> **Q#** = a question in `docs/QUESTIONS.md`. **Proposed** = my design choice where the prompt is silent. Like everything here, it waits for your OK.

## 0. What Phase 0 read

| Source | Version | Used for |
|---|---|---|
| `docs/BUILD_PROMPT.md` | v2, 29 Nov | the spec |
| Pitch deck *FloodFront – Nimbus 2001* | latest file 29 Nov (7 pages); first file 18 Nov | the stage story; checked for conflicts |
| `nimbus-flood` starter code (*FloodFront Source code.zip*) | 20 Nov | where the AI team's model service would start from |
| *FloodFront Dataset Submission* package | 20 Nov | data sources and label schema (nothing marked USED) |
| Dataset request email | 29 Nov | the organisers' dataset (no reply yet) |
| This repo | 29 Nov | `README.md` (title only), MIT `LICENSE` |
| The team lead's laptop | 29 Nov | tools installed and memory (R4) |

---

## 1. System overview

```
 STAGE: one laptop, offline
 [Sensor node ESP32] --LoRa 865-867 MHz--> [Gateway ESP32] --USB serial--> tools/serial_bridge.py (host process)
                                                                                     |
 REAL DEPLOYMENT                                                                     | POST /api/v1/ingest/sensor
 [Gateway ESP32] --Wi-Fi/4G----------------------------------------------------------+ (X-Gateway-Key)
                                                                                     v
 [Cameras: phone IP / USB / RTSP / upload] --> +-------------------------------------------+     +-----------------------+
                                               | backend: FastAPI, one uvicorn process     |<--->| PostgreSQL 16 +       |
                                               |  REST /api/v1 + WebSocket /ws             |     | PostGIS               |
                                               |  ingest, derive, rules, alerts, CAP       |     +-----------------------+
                                               |  frame grabber, scheduler, replay         |--HTTP (contract §7)--> model service
                                               +-------------------------------------------+                        (AI team's repo)
                                                          | WebSocket
                                            +-------------+-------------+
                                     Wall view (/wall)          Operator console (/console)
```

| Process | Port (Proposed) | Notes |
|---|---|---|
| PostgreSQL 16 + PostGIS | 5432 | in Docker or a native Windows install (Q30) |
| backend: FastAPI under uvicorn | 8000 | API, WebSocket, scheduler and frame grabber. Runs **one worker**, because pub/sub and the scheduler are in-process |
| frontend | 5173 in dev; static files in demo mode | not 3000, which is often taken on the demo laptop |
| model service | 8100 (AI team's choice) | reached only through `MODEL_SERVICE_URL` |
| `serial_bridge.py` | — | runs on the host, outside Docker: Docker Desktop on Windows can't reach COM ports without extra USB pass-through tools |
| mosquitto (profile `mqtt`) | 1883 | off by default |

**Why one backend process (Proposed).** The demo is one laptop and the load is small. 50 nodes at 60 s is about 1 packet/s, 50 cameras at 60 s is under 1 frame/s, and all inference runs in the model service. One process means in-process pub/sub for the WebSocket, with no Redis and no task queue. The cost is that uvicorn must run a single worker. If the load ever outgrows it, pub/sub moves to PostgreSQL `LISTEN/NOTIFY`.

## 2. Repository layout

Same as BUILD_PROMPT §13, with the backend split like this:

```
backend/app/
  main.py          app factory; lifespan starts the scheduler, frame grabber and model-health poller
  config.py        settings from env only (pydantic-settings)
  db.py            SQLAlchemy 2 engine and sessions (async)
  api/             routers: auth, ingest, nodes, gateways, hotspots, readings, cameras, detections,
                   overlays, forecasts, ranking, alerts, cards, teams, backtest, replay, health,
                   settings, users, audit, ws
  schemas/         Pydantic v2: sensor.v1 packet, model-service contract (§7), back-test file (§7.6),
                   API DTOs, the value envelope (§3.1 below)
  models/          ORM models (GeoAlchemy2 for geometry)
  services/        derive (pure functions), ingest, node_status, rules, alerts, ranking, cards, cap,
                   model_client, grabber, replay, backtest, overlays, pubsub, timers
  workers/         scheduled jobs (§5.4 below)
  cli.py           create-admin and other admin commands
```

`tools/check_model_service.py` imports the same contract schemas from `backend/app/schemas`, so the checker and the backend can't drift apart.

---

## 3. How the hard rules are enforced

### 3.1 The value envelope (Proposed)
Every number the UI can show travels as:

```json
{ "value": 23.4, "unit": "cm", "reason": null,
  "origin": "live", "observed_at": "2026-11-29T15:30:02Z", "expected_interval_s": 2 }
```

When there's nothing honest to show, it looks like this instead:

```json
{ "value": null, "unit": "cm", "reason": "NOT_CALIBRATED",
  "origin": "live", "observed_at": null, "expected_interval_s": 60 }
```

A `null` value always comes with a reason. One UI component, `<Value>`, renders either the number or "—" with the reason, plus the badge and the age. No screen formats raw numbers itself. That puts rule 2 (missing is not zero) and rule 3 (source and age) in one place. It also means the e2e check "every — has a reason" only has to look at one element type.

### 3.2 Reason codes

| Code | Text shown |
|---|---|
| `NO_SENSOR` | No sensor connected |
| `NEVER_SEEN` | Node registered, no packet yet |
| `NOT_CALIBRATED` | Node not calibrated |
| `SENSOR_CEILING` | Water at the sensor ceiling: depth unknown |
| `OUT_OF_RANGE` | Reading out of range |
| `TOO_FEW_POINTS` | Not enough readings for a rise rate |
| `THRESHOLD_NOT_SET` | Threshold not set |
| `MODEL_NOT_CONNECTED` | Model not connected |
| `TASK_NOT_OFFERED` | The model service doesn't offer this task |
| `CANT_SEE` | Can't see (frame unusable: *reason*) |
| `NOT_SUPPORTED` | The model doesn't count vehicles |
| `NO_VULNERABILITY` | Vulnerability not set, so it's left out of the ranking |
| `DISCONNECTED` | Disconnected |

Flags that don't hide the value are shown next to it: no temperature correction, spike, sensors disagree, clock skew.

### 3.3 Freshness and badges
- `origin` maps to a badge: `live` → LIVE, `replay:<id>` → REPLAY, `manual:<user>` → MANUAL, `exercise:<user>` → EXERCISE.
- Anything older than 3 × `expected_interval_s` is stale (N2): it's greyed and labelled "stale · 4 min ago".
- **Ages use the server's clock (Proposed).** Every WebSocket heartbeat carries `server_now`, and clients compute ages from that offset. A wall screen with a wrong clock then can't make old data look fresh.
- Reference data that isn't a measurement shows its source and upload time instead of a badge. Examples: imported hotspots, an uploaded back-test file.

### 3.4 Guards
- `scripts/check_no_fake_data.sh` runs in CI and as a pre-commit hook (§16). One consequence: WebSocket reconnects can't use `Math.random` jitter, so they use plain exponential backoff.
- Test fixtures live only under `tests/fixtures/`. The same script fails if app code imports from `tests`.
- Playwright runs on a fresh, empty database. Every page renders with no console errors and no domain numbers, and every "—" has a reason.

### 3.5 "Must never happen": mechanism and test

| | Mechanism | Test |
|---|---|---|
| N1 | Error boundary per panel. REST and WebSocket failures render a "disconnected" state, never an exception. WebSocket heartbeat every 2 s; "Connection lost, data may be stale" bar after 10 s. Model health polled every 5 s. Gateway heartbeat (Q27) | e2e: kill the model service and stop the bridge mid-run. The page stays up and labels appear within 10 s |
| N2 | The §3.3 stale rule inside `<Value>`; node-status sweep every 2 s | unit: age formatting. e2e: stop packets, and the value greys after 3 × interval |
| N3 | `quality.usable = false` stores counts as null with `CANT_SEE`. The schema rejects non-null counts on unusable frames | contract test + unit |
| N4 | Suppression key = rule + hotspot (or node). Re-alert only when severity rises | unit: same rule twice inside the window gives one alert; higher severity gives a new alert |
| N5 | Mode is stored on the server. The app shell renders the banner on every route, wall included, whenever mode = REPLAY | e2e: switch to REPLAY, visit every route, banner present |

---

## 4. Data flows

### 4.1 Sensor packet → screen (the W1 path)
1. The gateway prints one JSON line (§6.2). `serial_bridge.py` reads it and POSTs it with the stage gateway's key. If the backend is down, the bridge keeps the last 1,000 lines in memory and retries (Proposed).
2. The backend checks, in order: gateway key, JSON schema, node registered, duplicate `(origin, node_id, boot_count, seq)`.
   - Each failure returns a 4xx whose message names the field and the fix, because the hardware team reads these.
   - Duplicates return 200 `{"duplicate": true}` so the gateway doesn't resend, and they're counted on System Health.
   - Unknown node IDs are rejected and listed on System Health.
3. Store the raw packet (JSONB) with `server_received_at`. The effective time is the gateway time, unless that's missing or more than 5 min off (§6.2).
4. Derive values (§5.1) from the node's calibration and its recent raw history. Store a `sensor_readings` row with flags.
5. Evaluate rules for that node and its hotspot (§5.2), and open or update alerts.
6. Publish `reading` (and `alert`) on the WebSocket, carrying `server_received_at`.
7. The client renders, then shows two timers, both corrected to the server clock:
   - **Sensor → screen** = render time − `server_received_at`.
   - For a new alert, **Water crossed threshold → alert** = alert render time − the `server_received_at` of the packet that crossed the threshold.

Target: steps 2–6 take under 200 ms, which leaves margin under "≤ 2 s to screen". As §11 defines it, "Sensor → screen" starts at server receipt, so the radio and serial hop isn't included. Q27(b) closes most of that gap.

### 4.2 Camera frame → detections → screen
1. A grabber loop per camera fetches a frame into memory. Phone IP cameras are read by snapshot URL, which is more robust than holding a stream open. USB and RTSP go through OpenCV. Uploads come from the form.
2. The interval is the camera's `interval_s` (default 60 s). It drops to 15 s while the camera's hotspot is High/Critical or has an open alert. A per-camera override is also allowed, such as 5 s on stage.
3. For each task `/health` lists, the frame is POSTed to `/v1/detections` and `/v1/water-segmentation` (§7.2–7.3). Responses are validated strictly. An invalid response is logged on System Health, and nothing from it is shown.
4. Store results, never the frame. Only the latest frame per camera is kept, in memory, for the console. It's served with `Cache-Control: no-store`.
5. The `people_in_water_above` and `vehicles_in_water_above` rules run on the results. An alert based on counts needs an operator's **Confirm** before it can be approved (§9.3).
6. **Save evidence snapshot** is an operator action. It writes that one frame to `EVIDENCE_DIR` with a SHA-256 and `expires_at = now + 7 days`. An hourly job deletes expired files.
7. Water persistence across frames (deck: "checks area + persistence"): Proposed that the dashboard computes it from the stored per-frame results, so the model service stays stateless.

### 4.3 Forecast → ranking → queue
This runs every 10 min (configurable) and on demand:
1. POST `/v1/hotspot-forecast` with all hotspot IDs and a `context` per hotspot: the latest live depth, rise rate and 60-min rain, null where unmeasured.
2. Store the results.
3. Compute the §9.2 score per hotspot for the selected horizon and publish the ranked queue. If vulnerability is unset, it's left out of the formula and the queue says so.

With no model, every forecast area shows "Forecast model not connected", and the queue is empty with that reason.

### 4.4 Alert lifecycle

```
            acknowledge            approve               mark issued           resolve
   open ------------> acknowledged ----------> approved -------------> issued ---------> resolved
     |   (operator)        |        (approver; count-based        (manual, logged)
     |                     |         alerts need a confirmed
     |                     |         detection first)
     +--- dismiss (reason) +
```

Every transition writes an `alert_events` row: who, what, when, before and after. The table is append-only, enforced by a database trigger that rejects UPDATE and DELETE.

Escalation (configurable): a Critical alert not acknowledged in 5 min, or a High one in 15 min, gets an escalated banner and a sound on consoles. The mute button silences the sound only.

### 4.5 Replay
- Each upload creates a `datasets` row with a source note and the recorded time range. Rows imported from it carry `origin = replay:<dataset_id>`.
- Image sets go through the model service as a batch job with progress.
- Forecast replay calls `/v1/hotspot-forecast` with `as_of` stepping through the window.
- A playback clock on the server decides which replay rows count as "now". It supports 1×–60×, pause and a time slider.
- Every replay query filters on its origin, so live and replay rows never mix.
- Who sets the mode, and whether it's global, is Q20.

---

## 5. Backend details

### 5.1 Derived values (pure functions, unit-tested)
`services/derive.py` has no database access. It takes one packet, the node's calibration and the node's recent raw history, and returns the derived row and its flags, as specified in §6.4. Where §6.4 is silent, I propose:
- **Spike filter median:** over the last 5 *raw* readings, flagged ones included. Otherwise a real step change would be rejected forever (Q23).
- **Rise-rate window:** per node, as `rise_window_s` (default 600) (Q23).
- **Rain counter reset:** a lower `rain_tips_total` with a higher `boot_count` means a reboot, and counting restarts from 0. A lower count with the same `boot_count` is flagged and not used.
- **Clock skew:** gateway time is used only when it's present and within 5 min of server time. Otherwise server time is used, with a flag.
- **Projected time:** needs both a positive rise rate and an unsafe depth from the rules. Otherwise it's null, with the matching reason.

### 5.2 Rules engine
- **When it runs:** on each new reading, detection, segmentation and forecast, and every 2 s for time-based rules (`node_offline`, stale).
- **Defaults:** every numeric threshold starts null, meaning the rule is off and shows "Threshold not set". `sensor_ceiling_reached` and `node_offline` start on.
- **Interim preset:** one admin click writes 15 / 30 / 45 cm with `preset_source = "Interim: US NWS flood-safety guidance, replace with HYDRAA values"`, and that text is shown on every resulting alert.
  - The NWS figures are 6 in (people), 12 in (most cars) and 18–24 in (larger vehicles), all for *moving* water. 45 cm is the cautious end of the last one; NWS's main page says 2 ft.
  - The tooltip cites the exact NWS page.
- **Suppression:** keyed by rule + hotspot (or node, when the node has no hotspot), 15 min by default. A rule re-alerts immediately when severity rises.
- **Severity per rule:** Q22.

### 5.3 Model client
- Polls `GET /health` every 5 s. A task's UI is enabled only while `/health` lists that task and the last poll succeeded.
- Timeouts (Proposed): health 2 s, detections and segmentation 10 s, forecast 30 s. After 3 failures in a row a task is marked `error` for 30 s before retrying, so a dead service can't stall the grabber.
- Responses are validated strictly against the Pydantic contract. The model name and version are shown next to every model-derived number.

### 5.4 Scheduled jobs

| Job | Every | Does |
|---|---|---|
| node-status sweep | 2 s | sets `online/stale/offline` and publishes changes |
| model health | 5 s | as §5.3 |
| escalation | 30 s | escalates unacknowledged Critical and High alerts |
| forecast | 10 min (configurable) | as §4.3 |
| snapshot expiry | hourly | deletes expired evidence files and keeps the row with `deleted_at` |
| retention | nightly | deletes raw packets after 90 days and derived readings after 1 year; the audit log is never deleted |

### 5.5 Auth and roles
- Accounts are created only through `python -m app.cli create-admin`, then in Settings. There's no self sign-up and no default password.
- Sessions are stored server-side in PostgreSQL, in an httpOnly SameSite=Strict cookie. Passwords are hashed with Argon2id (Proposed).
- Console sessions expire after 8 h. The `wall` role may hold a long session on the trusted wall screen.

| | wall | operator | approver | admin |
|---|---|---|---|---|
| View the wall | ✓ | ✓ | ✓ | ✓ |
| Console pages | | ✓ | ✓ | ✓ |
| Acknowledge; confirm or reject a detection; save a snapshot | | ✓ | ✓ | ✓ |
| Approve, mark issued, resolve, dismiss | | | ✓ | ✓ |
| Switch LIVE/REPLAY | | | ✓ (Q20) | ✓ |
| Settings, users, keys, presets | | | | ✓ |

### 5.6 Secrets
- Gateway keys are shown once at creation and stored hashed.
- Camera URLs can contain passwords. They're stored encrypted with a key from `FLOODFRONT_SECRET_KEY` and never returned by the API after saving.
- `.env.example` lists every variable with no values. The repo is public (R10).

---

## 6. Data model

All times are `timestamptz` in UTC, and all geometry uses SRID 4326. Every measurement table carries `origin`.

| Table | Key columns and constraints |
|---|---|
| users | username (unique), password_hash, role (`wall/operator/approver/admin`), active |
| sessions *(Proposed)* | user, expires_at, last_seen_at |
| gateways | gateway_id (unique), key_hash, revoked_at, last_seen_at |
| nodes | node_id (pk), name, location, hotspot_id, mount_height_cm, sensor_offset_cm, ultrasonic_model, min/max_range_cm, out_of_range_tolerance_cm, expected_interval_s, **spike_limit_cm**, **rise_window_s**, rain_mm_per_tip, float_height_cm, divider ratios, pH/turbidity calibration, low_battery_mv, installed_at, notes. All nullable; nothing pre-filled. Bold = Q23 |
| sensor_packets_raw | payload JSONB, gateway_id, gateway_received_at, server_received_at, origin; **unique (origin, node_id, boot_count, seq)**. `origin` is in the key so an uploaded replay of a bench recording can't collide with live rows |
| sensor_readings | raw_id, node_id, observed_at, origin, distance_cm, depth_cm, rise_cm_per_min, projected_min_to_unsafe, temp_c, rain_mm_15, rain_mm_60, float_wet, battery_mv, flags[], plotted; index on (node_id, origin, observed_at) |
| hotspots | hotspot_id (pk), name, type, location, police_station, zone, **source NOT NULL and non-empty**, vulnerability (nullable) |
| cameras | camera_id, type (`phone_ip/usb/rtsp/upload`), url_encrypted, location, hotspot_id, interval_s, override_interval_s |
| detections | camera_id, captured_at, origin, model, usable, unusable_reason, people_total/in_water and vehicles_total/in_water (nullable), boxes JSONB, inference_ms, review (`unreviewed/confirmed/rejected`), reviewed_by/at |
| water_segmentations | camera_id, captured_at, origin, water_fraction, mask_polygons_px, confidence, model |
| evidence_snapshots | detection_id, path, sha256, saved_by, expires_at, deleted_at |
| flood_layers | source_type (`model/official/manual_upload`), geometry or raster_path, valid_at, confidence, uploaded_by, **source_note NOT NULL**, origin |
| forecasts | hotspot_id, as_of, origin, p_30 … p_120, time_to_impact_min, tti_p10, tti_p90, severity, model |
| alert_rules | rule_type, params JSONB (thresholds start null), enabled, severity, preset_source, suppression_min |
| alerts | rule, hotspot/node/camera, severity, status, evidence JSONB, crossed_at, origin, escalated_at, dismissed_reason |
| alert_events | alert, actor, action, before/after JSONB, at. **Append-only (trigger)** |
| sop_lines | text, **source_note NOT NULL**, active, sort |
| action_card_templates | language (`en/te/hi/ur`), body with named placeholders, native_speaker_checked_by/at |
| action_cards *(Proposed)* | alert, chosen SOP lines, suggested team, approver, rendered text per language. Keeps a record of exactly what was approved |
| teams | name, type (`drf/monsoon_emergency/static/bike_qrt/pump`), status, location, tag (`REAL/EXERCISE`) |
| backtest_results | file name, sha256, payload JSONB (validated against §7.6), model, uploaded_by/at |
| datasets | kind, name, recorded_start/end, **source_note NOT NULL**, status, progress |
| integration_status | integration key, state (`never_connected/connected/stale/error`), last_message_at, counts (messages, duplicates, rejected), last 50 errors, unknown node IDs |
| settings *(Proposed)* | key → JSON: ranking and severity weights, suppression, escalation, frame intervals, map defaults |

Charts covering more than 6 h use `date_bin()` buckets that return min, max and mean, so a short spike still shows up.

---

## 7. API and WebSocket (v1)

| Area | Endpoints |
|---|---|
| Ingest | `POST /api/v1/ingest/sensor` (X-Gateway-Key) · `POST /api/v1/ingest/heartbeat` (Q27) |
| Auth | `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/me` |
| Sensors | `GET/POST/PATCH /api/v1/nodes`, `GET /api/v1/nodes/{id}/readings?from&to`, `GET /api/v1/nodes/{id}/packets`, `GET/POST /api/v1/gateways` |
| Hotspots | `POST /api/v1/hotspots/import` (CSV; source required per row), `GET /api/v1/hotspots` |
| Forecast | `GET /api/v1/forecasts/latest`, `POST /api/v1/forecasts/run`, `GET /api/v1/ranking?horizon=60` (includes the formula and current weights) |
| Alerts | `GET /api/v1/alerts`, `POST /api/v1/alerts/{id}/{acknowledge,approve,issue,resolve,dismiss}`, `GET /api/v1/audit` (and `?format=csv`) |
| Cards | `GET /api/v1/alerts/{id}/card`, `GET /api/v1/alerts/{id}/cap.xml` |
| Cameras | `GET/POST/PATCH /api/v1/cameras`, `GET /api/v1/cameras/{id}/latest-frame`, `POST /api/v1/detections/{id}/{confirm,reject,snapshot}` |
| Overlays | `GET/POST /api/v1/overlays` (GeoJSON/GeoTIFF + source note) |
| Teams | `GET/POST/PATCH /api/v1/teams`, `GET /api/v1/teams/nearest?hotspot=` |
| Back-test | `POST /api/v1/backtest` (validated file), `GET /api/v1/backtest/latest` |
| Replay | `POST /api/v1/datasets`, `GET /api/v1/datasets/{id}`, `POST /api/v1/mode`, `POST /api/v1/replay/clock` |
| Health | `GET /api/v1/health` (per integration), `GET /api/v1/server-time` |
| Settings | `/api/v1/settings/*`, `/api/v1/users`, `/api/v1/sop-lines`, `/api/v1/card-templates`, `/api/v1/rules`, `POST /api/v1/rules/interim-preset` |

The WebSocket is at `/ws` and uses the session cookie.
- Every message has the shape `{ "type", "mode", "server_now", "data" }`.
- Message types: `heartbeat` (every 2 s, with integration states), `reading`, `node_status`, `detection`, `segmentation`, `forecast_cycle`, `ranking`, `alert`, `alert_event`, `mode`, `replay_clock`.
- After a reconnect, the client refetches snapshots over REST rather than trusting that it missed nothing.

---

## 8. Frontend

**Routes**
- `/login` and `/wall`.
- `/console` (Overview), then `/console/{forecast, alerts, sensors, sensors/:id, cameras, overlay, resources, backtest, replay, health, settings}`, in the §5.2 order.

**App shell** (every console route)
- Top bar: mode switch, IST clock (24 h), connection pills (sensors, cameras, model, DB), mute, and the user and role.
- The REPLAY banner and the connection-lost bar.
- The footer disclaimer.
- The wall gets the same banner and bar.

**Shared components**
- `<Value>` (§3.1) and `<FreshnessBadge>`.
- `<EmptyState>`: says what's missing and links to how to fix it.
- `<SeverityChip>`: colour + icon + text. Severity colours are used for nothing else.
- `<StatusChip>`, `<MapView>`, `<Timers>`.
- `<Chart>`: draws threshold lines only when a threshold is set.

**Everything else**
- **State:** TanStack Query for REST. WebSocket messages update the same query cache, and a reconnect triggers a refetch.
- **Map:** MapLibre GL with a local Hyderabad PMTiles file, **plus local glyphs and sprites**; without them, labels fail offline. OSM attribution is shown. The default view (17.385, 78.4867, zoom 11) comes from config.
- **Languages:** UI chrome uses i18next, English to start. Action-card text comes from the backend for each language, and Urdu blocks get `dir="rtl" lang="ur"`.
- **Fonts:** Noto Sans Telugu, Noto Sans Devanagari and Noto Nastaliq Urdu are bundled, so cards render the same on any offline laptop.
- **Theme:** dark by default, with a light toggle. Contrast meets WCAG AA, and status is never shown by colour alone.
- **Sizes:**
  - The wall is laid out for 1920×1080 read from 5 m: text at least 24 px, at most 4 headline numbers, and a slow pulse on Critical items only.
  - The console must also work at about 1163×565 CSS px. That's what the team lead's laptop shows at 150 % scaling and 110 % browser zoom.

---

## 9. CAP 1.2 export
- **What it is:** built on the server (lxml) from the approved card. It's a download and "Copy text" only; nothing is sent.
- **Header fields:** `status` is `Exercise` for everything in this prototype (Q19). `msgType` is `Alert` and `scope` is `Public`.
- **Times:** written as `2026-11-29T21:12:05+05:30`, with no fractional seconds and no `Z`. The CAP 1.2 schema rejects both, and the `nimbus-flood` builder produces both.
- **Info blocks:** one `<info>` per language (`en-IN`, `te-IN`, `hi-IN`, `ur-IN`). Severity maps low→Minor, moderate→Moderate, high→Severe and critical→Extreme.
- **Area:** `<area>` has an `areaDesc` and a `<circle>` around the hotspot, with the radius set in Settings.
- **Tests:** every export is validated against the OASIS CAP 1.2 XSD, bundled under `tests/fixtures/`.

---

## 10. Running it

**Docker (the default, §4).** `docker compose up` starts three services: `db` (the `postgis/postgis` 16 image), `backend`, and `frontend` (static build behind nginx, proxying `/api` and `/ws`). The `mqtt` profile adds mosquitto. `serial_bridge.py` always runs on the host.

**Without Docker on Windows (documented in the README):**
- PostgreSQL 16 + PostGIS, from the EDB installer plus StackBuilder.
- A Python 3.11 venv for the backend.
- Node 22+ to build the frontend.
- In demo mode the backend serves the built frontend. The stage then runs two processes plus the bridge.

**The team lead's laptop today:** neither route is ready. It has no Docker, no WSL and no PostgreSQL (Q30).

**Environment variables** (`.env.example`, no values):
- Backend: `DATABASE_URL`, `FLOODFRONT_SECRET_KEY`, `MODEL_SERVICE_URL`, `MAP_STYLE_URL`, `EVIDENCE_DIR`, `CORS_ORIGINS`, `SESSION_HOURS`, and optionally `MQTT_URL`.
- `serial_bridge.py`: `--port`, `--url` and `FLOODFRONT_GATEWAY_KEY`.

**Offline assets** to prepare once, with internet: the Hyderabad PMTiles extract, map glyphs and sprites, the Noto fonts and the CAP 1.2 XSD. Record the licence of each.

---

## 11. Firmware outline (only if Claude Code writes it: Q9)
- **`firmware/node`:**
  - Reads the ultrasonic as a median of 5 (`pulseIn` timeout about 30 ms), the DS18B20, the rain gauge (interrupt counter with debounce) and the float switch.
  - Reads battery and the optional analog pins with `analogReadMilliVolts`.
  - Keeps `boot_count` in NVS (`Preferences`).
  - Builds the §6.1 CSV line and sends it with the Sandeep Mistry `LoRa` library at a frequency inside 865–867 MHz.
  - Takes its interval from `config.h`: 2 s on stage, 60 s normally, 10 s when rising (trigger: Q26).
- **`firmware/gateway`:**
  - Receives LoRa, adds RSSI/SNR and converts the CSV to §6.2 JSON.
  - On stage it prints one line on USB serial; in real deployment it POSTs over Wi-Fi with `X-Gateway-Key`.
  - `gateway_received_at` comes from NTP when online, otherwise null.
- **Config:** pins and frequency in `config.h`, with a WROOM/WROVER compile-time switch. Secrets go in a git-ignored `secrets.h`, with a `secrets.example.h`.
- **Known gap:** LoRa frames are unauthenticated. That's fine for the stage and is listed as a gap for real deployment.

---

## 12. Phase 0 review

### 12.1 Contradictions

| # | Between | Conflict | Proposed resolution | Q |
|---|---|---|---|---|
| C1 | Prompt ↔ deck | Prompt: HYDRAA control room only; police aren't users. Deck (29 Nov): "police decision support"; users are Traffic Police, SHOs, HYDRAA/DRF and residents; "WHY POLICE NEED IT". The earliest deck file is titled "AI Flood Prediction & Police Response" | Team decides. The agency name lives in config, so code isn't blocked | Q11 |
| C2 | Prompt ↔ deck | Prompt: HYDRAA's own machines. Deck: on-prem at TGICCC, "data stays on police servers" | Follows C1 | Q11 |
| C3 | Prompt ↔ deck | Deck: "water-only analytics… frames discarded". Prompt: people and vehicle counts, plus 7-day evidence snapshots | Update the deck wording | Q12 |
| C4 | Prompt ↔ deck, old code | Deck: "public rain data + simulated feeds" and "simulated: team status"; `allocate.py` reads a simulated team file. Prompt rule 1: no simulated data | Deck says "recorded replays, live nodes, exercise-tagged teams" | Q13 |
| C5 | Prompt ↔ deck ↔ old code | Three ranking formulas: §9.2 is a product with time-to-impact as tie-break; the deck's product includes time-to-impact; the code is a weighted sum with guessed vulnerability. The old code's severity is binned probability, so §9.2 would count probability twice | Build §9.2, fix the slide, and make severity an impact class from the model | Q14 |
| C6 | Prompt ↔ deck | Deck: allocation across hotspots and flood-aware routing. Prompt: nearest team per card, straight-line | Prompt version in Phase 3; greedy allocation if time allows; routing stays on the slide | Q15 |
| C7 | Prompt ↔ deck | Deck: confidence, data quality and a 3–6 h WATCH horizon. §7.5 has none of these | Optional nullable fields; WATCH later | Q16 |
| C8 | Prompt ↔ deck | Deck: CAP + Bhashini. Prompt: template text only, offline | Bhashini only as an offline drafting aid | Q17 |
| C9 | Prompt §1 ↔ rest of prompt | Pathway B (reservoir releases → Musi colonies) has no input, rule or screen | Colonies as hotspots (`type = colony`) for now | Q18 |

### 12.2 Gaps in the prompt

| # | Gap | Proposed | Q |
|---|---|---|---|
| G1 | The spike filter's "per-node limit" and the rise-rate window aren't in the §6.3 registry | add `spike_limit_cm` and `rise_window_s` | Q23 |
| G2 | The median is "of the last 5", but which readings? If only accepted ones count, a real step is rejected forever | median over raw readings | Q23 |
| G3 | `sensor_offset_cm` is undefined. `mount_height_cm` is already measured from the sensor face, so the offset can double-count | offset = mount height − dry reading, default 0 | Q24 |
| G4 | `fw` in §6.2 has no source in the §6.1 CSV | gateway firmware, or CSV v2 | Q25 |
| G5 | The node's "rising" interval has no trigger rule | the hardware team picks one | Q26 |
| G6 | N1's "disconnected within 10 s" can't be met from node intervals alone | bridge/gateway heartbeat | Q27 |
| G7 | Alert severity per rule is undefined, yet escalation depends on it | a severity is required per rule | Q22 |
| G8 | The severity values aren't listed | `low/moderate/high/critical` | Q21 |
| G9 | Whether LIVE/REPLAY is global or per console is undefined, and the wall can't switch itself | one global mode | Q20 |
| G10 | CAP `status` isn't specified, and the old code emits `Actual` on approval | always `Exercise` | Q19 |
| G11 | The people-in-water total ignores cameras without a hotspot | count them separately | Q28 |
| G12 | The Venue-only MVP needs hotspot import (a Phase 2 item) to show a forecast or queue, but doesn't list it | include it | — |
| G13 | "Sensor → screen" starts at server receipt, so the radio and serial hop isn't measured | a tooltip says so; optional bridge timestamp | Q27 |

### 12.3 The `nimbus-flood` starter vs the §7 contract
This section is for the AI team. The starter is a sound base. It isn't a §7 service yet, though, and a few things in it would break FloodFront's honesty rules.

| Area | Now | Needed for §7 |
|---|---|---|
| Service | Python modules plus a Jinja dashboard; no §7 HTTP endpoints | A FastAPI service with `/health`, `/v1/detections`, `/v1/water-segmentation` and `/v1/hotspot-forecast` |
| Forecast horizons | One label ("event within 120 min"), so one probability | `p_30`, `p_60`, `p_90`, `p_120`, from per-horizon labels or models |
| Time-to-impact | A point estimate. **When no time-to-impact model exists, it invents one: `clip(120 − rain_rate × 4, 10, 120)`** | `time_to_impact_min` with `tti_p10`/`tti_p90` (for example from quantile models), or null. Never a heuristic presented as a model output |
| Confidence | **Bug:** `1 − 2·abs(p − 0.5)·0 + 2·abs(p − 0.5)` reduces to `1 + 2·abs(p − 0.5)`, so it's always between 1.0 and 2.0 | Fix it, or drop it until it's defined (Q16) |
| Severity | Binned probability | An impact class (Q14, Q21) |
| CCTV | `verify_clip` over a list of frames; water area + persistence | A per-frame §7.3 response. Persistence over frames is computed by the dashboard (§4.2, Proposed) |
| People / vehicles | Not present | A new model for §7.2, including `in_water` and `quality.usable` |
| Back-test output | `metrics.json`: per-row POD/FAR/Brier against a 30 mm/60 min rain threshold. **No lead time** | The §7.6 file, including `median_lead_time_min` and per-hotspot lead times, which are the deck's headline exhibit. The baseline threshold should come from the TGDPS–HYDRAA rule the deck cites, not an assumed 30 mm |
| CAP | `status=Actual` after approval; `sent` with microseconds | No longer the model service's job: FloodFront exports CAP (§9) |
| Synthetic fixture | `make_smoketest_fixture.py`, clearly labelled | Fine in the AI repo's tests, but a model trained on it must never be served. Q31 proposes provenance in `/health` |

### 12.4 Risks

| # | Risk | Level | Mitigation |
|---|---|---|---|
| R1 | The rules may not allow code written before the finals. The deck's two-day build plan suggests an on-site build | Critical | Answer Q1 before Phase 1, and keep the Venue-only MVP ready as the fallback |
| R2 | The deck and the dashboard tell different stories (C1–C9), and judges score the pitch most | High | Settle Q11–Q18, then update the deck once |
| R3 | There's no real data yet. Nothing in the dataset manifest is USED, the dataset request is unanswered, and the hotspot list has no sources. Without data, Phase 2 shows only honest empty states and W2 can't run | High | Push Q3, Q5 and Q6 now. W1 (live sensors) carries the "this works" moment regardless |
| R4 | The team lead's laptop has no Docker, WSL or PostgreSQL. It has Intel graphics only, so the models run on CPU, and 15.4 GB RAM with 25.1 of 26.5 GB of commit memory in use when checked. The database, backend, model service and browser may not fit alongside everyday apps | High | Decide the demo laptop (Q30), use the native PostgreSQL route, measure memory in Phase 1, and close other apps on demo day |
| R5 | The AI side is further from §7 than the deck suggests (§12.3) | High | Run the contract checker early, and have the AI team work to §7 from day one |
| R6 | W1 timing: the spike filter and the 10-min rise window work against "alert ≤ 5 s after crossing" | Medium | G1/G2 plus a stage profile; test with a recorded pour |
| R7 | Hardware: wrong-band LoRa modules (433 MHz parts are common), and the ultrasonic blind zone in a small stage container | Medium | Q2; check the rig geometry before the firmware is final |
| R8 | Offline assets (map tiles, glyphs, fonts, CAP schema) need internet once to prepare | Medium | Prepare them in Phase 2 and keep copies on the demo laptop |
| R9 | Scope vs time: five phases, and the demo date is unknown | Medium | The phases follow the stage story; stop after any phase that has a working demo |
| R10 | The repo is public, so gateway keys, camera URLs (which can hold passwords) and `.env` must never be committed | Medium | `.gitignore`, `secrets.h`, no secrets in fixtures, and a secret scan in CI |
| R11 | LoRa packets can be spoofed | Low on stage | A note for real deployment; signed frames later |

### 12.5 [OPEN] items: which phases they hold up
⛔ = blocks starting the phase · ⚠ = the phase can be built around it, but it's needed to accept or demo the phase · blank = not needed

| Open item | P1 | P2 | P3 | P4 | P5 | MVP |
|---|---|---|---|---|---|---|
| Q1 rules, demo date, time limit | ⛔ | ⛔ | ⛔ | ⛔ | ⛔ | ⛔ (decides MVP vs full) |
| Q2 ESP32 / ultrasonic / LoRa module | ⚠ firmware, W1 | | | | | ⚠ |
| Q3 organisers' dataset | | ⚠ its importer | | | | |
| Q4 AI repo, models ready, vehicles | | ⚠ forecast | | ⚠ cameras | | ⚠ |
| Q5 real flood-extent and rain data | | ⚠ W2 | | ⚠ overlay | | |
| Q6 hotspot list with sources | | ⛔ map, forecast, queue | ⚠ cards | ⚠ camera links | | ⛔ |
| Q7 SOP lines, language checks | | | ⚠ | | | |
| Q8 EXERCISE teams on stage | | | ⚠ | | | |
| Q9 ownership; firmware by Claude Code | ⛔ firmware part | | | | | ⛔ firmware part |
| Q10 flood-extent model input (§7.4) | | | | ⚠ model layers | | |

The review questions block no code, with these exceptions:
- **Phase 1:** Q21–Q25 (Q26–Q27 too, if the firmware is ours).
- **Phase 2:** Q14, Q16, Q18, Q20 and Q31.
- **Phase 3:** Q15 and Q19.
- **Phase 4:** Q28.
- **Before any phase:** Q29–Q30.

Q11, Q12, Q13 and Q17 change only the deck's wording and config values.

### 12.6 What Phase 1 needs from you
1. **Q1:** is pre-building allowed? If not, stop here, and the MVP gets built at the venue.
2. **Q29:** confirm `FloodFront` is the repo, and whether to commit these Phase 0 docs.
3. **Q30:** the demo laptop and database route.
4. **Q9**, plus Q2 if the firmware is ours.
5. **Q21–Q25:** "defaults OK", or your changes. They shape the Phase 1 tables and alerts.

---

## 13. Build plan by phase

| Phase | Build | Accept when (BUILD_PROMPT §15) | Held up by |
|---|---|---|---|
| 1. Live sensor loop | Scaffold (backend, frontend, compose, CI with the fake-data guard); DB + migrations; auth, roles, `create-admin`; gateway and node registry with the calibration form; ingest + `serial_bridge.py`; derived values; node status; Sensors page and node detail; System Health; depth / projected-time / ceiling / offline alerts with acknowledge → approve → audit; wall skeleton; the two timers; node and gateway firmware (Q9) | A fresh install shows only empty states; a `curl` packet shows the node live in ≤ 2 s; invalid packets get readable errors; unit tests pass for speed of sound, depth, rise rate, projected time, ceiling, spikes, dedupe, stale status and rain counter reset | Q1, Q29, Q30; Q21–Q25; Q2/Q9 for firmware |
| 2. Prediction story | Hotspot import (source required); map with risk shading; Forecast page; ranking with "How ranking works"; priority queue; Back-test page; Replay (sensor CSV, rain, forecast replay); mode switch with the banner everywhere | With no model, every forecast area says "Forecast model not connected"; an uploaded back-test file is displayed exactly as given | Q6; Q4/Q5 for W2; Q14, Q16, Q18, Q20, Q31 |
| 3. Respond | Action cards from SOP lines; 4-language templates (Urdu RTL); CAP 1.2 export; escalation; suppression; Resources page (REAL/EXERCISE); nearest team | Numeric rules stay off until thresholds or the interim preset are applied; an approver is required; every transition is in the audit log; CAP validates against CAP 1.2 | Q7, Q8; Q15, Q19 |
| 4. Verify with cameras | Camera sources; grabber with adaptive interval; detections and water masks; confirm/reject; evidence snapshots with expiry; Flood Overlay page; `check_model_service.py` | With `MODEL_SERVICE_URL` unset nothing errors; unusable frames show "Can't see" | Q4, Q10, Q28; Q12 |
| 5. Hardening and docs | The §14 docs; Playwright e2e including N1–N5; the guard in CI and pre-commit; offline basemap and fonts; a README that gets a new teammate running in < 15 min | W1, W2 and N1–N5 | — |
| Venue-only MVP | Phase 1 without the firmware extras, plus hotspot import (G12), the Forecast page and the priority queue | Phase 1 criteria, plus the Phase 2 forecast criteria | Q1 says no pre-building |

---

## 14. Phase 1 decisions (made while building; correct any in QUESTIONS.md)

- **Database on the demo laptop (Q30, option a):** a portable PostgreSQL 16 + PostGIS under `%LOCALAPPDATA%\FloodFront`, set up by `scripts/windows/pg-portable.ps1`. Docker (§10) is the second route: `docker-compose.yml` with PostGIS, the backend and nginx. Docker isn't installed on that laptop, so the compose route is untested there.
- **Small spec gaps (Q21–Q27):** built on the recommended defaults. Changing any of them is a settings or one-file change.
  - Q25: `fw` is the gateway's firmware version.
  - Q26: the node's "rising" interval uses the example rule, with its numbers in `firmware/node/config.h` until the hardware team answers.
  - Q27: the bridge heartbeat (every 2 s) and `bridge_received_at` are in the contract as optional extensions.
- **Turbidity is stored per reading** (`sensor_readings.turbidity_pin_mv`, migration 0002), so it can be graphed over time. Each reading keeps the pin millivolts. The divider ratio is applied when the reading is read, so correcting a ratio fixes the past too. There is no NTU conversion until a calibration format exists (Q32).
- **Live sensor graph** (`components/SensorLanes.tsx`, at the top of each node's page):
  - **Layout:** three lanes (water depth, turbidity, air temperature) on one shared time axis. Each lane has its own scale, so there is never a two-axis chart. Depth is the tallest lane and the only one with the danger lines.
  - **Header:** each lane leads with the latest value and its change since the first reading in the range ("Up 18.1 cm since 14:02, from 5.4 cm"). A dashed line marks that starting value, so how big the situation is now, compared with before, is the first thing read.
  - **Hover:** one crosshair moves through all three lanes, and the headers switch to the values at that moment.
  - **Updates:** live readings are appended from the WebSocket without a refetch. Ranges over 6 h use server-side bucket means (depth, temperature, turbidity).
  - **Missing values:** a gap in the line plus a reason in the header, never a drop to 0.
  - **Table:** a table view lists the same values.
- **Theme script:** the saved theme is applied before the first paint by `public/theme-init.js`. It is a file, not an inline script, so the backend's `script-src 'self'` policy allows it.
- **Phone layout:** below 768 px, the console's side menu becomes one scrolling row above the page.
- **Firmware:**
  - **Compile check:** `firmware/node` and `firmware/gateway` compile for ESP32 core 4.0.0. CI compiles the node, plus the gateway in both its serial and Wi-Fi modes.
  - **No values made up:**
    - The node sends an empty field for a sensor that isn't fitted, and for an echo that didn't come back (fewer than 3 of 5 pings).
    - The gateway rejects malformed CSV with a reason on serial, and never fills in a value.
  - **Scaling:** the battery is the one value the node scales itself (×2 divider), because the contract field is the battery's mV. The node sends pH and turbidity as mV at the pin.
- **Acceptance (§15 Phase 1)** is checked by `tests/acceptance/live_check.py` against a running server, in a throwaway schema. On the dev laptop:
  - empty states with reasons on a fresh install;
  - a curl packet reached the WebSocket in 128 ms (target ≤ 2 s);
  - readable 400/401/422 errors.
- **Hotspots and rain, ahead of Phase 2 (asked for on 30 Nov 2026: fill the site with real data):**
  - **Hotspot list:** `data/hotspots/hyderabad-waterlogging-areas.csv` holds 29 areas named in press reports of GHMC's lists, each with its citation. Positions are OpenStreetMap area centres, and the UI says so. The method and the gaps are in `data/hotspots/README.md`.
  - **Import:** `python tools/import_hotspots.py <csv>` (or `python -m app.cli import-hotspots`). It checks the whole file first, requires `source` on every row, and writes one audit entry. The Settings page import is still Phase 2.
  - **Rain:**
    - **Source:** Open-Meteo, free and keyless. Every `RAIN_REFRESH_S` (900 s), one batched request covers all hotspots. Values are stored per hotspot in `rain_estimates` (migration 0003): the last 15 min, 60 min, 24 h and 7 days, plus the hourly 7-day series.
    - **Labelling:** they are **model estimates**, so they carry the origin `model:open-meteo` and a MODEL badge and are never shown as gauge readings.
    - **Missing values:** a sum over a window with a missing value is missing, never 0.
    - **Failures:** a failed fetch keeps the last values and shows on System Health.
  - **Map:**
    - **Library:** MapLibre GL 6. Its worker is bundled as a same-origin file, because the default `blob:` worker would break the CSP.
    - **Dots:** coloured by the IMD 24-hour rainfall categories, with "no rain" as a hollow ring. A hover tooltip shows each dot's values, and the table below the map is the accessible view.
    - **Basemap:** none by default, fully offline. `MAP_STYLE_URL` / `MAP_STYLE_URL_DARK` add one, for example OpenFreeMap. The offline PMTiles basemap is still Phase 4.
  - **Wall screens** get the `rain` live message, since it carries no personal data.
- **Hosting on Vercel (asked for on 30 Nov 2026; a deviation from §1's single long-running process, approved by the user):**
  - **Layout:** `vercel.json` defines two services. The Vite site is served from the CDN, and the FastAPI backend (`backend/vercel_app.py`) runs as one Python function with `/api/*` routed to it. Functions run in `sin1` (Singapore), next to the Neon Postgres database, the closest Neon region to Hyderabad.
  - **Live updates:**
    - **Why polling:** a serverless function can't hold the WebSocket hub or the scheduler, so `LIVE_TRANSPORT=poll`.
    - **How:** each message the hub would push is written to `live_events` (migration 0004). Each screen calls `GET /api/v1/live/poll?after=<id>` every 4 s and gets the same messages plus a heartbeat. Wall screens get the same filtering as on the WebSocket.
    - **Cost:** packet-to-screen is up to about 5 s instead of ≤ 2 s. System Health shows the transport.
  - **Scheduled jobs:**
    - **When they run:** the node-status sweep, the rain refresh and pruning run when a poll finds them due (`services/live.py`, one poller at a time via an advisory lock).
    - **What that means:** with no screen open, nothing runs. A node's status and the rain catch up on the next poll.
  - **Database:** connections come from `DATABASE_URL_UNPOOLED` with `DB_POOL=null` (no pool kept across requests). Libpq-style URLs are converted for asyncpg (`config.async_db_url`).
  - **Sign-in lockout:** it uses `x-real-ip` (`CLIENT_IP_HEADER`). Its counters live in each function instance's memory, so on Vercel it is weaker than on one server.
  - **Not changed:** the local and Docker routes keep the WebSocket and the scheduler. `LIVE_TRANSPORT` defaults to `websocket`.
- **Open access on the hosted demo (decided by the team lead on 30 Nov 2026; overrides BUILD_PROMPT rule 7 and §11's sign-in there):**
  - **What it does:** `OPEN_ACCESS_USER=guest` lets every visitor in without signing in, as one shared account, "Guest (no sign-in)". The account has full access, is created on first use and gets a password nobody knows.
  - **What's switched off:** `/auth/login` and `/users` return 404, and the website hides "Sign out" and the Users section.
  - **Audit log:** the log still records every action, under that shared account, so it shows what was done but not by whom.
  - **Risk:** anyone with the link can approve alerts, add sensors, create gateway keys (and post readings with them) and edit rules.
  - **Where it applies:** only where the setting is on (floodfront.vercel.app). The local, Docker and real installs keep sign-in.
