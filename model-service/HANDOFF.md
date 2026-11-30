# FloodFront Python library notes

**Connecting a website? Read BACKEND_HANDOFF.md first.** It covers the HTTP
API. This file covers calling the Python code directly, without HTTP, and
the training details.

Python 3.12, CPU ONNX Runtime, NumPy, and Pillow were used for the laptop test.
Install the pinned dependencies from floodfront_camera/requirements-inference.txt.
Load WaterDetector once per process and reuse it for incoming frames.

The backend supplies a timestamped forecast, recent rainfall if available, and
a frame for each site. It passes site observations to build_priorities, which
returns an ordered list for review. Use consistent site IDs to join these feeds.

~~~python
from datetime import datetime, timedelta, timezone
from pathlib import Path

from floodfront_camera.vision import WaterDetector
from floodfront_risk import build_priorities

MODEL_DIR = Path(__file__).resolve().parent / "floodfront_camera" / "model"
detector = WaterDetector(MODEL_DIR)


def rank_site(site_id, image, road_polygon, captured_at, forecast_mm, fetched_at,
              as_of, observed_hour=None):
    camera, mask = detector.predict(image, road_polygon=road_polygon)
    camera["captured_at"] = captured_at.isoformat()
    rain = {}
    if forecast_mm is not None:
        rain["forecast"] = {
            "valid_from": as_of.isoformat(),
            "valid_through": (as_of + timedelta(hours=1)).isoformat(),
            "rain_mm": forecast_mm,
            "fetched_at": fetched_at.isoformat(),
        }
    if observed_hour is not None:
        rain["observed"] = observed_hour
    snapshot = {
        "mode": "live",
        "as_of": as_of.isoformat(),
        "sites": [{"id": site_id, "rain": rain, "camera": camera}],
    }
    return build_priorities(snapshot), mask
~~~

Use one timestamp with a timezone for the decision time, for example
datetime.now(timezone.utc). The forecast amount must represent the whole hour
starting exactly at that timestamp, even if a weather service sends hour bins.
Set issued_at when the source reports the actual forecast issue time. The
engine otherwise checks fetched_at. Fetch time is the time that the backend
received the forecast.

Supply an observed hour as a dictionary with through, available_at, and
last_60m_mm. through is the end of the measured period and available_at is
when the measurement became available. Add last_180m_mm when measured for
the same site and period end. To send a weather-model estimate instead, use
rain.estimated_recent with through, fetched_at, and last_60m_mm. Omit any
unavailable rain fields. A cumulative gauge total belongs in the dashboard
with its measurement period.

Use the camera's actual captured_at and a Pillow image. The road polygon
contains x/y points in pixel coordinates after applying EXIF orientation.
Omit camera when there is no fresh image. Send several site dictionaries in
the same snapshot for a ranked list. Keep the detector's mask if you want to
draw the water overlay in the site dashboard.

The live provider code is included as an example. Open-Meteo provides modeled
precipitation. The Telangana Development Planning Society's public report
provides the accumulated station reading for its displayed period. Weather
and camera inputs use the same backend contract if the organizers supply
another feed.

## If the organizers provide historical data

floodfront_risk/training.py includes utilities to assemble labeled examples
and evaluate a small rainfall model. For training, map the organizer data to
site IDs, times the readings were recorded and available, and verified flood
and clear-road outcomes. See RAIN_FIELDS and OUTCOME_FIELDS in that module.
Evaluate on held-out event groups before passing a historical RainModel
artifact as the optional model argument to build_priorities. The live watch
currently runs using thresholds and camera evidence.

## Next-hour flood model

`floodfront_risk/flood_training.py` is the separate training path for a
next-hour site-risk model. It uses last 60-minute rain, last 180-minute rain,
forecast rain for the next hour, and a checked official-hotspot flag. Camera
water detection stays a separate current-condition signal. pH and turbidity are
water-quality readings and are not flood-model features. Water-level sensor
features can be added after sensor units and matching historical labels are
known.

The header-only `floodfront_risk/flood_training_template.csv` documents the
required data; `floodfront_risk/TRAINING_DATA.md` defines each column. Each row
needs exactly one verified flood start within the next
hour or a site monitored clear through that whole hour. Rain and forecast values
must include their valid periods and availability times so the trainer can
reject future-data leakage. Rain start/end columns must describe exact 60-minute
and 180-minute windows. `known_hotspot` must reflect a checked site list;
unknown is not the same as false. The trainer groups holdout rows by rain event
and saves a model only when it has usable verified outcomes. This checks later
events; it checks unseen-site performance only when the holdout includes sites
absent from training. No trained next-hour flood model is included while those
labels are unavailable.

After preparing `floodfront_risk/flood_examples.csv`, validate and then train:

~~~powershell
python -m floodfront_risk.flood_training --examples floodfront_risk/flood_examples.csv --check-only
python -m floodfront_risk.flood_training --examples floodfront_risk/flood_examples.csv --model-out floodfront_risk/flood_model.json
~~~

The report includes holdout precision, recall, balanced accuracy, ranking AUC,
the same confusion counts for the 20 mm rain rule, and a `warnings` list. Do
not load the model for a demo if a warning says it did not beat the rain rule,
and do not quote its numbers while a warning says there are too few flood
onsets. The saved JSON carries a `provenance` block (training rows, onsets,
event IDs, training time). `tests/test_flood_training.py` covers the leakage
checks, the event split, and the live engine with and without a model.

Load the resulting artifact into the local demo with:

~~~powershell
python -m floodfront_live --risk-model floodfront_risk/flood_model.json
~~~

The live API accepts `known_hotspot`, `site_id`, and `site_name`. A model score
appears only when all required rain inputs and the checked hotspot status are
available. The score is an uncalibrated ranking score, not a flood probability.
The demo continues to run without a model artifact.

A model trained from rows with weak `label_quality` values has
`data_kind: "weak_historical"`. The live API then reports
`flood_model_status: "loaded_weak_label_demo_model"` and
`flood_risk_model.model_data_kind`, and includes `flood_model_provenance`. A
dashboard must show that label next to any score. The weak demo dataset and
model are in `floodfront_risk/weak_data/` (see README).

Use the same stable `site_id` in training and live requests to apply that site's
learned adjustment. Unknown site IDs use the shared rainfall/hotspot model.

In a site snapshot, set `known_hotspot` only after checking the site against an
official map or list. Pass an already-loaded artifact separately:

~~~python
from floodfront_risk import FloodRiskModel, build_priorities

risk_model = FloodRiskModel.load("floodfront_risk/flood_model.json")
result = build_priorities(snapshot, flood_model=risk_model)
~~~

The packaged local server still listens only on loopback. A camera on another
laptop needs a separately hosted or tunneled HTTPS backend with access tokens,
an origin allowlist, and frame-size limits; the local demo is not configured as
a public server. **INTEGRATION.md** gives the endpoint contract.

## Model and data attribution

The detector was fine-tuned on the [Image Dataset for Roadway Flooding](https://data.mendeley.com/datasets/t395bwcvbw/1)
by Cem Sazara, Mecit Cetin and Khan Iftekharuddin, version 1, DOI
10.17632/t395bwcvbw.1, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The starting weights were [NVIDIA SegFormer-B0](https://huggingface.co/nvidia/segformer-b0-finetuned-ade-512-512/tree/489d5cd81a0b59fab9b7ea758d3548ebe99677da).
Keep the included NVIDIA license and this attribution with the model. The
derivative model is distributed under that license for research and evaluation.
Model benchmark details are in floodfront_camera/model/model_info.json.

Public sources for the test bench are the [Open-Meteo forecast API](https://open-meteo.com/en/docs)
and the [Telangana GHMC rainfall report](https://tgdps.telangana.gov.in/liveghmcrain.jsp).
