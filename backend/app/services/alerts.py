"""Alert lifecycle (BUILD_PROMPT §9.3): open -> acknowledged -> approved -> issued -> resolved, or dismissed.

FloodFront never acts by itself: each step is a person's action, and each is written to the
append-only audit log with who, what, when, before and after.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import APPROVER_ROLES, CONSOLE_ROLES, Alert, User
from app.services import audit

COUNT_BASED_RULES = {"people_in_water_above", "vehicles_in_water_above"}


@dataclass(frozen=True)
class Transition:
    allowed_from: frozenset[str]
    to: str
    roles: tuple[str, ...]
    verb: str


TRANSITIONS: dict[str, Transition] = {
    "acknowledge": Transition(frozenset({"open"}), "acknowledged", CONSOLE_ROLES, "acknowledged"),
    "approve": Transition(frozenset({"acknowledged"}), "approved", APPROVER_ROLES, "approved"),
    "issue": Transition(frozenset({"approved"}), "issued", APPROVER_ROLES, "marked as issued"),
    "resolve": Transition(frozenset({"issued"}), "resolved", APPROVER_ROLES, "resolved"),
    "dismiss": Transition(frozenset({"open", "acknowledged", "approved"}), "dismissed", APPROVER_ROLES, "dismissed"),
}


class TransitionError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


async def transition(
    db: AsyncSession, alert_id: int, action: str, user: User, now: datetime,
    *, note: str | None = None, reason: str | None = None,
) -> tuple[Alert, str]:
    """Apply one lifecycle step. Returns (alert, previous status)."""
    step = TRANSITIONS.get(action)
    if step is None:
        raise TransitionError(404, "unknown_action", f"Unknown alert action '{action}'.")
    alert = await db.scalar(select(Alert).where(Alert.id == alert_id).with_for_update())
    if alert is None:
        raise TransitionError(404, "alert_not_found", f"Alert #{alert_id} does not exist.")
    if user.role not in step.roles:
        raise TransitionError(403, "forbidden", f"Only {' or '.join(step.roles)} accounts can {action} an alert.")
    if alert.status not in step.allowed_from:
        needed = " or ".join(sorted(step.allowed_from))
        raise TransitionError(409, "invalid_transition", f"Alert #{alert.id} is {alert.status}; to {action} it, it must be {needed}.")
    if action == "dismiss" and not (reason and reason.strip()):
        raise TransitionError(422, "reason_required", "Give a reason for dismissing the alert.")
    if action == "approve" and alert.rule_type in COUNT_BASED_RULES and not alert.evidence.get("detection_confirmed"):
        raise TransitionError(409, "detection_not_confirmed", "An operator must confirm the detection before approval.")

    previous = alert.status
    alert.status = step.to
    if action == "acknowledge":
        alert.acknowledged_at, alert.acknowledged_by = now, user.id
    elif action == "approve":
        alert.approved_at, alert.approved_by = now, user.id
    elif action == "issue":
        alert.issued_at, alert.issued_by = now, user.id
    else:
        alert.closed_at, alert.closed_by = now, user.id
        if action == "dismiss":
            alert.dismissed_reason = reason.strip() if reason else None

    await audit.record(
        db, actor=user, entity_type="alert", entity_id=alert.id, alert_id=alert.id, action=action,
        before={"status": previous}, after={"status": alert.status},
        note=(reason.strip() if action == "dismiss" and reason else note),
    )
    return alert, previous
