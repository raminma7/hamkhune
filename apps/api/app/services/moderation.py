"""Content moderation, shared by every content type.

Statuses: draft → pending → published, with rejected, suspended and archived. TRANSITIONS says who may make each
change: the item's owner, a reviewer (permission `moderation.review`) or the platform itself (SYSTEM: an item with
many reports goes back to review). Rejecting and suspending need a reason: one administrators defined for that content
type and action (`moderation_reasons`, Phase 5), or, while there are none, the built-in REASONS.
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
from app.models import Media, ModerationEvent, ModerationReason, User
from app.models.base import utcnow
from app.services import trust
from app.services.audit import audit
from app.services.notifications import Outgoing, notify
from app.services.registry import get_setting

STATUSES: tuple[str, ...] = ("draft", "pending", "published", "rejected", "suspended", "archived")
REASONS: tuple[str, ...] = ("spam", "offensive", "wrong_info", "fraud", "copyright", "low_quality", "other")
REPORT_REASONS: tuple[str, ...] = ("spam", "offensive", "wrong_info", "fraud", "copyright", "other")

# What a reason can be used for.
REASON_ACTIONS: tuple[str, ...] = ("reject", "suspend", "report", "appeal")

OWNER = "owner"
REVIEWER = "reviewer"
SYSTEM = "system"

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
    ("rejected", "published"): REVIEWER,  # a reviewer changes the decision (e.g. an appeal is upheld)
    ("published", "pending"): SYSTEM,  # held for review after many reports
}
NEEDS_REASON = frozenset({"rejected", "suspended"})
OWNER_NOTICE = {
    ("pending", "published"): "content.approved",
    ("pending", "rejected"): "content.rejected",
    ("published", "suspended"): "content.suspended",
    ("suspended", "published"): "content.reinstated",
    ("rejected", "published"): "content.approved",
    ("published", "pending"): "content.held",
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
    # Who may see (and so report) the item, for content that isn't simply public (closed and private groups, Phase 8).
    # None: published items with public visibility.
    viewer: Callable[[AsyncSession, object, User], Awaitable[bool]] | None = None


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


async def must_review(db: AsyncSession, target_type: str, user: User | None) -> bool:
    """Whether a new or resubmitted item from `user` waits for a reviewer: the pre-approval switch, or the content
    type's rule for flagged and new accounts (app/services/trust.py)."""
    return await needs_approval(db, adapter(target_type)) or await trust.should_hold(db, target_type, user)


# ---------- reasons ----------


def _applies(r: ModerationReason, target_type: str | None, action: str) -> bool:
    return r.enabled and action in r.actions and (not r.content_types or target_type is None or target_type in r.content_types)


async def custom_reasons(db: AsyncSession, target_type: str | None, action: str) -> list[ModerationReason]:
    rows = (await db.execute(select(ModerationReason).order_by(ModerationReason.sort_order, ModerationReason.created_at))).scalars()
    return [r for r in rows if _applies(r, target_type, action)]


def builtin_reasons(action: str) -> tuple[str, ...]:
    return REPORT_REASONS if action == "report" else REASONS


async def reason_choices(db: AsyncSession, target_type: str | None, action: str) -> list[dict]:
    """The reasons offered for `action` on `target_type`: the administrators' own, or the built-in list."""
    custom = await custom_reasons(db, target_type, action)
    if custom:
        return [
            {
                "key": r.key,
                "custom": True,
                "label_en": r.label_en,
                "label_fa": r.label_fa,
                "help_en": r.help_en,
                "help_fa": r.help_fa,
                "note_required": r.note_required,
            }
            for r in custom
        ]
    return [{"key": k, "custom": False, "note_required": k == "other"} for k in builtin_reasons(action)]


async def check_reason(db: AsyncSession, target_type: str | None, action: str, reason: str | None, note: str) -> dict | None:
    """Validates a reason (and the note it needs). Returns the labels of a custom reason, for messages."""
    choices = {c["key"]: c for c in await reason_choices(db, target_type, action)}
    c = choices.get(reason or "")
    if c is None:
        raise ApiError(422, "reason_required", "Choose a reason.", field="reason")
    rule_note = action in ("reject", "suspend") and target_type is not None and (await trust.rule_for(db, target_type)).note_required
    if (c["note_required"] or rule_note) and not note:
        raise ApiError(422, "note_required", "Explain the reason.", field="note")
    return {"en": c["label_en"], "fa": c["label_fa"]} if c["custom"] else None


async def reason_labels(db: AsyncSession, keys: set[str]) -> dict[str, dict]:
    """Labels of administrator-defined reasons (built-in ones are labelled by the web app)."""
    keys = {k for k in keys if k and k.startswith("c_")}
    if not keys:
        return {}
    rows = (await db.execute(select(ModerationReason).where(ModerationReason.key.in_(keys)))).scalars()
    return {r.key: {"en": r.label_en, "fa": r.label_fa} for r in rows}


async def transition(
    db: AsyncSession,
    target_type: str,
    item,
    to: str,
    *,
    actor_id: uuid.UUID | None,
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
    labels = None
    if to in NEEDS_REASON:
        labels = await check_reason(db, target_type, "reject" if to == "rejected" else "suspend", reason, note)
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
    kind = OWNER_NOTICE.get((frm, to)) if role in (REVIEWER, SYSTEM) else None
    owner_id = a.owner_id(item)
    if role == REVIEWER and to in NEEDS_REASON:
        await trust.record_rejection(db, owner_id)
    if kind is None or owner_id is None:
        return out
    owner = await db.get(User, owner_id)
    if owner is None:
        return out
    extra = {"reason_labels": labels} if labels else {}
    return out + await notify(db, owner, kind, link=a.owner_link, item=a.label(item), type=target_type, reason=reason, note=note, **extra)


async def after_report(db: AsyncSession, target_type: str, item) -> list[Outgoing]:
    """When enough different people report a published item, it goes back to review (the content type's rule)."""
    rule = await trust.rule_for(db, target_type)
    if not rule.auto_hold_reports or item.status != "published":
        return []
    n = await trust.open_reporters(db, target_type, str(item.id))
    if n < rule.auto_hold_reports:
        return []
    owner_id = adapter(target_type).owner_id(item)
    if owner_id is not None:
        await trust.signal(db, "many_reports", "user", owner_id, target_type=target_type, target_id=item.id, reports=n)
    audit(db, "moderation.auto_held", target_type=target_type, target_id=item.id, reports=n)
    return await transition(db, target_type, item, "pending", actor_id=None, role=SYSTEM)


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
