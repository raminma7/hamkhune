"""Content moderation, shared by every content type.

Statuses: draft → pending → published, with rejected, suspended and archived. TRANSITIONS says who may make each
change: the item's owner, or a reviewer (permission `moderation.review`). Rejecting and suspending need a reason.
Every change writes a history row (moderation_events) and the activity log, and tells the owner when a reviewer
acted. Content types plug in through MODERATABLE: media here; businesses, reviews, review replies and offers register
themselves in app/services/reviews.py (Phase 3); events join in Phase 4.
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError, not_found
from app.models import Media, ModerationEvent, User
from app.models.base import utcnow
from app.services.audit import audit
from app.services.notifications import Outgoing, notify
from app.services.registry import get_setting

STATUSES: tuple[str, ...] = ("draft", "pending", "published", "rejected", "suspended", "archived")
REASONS: tuple[str, ...] = ("spam", "offensive", "wrong_info", "fraud", "copyright", "low_quality", "other")
REPORT_REASONS: tuple[str, ...] = ("spam", "offensive", "wrong_info", "fraud", "copyright", "other")

OWNER = "owner"
REVIEWER = "reviewer"

TRANSITIONS: dict[tuple[str, str], str] = {
    ("draft", "pending"): OWNER,
    ("draft", "published"): OWNER,  # only when the content type doesn't need approval first
    ("rejected", "pending"): OWNER,  # correction: send it again
    ("draft", "archived"): OWNER,
    ("pending", "archived"): OWNER,
    ("published", "archived"): OWNER,
    ("rejected", "archived"): OWNER,
    ("archived", "draft"): OWNER,
    ("pending", "published"): REVIEWER,
    ("pending", "rejected"): REVIEWER,
    ("published", "suspended"): REVIEWER,
    ("suspended", "published"): REVIEWER,
}
NEEDS_REASON = frozenset({"rejected", "suspended"})
OWNER_NOTICE = {
    ("pending", "published"): "content.approved",
    ("pending", "rejected"): "content.rejected",
    ("published", "suspended"): "content.suspended",
    ("suspended", "published"): "content.reinstated",
}


@dataclass(frozen=True)
class Adapter:
    model: type
    label: Callable[[object], str]
    owner_id: Callable[[object], uuid.UUID | None]  # None: nobody to tell (an unclaimed business listing)
    owner_link: str  # where the owner manages their items (web path, without the language)
    pre_approval_setting: str | None
    # Called after every status change, in the same transaction (re-index search, tell others); returns email to send.
    on_change: Callable[[AsyncSession, object, str, str, str], Awaitable[list[Outgoing]]] | None = None
    # Extra fields for the moderation queue and reports.
    summary: Callable[[object], dict] | None = None
    # Called when someone reports the item (e.g. tell the business's managers); returns email to send.
    on_report: Callable[[AsyncSession, object, str], Awaitable[list[Outgoing]]] | None = None


MODERATABLE: dict[str, Adapter] = {
    "media": Adapter(
        Media, lambda m: m.original_name or str(m.id)[:8], lambda m: m.owner_id, "/account/media", "moderation.media_pre_approval"
    ),
}


def adapter(target_type: str) -> Adapter:
    a = MODERATABLE.get(target_type)
    if a is None:
        raise not_found("Content type")
    return a


async def load(db: AsyncSession, target_type: str, target_id: str):
    a = adapter(target_type)
    try:
        key = uuid.UUID(str(target_id))
    except ValueError:
        raise not_found("Item") from None
    item = await db.get(a.model, key)
    if item is None:
        raise not_found("Item")
    return a, item


async def needs_approval(db: AsyncSession, a: Adapter) -> bool:
    return bool(a.pre_approval_setting and await get_setting(db, a.pre_approval_setting))


async def transition(
    db: AsyncSession,
    target_type: str,
    item,
    to: str,
    *,
    actor_id: uuid.UUID,
    role: str,
    reason: str | None = None,
    note: str = "",
    ip: str | None = None,
) -> list[Outgoing]:
    """Moves `item` to status `to` as its owner or as a reviewer. Returns the owner's email to send after commit."""
    a = adapter(target_type)
    frm = item.status
    if to not in STATUSES:
        raise ApiError(422, "invalid_input", "Unknown status.", field="status")
    if TRANSITIONS.get((frm, to)) != role:
        raise ApiError(409, "invalid_transition", "This status change isn't allowed.", status_from=frm, status_to=to)
    if (frm, to) == ("draft", "published") and await needs_approval(db, a):
        raise ApiError(409, "approval_required", "This needs a reviewer's approval first.")
    note = (note or "").strip()
    if to in NEEDS_REASON:
        if reason not in REASONS:
            raise ApiError(422, "reason_required", "Choose a reason.", field="reason")
        if reason == "other" and not note:
            raise ApiError(422, "note_required", "Explain the reason.", field="note")
    else:
        reason = None
    item.status = to
    item.status_changed_at = utcnow()
    db.add(
        ModerationEvent(
            target_type=target_type, target_id=str(item.id), from_status=frm, to_status=to, actor_id=actor_id, reason=reason, note=note
        )
    )
    audit(
        db,
        "moderation.status_changed",
        actor_id=actor_id,
        target_type=target_type,
        target_id=item.id,
        ip=ip,
        status_from=frm,
        status_to=to,
        reason=reason,
    )
    out: list[Outgoing] = []
    if a.on_change is not None:
        out += await a.on_change(db, item, frm, to, role)
    kind = OWNER_NOTICE.get((frm, to)) if role == REVIEWER else None
    owner_id = a.owner_id(item)
    if kind is None or owner_id is None:
        return out
    owner = await db.get(User, owner_id)
    if owner is None:
        return out
    return out + await notify(db, owner, kind, link=a.owner_link, item=a.label(item), type=target_type, reason=reason, note=note)


async def latest_reasons(db: AsyncSession, target_type: str, ids: list[str]) -> dict[str, tuple[str | None, str]]:
    """The reason and note of the newest rejection or suspension of each item."""
    if not ids:
        return {}
    rows = (
        await db.execute(
            select(ModerationEvent)
            .where(
                ModerationEvent.target_type == target_type, ModerationEvent.target_id.in_(ids), ModerationEvent.to_status.in_(NEEDS_REASON)
            )
            .order_by(ModerationEvent.created_at)
        )
    ).scalars()
    return {e.target_id: (e.reason, e.note) for e in rows}
