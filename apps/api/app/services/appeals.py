"""Appeals and correction requests (Phase 5; owner's choices).

The owner or author of a decision's subject may ask, once per decision and within `moderation.appeal_days`, for
another look at: a rejected or suspended item of any moderated type, a rejected business claim or verification, a
rejected organizer verification, or the suspension of their own account. Anyone holding `appeals.review` (plus the
permission of that kind of decision) decides; upheld appeals undo the decision with a history row, denied ones are
final and carry a reason.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError, not_found
from app.models import AuditLog, BusinessClaim, ModerationEvent, OrganizerVerification, User
from app.services import moderation as mod
from app.services.registry import get_setting

SUBJECTS_EXTRA = ("claim", "verification", "account")
OUTCOMES = ("upheld", "denied")
# The permission the decider needs besides appeals.review, per kind of subject.
DECIDER_PERMISSION = {"claim": "businesses.verify", "verification": "organizers.verify", "account": "users.suspend"}


def subject_types() -> list[str]:
    return list(mod.MODERATABLE) + list(SUBJECTS_EXTRA)


def decider_permission(subject_type: str) -> str:
    return DECIDER_PERMISSION.get(subject_type, "moderation.review")


@dataclass
class Decision:
    subject_type: str
    subject_id: str
    ref: str  # unique per decision: one appeal each
    decision: str  # rejected | suspended
    reason: str | None
    note: str
    decided_at: datetime
    owner_id: uuid.UUID | None
    label: str
    item: object | None = None


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise not_found("Item") from None


async def current_decision(db: AsyncSession, subject_type: str, subject_id: str) -> Decision | None:
    """The decision standing on the subject now (None when nothing is rejected or suspended)."""
    if subject_type in mod.MODERATABLE:
        a, item = await mod.load(db, subject_type, subject_id)
        if item.status not in mod.NEEDS_REASON:
            return None
        ev = (
            await db.execute(
                select(ModerationEvent)
                .where(
                    ModerationEvent.target_type == subject_type,
                    ModerationEvent.target_id == str(item.id),
                    ModerationEvent.to_status == item.status,
                )
                .order_by(ModerationEvent.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if ev is None:
            return None
        return Decision(
            subject_type,
            str(item.id),
            f"mod:{ev.id}",
            item.status,
            ev.reason,
            ev.note,
            ev.created_at,
            a.owner_id(item),
            a.label(item),
            item,
        )
    if subject_type == "claim":
        c = await db.get(BusinessClaim, _uuid(subject_id))
        if c is None:
            raise not_found("Item")
        if c.status != "rejected" or c.decided_at is None:
            return None
        return Decision("claim", str(c.id), f"claim:{c.id}", "rejected", c.reason, c.note, c.decided_at, c.user_id, c.kind, c)
    if subject_type == "verification":
        v = await db.get(OrganizerVerification, _uuid(subject_id))
        if v is None:
            raise not_found("Item")
        if v.status != "rejected" or v.decided_at is None:
            return None
        return Decision("verification", str(v.id), f"verification:{v.id}", "rejected", v.reason, v.note, v.decided_at, v.user_id, "", v)
    if subject_type == "account":
        u = await db.get(User, _uuid(subject_id))
        if u is None:
            raise not_found("Item")
        if u.status != "suspended":
            return None
        row = (
            await db.execute(
                select(AuditLog)
                .where(AuditLog.action == "admin.user_suspended", AuditLog.target_id == str(u.id))
                .order_by(AuditLog.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        return Decision(
            "account", str(u.id), f"account:{row.id}", "suspended", None, u.suspended_reason or "", row.created_at, u.id, u.display_name, u
        )
    raise not_found("Content type")


async def deadline(db: AsyncSession, d: Decision) -> datetime:
    return d.decided_at + timedelta(days=int(await get_setting(db, "moderation.appeal_days")))


def check_owner(d: Decision | None, user_id: uuid.UUID) -> Decision:
    """Only the subject's owner or author may appeal; everyone else gets 404, like for the item itself."""
    if d is None or d.owner_id != user_id:
        raise ApiError(404, "not_found", "Nothing to appeal here.")
    return d
