# FloodFront Live

**Connecting a website? Start with BACKEND_HANDOFF.md.**

**Two ways to run it:**
- **Model API for a teammate's website** (no webpage): `outputs\Run-FloodFront-API.cmd`.
  Their backend sends frames and site lists and gets JSON back. See
  **BACKEND_HANDOFF.md** (full contract) or **API_GUIDE.md** (short version).
- **Built-in test page** (this README below): `outputs\Run-FloodFront-Live.cmd`. It
  is a stand-alone demo/backup on one laptop.

On this laptop, double-click **outputs\Run-FloodFront-Live.cmd**. Keep the command
window open. If the browser does not open, go to **http://127.0.0.1:8765**.

1. Enter a location's latitude and longitude and select **Refresh rain**.
   The starting point is central Hyderabad.
2. Select a Telangana rain gauge close to the location. Check the station name and
   the reporting period. The station list follows the current public report.
3. Select **Start laptop camera** and allow access in the browser. Adjust the
   yellow line so the selected area corresponds to the road in your view.
   The demo checks a frame about every 2.5 seconds. Use **Stop camera** to end the feed.
4. Read **Review recommendation** to see which inputs triggered it. **Try a photo
   locally** runs the same detector on a photo you choose and labels it as a
   photo test. Its result stays in the camera panel.

The next-hour number comes from Open-Meteo's hourly precipitation estimates,
weighted by the portion of each hour inside the next 60 minutes. The recent
estimate uses the last complete weather-feed hour. The live weather module
caches successful requests for 90 seconds and retries failed feeds within
about 24 seconds. **Refresh rain** requests fresh readings right away. The
selected Telangana gauge shows its measured accumulation and reporting period. When
the same gauge provides totals exactly one hour apart from the same reporting
start, the app can also calculate a measured hourly amount. Unavailable or stale
inputs are labeled in the demo. A measured gauge hourly total takes precedence
over the estimated recent hour in the recommendation.

The camera model runs on this laptop. The browser sends frames to the local
server. Weather requests send coordinates to Open-Meteo. The local server listens
on loopback. It keeps a short in-memory weather cache and never writes frames to
disk. The laptop camera shows the laptop's surroundings. For a site-specific
assessment, use a frame from that same site.

Rainfall watches apply a prototype threshold of more than 20 mm in either
relevant hour. Camera evidence needs at least 2% of the selected area marked
as water and always needs human review. These thresholds and the rainfall watch
have not been validated against local underpass flood outcomes.

## Next-hour flood model status

The project includes a separate event-held-out training path for next-hour site
risk. It uses rain over the last 60 and 180 minutes, the next-hour forecast,
and whether the site is listed as a known hotspot. The live baseline has no
trained flood-risk artifact because the project has no verified flood-onset and
monitored-clear records. It continues to show rainfall and camera review
signals, and labels that no historical flood model is loaded.

`floodfront_risk/flood_training_template.csv` documents the required data, and
`floodfront_risk/TRAINING_DATA.md` explains every column. The template contains
only a header. It is not training data. Each row needs real rain
totals for exact 60-minute and 180-minute windows, their availability time, a
forecast for the next exact hour with issue/availability times, and one verified
flood-onset or a full-hour monitored-clear outcome. Do not fill labels from
hotspot status or invent examples. pH and turbidity are not flood-prediction
features.

After adding verified records as `floodfront_risk/flood_examples.csv`, first
check the file (this trains nothing and names the line of any problem):

~~~powershell
.\.venv\Scripts\python.exe -m floodfront_risk.flood_training --examples .\floodfront_risk\flood_examples.csv --check-only
~~~

Then train:

~~~powershell
.\.venv\Scripts\python.exe -m floodfront_risk.flood_training --examples .\floodfront_risk\flood_examples.csv --model-out .\floodfront_risk\flood_model.json
~~~

Training uses NumPy on the CPU. In a check with 10,000 throwaway test rows it
took under 2 seconds and about 20 MB of memory. The trainer holds out later
rain events and reports precision, recall, balanced accuracy, and a ranking
AUC, next to the same numbers for the simple 20 mm rain rule. Its `warnings`
list says when there are too few flood onsets to trust the numbers, when the
holdout says nothing about new locations, or when the model did not beat the
rain rule. Flood onsets and clear hours get equal total weight during training,
because floods are rare and an unweighted model learns to always say "clear". It learns a shrunk site-specific adjustment for sites seen
in training; a new site uses the shared rainfall and hotspot signals. The
holdout measures new-location performance only when its report lists unseen
test sites. Its score is uncalibrated and must not be described as a percentage
chance of flooding. Load a trained artifact into the local demo with
`--risk-model .\floodfront_risk\flood_model.json`. Live scoring also needs a
recent 3-hour rain estimate, a next-hour forecast, and a checked hotspot-list
status.

## Weak-label demo model (hackathon only)

`floodfront_risk/weak_data/` holds a demo dataset and model built on
2026-11-29. They are **not verified and not validated**:

- Flood rows: 20 public waterlogging reports from June to September 2026
  (Hyderabad Urban Observatory, mostly Traffic Police and public posts, none
  confirmed). The report time is used as the flood time.
- Clear rows: 720 *proxy* dry hours at the same places (no modeled rain for 3 h
  before and 1 h after, no report within 24 h). Nobody watched those roads.
- Rain: archived Open-Meteo model rainfall. The forecast issue time is approximate.
- Hotspot flag: checked by name against the GHMC / Traffic Police 116-point list.

The main finding is that Open-Meteo's modeled rain was under 2 mm for the whole
day at almost every reported flood. The weather model missed these local
cloudbursts, and the 20 mm rule would have caught none of them. The weak
model's perfect holdout score is an artefact of choosing dry hours as clear
rows, and the training report says so. Rebuild the dataset with
`python -m floodfront_risk.weak_data.build_weak_dataset`. Run the page with this
model using `outputs\Run-FloodFront-Live-WeakModel.cmd`. The page then labels it
"Weak-label demo model ... not validated".

### Added 2020–2026 news reports (weak labels)

`floodfront_risk/weak_data/news_events_2020_2026.json` lists 8 storms reported
in the news between 2020 and 2026, with 37 place-level waterlogging reports. Each
has its article link. The times are **approximate** (usually just "evening" or
"early morning"), and each row's `time_precision` says so. Places were turned
into coordinates with OpenStreetMap. One wrong result (Tank Bund) was fixed by
hand, and 2 places could not be found. `build_news_dataset.py` merges these
with the 2026 Urban Observatory reports into `news_weak_flood_examples.csv`:
57 flood rows, 2,200 proxy dry hours and 48 sites.

The training report is in `news_weak_training_report.json`. The training set
had 33 flood onsets. The holdout was the 2026 storms, with 24 reported floods.

| On the 24 held-out reported floods | Model | 20 mm rule |
| --- | --- | --- |
| Flagged | 15 | 0 |
| Ranking AUC | 0.86 | - |

**What this does and doesn't show:**

- **The data finding is stronger.** Across all 57 reported floods from 2020–2026,
  the 20 mm rule on archived Open-Meteo rain would have fired **0 times**. Only 5
  floods had even 5 mm in any hour within 3 hours of the report. The only storm
  Open-Meteo clearly "saw" was 13 Oct 2020.
- **The model's 15 of 24 is not proof of skill.** It mostly learns "a little
  rain or a known flood site" against completely dry hours. Its false-alarm rate
  in rainy hours that did *not* flood is unknown, because no data says which
  rainy hours stayed clear.
- `outputs\Run-FloodFront-Live-WeakModel.cmd` now loads this model
  (`news_weak_flood_model.json`). The older 2026-only model is kept as
  `weak_flood_model.json`.
- The Open-Meteo rain caches are not in the backup ZIP. The build scripts fetch
  the rain again when they are run (internet needed).

## SIMULATED pipeline model (shows the training pipeline only)

`floodfront_risk/simulated/` has a dataset whose **flood labels are made up by
a rule**. The rainfall is real: hourly Telangana state-gauge readings from
2021–2025 (none inside Hyderabad). The sites (`sim-site-01` to `sim-site-12`),
their drainage capacity and every flood/clear label are simulated. The full
rule is in `build_simulated_dataset.py`. Trained on 7,838 rows (182 simulated
onsets), the simulated holdout scores were recall 1.00, precision 0.10 and
ranking AUC 0.98, against recall 0.76 and precision 0.24 for the 20 mm rule.
These numbers only show that the model re-learned the rule. **They are not
flood-prediction accuracy.** Run the page with this model using
`outputs\Run-FloodFront-Live-SimulatedModel.cmd`. The page labels it
"SIMULATED-data pipeline model". The trainer refuses files that mix simulated
rows with real rows. The 5 MB simulated CSV is not in the backup ZIP; rebuild it
with `build_simulated_dataset.py --gauges <telangana-hourly-2021-25.csv>`.

Kaggle (checked 2026-11-29): no usable real dataset. "Flood Risk in India" says
in its file description that it is synthetic. "Urban Flood Dataset of
Bangalore" has perfectly uniform columns and no description. Neither has
timestamps.

Hyderabad photo test (`outputs/hyderabad-photo-test.json`): the camera model
flagged water in 17 of the 22 photos attached to the 2026 Hyderabad reports.
All 5 misses were dark night-time video screenshots. One screenshot's white
page margin was also marked as water. These are social-media screenshots, not
CCTV frames, so night-time camera performance still needs testing.

The camera re-test is in `outputs/camera-test-report.json`. The script is
`work/camera_eval.py`, or `tools/camera_eval.py` in the backup ZIP.
It gave 91.8% water IoU on the 66 held-out public test photos, matching the
model card, with no water flagged on 9 dry-road photos. The demo plan is in
`outputs/DEMO_SCRIPT.md`.

## People counting (NEXTRAF)

Every camera frame is also checked for people. The detector is the teammate
project NEXTRAF's model, Ultralytics YOLO26n pretrained on COCO, converted from
ExecuTorch to ONNX so that it needs no PyTorch. It lives in
`floodfront_camera/model/people/`.

- On NEXTRAF's 25 frames it gave the same counts as the teammate's `.pte`.
- It takes about 30-50 ms per frame.
- The page shows people as orange boxes and reports how many stand in the road
  area. Sites with people in road water rank first.
- The count accuracy is not measured.
- The model weights are AGPL-3.0. See `model/people/LICENSE-NOTE.txt`.

## Setup on another laptop

From this folder, using Python 3.12:

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\floodfront_camera\requirements-inference.txt   # or requirements.txt in the backup ZIP
.\.venv\Scripts\python.exe -m floodfront_live
~~~

Run the automated checks (they use throwaway test rows built in a temporary
folder, never real or saved data):

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
~~~

See **BACKEND_HANDOFF.md** for the backend contract, **HANDOFF.md** for using
the Python library directly, and **INTEGRATION.md** for connecting a camera on
another laptop and a separate dashboard.
