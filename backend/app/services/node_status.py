"""Node-status sweep (every 2 s): never_seen | online | stale (> 3x interval) | offline (> 10x)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Node
from app.services import rules as rules_mod
from app.services.derive import node_status
from app.services.pubsub import Hub
from app.services.views import alert_view
from app.timeutil import iso, utcnow


def _age_text(seconds: float) -> str:
    if seconds < 120:
        return f"{seconds:.0f} s"
    if seconds < 7200:
        return f"{seconds / 60:.0f} min"
    return f"{seconds / 3600:.1f} h"


async def sweep(sessionmaker: async_sessionmaker[AsyncSession], hub: Hub | None, now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or utcnow()
    changes: list[dict[str, Any]] = []
    outcomes: list[rules_mod.Outcome] = []
    cleared: list[int] = []
    async with sessionmaker() as db:
        nodes = (await db.scalars(select(Node).with_for_update(skip_locked=True))).all()
        rules = await rules_mod.load_rules(db)
        offline_rule = rules_mod.find_rule(rules, "node_offline")
        for node in nodes:
            status = node_status(node.last_seen_at, node.expected_interval_s, now)
            if status == node.status:
                continue
            previous = node.status
            node.status = status
            node.status_changed_at = now
            changes.append({"node_id": node.node_id, "status": status, "previous": previous,
                            "last_seen_at": iso(node.last_seen_at), "status_changed_at": iso(now)})
            if status == "offline" and offline_rule is not None and offline_rule.enabled and node.last_seen_at:
                age = _age_text((now - node.last_seen_at).total_seconds())
                trig = rules_mod.Trigger(
                    rule=offline_rule, subject_key=f"node:{node.node_id}",
                    title=f"{node.name} ({node.node_id}) offline: no packet for {age}",
                    origin="live", crossed_at=now, node_id=node.node_id, hotspot_id=node.hotspot_id,
                    evidence={"node_id": node.node_id, "node_name": node.name, "last_seen_at": iso(node.last_seen_at),
                              "expected_interval_s": node.expected_interval_s},
                )
                outcome = await rules_mod.raise_alert(db, trig, now)
                if outcome:
                    outcomes.append(outcome)
            elif status == "online" and previous in ("offline", "stale"):
                cleared += await rules_mod.mark_cleared(db, "node_offline", f"node:{node.node_id}", "live", now)
        await db.commit()
    if hub is not None:
        for change in changes:
            hub.publish("node_status", change)
        for o in outcomes:
            hub.publish("alert", {"kind": o.kind, "alert": alert_view(o.alert)})
        if cleared:
            hub.publish("alerts_cleared", {"ids": cleared})
    return changes
