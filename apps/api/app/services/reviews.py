"""Reviews, replies and offers in moderation, and the rules that keep ratings honest.

Registers the directory's content types in MODERATABLE (businesses, reviews, review replies, offers): every status
change re-indexes the business (its rating, offers and visibility live in its search document) and tells the people
concerned. The rules for reviews:

- the author has a confirmed email and an account at least `directory.review_min_account_hours` old;
- one live review per author and business (deleting it archives it; the history stays);
- owners and managers can't review their own business, and can't delete reviews of it: they reply or report;
- a rate limit per author; the same text posted on other businesses, or a review full of links, waits for a moderator
  even when reviews don't need approval;
- every edit keeps the previous version (review_revisions) and, with approval on, goes back to the queue.
"""

import re
import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.models import Business, BusinessMember, Offer, Review, ReviewReply, User
from app.models.base import utcnow
from app.services import moderation as mod
from app.services.directory import reindex_business
from app.services.notifications import Outgoing, notify
from app.services.registry import get_setting
from app.services.textnorm import normalize

LINK = re.compile(r"(https?://|www\.)\S+", re.IGNORECASE)
MAX_LINKS = 2
REPEAT_WINDOW = timedelta(days=30)


async def members(db: AsyncSession, business_id: uuid.UUID) -> list[User]:
    return list(
        (
            await db.execute(
                select(User)
                .join(BusinessMember, BusinessMember.user_id == User.id)
                .where(BusinessMember.business_id == business_id, User.status == "active")
            )
        ).scalars()
    )


async def tell_members(db: AsyncSession, business_id: uuid.UUID, kind: str, *, link: str, **params) -> list[Outgoing]:
    out: list[Outgoing] = []
    for u in await members(db, business_id):
        out += await notify(db, u, kind, link=link, **params)
    return out


def business_link(business_id: uuid.UUID, section: str = "") -> str:
    return f"/account/businesses/{business_id}{'/' + section if section else ''}"


# ---------- review rules ----------


async def check_author(db: AsyncSession, user: User, business: Business) -> None:
    hours = int(await get_setting(db, "directory.review_min_account_hours"))
    if user.created_at > utcnow() - timedelta(hours=hours):
        raise ApiError(403, "account_too_new", "Your account is too new to write reviews yet.", hours=hours)
    role = await db.scalar(select(BusinessMember.role).where(BusinessMember.business_id == business.id, BusinessMember.user_id == user.id))
    if role is not None:
        raise ApiError(403, "own_business", "You can't review a business you manage.")


async def suspicious(db: AsyncSession, user_id: uuid.UUID, body: str, *, exclude: uuid.UUID | None = None) -> bool:
    """A review that waits for a moderator whatever the setting: many links, or the same text the same person
    posted on another business recently."""
    if len(LINK.findall(body)) > MAX_LINKS:
        return True
    norm = normalize(body)
    if len(norm) < 20:
        return False
    stmt = select(func.count(Review.id)).where(
        Review.owner_id == user_id, Review.norm_body == norm, Review.created_at > utcnow() - REPEAT_WINDOW
    )
    if exclude is not None:
        stmt = stmt.where(Review.id != exclude)
    return bool(await db.scalar(stmt))


# ---------- moderation adapters ----------


async def _business_changed(db: AsyncSession, item, frm: str, to: str, role: str) -> list[Outgoing]:
    await reindex_business(db, item.id)
    return []


async def _review_changed(db: AsyncSession, item, frm: str, to: str, role: str) -> list[Outgoing]:
    await reindex_business(db, item.business_id)
    if role == mod.REVIEWER and (frm, to) == ("pending", "published"):
        b = await db.get(Business, item.business_id)
        return await tell_members(
            db, item.business_id, "review.published", link=business_link(item.business_id, "reviews"), business=b.name
        )
    return []


async def _offer_changed(db: AsyncSession, item, frm: str, to: str, role: str) -> list[Outgoing]:
    await reindex_business(db, item.business_id)
    return []


async def _business_reported(db: AsyncSession, item, reason: str) -> list[Outgoing]:
    if reason != "wrong_info":
        return []
    return await tell_members(db, item.id, "business.info_reported", link=business_link(item.id), business=item.name)


def _excerpt(text: str, n: int = 80) -> str:
    t = " ".join((text or "").split())
    return t if len(t) <= n else t[: n - 1] + "…"


mod.MODERATABLE["business"] = mod.Adapter(
    Business,
    lambda b: b.name,
    lambda b: b.owner_id,
    "/account/businesses",
    "directory.business_pre_approval",
    on_change=_business_changed,
    summary=lambda b: {"slug": b.slug, "url": f"/businesses/{b.slug}", "verification": b.verification},
    on_report=_business_reported,
)
mod.MODERATABLE["review"] = mod.Adapter(
    Review,
    lambda r: _excerpt(r.body) or f"{r.rating}/5",
    lambda r: r.owner_id,
    "/account/reviews",
    "directory.review_pre_approval",
    on_change=_review_changed,
    summary=lambda r: {"rating": r.rating, "body": r.body, "business_id": str(r.business_id)},
)
mod.MODERATABLE["review_reply"] = mod.Adapter(
    ReviewReply,
    lambda r: _excerpt(r.body),
    lambda r: r.owner_id,
    "/account/businesses",
    None,
    on_change=_offer_changed,
    summary=lambda r: {"body": r.body, "business_id": str(r.business_id)},
)
mod.MODERATABLE["offer"] = mod.Adapter(
    Offer,
    lambda o: o.title_en or o.title_fa,
    lambda o: o.owner_id,
    "/account/businesses",
    None,
    on_change=_offer_changed,
    summary=lambda o: {"title_en": o.title_en, "title_fa": o.title_fa, "business_id": str(o.business_id)},
)
