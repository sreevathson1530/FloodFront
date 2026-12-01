"""Import hotspots from a CSV into the FloodFront database (BUILD_PROMPT §12, DATA_IMPORT.md).

    python tools/import_hotspots.py data/hotspots/hyderabad-waterlogging-areas.csv

Uses the backend's settings (DATABASE_URL from .env) and its virtualenv. Same as
`python -m app.cli import-hotspots <csv>` run from backend/. Every row needs a `source`.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    csv_path = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(ROOT / "backend"))
    import os

    os.chdir(ROOT / "backend")  # the settings read backend/.env or ../.env
    from app.cli import main

    main(["import-hotspots", str(csv_path)])
