# FloodFront

A flood command dashboard designed for HYDRAA (Hyderabad), built for CipherCop 2026, Track 2.

Water-level sensor nodes (ESP32 + ultrasonic + LoRa) report through a gateway. FloodFront turns
their readings into depth, rise rate and time-to-unsafe-depth. It raises alerts that officials
acknowledge and approve, and shows it all on an operator console and a wall screen within 2 s of
each packet.

**Status: Phase 1 (live sensor loop) plus the AI team's models.** The model service in
`model-service/` ranks every hotspot for review from live rain (Forecast & risk review page) and
checks road photos for water and people (Cameras page). Action cards and the other pages come in
later phases (`docs/ARCHITECTURE.md` §13).

## The AI models (`model-service/`)

Built by the AI team and kept as they delivered it; see `model-service/README.md` and
`model-service/API_GUIDE.md`.

| Model | What it does | File |
| --- | --- | --- |
| Flood-risk ranking (logistic, weak labels) | Ranks sites for review from rain in the last hour, last 3 hours and next hour, and GHMC-list status. Its score ranks sites: it is not a probability. | `floodfront_risk/weak_data/news_weak_flood_model.json` |
| Water segmentation (SegFormer-B0) | Share of the road area that is water in a photo | `floodfront_camera/model/*.onnx` |
| People counter (YOLO26n, from NEXTRAF) | People in the photo and on the road area | `floodfront_camera/model/people/yolo26n_640.onnx` |

The backend calls it only through `MODEL_SERVICE_URL` with `MODEL_SERVICE_TOKEN` (the service's
`FLOODFRONT_API_TOKEN`). Without them every model area says "Model not connected" and nothing else
changes. Run it locally (Python 3.12+):

```powershell
cd model-service
py -3.13 -m venv .venv; .venv\Scripts\pip install -r requirements.txt uvicorn
$env:FLOODFRONT_API_TOKEN = "<a random secret of 16+ characters>"
.venv\Scripts\python -m uvicorn app:app --port 8800
# backend .env: MODEL_SERVICE_URL=http://127.0.0.1:8800 and MODEL_SERVICE_TOKEN=<the same secret>
```

Licences: the water model keeps NVIDIA's SegFormer licence (non-commercial); the people model's
weights are AGPL-3.0 (Ultralytics). See the licence files next to each model.

## The rules it keeps

- **No fake data.** Every number comes from a sensor, a model or a file someone uploaded. A missing value shows "—" with the reason, never 0.
- **Every number shows its source and age.** Old readings are marked stale. Replayed data carries a REPLAY banner.
- **AI recommends, officials decide.** Alerts need an approver, and every step is in the audit log.
- **HYDRAA staff only.** There are no public pages and no self sign-up.

The full brief is `docs/BUILD_PROMPT.md`, and `scripts/check_no_fake_data.sh` guards the first rule in CI.

---

## Run it

Pick one route. Both end with the site on your computer and an admin account you created.

### Route A: Windows, no Docker (what the demo laptop uses)

Needs Python 3.11 and Node 22.

```powershell
# 1. Database: a portable PostgreSQL 16 + PostGIS. No installer, no admin rights, localhost only.
#    Download the two zips named in the script's header once, then:
powershell -ExecutionPolicy Bypass -File scripts\windows\pg-portable.ps1 install -PgZip <postgresql zip> -PostgisZip <postgis zip>
powershell -ExecutionPolicy Bypass -File scripts\windows\pg-portable.ps1 start
#    "install" also writes DATABASE_URL and TEST_DATABASE_URL into the git-ignored .env.

# 2. Backend
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m app.cli migrate
.venv\Scripts\python -m app.cli create-admin --username <name> --display-name "<Full name>"   # asks for a password
.venv\Scripts\python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000

# 3. Website (a second terminal)
cd frontend
npm ci
npm run dev          # http://localhost:5173 (API and live updates are proxied to port 8000)
```

**Demo mode** runs one process instead of two. Run `npm run build` once, set `FRONTEND_DIST=frontend/dist` in `.env`, and start the backend. It then serves the site itself on http://127.0.0.1:8000.

### Route B: Docker

```bash
cp .env.example .env        # then set POSTGRES_PASSWORD
docker compose up --build
docker compose exec backend python -m app.cli create-admin --username <name> --display-name "<Full name>"
# open http://localhost:8080
```

This starts three containers:
- PostGIS;
- the backend, which runs migrations on start;
- nginx, which serves the built site and forwards `/api` and `/ws`.

### Connect real sensors

See **`docs/HARDWARE_INTEGRATION.md`**. It covers wiring, flashing `firmware/node` and `firmware/gateway`, the serial bridge (`tools/serial_bridge.py`), calibration, and a `curl` example.

---

## Hotspots and rain

A fresh install has no hotspots. To load the interim list of 29 Hyderabad waterlogging areas (every row cited, see `data/hotspots/README.md`):

```
python tools/import_hotspots.py data/hotspots/hyderabad-waterlogging-areas.csv
```

The backend then fetches rain estimates for each hotspot from Open-Meteo every 15 min. These are free model estimates, labelled MODEL, and the backend needs internet access for them. Run `python -m app.cli refresh-rain` from `backend/` to fetch them once by hand, and set `OPEN_METEO_URL=` (empty) to switch them off.

The map has no street basemap unless `MAP_STYLE_URL` is set (`.env.example`).

## Hosted on Vercel

`vercel.json` deploys the site, the backend and the model service (private: only the backend reaches it, through a service binding that sets `MODEL_SERVICE_URL`) to one Vercel project, with a Neon Postgres from the Vercel Marketplace (`DATABASE_URL`, `DATABASE_URL_UNPOOLED`). The project also needs these settings:

```
LIVE_TRANSPORT=poll   DB_POOL=null   RUN_SCHEDULER=false   COOKIE_SECURE=true   CLIENT_IP_HEADER=x-real-ip
MODEL_SERVICE_TOKEN=<secret>   FLOODFRONT_API_TOKEN=<the same secret>
MAP_STYLE_URL=...     MAP_STYLE_URL_DARK=...   (optional basemap; add its host to the CSP in vercel.json)
```

The steps:
1. Migrate the database and create the first admin from your computer, with the production URLs in the environment: `python -m app.cli migrate`, `create-admin`, and optionally `python tools/import_hotspots.py ...`.
2. Deploy with `vercel deploy --prod`.

Live updates there come by polling every 4 s, not over a WebSocket (ARCHITECTURE §14).

The hosted demo also sets `OPEN_ACCESS_USER=guest`: it opens without sign-in, and every visitor shares one account with full access. Never set it on a real install.

## Tests

```powershell
# Backend (needs TEST_DATABASE_URL; each test runs in a throwaway schema)
backend\.venv\Scripts\python -m pytest -q

# Website
cd frontend
npm run typecheck
npm test
npm run build

# No-fake-data guard (also runs as a pre-commit hook: git config core.hooksPath .githooks)
bash scripts/check_no_fake_data.sh
```

The Phase 1 acceptance check runs against a live server: `tests/acceptance/live_check.py`. See HARDWARE_INTEGRATION.md §6.

CI (`.github/workflows/ci.yml`) runs on every push and pull request:
- the guard;
- the backend tests against PostGIS;
- the website checks;
- a compile of both firmware sketches.

---

## Repository

```
frontend/            React + TypeScript website: wall view and operator console
backend/app/         FastAPI app: api/, models/, schemas/, services/, cli.py
model-service/       the AI team's models and their API (app.py hosts it; python -m floodfront_api on a laptop)
backend/alembic/     database migrations
firmware/node/       ESP32 sensor node sketch (Arduino IDE)
firmware/gateway/    ESP32 LoRa gateway sketch
tools/               serial_bridge.py
scripts/             check_no_fake_data.sh, windows/pg-portable.ps1
tests/               backend tests, acceptance check (app code never imports tests/)
docs/                BUILD_PROMPT, ARCHITECTURE, QUESTIONS, HARDWARE_INTEGRATION
```

Open questions for the team are in `docs/QUESTIONS.md`. Answer them in place.

## Secrets

Settings come from environment variables or a git-ignored `.env` (see `.env.example`). Never
commit any of these, because this repository is public:
- `.env`;
- the gateway keys;
- `firmware/**/secrets.h`;
- an admin password.

## Licence

MIT, see `LICENSE`.
