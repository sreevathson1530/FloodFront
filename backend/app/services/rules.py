"""Alert rules (BUILD_PROMPT §9.1) and N4 suppression.

Suppression key = rule family + subject + origin. Water rules (depth, projected time, ceiling)
use the node's hotspot as the subject when it has one, else the node; device rules use the node.
- While an alert for the key is active, new triggers update it instead of opening another.
- A higher severity opens a new alert at once, which supersedes the active one.
- After the alert is closed, the same or lower severity stays quiet for `suppression_min`.
Humans close alerts. A condition that stops holding only sets `cleared_at`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ACTIVE_ALERT_STATUSES, SEVERITY_RANK, Alert, AlertRule, Node, SensorReading
from app.services import audit
from app.services.derive import F_CEILING, F_DISAGREE
from app.timeutil import iso

WATER_FAMILIES = {"depth", "projected_time", "ceiling"}
FAMILY_OF = {
    "depth_above_cm": "depth",
    "projected_time_to_unsafe_below_min": "projected_time",
    "sensor_ceiling_reached": "ceiling",
    "node_offline": "node_offline",
    "sensors_disagree": "sensors_disagree",
    "low_battery": "low_battery",
}


def rank(severity: str | None) -> int:
    return SEVERITY_RANK.get(severity or "", 0)


def fmt(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "—"
    text_ = f"{value:.{digits}f}"
    return text_.rstrip("0").rstrip(".") if "." in text_ else text_


@dataclass
class Trigger:
    rule: AlertRule
    subject_key: str
    title: str
    origin: str
    crossed_at: datetime
    node_id: str | None = None
    hotspot_id: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)

    @property
    def family(self) -> str:
        return FAMILY_OF[self.rule.rule_type]

    @property
    def severity(self) -> str | None:
        return self.rule.severity


@dataclass
class Outcome:
    alert: Alert
    kind: str  # "opened" | "updated"
    superseded: Alert | None = None


async def load_rules(db: AsyncSession) -> list[AlertRule]:
    return list((await db.scalars(select(AlertRule).order_by(AlertRule.sort, AlertRule.id))).all())


def find_rule(rules: list[AlertRule], rule_type: str, rule_key: str = "") -> AlertRule | None:
    return next((r for r in rules if r.rule_type == rule_type and r.rule_key == rule_key), None)


def unsafe_depth_cm(rules: list[AlertRule]) -> float | None:
    """§9.1: the unsafe depth for "projected time" is the people-unsafe value."""
    rule = find_rule(rules, "depth_above_cm", "people_unsafe")
    return rule.threshold if rule else None


def subject_for(node: Node, family: str) -> str:
    if family in WATER_FAMILIES and node.hotspot_id:
        return f"hotspot:{node.hotspot_id}"
    return f"node:{node.node_id}"


async def _lock(db: AsyncSession, family: str, subject_key: str, origin: str) -> None:
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"alert|{family}|{subject_key}|{origin}"})


async def raise_alert(db: AsyncSession, trig: Trigger, now: datetime) -> Outcome | None:
    """Open, update or suppress. Returns None when suppressed (N4)."""
    await _lock(db, trig.family, trig.subject_key, trig.origin)
    latest = await db.scalar(
        select(Alert)
        .where(Alert.family == trig.family, Alert.subject_key == trig.subject_key, Alert.origin == trig.origin)
        .order_by(Alert.opened_at.desc(), Alert.id.desc())
        .limit(1)
    )
    if latest is not None and latest.status in ACTIVE_ALERT_STATUSES:
        if rank(trig.severity) > rank(latest.severity):
            new = await _open(db, trig, now, supersedes=latest)
            await audit.record(
                db, actor=None, entity_type="alert", entity_id=latest.id, alert_id=latest.id, action="superseded",
                note=f"Alert #{new.id} opened at higher severity ({trig.severity})",
            )
            return Outcome(new, "opened", superseded=latest)
        latest.last_triggered_at = now
        latest.trigger_count += 1
        latest.evidence = trig.evidence
        latest.cleared_at = None
        return Outcome(latest, "updated")
    if latest is not None and rank(trig.severity) <= rank(latest.severity):
        if now - latest.last_notified_at < timedelta(minutes=trig.rule.suppression_min):
            return None
    return Outcome(await _open(db, trig, now), "opened")


async def _open(db: AsyncSession, trig: Trigger, now: datetime, supersedes: Alert | None = None) -> Alert:
    alert = Alert(
        rule_id=trig.rule.id,
        rule_type=trig.rule.rule_type,
        rule_key=trig.rule.rule_key,
        family=trig.family,
        subject_key=trig.subject_key,
        title=trig.title,
        severity=trig.severity,
        status="open",
        origin=trig.origin,
        node_id=trig.node_id,
        hotspot_id=trig.hotspot_id,
        evidence=trig.evidence,
        preset_source=trig.rule.preset_source,
        crossed_at=trig.crossed_at,
        opened_at=now,
        last_notified_at=now,
        last_triggered_at=now,
        trigger_count=1,
        supersedes_id=supersedes.id if supersedes else None,
    )
    db.add(alert)
    await db.flush()
    await audit.record(
        db, actor=None, entity_type="alert", entity_id=alert.id, alert_id=alert.id, action="opened",
        after={"status": "open", "severity": alert.severity, "title": alert.title, "rule": trig.rule.label},
    )
    return alert


async def mark_cleared(db: AsyncSession, family: str, subject_key: str, origin: str, now: datetime) -> list[int]:
    result = await db.execute(
        update(Alert)
        .where(
            Alert.family == family,
            Alert.subject_key == subject_key,
            Alert.origin == origin,
            Alert.status.in_(ACTIVE_ALERT_STATUSES),
            Alert.cleared_at.is_(None),
        )
        .values(cleared_at=now)
        .returning(Alert.id)
    )
    return [row[0] for row in result.all()]


def reading_evidence(node: Node, r: SensorReading, rule: AlertRule) -> dict[str, Any]:
    return {
        "node_id": node.node_id,
        "node_name": node.name,
        "reading_id": r.id,
        "depth_cm": r.depth_cm,
        "depth_reason": r.depth_reason,
        "rise_cm_per_min": r.rise_cm_per_min,
        "projected_min_to_unsafe": r.projected_min_to_unsafe,
        "unsafe_depth_cm": r.unsafe_depth_cm,
        "threshold": rule.threshold,
        "unit": rule.unit,
        "battery_mv": r.battery_mv,
        "float_wet": r.float_wet,
        "flags": list(r.flags or []),
        "observed_at": iso(r.observed_at),
        "server_received_at": iso(r.server_received_at),
    }


async def evaluate_reading(
    db: AsyncSession, node: Node, r: SensorReading, rules: list[AlertRule], now: datetime
) -> tuple[list[Outcome], list[int]]:
    """Rules that depend on one sensor reading. Returns (outcomes, ids of alerts that cleared)."""
    outcomes: list[Outcome | None] = []
    cleared: list[int] = []

    def trig(rule: AlertRule, title: str) -> Trigger:
        family = FAMILY_OF[rule.rule_type]
        return Trigger(
            rule=rule, subject_key=subject_for(node, family), title=title, origin=r.origin,
            crossed_at=r.server_received_at, node_id=node.node_id, hotspot_id=node.hotspot_id,
            evidence=reading_evidence(node, r, rule),
        )

    # Depth classes share one family, so a deeper class is a severity rise, not a second alert.
    depth_rules = [x for x in rules if x.rule_type == "depth_above_cm" and x.enabled and x.threshold is not None]
    if r.plotted and r.depth_cm is not None and depth_rules:
        crossed = [x for x in depth_rules if r.depth_cm >= x.threshold]
        if crossed:
            top = max(crossed, key=lambda x: (rank(x.severity), x.threshold))
            title = f"{node.name}: water {fmt(r.depth_cm)} cm, at or above {fmt(top.threshold)} cm ({top.label.lower()})"
            outcomes.append(await raise_alert(db, trig(top, title), now))
        else:
            cleared += await mark_cleared(db, "depth", subject_for(node, "depth"), r.origin, now)

    # Early warning only while the water is still below the unsafe depth; above it, the depth
    # rule speaks, and an active projected-time alert is left as it is (not cleared).
    proj = find_rule(rules, "projected_time_to_unsafe_below_min")
    if proj and proj.enabled and proj.threshold is not None and r.unsafe_depth_cm is not None:
        p = r.projected_min_to_unsafe
        below_unsafe = r.depth_cm is not None and r.depth_cm < r.unsafe_depth_cm
        if below_unsafe and p is not None and p < proj.threshold:
            title = (
                f"{node.name}: unsafe depth ({fmt(r.unsafe_depth_cm)} cm) in about {fmt(p, 0)} min, "
                f"rising {fmt(r.rise_cm_per_min)} cm/min"
            )
            outcomes.append(await raise_alert(db, trig(proj, title), now))
        elif below_unsafe and r.rise_cm_per_min is not None:
            cleared += await mark_cleared(db, "projected_time", subject_for(node, "projected_time"), r.origin, now)

    ceiling = find_rule(rules, "sensor_ceiling_reached")
    if ceiling and ceiling.enabled:
        if F_CEILING in (r.flags or []):
            title = f"{node.name}: water at the sensor ceiling, depth unknown"
            outcomes.append(await raise_alert(db, trig(ceiling, title), now))
        elif r.depth_cm is not None:
            cleared += await mark_cleared(db, "ceiling", subject_for(node, "ceiling"), r.origin, now)

    disagree = find_rule(rules, "sensors_disagree")
    if disagree and disagree.enabled:
        if F_DISAGREE in (r.flags or []):
            title = f"{node.name}: float switch and ultrasonic disagree"
            outcomes.append(await raise_alert(db, trig(disagree, title), now))
        elif r.float_wet is not None and r.depth_cm is not None:
            cleared += await mark_cleared(db, "sensors_disagree", f"node:{node.node_id}", r.origin, now)

    battery = find_rule(rules, "low_battery")
    if battery and battery.enabled and node.low_battery_mv is not None and r.battery_mv is not None:
        if r.battery_mv < node.low_battery_mv:
            title = f"{node.name}: battery {r.battery_mv} mV, below {node.low_battery_mv} mV"
            outcomes.append(await raise_alert(db, trig(battery, title), now))
        else:
            cleared += await mark_cleared(db, "low_battery", f"node:{node.node_id}", r.origin, now)

    return [o for o in outcomes if o is not None], cleared
