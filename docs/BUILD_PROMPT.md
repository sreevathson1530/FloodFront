# FloodFront: Build Prompt for Claude Code (v2)

> **Before you use this:** check that the CipherCop 2026 rules allow code written before the finals. If they don't, use only the "Venue-only MVP" in Section 15.
>
> **How to use**
> 1. Put this file in the repo as `docs/BUILD_PROMPT.md` and the answered question list as `docs/QUESTIONS.md`.
> 2. Open Claude Code in the repo root and say:
>    *"Read docs/BUILD_PROMPT.md and docs/QUESTIONS.md fully. Do Phase 0 only, then stop and wait for my OK."*
> 3. **[OPEN]** = only the team can answer; keep that part pluggable. **[DEFAULT]** = a decision already made; change it only if the team says so.

---

## 0. Your role and the rules

You are building **FloodFront**, an urban flood intelligence and response dashboard **designed for HYDRAA** (Hyderabad Disaster Response and Asset Protection Agency), for the CipherCop 2026 Track 2 finals by team NIMBUS 2001. Judges score the **pitch** most, so the product must tell one clear, honest, working story on stage.

The hardware firmware and AI models are being built in parallel. **There is no real data yet.** Build a complete dashboard that shows honest empty states today and lights up automatically when the sensor nodes and the model service connect through the contracts in Sections 6 and 7.

### Hard rules (never break, even to make a screen look nicer)

1. **No fake data, anywhere.** Never generate, seed, hard-code or randomise readings, counts, polygons, forecasts, hotspots, teams, alerts or metrics. No `Math.random`, `faker`, `np.random`, "demo seed" or "sample" values in app code. Test fixtures live only in `tests/` and are never imported by app code.
2. **Missing is not zero.** Unmeasured = `null` in the API and "—" in the UI with the reason ("No sensor connected", "Model not connected", "Threshold not set", "Can't see").
3. **Every number shows its source and age**: badge `LIVE`, `REPLAY`, `MANUAL` or `EXERCISE`, plus age ("12 s ago").
4. **Build against the contracts**, never guess a format. If something isn't covered, ask.
5. **AI recommends, HYDRAA officials approve.** FloodFront never closes roads, orders evacuations or sends public alerts by itself. Every approval is logged.
6. **Privacy:** counts people and vehicles in floodwater only. No face recognition, no identity, no tracking. Frames are not written to disk, except a single evidence snapshot an operator chooses to save (auto-deleted after 7 days).
7. **HYDRAA only.** No public pages, no self sign-up. Accounts are created by an admin.
8. **No HYDRAA logo or official branding.** Product name FloodFront, label "designed for HYDRAA", team's own colours.
9. **Ask before deviating.** If this prompt conflicts with the repo or itself, stop and tell me.

### Must never happen on stage (each is an acceptance test in Section 15)

- **N1:** The UI crashes, freezes or goes blank when a sensor, gateway, camera or the model service disconnects. It must keep running and show "disconnected" within 10 s.
- **N2:** Old data looks live. Anything older than 3× its expected interval is greyed and labelled "stale" with its age.
- **N3:** A confident number from an unusable frame. If the model says the frame is unusable, show "Can't see", never 0.
- **N4:** Alert spam. The same rule on the same hotspot doesn't repeat within the suppression window unless severity goes up.
- **N5:** Replay mistaken for live. In REPLAY mode, every page including the wall view shows a persistent banner.

---

## 1. Context

### From the team's pitch deck (unchanged plan)
- **Problem:** Hyderabad has ~1,000 waterlogging hotspots. Responders lack hotspot-level timing and severity, and a way to decide where scarce teams go first.
- **Predict → Prepare → Respond:**
  - **Predict (the core):** per-hotspot flood probability at 30/60/90/120 min, time-to-impact with uncertainty, severity Low→Critical (LightGBM).
  - **Verify:** CCTV water segmentation (SegFormer-B0, YOLO-seg backup), ~1 frame/min per camera.
  - **Prepare/Respond:** risk-based ranking of hotspots, action cards, human approval, alerts in English, Telugu, Hindi and Urdu (CAP format, SACHET-ready), audit log.
  - Two pathways: (A) rain-driven waterlogging at underpasses, (B) reservoir-release exposure for Musi-bank colonies.
  - Headline exhibit: lead time vs false alarms against the current rain-threshold rule, replayed for past storms (26–27 Sep 2025 Musi flood).
  - On-prem: data stays on the agency's own machines.

### Team decisions
- **User:** HYDRAA control room only. It coordinates DRF teams, monsoon emergency teams, static teams at waterlogging points, and pumps. Traffic police are an agency HYDRAA *requests* diversions from; they are not users.
- **Screens:** a **wall view** (big shared screen) and an **operator console** (desks). Clean, calm UI.
- **Added on top of the deck:** people and vehicles detected in floodwater, flood overlay, live water depth from the team's own IoT nodes.
- **How the sensors fit the story:** *Predict* (forecast says a hotspot floods in ~40 min) → *Verify* (sensor depth and camera confirm it) → *Learn* (sensor readings become new labels for the model; the deck's event label is "a verified incident or a pre-agreed water depth").
- **"This works" =** it visibly solves a real-time problem: water rises → HYDRAA sees it, gets a recommended action, approves it, all in seconds, with the delay shown on screen.

### Hardware (ESP32, programmed with the Arduino IDE)
**[OPEN]** confirm module is ESP32-WROOM-32. If it's a WROVER, GPIO16/17 are taken by PSRAM: use the "WROVER" column.

| Function | GPIO (WROOM) | GPIO (WROVER) | Notes |
|---|---|---|---|
| Ultrasonic TRIG | 32 | 32 | |
| Ultrasonic ECHO | 33 | 33 | If the sensor runs at 5 V: divider 1 kΩ (from ECHO) + 2 kΩ (to GND), junction to GPIO33 |
| DS18B20 (in air, next to ultrasonic) | 4 + 4.7 kΩ pull-up | 4 | Used for speed-of-sound correction |
| Rain gauge reed switch (optional) | 25, internal pull-up, interrupt | 25 | Tipping bucket |
| Float switch (optional) | 13, internal pull-up | 13 | Cross-check at one known height |
| Battery voltage (optional) | 36 via 100 kΩ/100 kΩ divider | 36 | ADC1 |
| pH (optional, not in demo story) | 34 via divider | 34 | ADC1 |
| Turbidity (optional, not in demo story) | 35 via divider | 35 | ADC1 |
| LoRa SX127x SPI | SCK 18, MISO 19, MOSI 23 | same | |
| LoRa NSS / RST / DIO0 | 5 / 17 / 16 | 5 / 27 / 26 | |

- Ultrasonic: JSN-SR04T or AJ-SR04M (waterproof) for real deployment; HC-SR04 acceptable on stage. **[OPEN]** which one the team owns.
- LoRa: plain point-to-point, **865–867 MHz** (India licence-exempt band). **[OPEN]** exact module.
- Gateway: a second ESP32 + LoRa module.

---

## 2. What the dashboard answers (priority order on screen)

1. **Which hotspots will flood next, how soon, how sure?** (forecast, priority queue)
2. **What should HYDRAA do first?** (action cards, recommended team/pump, approval)
3. **Is it happening right now?** (live sensor depth, rise rate, projected time to unsafe depth)
4. **Are people or vehicles in the water?** (camera detections, confirmed vs unverified)
5. **Where is the water?** (flood overlay layers)
6. **Did FloodFront beat the current rule?** (back-test page)

---

## 3. Architecture

```
STAGE (offline, one laptop)
[Sensor node ESP32] --LoRa 865–867 MHz--> [Gateway ESP32] --USB serial--> [tools/serial_bridge.py]
                                                                                   |
REAL DEPLOYMENT                                                                    | HTTP POST /api/v1/ingest/sensor
[Gateway ESP32] --Wi-Fi/4G--------------------------------------------------------->|
                                                                                   v
[Camera: phone/webcam/RTSP/uploads] --> [Frame grabber] --> [Backend FastAPI] <--> [PostgreSQL + PostGIS]
                                                               |      ^
                                                               |      | HTTP (contract §7)
                                                               |      v
                                                               |   [Model service: in the team's AI repo]
                                                               |
                                                               +--WebSocket--> [Wall view]  [Operator console]
```

- **[DEFAULT]** Ingest adapters: `serial_bridge` (stage), `http` (real), `mqtt` (optional, off). All produce the same validated packet.
- **[DEFAULT]** The model service is a separate process in the AI team's repo. The dashboard only calls its HTTP contract.
- **[DEFAULT]** Everything runs offline on one laptop at the demo. No cloud services at runtime.

---

## 4. Tech stack [DEFAULT]

- **Frontend:** React 18 + TypeScript + Vite, Tailwind CSS, MapLibre GL JS, Apache ECharts, TanStack Query, native WebSocket with auto-reconnect, i18next (UI strings).
- **Backend:** Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2 + Alembic, GeoAlchemy2, httpx, OpenCV (frame grabbing), APScheduler (jobs), pyserial (bridge).
- **Database:** PostgreSQL 16 + PostGIS.
- **Maps:** offline Hyderabad basemap as a PMTiles file built from OpenStreetMap data, served locally (with OSM attribution). `MAP_STYLE_URL` env var to switch. Default view lat 17.385, lon 78.4867, zoom 11 (config, not data).
- **Run:** `docker compose up` (db, backend, frontend; optional `mqtt` profile). Also document running without Docker on Windows.
- **Time:** store UTC, display Asia/Kolkata, 24-hour.
- **Units:** depth cm, rise cm/min, temperature °C, rain mm.

---

## 5. User interface

Two surfaces. Both use the same API and WebSocket.

### 5.1 Wall view (`/wall`, role `wall`, read-only, no clicks needed)

```
+--------------------------------------------------------------------------------+
| FLOODFRONT · designed for HYDRAA       LIVE ●        21:42:05 IST   [REPLAY bar] |
+------------------------------------------------------+-------------------------+
|                                                      | PRIORITY HOTSPOTS       |
|   MAP: hotspot risk shading, sensor depth markers,   | 1 Balkampet RUB  HIGH   |
|   camera markers with people-in-water badges,        |   p60 0.86 · ~40 min    |
|   flood overlay layers                               | 2 …                     |
|                                                      | (top 5 only)            |
|                                                      +-------------------------+
|                                                      | People in water   — / — |
|                                                      | (confirmed / unverified)|
|                                                      | Max depth now      —    |
|                                                      | Critical alerts    —    |
|                                                      | Nodes online      — / — |
+------------------------------------------------------+-------------------------+
```

- Minimum text size 24 px; readable from 5 m. Max 4 headline numbers.
- **People in water:** for each hotspot, take the highest count among its cameras (latest result per camera, within 2 of its intervals); the total is the sum over hotspots. Show confirmed and unverified separately, with the note "cameras may overlap". Never a running total over time.
- If the WebSocket drops for > 10 s, show a full-width "Connection lost, data may be stale" bar (N1, N2).
- No animation except a slow pulse on Critical items.

### 5.2 Operator console (roles `operator`, `approver`, `admin`)

Top bar: mode switch (LIVE / REPLAY), IST clock, connection pills (sensors, cameras, model, DB), mute button, user and role.

Left navigation, in this order:

1. **Overview:** map + priority queue + live event feed + headline numbers.
2. **Forecast:** per hotspot p30/p60/p90/p120, time-to-impact with range, severity, model version. Empty: "Forecast model not connected".
3. **Alerts & Action Cards:** Section 9.
4. **Sensors:** node table (status, last seen, depth, rise rate, projected time to unsafe depth, temp, rain, battery, RSSI/SNR, packet loss) and node detail (charts with threshold lines only if set, raw packets, calibration form, flags). Empty: "No nodes registered" + "Add node".
5. **Cameras & Detections:** per camera: latest frame (memory only) with boxes and water mask, people in water, vehicles in water, confidence, frame quality, model version, time; **Confirm / Reject**; "Save evidence snapshot". Empty: "No cameras" or "Model not connected".
6. **Flood Overlay:** layer list (source, valid time, confidence, uploader), opacity, time slider, upload GeoJSON/GeoTIFF from a named real source. Empty: "No flood overlay yet".
7. **Resources:** HYDRAA teams and pumps (DRF, monsoon emergency team, static team, bike quick-response, pump), status, location, tag `REAL` or `EXERCISE`. Nearest available team suggestion by straight-line distance. Empty: "No teams entered".
8. **Back-test:** displays the AI team's results file (Section 7.6). Never computes or invents metrics. Empty: "No back-test results uploaded".
9. **Replay:** Section 10.
10. **System Health:** per integration: `never connected | connected | stale | error`, last message, counts (messages, duplicates, rejected), last 50 errors, unknown node IDs seen, "how to connect" links.
11. **Settings:** nodes, gateways (keys), cameras, hotspots import, alert thresholds and presets, SOP lines, action-card templates, ranking weights, users.

### 5.3 Visual rules
- Dark theme default, light toggle. WCAG AA contrast.
- Status = colour + icon + text, never colour alone.
- Severity colours used only for severity; everything else neutral.
- Every empty state says what's missing and links to how to fix it.
- Footer on every page: "Decision support only. Actions require approval by an authorised HYDRAA official."

---

## 6. Sensor data contract

### 6.1 On air (LoRa), node → gateway: compact CSV, one line

```
v1,<node_id>,<boot_count>,<seq>,<echo_us>,<temp_c>,<rain_tips>,<float>,<batt_mv>,<ph_mv>,<turb_mv>
```
Empty field = null. Example: `v1,FF-N01,12,1042,10612,27.6,3,0,3920,,`

### 6.2 Gateway → backend: JSON (one object per packet; one JSON line on serial)

```json
{
  "schema": "floodfront.sensor.v1",
  "node_id": "FF-N01",
  "boot_count": 12,
  "seq": 1042,
  "fw": "0.1.0",
  "readings": {
    "us_echo_us": 10612,
    "us_distance_cm": null,
    "temp_c": 27.6,
    "rain_tips_total": 3,
    "float_wet": false,
    "battery_mv": 3920,
    "ph_pin_mv": null,
    "turbidity_pin_mv": null
  },
  "link": { "rssi_dbm": -97, "snr_db": 7.5, "gateway_id": "FF-GW01" },
  "gateway_received_at": "2026-11-29T15:30:00Z"
}
```

Rules:
- Every reading is optional and nullable. Absent sensor = `null`, never `0`.
- `us_echo_us` = median of ≥ 5 pings. `us_distance_cm` accepted if a node sends distance instead.
- `rain_tips_total` is a counter since boot; the server computes mm from the per-node "mm per tip" calibration and handles counter resets on reboot.
- `*_pin_mv` = millivolts at the ESP32 pin (`analogReadMilliVolts`); the server applies the divider ratio.
- Nodes have no clock: the gateway stamps `gateway_received_at` (if it has NTP) else `null`; the server stores `server_received_at` and uses it when the gateway time is missing or off by > 5 min.
- Duplicate key `(node_id, boot_count, seq)`: drop silently, count on Health page.
- Auth: header `X-Gateway-Key`. `serial_bridge.py` sends the key configured for the stage gateway. Unknown keys rejected; unknown node IDs rejected and listed on the Health page.
- Store the raw packet (JSONB) and derived values separately.

### 6.3 Node registry (Settings → Nodes; nothing pre-filled)
`node_id`, name, lat/lon, hotspot_id, **mount_height_cm** (sensor face to dry surface), sensor_offset_cm, ultrasonic model, min_range_cm, max_range_cm, out-of-range tolerance_cm, expected_interval_s, rain mm-per-tip, float switch height_cm, divider ratios, pH/turbidity calibration (if used), installed_at, notes.

### 6.4 Derived values (server-side, unit-tested)
- Speed of sound: `c = 331.3 + 0.606 × temp_c` m/s when `temp_c` present, else 343 m/s and flag "no temperature correction".
- Distance: `distance_cm = c × echo_us / 20_000`.
- **Depth:** `mount_height_cm − sensor_offset_cm − distance_cm`, clamped at 0. No mount height → `null` ("Node not calibrated").
- **Sensor ceiling:** `distance_cm < min_range_cm` → depth unknown and raise `SENSOR_CEILING_REACHED` (Critical).
- Out of range: `distance_cm > max_range_cm` or `> mount_height_cm + tolerance_cm` → invalid, flagged, not plotted.
- Spike filter: differs from the median of the last 5 by more than a per-node limit → kept in raw data, flagged, not plotted.
- **Rise rate (cm/min):** least-squares slope over a trailing window (default 10 min), ≥ 3 valid points, else `null`.
- **Projected time to unsafe depth (min):** `(unsafe_depth_cm − depth_cm) / rise_rate`, only when rise rate > 0 and an unsafe depth is set; else `null`.
- Float check: `float_wet` disagrees with the ultrasonic depth vs `float_height_cm` → flag "sensors disagree".
- Rain: mm in last 15 min and 60 min.
- Node status: `never_seen`, `online`, `stale` (no packet for 3× expected interval), `offline` (10×), `low_battery` (threshold set by admin; null = off).

---

## 7. AI model service contract (the AI team implements this in their repo)

Base URL from `MODEL_SERVICE_URL`. Unset or unreachable → "Model not connected" in every model area, nothing else breaks (N1). Features are enabled only for tasks listed in `/health`.

### 7.1 `GET /health`
```json
{
  "service": "floodfront-models",
  "ready": true,
  "models": [
    { "task": "detections", "name": "string", "version": "string", "display_confidence_min": 0.5 },
    { "task": "water_segmentation", "name": "string", "version": "string" },
    { "task": "flood_extent", "name": "string", "version": "string" },
    { "task": "hotspot_forecast", "name": "string", "version": "string" }
  ]
}
```

### 7.2 `POST /v1/detections` (multipart: `image`, `source_id`, `captured_at`)
```json
{
  "source_id": "CAM-01",
  "captured_at": "2026-11-29T15:30:00Z",
  "model": { "name": "string", "version": "string" },
  "image_size": [1280, 720],
  "quality": { "usable": true, "reason": null },
  "people_total": 3,
  "people_in_water": 2,
  "vehicles_total": 1,
  "vehicles_in_water": 1,
  "detections": [
    { "class": "person", "bbox_xyxy": [410, 220, 470, 380], "confidence": 0.81, "in_water": true }
  ],
  "inference_ms": 142
}
```
- `quality.usable=false` → "Can't see" (N3). Counts must be `null` then.
- `in_water` = bottom-centre of the box lies inside the water mask (AI team computes it).
- `vehicles_*` may be `null` if the model doesn't support vehicles.

### 7.3 `POST /v1/water-segmentation` (same inputs)
```json
{ "water_fraction": 0.37, "mask_polygons_px": [[[0, 500], [1280, 480], [1280, 720], [0, 720]]],
  "confidence": 0.74, "model": { "name": "string", "version": "string" } }
```

### 7.4 `POST /v1/flood-extent`
Input **[OPEN]** (image + georeference, or area + time). Output: GeoJSON `FeatureCollection`; each feature `properties: { class: "water", depth_class: null | "people_unsafe" | "small_car_unsafe" | "large_vehicle_unsafe", confidence, valid_at, source }`.

### 7.5 `POST /v1/hotspot-forecast`
Input: `{ "as_of": "...", "hotspot_ids": [...], "context": { "<hotspot_id>": { "depth_cm": ..., "rise_cm_per_min": ..., "rain_mm_60": ... } } }`. The model service builds its own features (rain, nowcast, terrain, drainage, reservoirs). Output:
```json
[ { "hotspot_id": "HS-0042", "p_30": 0.12, "p_60": 0.31, "p_90": 0.55, "p_120": 0.71,
    "time_to_impact_min": 75, "tti_p10": 50, "tti_p90": 110, "severity": "high",
    "model": { "name": "string", "version": "string" } } ]
```
Forecast runs every 10 min (configurable) and on demand.

### 7.6 Back-test results file (uploaded on the Back-test page; the dashboard only displays it)
```json
{
  "model": { "name": "string", "version": "string" },
  "storms": [ { "name": "Musi flood", "start": "2025-09-26T00:00:00+05:30", "end": "2025-09-28T00:00:00+05:30" } ],
  "event_label_rule": "string",
  "floodfront": { "pod": 0.0, "far": 0.0, "brier": 0.0, "median_lead_time_min": 0 },
  "baseline_rain_threshold": { "pod": 0.0, "far": 0.0, "median_lead_time_min": 0 },
  "detections_eval": { "count_mae": 0.0, "in_water_precision": 0.0, "in_water_recall": 0.0, "test_set": "string" },
  "per_hotspot": [ { "hotspot_id": "string", "lead_time_min": 0, "hit": true } ]
}
```
(The zeros above only show types; they are not values to display.)

### 7.7 Contract checker
`tools/check_model_service.py --url <URL> --image <path>`: calls `/health` and each listed task, validates against the Pydantic schemas, prints PASS/FAIL per task. **Do not** build a stub model service that returns made-up outputs.

---

## 8. Data model (minimum)

`users`, `nodes`, `gateways`, `sensor_packets_raw`, `sensor_readings` (derived), `cameras` (type `phone_ip | usb | rtsp | upload`, URL as secret, location, hotspot_id, interval_s), `detections`, `water_segmentations`, `evidence_snapshots` (expires_at), `flood_layers` (source_type `model | official | manual_upload`, geometry or raster path, valid_at, confidence, uploaded_by, source_note), `hotspots` (imported; `source` column **required**), `forecasts`, `alert_rules`, `alerts`, `alert_events` (append-only audit), `sop_lines` (text + source note), `action_card_templates` (per language), `teams` (type, status, location, tag REAL/EXERCISE), `backtest_results`, `datasets`, `integration_status`.

Every measurement row has `origin`: `live`, `replay:<dataset_id>`, `manual:<user_id>` or `exercise:<user_id>`.

---

## 9. Alerts, ranking, action cards, approvals

### 9.1 Rules
- `depth_above_cm` (per class), `projected_time_to_unsafe_below_min` (default 15 min), `people_in_water_above`, `vehicles_in_water_above`, `forecast_probability_above (horizon, p)`, `sensor_ceiling_reached`, `node_offline`, `sensors_disagree`, `low_battery`.
- **All numeric thresholds start `null` (rule off, "Threshold not set").**
- **Interim preset** (admin applies with one click; every resulting alert shows "Interim: US NWS flood-safety guidance, replace with HYDRAA values"): people unsafe 15 cm, small car unsafe 30 cm, larger vehicles unsafe 45 cm. Unsafe depth for "projected time" = the people-unsafe value.
- `sensor_ceiling_reached` and `node_offline` are on by default (no number needed).
- Suppression: 15 min per rule per hotspot (configurable); re-alert immediately if severity rises (N4).
- Escalation: Critical not acknowledged in 5 min, High in 15 min → escalated banner + sound on console (configurable).

### 9.2 Priority ranking (only when forecast data exists)
`score = p(selected horizon) × severity_weight × vulnerability`; ties broken by shorter time-to-impact. Severity weights and per-hotspot vulnerability are admin settings; if vulnerability isn't set, it's left out of the formula and the queue says so. The Forecast page has a "How ranking works" panel showing the formula and current weights.

### 9.3 Lifecycle and approval
`open → acknowledged (operator) → approved (approver) → issued → resolved`, or `dismissed` with a reason.
- An alert based on a people/vehicle count cannot be approved until the detection is **confirmed** by an operator.
- Audit log: append-only, who/what/when/before/after, filterable, CSV export.

### 9.4 Action card
Hotspot, severity, probability and horizon, time-to-impact, evidence (latest depth, rise rate, projected time to unsafe, detection counts with confirmed flag, snapshot ref), recommended actions chosen from the team's **SOP lines** (never generated text), suggested nearest available team/pump, approver, status, disclaimer.
- Example SOP lines the team will write: "Send nearest DRF team with pump", "Request diversion from traffic police", "Post static team at the underpass".
- Text in English, Telugu, Hindi, Urdu from editable templates. **Urdu renders right-to-left.**
- "Export CAP 1.2 XML" and "Copy text" only. Marking as issued is manual and logged. No SMS/WhatsApp sending.

---

## 10. Replay (the only way to show non-live data)

- Upload: sensor CSV in Section 6.2 field names (e.g. the team's real bench-test recording), rain series, image folders/zip for the model, GeoJSON layers, the dataset the organisers provided **[OPEN: format]**.
- Image datasets go through the model service in a batch job with progress; results stored with `origin=replay:<id>`.
- Forecast replay: for a replay time window, call `/v1/hotspot-forecast` with `as_of` stepping through the window and store results with the replay origin.
- Mode switch LIVE / REPLAY. REPLAY banner on every page including wall: *"REPLAY: <dataset>, recorded <date range>. Not live."* Playback 1×–60×, time slider, pause.
- Replay and live data never mix.

---

## 11. Non-functional

- Packet received → wall and console updated within 2 s.
- The console shows **"Sensor → screen: X s"** for the latest packet and **"Water crossed threshold → alert: X s"** for the latest alert (from `server_received_at` to UI render).
- Charts: server-side downsampling for ranges > 6 h; smooth at 7 days × 1/min × 50 nodes.
- Scale target: 50 nodes, 50 cameras, ~1,000 hotspots.
- Ingest returns clear 4xx messages (the hardware team will read them).
- Secrets only from env; `.env.example` has no real values.
- Retention defaults: raw packets 90 days, derived readings 1 year, audit log never deleted.
- Accounts: created by `python -m app.cli create-admin` and then in Settings. No default passwords. Session timeout 8 h for console roles; the `wall` role can stay logged in on the trusted wall screen.

---

## 12. Firmware (`/firmware`, Arduino IDE)

Skip this if the hardware team writes their own, but they must still follow Section 6.

- **`node/`**: reads ultrasonic (median of 5, `pulseIn` timeout ~30 ms), DS18B20, rain gauge (interrupt counter with debounce), float switch, battery and optional analog pins with `analogReadMilliVolts`; keeps `boot_count` in NVS (`Preferences`); sends the Section 6.1 CSV line via the `LoRa` library (Sandeep Mistry) at a frequency inside 865–867 MHz; interval from config (stage 2 s, normal 60 s, rising 10 s).
- **`gateway/`**: receives LoRa, adds RSSI/SNR, converts to the Section 6.2 JSON, prints one JSON line on USB serial (stage) or POSTs over Wi-Fi with `X-Gateway-Key` (real).
- Pins, frequency, Wi-Fi and keys in `config.h`; secrets in a git-ignored `secrets.h` with a `secrets.example.h`.
- Pin table: Section 1, with a compile-time switch for WROOM/WROVER.

---

## 13. Repo layout

```
/frontend            React app (wall view + operator console)
/backend/app         FastAPI app (api/, models/, schemas/, services/, workers/, cli.py)
/backend/alembic     migrations
/firmware/node       ESP32 sensor node sketch
/firmware/gateway    ESP32 gateway sketch
/tools               serial_bridge.py, check_model_service.py, import_hotspots.py
/scripts             check_no_fake_data.sh
/docs                BUILD_PROMPT.md, QUESTIONS.md, ARCHITECTURE.md, HARDWARE_INTEGRATION.md,
                     MODEL_INTEGRATION.md, DATA_IMPORT.md, DEMO_RUNBOOK.md
/tests               backend, e2e, fixtures (never imported by app code)
docker-compose.yml, .env.example, README.md
```

---

## 14. Docs to write

- **HARDWARE_INTEGRATION.md:** Sections 1 and 6, wiring notes (ECHO divider, WROVER pins, 865–867 MHz), registering a node, calibration (measure mount height on a dry surface; rain gauge mm-per-tip by pouring a known volume), serial bridge usage, `curl` example.
- **MODEL_INTEGRATION.md:** Section 7, a minimal FastAPI wrapper with the model call left as a marked TODO (no fake outputs), running the contract checker, back-test file format.
- **DATA_IMPORT.md:** hotspot CSV (`id, name, type, lat, lon, police_station, zone, source`), sensor CSV, image datasets, flood layers, replay steps.
- **DEMO_RUNBOOK.md:** start order, health checks, the stage script (Section 15), and what to do if hardware or the model fails (switch to REPLAY of the real bench recording, banner visible).

---

## 15. Build phases (ordered by the stage story)

**Phase 0: plan (no code).** Read this file, `docs/QUESTIONS.md` and the repo. Write `docs/ARCHITECTURE.md`. List contradictions, risks, and which [OPEN] items block which phase. Stop for my OK.

**Phase 1: live sensor loop (the "real-time" proof).**
Scaffold, DB, auth and roles, node/gateway registry, ingest, `serial_bridge.py`, derived values, Sensors page, System Health, depth/projected-time/ceiling alerts with acknowledge → approve → audit, wall view skeleton, the "Sensor → screen" and "threshold → alert" timers, firmware node + gateway.
*Accept when:* a fresh install shows only empty states; posting a packet with `curl` makes the node appear live in ≤ 2 s; invalid packets get readable errors; unit tests pass for speed of sound, depth, rise rate, projected time, ceiling, spikes, dedupe, stale status, rain counter reset.

**Phase 2: prediction story.**
Hotspot import (source required), map with risk shading, Forecast page, priority queue and ranking panel, Back-test page, Replay (sensor CSV, rain, forecast replay), REPLAY banner everywhere.
*Accept when:* with no model, every forecast area says "Forecast model not connected"; an uploaded back-test file is displayed exactly as given.

**Phase 3: respond.**
Action cards with SOP lines, 4-language templates (Urdu RTL), CAP 1.2 export, escalation, suppression, Resources page (REAL/EXERCISE tags), nearest-team suggestion.
*Accept when:* all numeric rules stay off until thresholds or the interim preset are applied; an approver is required; every transition is in the audit log; CAP XML validates against CAP 1.2.

**Phase 4: verify with cameras.**
Camera sources (phone IP camera, USB webcam, RTSP, upload), frame grabber with adaptive interval (60 s normally, 15 s when the linked hotspot is High/Critical or has an open alert, per-camera override such as 5 s on stage), detections and water masks, confirm/reject, evidence snapshot with expiry, Flood Overlay page with uploads and model layers, `check_model_service.py`.
*Accept when:* with `MODEL_SERVICE_URL` unset nothing errors; unusable frames show "Can't see".

**Phase 5: hardening and docs.**
All docs in Section 14, Playwright e2e, no-fake-data guard in CI and pre-commit, offline basemap, README that gets a new teammate running in < 15 min.

### Final acceptance tests (the definition of "this works")
- **W1 (live):** water poured under the sensor on stage → depth and rise rate climb on wall and console → "projected time to unsafe depth" alert appears ≤ 5 s after the threshold is crossed → operator acknowledges, approver approves → action card with Telugu and Urdu text → audit log shows every step, with timers visible.
- **W2 (replay):** Sep 2025 Musi storm in REPLAY → forecast highlights the top hotspots with time-to-impact → Back-test page shows FloodFront's lead time and false-alarm rate next to the rain-threshold baseline, from the AI team's file.
- **N1–N5** from Section 0, each as an automated or scripted check (e.g. kill the model service and unplug the gateway mid-run in an e2e test).

### Venue-only MVP (if pre-building is not allowed)
Phase 1 (without firmware extras) + Forecast page and priority queue from Phase 2. Everything else stays as slides.

---

## 16. Tests and the no-fake-data guard

- Backend: pytest (contracts, derived values, rules, suppression, escalation, lifecycle, auth, replay separation, back-test display).
- Frontend: Vitest (formatters, empty states, RTL rendering).
- E2E (Playwright): on a fresh empty DB, every page and the wall view render with no console errors, no domain numbers, and a reason on every "—".
- `scripts/check_no_fake_data.sh` fails if `Math.random`, `faker`, `@faker-js`, `np.random`, `random.uniform` or `random.randint` appear in `frontend/src` or `backend/app`. Runs in CI and as a pre-commit hook.

---

## 17. Open items (only the team can answer)

1. CipherCop rules on pre-built code; demo date; demo time limit.
2. Exact ESP32 module, ultrasonic sensor, LoRa module (must support 865–867 MHz).
3. The organisers' dataset: what it is, format, labels.
4. AI repo URL; which models are ready; whether vehicles are supported.
5. Real flood-extent data for the Musi replay, and real rain data for back-testing.
6. Real hotspot list with sources (10–20 rows).
7. SOP lines and native-speaker checks for Telugu and Urdu templates.
8. Whether EXERCISE-tagged teams are OK on stage.
9. Who owns which part, and whether the hardware team wants Claude Code to write the firmware.
