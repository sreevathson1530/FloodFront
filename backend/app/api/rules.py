"""Alert rules and the interim preset (BUILD_PROMPT §9.1)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ApiError, admin_user, console_user
from app.db import get_db
from app.models import AlertRule, User
from app.schemas.api import RulePatch
from app.services import audit
from app.timeutil import iso, utcnow

router = APIRouter(tags=["rules"])

INTERIM_SOURCE = "Interim: US NWS flood-safety guidance, replace with HYDRAA values"
INTERIM_SOURCE_URL = "https://www.weather.gov/safety/flood-turn-around-dont-drown"
# Depths from §9.1. The severities are FloodFront's suggestion (QUESTIONS.md Q22) and are shown
# with the preset before an admin applies it.
INTERIM_PRESET = [
    {"rule_type": "depth_above_cm", "rule_key": "people_unsafe", "threshold": 15, "severity": "moderate"},
    {"rule_type": "depth_above_cm", "rule_key": "small_car_unsafe", "threshold": 30, "severity": "high"},
    {"rule_type": "depth_above_cm", "rule_key": "large_vehicle_unsafe", "threshold": 45, "severity": "critical"},
    {"rule_type": "projected_time_to_unsafe_below_min", "rule_key": "", "threshold": 15, "severity": "moderate"},
]


def rule_state(r: AlertRule) -> str:
    if not r.enabled:
        if r.numeric and r.threshold is None:
            return "THRESHOLD_NOT_SET"
        return "OFF"
    if r.severity is None:
        return "ON_SEVERITY_NOT_SET"
    return "ON"


def rule_view(r: AlertRule) -> dict:
    return {
        "id": r.id, "rule_type": r.rule_type, "rule_key": r.rule_key, "label": r.label, "unit": r.unit,
        "numeric": r.numeric, "threshold": r.threshold, "severity": r.severity, "enabled": r.enabled,
        "preset_source": r.preset_source, "suppression_min": r.suppression_min, "state": rule_state(r),
        "updated_at": iso(r.updated_at),
    }


def _snapshot(r: AlertRule) -> dict:
    return {"threshold": r.threshold, "severity": r.severity, "enabled": r.enabled,
            "suppression_min": r.suppression_min, "preset_source": r.preset_source}


@router.get("/rules")
async def list_rules(user: User = Depends(console_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(AlertRule).order_by(AlertRule.sort, AlertRule.id))).all()
    return {"rules": [rule_view(r) for r in rows]}


@router.patch("/rules/{rule_id}")
async def patch_rule(rule_id: int, body: RulePatch, request: Request, user: User = Depends(admin_user),
                     db: AsyncSession = Depends(get_db)):
    rule = await db.scalar(select(AlertRule).where(AlertRule.id == rule_id).with_for_update())
    if rule is None:
        raise ApiError(404, "rule_not_found", f"Rule {rule_id} does not exist.")
    changes = body.model_dump(exclude_unset=True)
    if "threshold" in changes and not rule.numeric:
        raise ApiError(422, "not_numeric", f"'{rule.label}' has no threshold.")
    if "enabled" in changes and changes["enabled"] is None:
        raise ApiError(422, "invalid_enabled", "enabled must be true or false.")
    if "suppression_min" in changes and changes["suppression_min"] is None:
        raise ApiError(422, "invalid_suppression", "suppression_min can't be empty.")
    before = _snapshot(rule)
    for key, value in changes.items():
        setattr(rule, key, value)
    if rule.numeric and rule.enabled and (rule.threshold is None or rule.severity is None):
        raise ApiError(422, "rule_incomplete", "Set a threshold and a severity before switching this rule on (Q22).")
    if any(k in changes and before[k] != changes[k] for k in ("threshold", "severity")):
        rule.preset_source = None  # a value changed by hand is no longer the interim preset
    rule.updated_by, rule.updated_at = user.id, utcnow()
    b, a = audit.diff(before, _snapshot(rule))
    if a:
        await audit.record(db, actor=user, entity_type="rule", entity_id=rule.id, action="updated", before=b, after=a)
    await db.commit()
    request.app.state.hub.publish("rules", {"rule": rule_view(rule)})
    return {"rule": rule_view(rule)}


@router.get("/rules/interim-preset")
async def describe_preset(user: User = Depends(console_user)):
    return {"source": INTERIM_SOURCE, "source_url": INTERIM_SOURCE_URL, "values": INTERIM_PRESET,
            "note": "NWS figures are for moving water: 6 in (people), 12 in (most cars), 18-24 in (larger vehicles). "
                    "The severities are a FloodFront suggestion."}


@router.post("/rules/interim-preset")
async def apply_preset(request: Request, user: User = Depends(admin_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(AlertRule).with_for_update())).all()
    by_key = {(r.rule_type, r.rule_key): r for r in rows}
    changed = []
    for item in INTERIM_PRESET:
        rule = by_key.get((item["rule_type"], item["rule_key"]))
        if rule is None:
            continue
        before = _snapshot(rule)
        rule.threshold, rule.severity, rule.enabled = item["threshold"], item["severity"], True
        rule.preset_source = INTERIM_SOURCE
        rule.updated_by, rule.updated_at = user.id, utcnow()
        b, a = audit.diff(before, _snapshot(rule))
        if a:
            await audit.record(db, actor=user, entity_type="rule", entity_id=rule.id, action="interim_preset_applied",
                               before=b, after=a, note=INTERIM_SOURCE)
        changed.append(rule)
    await db.commit()
    for rule in changed:
        request.app.state.hub.publish("rules", {"rule": rule_view(rule)})
    return {"rules": [rule_view(r) for r in sorted(rows, key=lambda r: (r.sort, r.id))]}
