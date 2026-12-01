# FloodFront: questions for the team

Companion to `docs/BUILD_PROMPT.md` and `docs/ARCHITECTURE.md`. Created in Phase 0 (29 Nov 2026) because no answered list existed yet, so **nothing below is answered**. Write answers under each **Answer:** line and leave it blank if unknown. Claude Code reads this file at the start of every phase.

- **Blocks** = that work can't start until this is answered.
- **Needed by** = the work can be built around it (kept pluggable), but can't be accepted or demoed without it.
- **Recommendation** = a default you can accept by writing "OK".

## Answer these before Phase 1

| | Question | Why now |
|---|---|---|
| Q1 | Do the rules allow code written before the finals? | Decides full build vs Venue-only MVP |
| Q29 | Which GitHub repo is the real one? | Where Phase 1 goes |
| Q30 | Which laptop runs the demo: Docker or native PostgreSQL? | First thing Phase 1 installs |
| Q9 | Who owns what? Should Claude Code write the firmware? | Firmware is part of Phase 1 |
| Q2 | Exact ESP32, ultrasonic and LoRa modules | Only if the firmware is ours |
| Q21–Q25 | Small spec gaps, each with a recommended default | They shape Phase 1 tables and alerts; "defaults OK" is enough |

Everything else can be answered during later phases.

---

## A. Open items from BUILD_PROMPT §17 (and the matching [OPEN] markers)

### Q1. CipherCop rules on code written before the finals; demo date; demo time limit
- **Blocks:** everything. If pre-building isn't allowed, only the Venue-only MVP (§15) gets built, at the venue.
- **Found so far:** a web search (29 Nov) found no public rules page. The deck's "two-day build plan" (Day 1 11:00 → Day 2 14:00) suggests the finals include an on-site build.
- **Answer:**

### Q2. Exact ESP32 module, ultrasonic sensor and LoRa module (§1 [OPEN] ×3)
- **Needed by:** Phase 1 firmware (WROOM vs WROVER pin map) and the W1 stage rig.
- **Notes:** the LoRa module must work at 865–867 MHz. The SX1278 "Ra-02" modules common in India are 433 MHz parts; you need an SX1276 module for the 868 MHz band (for example RFM95W-868). Waterproof ultrasonics (JSN-SR04T, AJ-SR04M) have a blind zone of about 20–25 cm. The stage mount height must exceed blind zone + deepest pour, or the node reports SENSOR_CEILING_REACHED.
- **Answer:**

### Q3. The organisers' dataset: what it is, its format, its labels (§10 [OPEN: format])
- **Needed by:** Phase 2, but only for that dataset's replay importer.
- **Found so far:** a dataset request was emailed on 29 Nov, and the team files show no reply yet. The dataset submission package (20 Nov) is a list of sources only, and nothing in it is marked USED.
- **Answer:**

### Q4. AI repo URL; which models are ready; are vehicles supported?
- **Needed by:** Phase 2 forecast and Phase 4 cameras. Until then every model area shows "Model not connected", which is the accepted empty state.
- **Found so far:** the `nimbus-flood` starter (*FloodFront Source code.zip*, 20 Nov). I found no GitHub copy under the team lead's account. It isn't a §7 HTTP service yet; ARCHITECTURE.md §12.3 lists the gaps.
- **Answer:**

### Q5. Real flood-extent data for the Musi replay; real rain data for back-testing
- **Needed by:** W2 (replay + back-test) and the Phase 4 flood overlay.
- **Found so far:** the dataset manifest lists candidates (NWIC hourly rainfall and SCADA, GPM IMERG, ERA5-Land, IMD gridded rainfall, India Flood Inventory and others). All are PLANNED; none has been downloaded or inspected.
- **Answer:**

### Q6. Real hotspot list with sources (10–20 rows)
- **Blocks:** the map, forecast and priority queue in Phase 2. The importer can be built, but there's nothing honest to import.
- **Found so far:** `nimbus-flood/data/hotspots/hyderabad_hotspots.csv` has 20 rows (`hotspot_id,name,type,commissionerate,lat,lon,notes`). It has **no source column** and no record of where the coordinates came from, so each row needs a citation before import. The import format (§14) is `id,name,type,lat,lon,police_station,zone,source`.
- **Answer:**

### Q7. SOP lines; native-speaker checks for the Telugu and Urdu templates
- **Needed by:** Phase 3. Action cards only show SOP lines the team writes.
- **Found so far:** `nimbus-flood/src/alerts/cap_alert.py` has one alert sentence in en/hi/te/ur ("…follow police instructions"). There's no record of a native-speaker check.
- **Answer:**

### Q8. Are EXERCISE-tagged teams OK on stage?
- **Needed by:** Phase 3 (Resources page demo).
- **Answer:**

### Q9. Who owns which part? Should Claude Code write the firmware?
- **Blocks:** the firmware part of Phase 1.
- **Answer:**

### Q10. Flood-extent model input (§7.4 [OPEN])
- **Needed by:** Phase 4 model layers. Manual GeoJSON/GeoTIFF uploads don't wait for it.
- **Answer:**

---

## B. Decisions raised by the Phase 0 review

Details are in ARCHITECTURE.md §12. Nothing here is applied until you answer.

### Q11. Who uses FloodFront, and on whose servers? (C1, C2)
- **Prompt:** HYDRAA control room only. Traffic police aren't users. It runs on HYDRAA's own machines.
- **Deck (29 Nov):** "urban flood intelligence & police decision support" and "WHY POLICE NEED IT". Users are Traffic Police, Law & Order Police (SHOs), HYDRAA/DRF/NDRF and residents, and it's "designed for on-prem TGICCC: data stays on police servers". The earliest deck file is titled "AI Flood Prediction & Police Response".
- **Options:** (a) HYDRAA only, and update the deck; (b) a police control room is the user; (c) HYDRAA operates it, and police stations receive approved action cards (export only).
- **Recommendation:** decide with the organisers' Track 2 brief open. It isn't in the team files, so please add it to `docs/`. The agency name lives in config, so Phase 1 isn't blocked.
- **Answer:**

### Q12. CCTV privacy wording (C3)
- The deck says "water-only analytics … frames discarded"; its first version said "water pixels only, no faces, no storage". The prompt adds people and vehicle counts, plus evidence snapshots kept 7 days.
- **Options:** update the deck to "people and vehicles in water are counted; no identity, no tracking; frames aren't stored except an operator-chosen snapshot deleted after 7 days". Or drop the counts and snapshots.
- **Answer:**

### Q13. "Simulated feeds" in the deck (C4)
- The deck says "replay … with public rain data + simulated feeds" and "Simulated in prototype: team status". Prompt rule 1 forbids simulated data.
- **Recommendation:** the deck says "recorded replays, live sensor nodes, exercise-tagged teams".
- **Answer:**

### Q14. Ranking formula (C5)
- Three versions exist:
  - Prompt §9.2: `p × severity_weight × vulnerability`, with time-to-impact breaking ties.
  - Deck: "probability × time-to-impact × severity × vulnerability".
  - `nimbus-flood`: `0.40·p + 0.25·urgency + 0.20·severity + 0.15·vulnerability`, with guessed vulnerability values.
- `nimbus-flood` also derives severity from probability bins, so §9.2 would count probability twice.
- **Recommendation:** build §9.2 as written, change the slide to match, and have the model return severity as an impact class.
- **Answer:**

### Q15. Team allocation and routing (C6)
- The deck promises allocation across hotspots ("3 high-risk hotspots, 2 free teams: who goes where first") and flood-aware routing. The prompt has only the nearest available team per card, by straight-line distance.
- **Options:** (a) the prompt only; (b) also greedy allocation down the priority queue, still straight-line; (c) also offline road routing, which needs an OSM road graph built in advance.
- **Recommendation:** (a) in Phase 3, plus (b) if time allows. Routing stays on the slide.
- **Answer:**

### Q16. Forecast contract extras (C7)
- The deck promises confidence and data quality per forecast, and a 3–6 h WATCH horizon. §7.5 has none of these.
- **Options:** add optional, nullable `confidence` and `data_quality` fields to §7.5 now, and do WATCH later or keep it slide-only.
- **Answer:**

### Q17. Bhashini (C8)
- The deck lists Bhashini for alerts. The prompt says text comes only from editable templates, and nothing calls the cloud at runtime.
- **Recommendation:** use Bhashini at most to draft templates offline, before the native-speaker check. Never call it at runtime.
- **Answer:**

### Q18. Pathway B: reservoir releases → Musi colonies (C9)
- It's in the deck and prompt §1, but nothing in the prompt implements it: no input, rule or screen.
- **Recommendation:** Musi-bank colonies become hotspots with `type = colony` and use the same forecast contract. A gate-release input and rule would be new scope.
- **Answer:**

### Q19. CAP `status`
- `nimbus-flood` marks an approved alert `Actual`. An export from a hackathon prototype shouldn't claim to be a real alert.
- **Recommendation:** always `Exercise`, with `Actual` only behind an admin deployment flag that stays off.
- **Answer:**

### Q20. LIVE / REPLAY scope
- The wall can't be clicked, so it has to follow a shared mode, but the prompt doesn't say who sets it.
- **Recommendation:** one global mode, switched by an approver or admin. Live ingest and live alerts keep running during REPLAY, and a live Critical alert shows on every page even in REPLAY.
- **Answer:**

### Q21. Severity values
- §7.5's example uses "high", the deck says "Low → Critical", and `nimbus-flood` uses `low | moderate | high | critical`.
- **Recommendation:** those four, lower-case, everywhere.
- **Answer:**

### Q22. Severity per alert rule
- Escalation depends on severity (Critical 5 min, High 15 min), but only SENSOR_CEILING_REACHED has one.
- **Recommendation:** each rule carries a severity set in Settings, and a numeric rule can't be switched on without one.
- **Answer:**

### Q23. Stage profile for W1
- On stage, packets arrive every 2 s and the water is poured in suddenly. Two filters then delay the "projected time" alert, which can miss "≤ 5 s after crossing":
  - the median-of-5 spike filter flags the first rising readings;
  - a 10-minute least-squares window flattens the slope after a step.
- **Recommendation:**
  - Add `spike_limit_cm` and `rise_window_s` to the node registry. §6.4 mentions a per-node limit, but §6.3 doesn't list it.
  - Take the spike median over raw readings, flagged ones included, so a real step is accepted after 2–3 readings.
  - Set stage values after a bench test.
- **Answer:**

### Q24. Meaning of `sensor_offset_cm`
- §6.3 measures `mount_height_cm` from the sensor face to the dry surface, and §6.4 also subtracts `sensor_offset_cm`.
- **Recommendation:** `sensor_offset_cm = mount_height_cm − the sensor's own reading over the dry surface`, default 0. The calibration form fills it in from a dry reading.
- **Answer:**

### Q25. `fw` in the gateway JSON
- §6.2 has `fw`, but the §6.1 CSV carries no firmware version, so the gateway can't know the node's.
- **Options:** `fw` = the gateway's firmware version, or a `v2` CSV with a node firmware field.
- **Answer:**

### Q26. Trigger for the node's "rising" interval (§12)
- Nodes switch from 60 s to 10 s when water is "rising", but a node knows no thresholds. An example rule: "median distance shortened by ≥ X cm over the last N readings", with X and N in `config.h`.
- **Answer (hardware team):**

### Q27. Two small additions to the bridge → backend contract
- (a) A **heartbeat** every 2 s from `serial_bridge.py` (and the Wi-Fi gateway) carrying the serial-port state. Without it, N1's "disconnected within 10 s" can't be met at the normal 60 s node interval.
- (b) An optional **`bridge_received_at`** field. "Sensor → screen" starts at server receipt, so the radio and serial hop isn't counted. On stage the bridge shares the server's clock, so this closes most of the gap.
- **Answer:**

### Q28. Cameras with no hotspot in the people-in-water total
- §5.1 sums per hotspot, which leaves out a camera without a `hotspot_id`.
- **Recommendation:** count each unlinked camera as its own group.
- **Answer:**

---

## C. Practical

### Q29. Which repo is the real one?
- Two repos were created on 29 Nov: `FloodFront` (README + MIT LICENSE) and `Flood-Front` (empty). Phase 0 used `FloodFront`. Both are public. Keep them public through the finals?
- **Answer:**

### Q30. Demo laptop and database
- The team lead's laptop (checked 29 Nov):
  - no Docker, no WSL, no PostgreSQL;
  - Intel graphics only, so models run on CPU;
  - 15.4 GB RAM, with 25.1 of 26.5 GB of commit memory in use when checked.

  Docker Desktop would need WSL2 installed first.
- **Options:** (a) native PostgreSQL 16 + PostGIS on Windows; (b) install WSL2 + Docker Desktop; (c) a different laptop.
- **Recommendation:** (a) on this laptop. The README documents both routes either way.
- **Answer:**

### Q31. Model provenance (request to the AI team)
- A model trained on `nimbus-flood`'s synthetic smoke-test fixture would serve confident-looking numbers.
- **Recommendation:** `/health` reports `trained_on` (dataset IDs) and `trained_at` for each model. FloodFront shows both on System Health and beside the model version, and plainly labels a model trained on the fixture. This adds fields to §7.1.
- **Answer:**

### Q32. Turbidity: which sensor, and how to turn its voltage into NTU (raised in Phase 1)
- The sensor page now graphs turbidity live beside depth and temperature. §6.2 sends `turbidity_pin_mv`, and §6.3 lists a "turbidity calibration" but gives it no format. So the graph shows **millivolts**:
  - the sensor's output voltage when the node's turbidity divider ratio is set;
  - otherwise, the voltage at the ESP32 pin, labelled as such.
- Nothing is converted to NTU, because a made-up curve would be a number without a source (rule 4).
- On most analog turbidity modules (for example DFRobot SEN0189) the voltage **falls** as the water gets muddier. The graph says so under the lane title.
- **Needed:**
  - (a) the sensor model and its divider;
  - (b) a calibration format. **Recommendation:** two or more measured points, (mV, NTU) pairs taken in clear water and in a reference sample, with linear interpolation between them. Once set, the graph shows NTU, and the mV stays on hover.
- **Answer:**

### Q33. The real hotspot list (raised 30 Nov 2026)
- The site now shows 29 interim waterlogging **areas** (`data/hotspots/README.md`). They are built from two sources:
  - the Telangana Today report of 8 Aug 2026;
  - the area names in the 2019 GHMC list, as reported by The News Minute.
- These are areas, not points. Positions are area centres from OpenStreetMap.
- No public source gives the current point-level lists. GHMC's 523 points (105 major, 157 medium, 261 minor) and the CMC and MMC lists are only reported as counts.
- **Needed from HYDRAA or GHMC:** the point list as CSV (`id, name, type, lat, lon, police_station, zone, source`), with grades if they exist. Importing it updates the map and the rain table without code changes. The interim rows can then be removed.
- **Rain:** the rain shown per area is an Open-Meteo **model** estimate, not a gauge reading. If HYDRAA or TSDPS share AWS or gauge data, it can replace or sit beside the estimate.
- **Answer:**
