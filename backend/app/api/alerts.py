"""Alerts, their lifecycle actions and the audit log."""

from __future__ import annotations

import csv
import io
import json
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import AwareDatetime
from sqlalchemy import case, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ApiError, console_user
from app.db import get_db
from app.models import ACTIVE_ALERT_STATUSES, CLOSED_ALERT_STATUSES, SEVERITY_RANK, Alert, AlertEvent, AlertRule, User
from app.schemas.api import AlertActionIn
from app.services import alerts as alerts_mod
from app.services.views import alert_user_ids, alert_view, user_labels
from app.timeutil import iso, utcnow

router = APIRouter(tags=["alerts"])


_FORMULA_START = ("=", "+", "-", "@", chr(9), chr(13))  # chr(9) tab, chr(13) carriage return


def _csv_cell(value: object) -> object:
    """Notes and names are typed by people: a cell starting with = + - @ (or a tab/CR) would run as a
    formula in Excel or Sheets. A leading apostrophe makes the spreadsheet show it as plain text."""
    if isinstance(value, str) and value[:1] in _FORMULA_START:
        return "'" + value
    return value


def _event_view(e: AlertEvent) -> dict:
    return {"id": e.id, "at": iso(e.at), "actor": e.actor_label, "entity_type": e.entity_type,
            "entity_id": e.entity_id, "alert_id": e.alert_id, "action": e.action,
            "before": e.before, "after": e.after, "note": e.note}


async def _rules_by_id(db: AsyncSession) -> dict[int, AlertRule]:
    return {r.id: r for r in (await db.scalars(select(AlertRule))).all()}


@router.get("/alerts")
async def list_alerts(
    scope: Literal["active", "closed", "all"] = "active",
    limit: int = Query(default=100, ge=1, le=500),
    user: User = Depends(console_user),
    db: AsyncSession = Depends(get_db),
):
    severity_order = case(SEVERITY_RANK, value=Alert.severity, else_=0)
    stmt = select(Alert).order_by(severity_order.desc(), Alert.opened_at.desc()).limit(limit)
    if scope == "active":
        stmt = stmt.where(Alert.status.in_(ACTIVE_ALERT_STATUSES))
    elif scope == "closed":
        stmt = stmt.where(Alert.status.in_(CLOSED_ALERT_STATUSES)).order_by(None).order_by(Alert.closed_at.desc())
    rows = list((await db.scalars(stmt)).all())
    labels = await user_labels(db, alert_user_ids(rows))
    rules = await _rules_by_id(db)
    return {"alerts": [alert_view(a, labels, rules.get(a.rule_id)) for a in rows], "server_now": iso(utcnow())}


@router.get("/alerts/{alert_id}")
async def get_alert(alert_id: int, user: User = Depends(console_user), db: AsyncSession = Depends(get_db)):
    alert = await db.get(Alert, alert_id)
    if alert is None:
        raise ApiError(404, "alert_not_found", f"Alert #{alert_id} does not exist.")
    events = (await db.scalars(select(AlertEvent).where(AlertEvent.alert_id == alert_id).order_by(AlertEvent.at))).all()
    labels = await user_labels(db, alert_user_ids([alert]))
    rule = await db.get(AlertRule, alert.rule_id)
    return {"alert": alert_view(alert, labels, rule), "events": [_event_view(e) for e in events]}


@router.post("/alerts/{alert_id}/{action}")
async def alert_action(
    alert_id: int,
    action: Literal["acknowledge", "approve", "issue", "resolve", "dismiss"],
    request: Request,
    body: AlertActionIn | None = None,
    user: User = Depends(console_user),
    db: AsyncSession = Depends(get_db),
):
    body = body or AlertActionIn()
    try:
        alert, previous = await alerts_mod.transition(db, alert_id, action, user, utcnow(), note=body.note, reason=body.reason)
    except alerts_mod.TransitionError as err:
        await db.rollback()
        raise ApiError(err.status, err.code, err.message) from err
    await db.commit()
    labels = await user_labels(db, alert_user_ids([alert]))
    rule = await db.get(AlertRule, alert.rule_id)
    view = alert_view(alert, labels, rule)
    request.app.state.hub.publish("alert_event", {"alert": view, "action": action, "previous": previous,
                                                  "actor": user.username})
    return {"alert": view}


@router.get("/audit")
async def audit_log(
    entity_type: str | None = None,
    entity_id: str | None = None,
    alert_id: int | None = None,
    actor: str | None = None,
    start: AwareDatetime | None = Query(default=None, alias="from"),
    end: AwareDatetime | None = Query(default=None, alias="to"),
    limit: int = Query(default=200, ge=1, le=5000),
    format: Literal["json", "csv"] = "json",
    user: User = Depends(console_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(AlertEvent).order_by(AlertEvent.at.desc(), AlertEvent.id.desc()).limit(limit)
    if entity_type:
        stmt = stmt.where(AlertEvent.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AlertEvent.entity_id == entity_id)
    if alert_id is not None:
        stmt = stmt.where(AlertEvent.alert_id == alert_id)
    if actor:
        stmt = stmt.where(AlertEvent.actor_label == actor)
    if start:
        stmt = stmt.where(AlertEvent.at >= start)
    if end:
        stmt = stmt.where(AlertEvent.at <= end)
    events = [_event_view(e) for e in (await db.scalars(stmt)).all()]
    if format == "json":
        return {"events": events}
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "at_utc", "actor", "entity_type", "entity_id", "alert_id", "action", "before", "after", "note"])
    for e in events:
        writer.writerow([_csv_cell(v) for v in (
            e["id"], e["at"], e["actor"], e["entity_type"], e["entity_id"], e["alert_id"] or "", e["action"],
            json.dumps(e["before"], ensure_ascii=False) if e["before"] is not None else "",
            json.dumps(e["after"], ensure_ascii=False) if e["after"] is not None else "", e["note"] or "")])
    return Response(content=buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="floodfront-audit.csv"'})
