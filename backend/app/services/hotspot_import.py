"""Hotspot CSV import (BUILD_PROMPT §5.2 item 11, DATA_IMPORT.md).

Columns: id, name, type, lat, lon, police_station, zone, source. `source` is required on every row:
no hotspot without a citation (rule 1). Rows are validated as a whole file first; nothing is written
unless every row is valid. Existing ids are updated, new ids are added, and nothing is deleted.
"""

from __future__ import annotations

import csv
import io
import math
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Hotspot, User
from app.services import audit
from app.timeutil import utcnow

COLUMNS = ["id", "name", "type", "lat", "lon", "police_station", "zone", "source"]
REQUIRED = ["id", "name", "lat", "lon", "source"]
ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,31}$")


@dataclass
class ImportResult:
    added: int
    updated: int
    unchanged: int


class ImportProblem(ValueError):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems[:5]))
        self.problems = problems


def _float(value: str, field: str, row: int, problems: list[str], lo: float, hi: float) -> float | None:
    try:
        number = float(value)
    except ValueError:
        problems.append(f"row {row}: {field} '{value}' is not a number")
        return None
    if not math.isfinite(number) or not lo <= number <= hi:
        problems.append(f"row {row}: {field} {value} is outside {lo}..{hi}")
        return None
    return number


def parse(text: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    header = [h.strip() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        raise ImportProblem([f"missing column(s): {', '.join(missing)} (expected {', '.join(COLUMNS)})"])
    unknown = [h for h in header if h not in COLUMNS]
    if unknown:
        raise ImportProblem([f"unknown column(s): {', '.join(unknown)} (expected {', '.join(COLUMNS)})"])
    problems: list[str] = []
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for n, raw in enumerate(reader, start=2):
        r = {k.strip(): (v or "").strip() for k, v in raw.items() if k}
        for field in REQUIRED:
            if not r.get(field):
                problems.append(f"row {n}: {field} is empty" + (" (every hotspot needs a citation)" if field == "source" else ""))
        hid = r.get("id", "")
        if hid and not ID_PATTERN.match(hid):
            problems.append(f"row {n}: id '{hid}' must be 1-32 letters, digits, '-', '_' or '.'")
        if hid in seen:
            problems.append(f"row {n}: id '{hid}' appears twice")
        seen.add(hid)
        lat = _float(r.get("lat", ""), "lat", n, problems, -90, 90) if r.get("lat") else None
        lon = _float(r.get("lon", ""), "lon", n, problems, -180, 180) if r.get("lon") else None
        rows.append({"hotspot_id": hid, "name": r.get("name", "")[:160], "type": r.get("type") or None,
                     "lat": lat, "lon": lon, "police_station": r.get("police_station") or None,
                     "zone": r.get("zone") or None, "source": r.get("source", "")})
    if not rows:
        problems.append("the file has no rows")
    if problems:
        raise ImportProblem(problems)
    return rows


FIELDS = ("name", "type", "lat", "lon", "police_station", "zone", "source")


async def apply(db: AsyncSession, rows: list[dict[str, Any]], *, actor: User | None, actor_label: str | None,
                file_name: str) -> ImportResult:
    existing = {h.hotspot_id: h for h in (await db.scalars(
        select(Hotspot).where(Hotspot.hotspot_id.in_([r["hotspot_id"] for r in rows])))).all()}
    added = updated = unchanged = 0
    now = utcnow()
    for r in rows:
        h = existing.get(r["hotspot_id"])
        if h is None:
            db.add(Hotspot(**r, imported_at=now, imported_by=actor.id if actor else None))
            added += 1
        elif any(getattr(h, f) != r[f] for f in FIELDS):
            for f in FIELDS:
                setattr(h, f, r[f])
            h.imported_at, h.imported_by = now, actor.id if actor else None
            updated += 1
        else:
            unchanged += 1
    await db.flush()
    await audit.record(db, actor=actor, actor_label=actor_label, entity_type="hotspots", entity_id=file_name[:64],
                       action="imported", after={"added": added, "updated": updated, "unchanged": unchanged,
                                                 "file": file_name})
    return ImportResult(added, updated, unchanged)
