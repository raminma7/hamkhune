"""The business directory: public categories and business pages, reviews, claims; and its administration
(categories, listings, claims and verification, duplicates).

Everything public needs the "directory" feature (reviews also "reviews") and shows only published businesses in public
places. Members of a business (owner, managers) and administrators also see it before it is published (a preview).
"""

import secrets
import uuid
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Request
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import Db, MaybePrincipal, Principal, client_ip, require
from app.core.errors import ApiError, not_found
from app.core.security import hash_token
from app.models import (
    Business,
    BusinessCategory,
    BusinessCategoryLink,
    BusinessClaim,
    BusinessDuplicate,
    BusinessLocation,
    BusinessMedia,
    BusinessService,
    BusinessServiceArea,
    BusinessStatDay,
    City,
    Country,
    Media,
    ModerationEvent,
    Offer,
    OfferStatDay,
    Review,
    ReviewReply,
    ReviewRevision,
    User,
)
from app.models.base import utcnow
from app.routers.common import like, page_bounds, paged
from app.schemas import _clean_name
from app.services import analytics as an
from app.services import billing, sms, trust
from app.services import directory as d
from app.services import moderation as mod
from app.services import reviews as rv
from app.services.audit import audit
from app.services.notifications import Outgoing, notify, send_outgoing
from app.services.privacy import mask_email
from app.services.registry import require_feature
from app.services.textnorm import normalize

public = APIRouter(tags=["directory"], dependencies=[require_feature("directory")])
admin = APIRouter(prefix="/admin/directory", tags=["admin-directory"])

KEY = r"^[a-z0-9][a-z0-9-]{0,62}[a-z0-9]$"
ICONS = (
    "store",
    "food",
    "health",
    "law",
    "briefcase",
    "home",
    "globe",
    "sparkle",
    "music",
    "chart",
    "user",
    "ticket",
    "compass",
    "map",
    "chat",
    "heart",
    "star",
    "phone",
    "calendar",
    "edit",
)
CODE_TTL = timedelta(minutes=10)
CODE_ATTEMPTS = 5


# ---------- output ----------


def media_ref(m: Media | None) -> dict | None:
    if m is None:
        return None
    return {"id": m.id, "url": f"/api/media/{m.id}/file", "alt_en": m.alt_en, "alt_fa": m.alt_fa, "width": m.width, "height": m.height}


def category_out(c: BusinessCategory, parent: BusinessCategory | None = None) -> dict:
    return {
        "id": c.id,
        "key": c.key,
        "parent_id": c.parent_id,
        "parent_key": parent.key if parent else None,
        "name_en": c.name_en,
        "name_fa": c.name_fa,
        "description_en": c.description_en,
        "description_fa": c.description_fa,
        "icon": c.icon,
        "sort_order": c.sort_order,
        "enabled": c.enabled,
    }


def _hhmm(t) -> str | None:
    return t.strftime("%H:%M") if t else None


async def locations_out(db, business_id: uuid.UUID, *, public_only: bool) -> list[dict]:
    places = await d.locations(db, business_id, public_only=public_only)
    weekly, special = await d.hours_for(db, [x.location.id for x in places])
    out = []
    for x in places:
        loc, tz = x.location, x.city.timezone or x.country.default_timezone or "UTC"
        local = datetime.now(d.zone(tz))
        out.append(
            {
                "id": loc.id,
                "is_primary": loc.is_primary,
                "label_en": loc.label_en,
                "label_fa": loc.label_fa,
                "address": loc.address,
                "postal_code": loc.postal_code,
                "latitude": float(loc.latitude) if loc.latitude is not None else None,
                "longitude": float(loc.longitude) if loc.longitude is not None else None,
                "phone": loc.phone,
                "city": {
                    "id": x.city.id,
                    "slug": x.city.slug,
                    "name_en": x.city.name_en,
                    "name_fa": x.city.name_fa,
                    "country_code": x.country.code,
                    "country_name_en": x.country.name_en,
                    "country_name_fa": x.country.name_fa,
                    "region_name_en": x.region.name_en if x.region else None,
                    "region_name_fa": x.region.name_fa if x.region else None,
                },
                "timezone": tz,
                "open_now": d.open_at(weekly[loc.id], special[loc.id], local.replace(tzinfo=None)),
                "hours": [
                    {"weekday": h.weekday, "opens": _hhmm(h.opens), "closes": _hhmm(h.closes)}
                    for h in sorted(weekly[loc.id], key=lambda h: (h.weekday, h.opens))
                ],
                "special_hours": [
                    {
                        "day": s.day,
                        "closed": s.closed,
                        "opens": _hhmm(s.opens),
                        "closes": _hhmm(s.closes),
                        "note_en": s.note_en,
                        "note_fa": s.note_fa,
                    }
                    for s in sorted(special[loc.id], key=lambda s: s.day)
                    if s.day >= local.date() - timedelta(days=1) or not public_only
                ],
            }
        )
    return out


def offer_out(o: Offer, *, full: bool = False) -> dict:
    out = {
        "id": o.id,
        "title_en": o.title_en,
        "title_fa": o.title_fa,
        "description_en": o.description_en,
        "description_fa": o.description_fa,
        "terms_en": o.terms_en,
        "terms_fa": o.terms_fa,
        "code": o.code,
        "starts_at": o.starts_at,
        "ends_at": o.ends_at,
    }
    if full:
        now = utcnow()
        state = "expired" if o.ends_at <= now else ("scheduled" if o.starts_at > now else "active")
        out |= {"status": o.status, "state": state, "created_at": o.created_at}
    return out


async def _offers(db, business_id: uuid.UUID, public_only: bool) -> list:
    rows = await d.active_offers(db, business_id)
    return await billing.visible(db, business_id, "offers_active_max", rows) if public_only else rows


async def business_out(db, b: Business, *, public_only: bool) -> dict:
    """Everything shown on a business's page (`public_only`: only what visitors may see)."""
    cats = await d.categories_of(db, b.id, enabled_only=public_only)
    services = list(
        (
            await db.execute(select(BusinessService).where(BusinessService.business_id == b.id).order_by(BusinessService.sort_order))
        ).scalars()
    )
    areas = (
        await db.execute(
            select(City, Country)
            .join(BusinessServiceArea, BusinessServiceArea.city_id == City.id)
            .join(Country, Country.id == City.country_id)
            .where(BusinessServiceArea.business_id == b.id)
            .order_by(City.name_en)
        )
    ).all()
    gallery_rows = (
        await db.execute(
            select(Media)
            .join(BusinessMedia, BusinessMedia.media_id == Media.id)
            .where(BusinessMedia.business_id == b.id)
            .order_by(BusinessMedia.sort_order)
        )
    ).scalars()
    if public_only:
        logo, cover = await d.public_media(db, b.logo_id), await d.public_media(db, b.cover_id)
        gallery = await billing.visible(
            db, b.id, "gallery_max", [m for m in gallery_rows if m.status == "published" and m.visibility == "public"]
        )
        services = await billing.visible(db, b.id, "services_max", services)
    else:
        logo = await db.get(Media, b.logo_id) if b.logo_id else None
        cover = await db.get(Media, b.cover_id) if b.cover_id else None
        gallery = list(gallery_rows)
    locs = await locations_out(db, b.id, public_only=public_only)
    return {
        "id": b.id,
        "slug": b.slug,
        "name": b.name,
        "name_alt": b.name_alt,
        "description_en": b.description_en,
        "description_fa": b.description_fa,
        "mode": b.mode,
        "phone": b.phone,
        "email": b.email,
        "website": b.website,
        "social": b.social or {},
        "languages": b.languages or [],
        "logo": media_ref(logo),
        "cover": media_ref(cover),
        "gallery": [media_ref(m) | ({"status": m.status} if not public_only else {}) for m in gallery],
        "categories": [category_out(c, parent) for c, parent in cats],
        "services": [
            {"id": s.id, "name_en": s.name_en, "name_fa": s.name_fa, "description_en": s.description_en, "description_fa": s.description_fa}
            for s in services
        ],
        "service_areas": [
            {"id": c.id, "name_en": c.name_en, "name_fa": c.name_fa, "country_code": co.code}
            for c, co in areas
            if not public_only or (c.enabled and co.enabled)
        ],
        "locations": (await billing.visible(db, b.id, "locations_max", locs)) if public_only else locs,
        "operating_status": b.operating_status,
        "reopens_on": b.reopens_on,
        "verification": b.verification,
        "verified_at": b.verified_at,
        "claimed": b.owner_id is not None,
        "status": b.status,
        "membership": await d.membership(db, b),
        "rating": await d.rating(db, b.id),
        "offers": [offer_out(o) for o in await _offers(db, b.id, public_only)],
        "created_at": b.created_at,
        "updated_at": b.updated_at,
    }


# ---------- public: categories ----------


async def _tree(db, *, enabled_only: bool) -> list[dict]:
    stmt = select(BusinessCategory).order_by(BusinessCategory.sort_order, BusinessCategory.name_en)
    if enabled_only:
        stmt = stmt.where(BusinessCategory.enabled)
    rows = list((await db.execute(stmt)).scalars())
    tops = [c for c in rows if c.parent_id is None]
    return [category_out(c) | {"children": [category_out(x, c) for x in rows if x.parent_id == c.id]} for c in tops]


@public.get("/directory/categories")
async def categories(db: Db):
    return {"items": await _tree(db, enabled_only=True)}


@public.get("/directory/categories/{key}")
async def category(key: Annotated[str, Path(max_length=64)], db: Db):
    c = (await db.execute(select(BusinessCategory).where(BusinessCategory.key == key, BusinessCategory.enabled))).scalar_one_or_none()
    parent = await db.get(BusinessCategory, c.parent_id) if c and c.parent_id else None
    if c is None or (parent is not None and not parent.enabled):
        raise not_found("Category")
    children = []
    if parent is None:
        children = list(
            (
                await db.execute(
                    select(BusinessCategory)
                    .where(BusinessCategory.parent_id == c.id, BusinessCategory.enabled)
                    .order_by(BusinessCategory.sort_order, BusinessCategory.name_en)
                )
            ).scalars()
        )
    return category_out(c, parent) | {
        "parent": category_out(parent) if parent else None,
        "children": [category_out(x, c) for x in children],
    }


# ---------- public: businesses ----------


async def _viewer_role(db, b: Business, p: Principal | None) -> str | None:
    if p is None:
        return None
    role = await d.member_role(db, b.id, p.user.id)
    if role is None and (p.can("directory.manage") or p.can("moderation.review")):
        role = "admin"
    return role


@public.get("/businesses/similar")
async def similar(
    db: Db,
    p: Principal = require("business.create"),
    name: Annotated[str, Query(max_length=150)] = "",
    city: uuid.UUID | None = None,
    phone: Annotated[str, Query(max_length=32)] = "",
    website: Annotated[str, Query(max_length=500)] = "",
):
    """Before listing a business: existing listings that look like the same one (claim them instead)."""
    probe = Business(id=uuid.uuid4(), name=name, norm_name=d.normalized_name(name, ""), phone=phone, website=website)
    found: dict[uuid.UUID, tuple[Business, list[str]]] = {}
    if probe.norm_name and city:
        sim = func.similarity(Business.norm_name, probe.norm_name)
        rows = (
            await db.execute(
                select(Business)
                .join(BusinessLocation, BusinessLocation.business_id == Business.id)
                .where(BusinessLocation.city_id == city, sim >= 0.45, Business.status == "published")
                .order_by(sim.desc())
                .limit(5)
            )
        ).scalars()
        for b in rows:
            found[b.id] = (b, ["name"])
    for b, reasons, _ in await d.find_duplicates(db, probe):
        if b.status == "published":
            found.setdefault(b.id, (b, []))[1].extend(r for r in reasons if r not in found[b.id][1])
    out = []
    for b, reasons in list(found.values())[:8]:
        places = await d.locations(db, b.id, public_only=True)
        out.append(
            {
                "id": b.id,
                "slug": b.slug,
                "name": b.name,
                "claimed": b.owner_id is not None,
                "reasons": reasons,
                "city_en": places[0].city.name_en if places else None,
                "city_fa": places[0].city.name_fa if places else None,
            }
        )
    return {"items": out}


@public.get("/businesses/{slug}")
async def business_page(slug: Annotated[str, Path(max_length=100)], db: Db, p: MaybePrincipal):
    b = (await db.execute(select(Business).where(Business.slug == slug))).scalar_one_or_none()
    if b is None:
        raise not_found("Business")
    role = await _viewer_role(db, b, p)
    if not d.is_public(b) and role is None:
        raise not_found("Business")
    out = await business_out(db, b, public_only=True)
    if role is None and not out["locations"]:
        raise not_found("Business")  # every location is in a place that isn't public any more
    mine = None
    if p is not None:
        r = (
            await db.execute(select(Review).where(Review.business_id == b.id, Review.owner_id == p.user.id, Review.status != "archived"))
        ).scalar_one_or_none()
        mine = await review_out(db, r, own=True) if r else None
    claim = None
    if p is not None and b.owner_id is None:
        c = (
            await db.execute(
                select(BusinessClaim)
                .where(BusinessClaim.business_id == b.id, BusinessClaim.user_id == p.user.id)
                .order_by(BusinessClaim.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        claim = claim_out(c) if c else None
    return out | {
        "preview": not d.is_public(b),
        "viewer_role": role,
        "my_review": mine,
        "my_claim": claim,
        "claimable": b.owner_id is None and d.is_public(b),
        "phone_claim": b.owner_id is None and b.phone_by_admin and sms.available() and sms.e164(b.phone) is not None,
        "phone_masked": sms.mask(b.phone) if b.owner_id is None and b.phone_by_admin else "",
    }


class TrackIn(BaseModel):
    event: Literal["view", "call", "website", "directions", "share"]


@public.post("/businesses/{business_id}/track", status_code=204)
async def track(business_id: uuid.UUID, body: TrackIn, request: Request, db: Db, p: MaybePrincipal):
    """Counts a page view or a contact action for the owner's statistics, in the business's local day. Nothing about
    the visitor is stored; bots, Do Not Track / Global Privacy Control, staff and the business's own team are not
    counted, nor the same action repeated within half an hour (services/analytics.py)."""
    try:
        await ratelimit.hit(f"track:{client_ip(request)}:{business_id}:{body.event}", get_settings().rl_track)
    except ApiError:
        return None  # over the limit: not counted, not an error for the visitor
    b = await db.get(Business, business_id)
    if b is None or not d.is_public(b):
        return None
    if not await an.countable(db, request, p) or await an.in_business_team(db, b.id, p):
        return None
    if not await an.first_time(request, f"b:{b.id}:{body.event}"):
        return None
    col = {"view": "views", "call": "calls", "website": "website", "directions": "directions", "share": "shares"}[body.event]
    day = an.local_today(await an.business_zone(db, b.id))
    await an.bump_row(db, BusinessStatDay, "business_id", b.id, day, col)
    await db.commit()
    return None


class OfferTrackIn(BaseModel):
    event: Literal["view", "code"]


@public.post("/offers/{offer_id}/track", status_code=204)
async def track_offer(offer_id: uuid.UUID, body: OfferTrackIn, request: Request, db: Db, p: MaybePrincipal):
    """Counts an offer seen on its business's page, or its code revealed. Same rules as the business counters."""
    try:
        await ratelimit.hit(f"track:{client_ip(request)}:{offer_id}:{body.event}", get_settings().rl_track)
    except ApiError:
        return None
    o = await db.get(Offer, offer_id)
    b = await db.get(Business, o.business_id) if o else None
    if o is None or b is None or not d.is_public(b) or o not in await d.active_offers(db, b.id):
        return None
    if not await an.countable(db, request, p) or await an.in_business_team(db, b.id, p):
        return None
    if not await an.first_time(request, f"o:{o.id}:{body.event}"):
        return None
    day = an.local_today(await an.business_zone(db, b.id))
    await an.bump_row(db, OfferStatDay, "offer_id", o.id, day, {"view": "views", "code": "code_reveals"}[body.event])
    await db.commit()
    return None


# ---------- reviews ----------


async def review_out(db, r: Review, *, own: bool = False, author: User | None = None) -> dict:
    reply = (await db.execute(select(ReviewReply).where(ReviewReply.review_id == r.id))).scalar_one_or_none()
    if author is None:
        author = await db.get(User, r.owner_id)
    out = {
        "id": r.id,
        "business_id": r.business_id,
        "rating": r.rating,
        "body": r.body,
        "lang": r.lang,
        "author_name": author.display_name if author else "",
        "created_at": r.created_at,
        "edited_at": r.edited_at,
        "reply": (
            {"id": reply.id, "body": reply.body, "updated_at": reply.updated_at, "status": reply.status}
            if reply and (reply.status == "published" or own)
            else None
        ),
    }
    if own:
        reasons = await mod.latest_reasons(db, "review", [str(r.id)])
        reason = reasons.get(str(r.id))
        out |= {
            "status": r.status,
            "status_reason": reason[0] if reason and r.status in mod.NEEDS_REASON else None,
            "status_note": reason[1] if reason and r.status in mod.NEEDS_REASON else "",
        }
    return out


@public.get("/businesses/{business_id}/reviews", dependencies=[require_feature("reviews")])
async def business_reviews(
    business_id: uuid.UUID,
    db: Db,
    p: MaybePrincipal,
    sort: Annotated[str, Query(pattern="^(newest|highest|lowest)$")] = "newest",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=50)] = 10,
):
    b = await db.get(Business, business_id)
    if b is None or (not d.is_public(b) and await _viewer_role(db, b, p) is None):
        raise not_found("Business")
    stmt = select(Review, User).join(User, User.id == Review.owner_id).where(Review.business_id == b.id, Review.status == "published")
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    order = {
        "newest": [Review.created_at.desc()],
        "highest": [Review.rating.desc(), Review.created_at.desc()],
        "lowest": [Review.rating.asc(), Review.created_at.desc()],
    }[sort]
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(*order, Review.id).offset(off).limit(lim))).all()
    counts = dict(
        (
            await db.execute(
                select(Review.rating, func.count()).where(Review.business_id == b.id, Review.status == "published").group_by(Review.rating)
            )
        ).all()
    )
    return paged([await review_out(db, r, author=u) for r, u in rows], total, page, size) | {
        "rating": await d.rating(db, b.id),
        "distribution": {str(i): counts.get(i, 0) for i in range(1, 6)},
    }


class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    body: str = Field(min_length=1, max_length=4000)
    lang: Literal["fa", "en"] = "fa"

    @field_validator("body")
    @classmethod
    def _body(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 10:
            raise ValueError("too_short")
        return v


@public.post("/businesses/{business_id}/reviews", status_code=201, dependencies=[require_feature("reviews")])
async def write_review(business_id: uuid.UUID, body: ReviewIn, request: Request, db: Db, p: Principal = require("review.write")):
    b = await db.get(Business, business_id)
    if b is None or not d.is_public(b):
        raise not_found("Business")
    await rv.check_author(db, p.user, b)
    await trust.limit(db, f"review:{p.user.id}", get_settings().rl_review, user=p.user, ip=client_ip(request))
    existing = await db.scalar(
        select(Review.id).where(Review.business_id == b.id, Review.owner_id == p.user.id, Review.status != "archived")
    )
    if existing is not None:
        raise ApiError(409, "already_reviewed", "You've already reviewed this business. Edit your review instead.")
    rid = uuid.uuid4()
    held = await mod.must_review(db, "review", p.user) or await rv.suspicious(db, p.user.id, body.body)
    held = await trust.check_text(db, p.user, "review", rid, body.body) or held
    r = Review(
        id=rid,
        business_id=b.id,
        owner_id=p.user.id,
        rating=body.rating,
        body=body.body,
        norm_body=normalize(body.body),
        lang=body.lang,
        status="pending" if held else "published",
    )
    db.add(r)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise ApiError(409, "already_reviewed", "You've already reviewed this business. Edit your review instead.") from None
    db.add(ModerationEvent(target_type="review", target_id=str(r.id), from_status="draft", to_status=r.status, actor_id=p.user.id))
    audit(
        db,
        "review.created",
        actor_id=p.user.id,
        target_type="review",
        target_id=r.id,
        ip=client_ip(request),
        business_id=b.id,
        rating=r.rating,
    )
    out: list[Outgoing] = []
    if r.status == "published":
        await d.reindex_business(db, b.id)
        out = await rv.tell_members(db, b.id, "review.published", link=rv.business_link(b.id, "reviews"), business=b.name)
    await db.commit()
    await send_outgoing(out)
    return await review_out(db, r, own=True)


async def _own_review(db, review_id: uuid.UUID, p: Principal) -> Review:
    r = await db.get(Review, review_id)
    if r is None or r.owner_id != p.user.id or r.status == "archived":
        raise not_found("Review")
    return r


@public.patch("/reviews/{review_id}", dependencies=[require_feature("reviews")])
async def edit_review(review_id: uuid.UUID, body: ReviewIn, request: Request, db: Db, p: Principal = require("review.write")):
    r = await _own_review(db, review_id, p)
    if r.status == "suspended":
        raise ApiError(409, "invalid_transition", "A moderator hid this review; it can't be changed.")
    await trust.limit(db, f"review:{p.user.id}", get_settings().rl_review, user=p.user, ip=client_ip(request))
    if (r.rating, r.body) == (body.rating, body.body) and r.lang == body.lang:
        return await review_out(db, r, own=True)
    db.add(ReviewRevision(review_id=r.id, rating=r.rating, body=r.body))
    r.rating, r.body, r.norm_body, r.lang, r.edited_at = body.rating, body.body, normalize(body.body), body.lang, utcnow()
    held = await mod.must_review(db, "review", p.user) or await rv.suspicious(db, p.user.id, body.body, exclude=r.id)
    held = await trust.check_text(db, p.user, "review", r.id, body.body) or held
    frm = r.status
    to = "pending" if held else ("published" if frm in ("published", "pending", "rejected") else frm)
    if to != frm:
        r.status, r.status_changed_at = to, utcnow()
        db.add(ModerationEvent(target_type="review", target_id=str(r.id), from_status=frm, to_status=to, actor_id=p.user.id, note="edited"))
    audit(db, "review.edited", actor_id=p.user.id, target_type="review", target_id=r.id, ip=client_ip(request), rating=r.rating)
    await d.reindex_business(db, r.business_id)
    await db.commit()
    return await review_out(db, r, own=True)


@public.delete("/reviews/{review_id}", status_code=204, dependencies=[require_feature("reviews")])
async def delete_review(review_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    """Only the author deletes a review (it is archived and kept in the history). Business owners can't."""
    r = await _own_review(db, review_id, p)
    await mod.transition(db, "review", r, "archived", actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    await db.commit()
    return None


@public.get("/me/reviews")
async def my_reviews(db: Db, p: Principal = require()):
    rows = (
        await db.execute(
            select(Review, Business)
            .join(Business, Business.id == Review.business_id)
            .where(Review.owner_id == p.user.id, Review.status != "archived")
            .order_by(Review.created_at.desc())
            .limit(200)
        )
    ).all()
    return {"items": [await review_out(db, r, own=True, author=p.user) | {"business": {"slug": b.slug, "name": b.name}} for r, b in rows]}


class ReplyIn(BaseModel):
    body: str = Field(min_length=1, max_length=3000)

    @field_validator("body")
    @classmethod
    def _body(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


@public.put("/reviews/{review_id}/reply", dependencies=[require_feature("reviews")])
async def reply(review_id: uuid.UUID, body: ReplyIn, request: Request, db: Db, p: Principal = require()):
    """The business answers a review in public (one answer per review; writing again replaces it)."""
    r = await db.get(Review, review_id)
    if r is None or r.status != "published":
        raise not_found("Review")
    b, role = await d.managed(db, r.business_id, p)
    if role == "admin" and await d.member_role(db, b.id, p.user.id) is None:
        raise not_found("Review")  # administrators moderate replies; they don't write them for a business
    existing = (await db.execute(select(ReviewReply).where(ReviewReply.review_id == r.id))).scalar_one_or_none()
    if existing is not None and existing.status == "suspended":
        raise ApiError(409, "invalid_transition", "A moderator hid this reply; it can't be changed.")
    out: list[Outgoing] = []
    if existing is None:
        existing = ReviewReply(review_id=r.id, business_id=b.id, owner_id=p.user.id, body=body.body, status="published")
        db.add(existing)
        await db.flush()
        author = await db.get(User, r.owner_id)
        if author is not None:
            out = await notify(db, author, "review.replied", link=f"/businesses/{b.slug}", business=b.name)
    else:
        existing.body, existing.owner_id = body.body, p.user.id
        if existing.status == "archived":
            existing.status = "published"
    audit(db, "review.replied", actor_id=p.user.id, target_type="review", target_id=r.id, ip=client_ip(request), business_id=b.id)
    await db.commit()
    await send_outgoing(out)
    return {"id": existing.id, "body": existing.body, "status": existing.status, "updated_at": existing.updated_at}


@public.delete("/reviews/{review_id}/reply", status_code=204, dependencies=[require_feature("reviews")])
async def delete_reply(review_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    rep = (await db.execute(select(ReviewReply).where(ReviewReply.review_id == review_id))).scalar_one_or_none()
    if rep is None or rep.status == "archived":
        raise not_found("Reply")
    b, role = await d.managed(db, rep.business_id, p)
    if role == "admin" and await d.member_role(db, b.id, p.user.id) is None:
        raise not_found("Reply")
    rep.status, rep.status_changed_at = "archived", utcnow()
    audit(db, "review.reply_deleted", actor_id=p.user.id, target_type="review", target_id=review_id, ip=client_ip(request))
    await db.commit()
    return None


# ---------- claims ----------


def claim_out(c: BusinessClaim, *, business: Business | None = None, user: User | None = None) -> dict:
    out = {
        "id": c.id,
        "business_id": c.business_id,
        "kind": c.kind,
        "method": c.method,
        "status": c.status,
        "document_ids": c.document_ids,
        "message": c.message,
        "reason": c.reason,
        "note": c.note,
        "attempts_left": max(CODE_ATTEMPTS - c.attempts, 0) if c.method == "phone" else None,
        "code_expires_at": c.code_expires_at,
        "created_at": c.created_at,
        "decided_at": c.decided_at,
    }
    if business is not None:
        out["business"] = {"id": business.id, "slug": business.slug, "name": business.name, "phone_masked": sms.mask(business.phone)}
    if user is not None:
        # Reviewers see the claimant's address masked (holders of pii.reveal can reveal it).
        out["user"] = {"id": user.id, "email": mask_email(user.email), "name": user.display_name}
    return out


class ClaimIn(BaseModel):
    method: Literal["phone", "documents"]
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=5)
    message: str = Field(default="", max_length=1000)


async def check_documents(db, ids: list[uuid.UUID], p: Principal) -> list[str]:
    if not ids:
        raise ApiError(422, "documents_required", "Add at least one document.", field="document_ids")
    for i in ids:
        m = await db.get(Media, i)
        if m is None or m.owner_id != p.user.id:
            raise ApiError(422, "invalid_media", "Choose files you uploaded.", field="document_ids")
    return [str(i) for i in ids]


async def _send_code(db, c: BusinessClaim, b: Business, p: Principal) -> None:
    await ratelimit.hit(f"sms:{p.user.id}", get_settings().rl_sms)
    await ratelimit.hit(f"sms:business:{b.id}", get_settings().rl_sms)
    code = f"{secrets.randbelow(1_000_000):06d}"
    c.code_hash, c.code_expires_at, c.attempts, c.status = hash_token(f"{c.id}:{code}"), utcnow() + CODE_TTL, 0, "code_sent"
    try:
        await sms.send(b.phone, sms.code_text(code, p.user.locale))
    except sms.SmsError:
        raise ApiError(503, "sms_failed", "We couldn't send the text message. Try again later or use documents.") from None


@public.post("/businesses/{business_id}/claims", status_code=201)
async def claim(business_id: uuid.UUID, body: ClaimIn, request: Request, db: Db, p: Principal = require("business.create")):
    """Asks to become the owner of an unclaimed listing: by a code sent to its listed phone, or by documents."""
    b = await db.get(Business, business_id)
    if b is None or not d.is_public(b):
        raise not_found("Business")
    if b.owner_id is not None:
        raise ApiError(409, "already_claimed", "This business already has an owner.")
    await ratelimit.hit(f"claim:{p.user.id}", get_settings().rl_claim)
    open_claim = (
        await db.execute(
            select(BusinessClaim).where(
                BusinessClaim.business_id == b.id, BusinessClaim.user_id == p.user.id, BusinessClaim.status.in_(("pending", "code_sent"))
            )
        )
    ).scalar_one_or_none()
    if open_claim is not None:
        open_claim.status, open_claim.decided_at = "cancelled", utcnow()
        await db.flush()
    c = BusinessClaim(id=uuid.uuid4(), business_id=b.id, user_id=p.user.id, kind="claim", method=body.method, message=body.message.strip())
    if body.method == "phone":
        if not (b.phone_by_admin and sms.available() and sms.e164(b.phone)):
            raise ApiError(422, "phone_claim_unavailable", "Claiming by phone isn't available for this business.", field="method")
        db.add(c)
        await db.flush()
        await _send_code(db, c, b, p)
    else:
        c.document_ids = await check_documents(db, body.document_ids, p)
        db.add(c)
    audit(
        db,
        "business.claim_requested",
        actor_id=p.user.id,
        target_type="business",
        target_id=b.id,
        ip=client_ip(request),
        method=body.method,
    )
    await db.commit()
    return claim_out(c, business=b)


async def _own_claim(db, claim_id: uuid.UUID, p: Principal) -> tuple[BusinessClaim, Business]:
    c = await db.get(BusinessClaim, claim_id)
    if c is None or c.user_id != p.user.id:
        raise not_found("Claim")
    return c, await db.get(Business, c.business_id)


@public.post("/claims/{claim_id}/resend")
async def resend_code(claim_id: uuid.UUID, db: Db, p: Principal = require("business.create")):
    c, b = await _own_claim(db, claim_id, p)
    if c.method != "phone" or c.status != "code_sent" or b.owner_id is not None:
        raise ApiError(409, "claim_closed", "This request is closed.")
    await _send_code(db, c, b, p)
    await db.commit()
    return claim_out(c, business=b)


class CodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


@public.post("/claims/{claim_id}/verify")
async def verify_code(claim_id: uuid.UUID, body: CodeIn, request: Request, db: Db, p: Principal = require("business.create")):
    c, b = await _own_claim(db, claim_id, p)
    if c.method != "phone" or c.status != "code_sent":
        raise ApiError(409, "claim_closed", "This request is closed.")
    if b.owner_id is not None:
        c.status, c.decided_at = "cancelled", utcnow()
        await db.commit()
        raise ApiError(409, "already_claimed", "This business already has an owner.")
    if c.attempts >= CODE_ATTEMPTS or not c.code_expires_at or c.code_expires_at <= utcnow():
        raise ApiError(410, "code_expired", "The code has expired. Ask for a new one.")
    c.attempts += 1
    if hash_token(f"{c.id}:{body.code}") != c.code_hash:
        await trust.record_failure(db, p.user, "code_failed")
        await db.commit()
        raise ApiError(422, "wrong_code", "That code isn't right.", field="code", attempts_left=max(CODE_ATTEMPTS - c.attempts, 0))
    c.status, c.decided_at, c.code_hash = "approved", utcnow(), None
    await d.set_owner(db, b, p.user.id, added_by=p.user.id)
    # A code to the phone the administrators listed proves who runs the business: it is verified too.
    b.verification, b.verified_at, b.verified_method = "verified", utcnow(), "phone"
    audit(db, "business.claimed", actor_id=p.user.id, target_type="business", target_id=b.id, ip=client_ip(request), method="phone")
    await d.reindex_business(db, b.id)
    await db.commit()
    return claim_out(c, business=b)


@public.get("/me/claims")
async def my_claims(db: Db, p: Principal = require()):
    rows = (
        await db.execute(
            select(BusinessClaim, Business)
            .join(Business, Business.id == BusinessClaim.business_id)
            .where(BusinessClaim.user_id == p.user.id)
            .order_by(BusinessClaim.created_at.desc())
            .limit(100)
        )
    ).all()
    return {"items": [claim_out(c, business=b) for c, b in rows]}


# ---------- administration: categories ----------


class CategoryIn(BaseModel):
    key: str = Field(pattern=KEY)
    parent_id: uuid.UUID | None = None
    name_en: str = Field(min_length=1, max_length=120)
    name_fa: str = Field(min_length=1, max_length=120)
    description_en: str = Field(default="", max_length=500)
    description_fa: str = Field(default="", max_length=500)
    icon: str = Field(default="store", max_length=32)
    enabled: bool = True

    _n = field_validator("name_en", "name_fa")(_clean_name)


class CategoryPatch(BaseModel):
    key: str | None = Field(default=None, pattern=KEY)
    name_en: str | None = Field(default=None, min_length=1, max_length=120)
    name_fa: str | None = Field(default=None, min_length=1, max_length=120)
    description_en: str | None = Field(default=None, max_length=500)
    description_fa: str | None = Field(default=None, max_length=500)
    icon: str | None = Field(default=None, max_length=32)
    enabled: bool | None = None


def _icon(v: str | None) -> None:
    if v is not None and v not in ICONS:
        raise ApiError(422, "invalid_input", "Choose an icon from the list.", field="icon")


@admin.get("/categories")
async def admin_categories(db: Db, p: Principal = require("directory.manage")):
    tree = await _tree(db, enabled_only=False)
    used = dict((await db.execute(select(BusinessCategoryLink.category_id, func.count()).group_by(BusinessCategoryLink.category_id))).all())
    for c in tree:
        c["businesses"] = used.get(c["id"], 0)
        for x in c["children"]:
            x["businesses"] = used.get(x["id"], 0)
    return {"items": tree, "icons": list(ICONS)}


@admin.post("/categories", status_code=201)
async def create_category(body: CategoryIn, request: Request, db: Db, p: Principal = require("directory.manage")):
    _icon(body.icon)
    if body.parent_id is not None:
        parent = await db.get(BusinessCategory, body.parent_id)
        if parent is None or parent.parent_id is not None:
            raise ApiError(422, "invalid_parent", "Choose a top-level category as the parent.", field="parent_id")
    if await db.scalar(select(BusinessCategory.id).where(BusinessCategory.key == body.key)):
        raise ApiError(409, "key_taken", "Another category uses this key.", field="key")
    level = BusinessCategory.parent_id.is_(None) if body.parent_id is None else BusinessCategory.parent_id == body.parent_id
    last = await db.scalar(select(func.max(BusinessCategory.sort_order)).where(level))
    c = BusinessCategory(**body.model_dump(), sort_order=(last if last is not None else -1) + 1)
    db.add(c)
    await db.flush()
    audit(db, "directory.category_created", actor_id=p.user.id, target_type="category", target_id=c.id, ip=client_ip(request), key=c.key)
    await d.reindex_category(db, c.id)
    await db.commit()
    return category_out(c)


@admin.patch("/categories/{category_id}")
async def update_category(
    category_id: uuid.UUID, body: CategoryPatch, request: Request, db: Db, p: Principal = require("directory.manage")
):
    c = await db.get(BusinessCategory, category_id)
    if c is None:
        raise not_found("Category")
    _icon(body.icon)
    data = body.model_dump(exclude_unset=True)
    for k in ("name_en", "name_fa"):
        if k in data:
            if data[k] is None:
                raise ApiError(422, "invalid_input", "Required.", field=k)
            data[k] = _clean_name(data[k])
    if data.get("key") and data["key"] != c.key and await db.scalar(select(BusinessCategory.id).where(BusinessCategory.key == data["key"])):
        raise ApiError(409, "key_taken", "Another category uses this key.", field="key")
    changes = {k: v for k, v in data.items() if v is not None and getattr(c, k) != v}
    for k, v in changes.items():
        setattr(c, k, v)
    if changes:
        action = "directory.category_disabled" if changes.get("enabled") is False else "directory.category_updated"
        audit(db, action, actor_id=p.user.id, target_type="category", target_id=c.id, ip=client_ip(request), changes=changes)
        await d.reindex_category(db, c.id)
    await db.commit()
    return category_out(c)


@admin.delete("/categories/{category_id}", status_code=204)
async def delete_category(category_id: uuid.UUID, request: Request, db: Db, p: Principal = require("directory.manage")):
    c = await db.get(BusinessCategory, category_id)
    if c is None:
        raise not_found("Category")
    children = await db.scalar(select(func.count(BusinessCategory.id)).where(BusinessCategory.parent_id == c.id))
    used = await db.scalar(select(func.count()).select_from(BusinessCategoryLink).where(BusinessCategoryLink.category_id == c.id))
    if children or used:
        raise ApiError(409, "in_use", "This category is in use. Disable it instead.")
    from app.services.search import unindex

    await unindex(db, "category", c.id)
    await db.delete(c)
    audit(
        db,
        "directory.category_deleted",
        actor_id=p.user.id,
        target_type="category",
        target_id=category_id,
        ip=client_ip(request),
        key=c.key,
    )
    await db.commit()
    return None


class OrderIn(BaseModel):
    parent_id: uuid.UUID | None = None
    ids: list[uuid.UUID] = Field(max_length=500)


@admin.put("/categories/order")
async def order_categories(body: OrderIn, request: Request, db: Db, p: Principal = require("directory.manage")):
    """New order of the top-level categories, or of one category's subcategories: every one of them, once."""
    cond = BusinessCategory.parent_id.is_(None) if body.parent_id is None else BusinessCategory.parent_id == body.parent_id
    rows = {c.id: c for c in (await db.execute(select(BusinessCategory).where(cond))).scalars()}
    if sorted(rows, key=str) != sorted(body.ids, key=str) or len(set(body.ids)) != len(body.ids):
        raise ApiError(422, "invalid_order", "Send every category of this level once.", field="ids")
    for i, cid in enumerate(body.ids):
        rows[cid].sort_order = i
    audit(db, "directory.categories_reordered", actor_id=p.user.id, target_type="category", ip=client_ip(request), parent_id=body.parent_id)
    await db.flush()
    for cid in body.ids:
        await d.reindex_category(db, cid)
    await db.commit()
    return await admin_categories(db, p)


# ---------- administration: businesses ----------


def summary_out(b: Business, *, city: City | None = None, owner: User | None = None) -> dict:
    return {
        "id": b.id,
        "slug": b.slug,
        "name": b.name,
        "name_alt": b.name_alt,
        "status": b.status,
        "status_changed_at": b.status_changed_at,
        "operating_status": b.operating_status,
        "verification": b.verification,
        "claimed": b.owner_id is not None,
        "mode": b.mode,
        "plan": b.plan,
        "city_en": city.name_en if city else None,
        "city_fa": city.name_fa if city else None,
        "owner_id": owner.id if owner else None,
        "owner_email": mask_email(owner.email) if owner else None,
        "owner_name": owner.display_name if owner else None,
        "created_at": b.created_at,
        "updated_at": b.updated_at,
    }


@admin.get("/businesses")
async def admin_businesses(
    db: Db,
    p: Principal = require("directory.manage"),
    q: Annotated[str, Query(max_length=120)] = "",
    status: Annotated[str | None, Query(pattern="^(draft|pending|published|rejected|suspended|archived)$")] = None,
    claimed: bool | None = None,
    verified: bool | None = None,
    city: uuid.UUID | None = None,
    category: uuid.UUID | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    Owner = aliased(User)
    primary = select(BusinessLocation.business_id, BusinessLocation.city_id).where(BusinessLocation.is_primary).subquery()
    stmt = (
        select(Business, City, Owner)
        .outerjoin(primary, primary.c.business_id == Business.id)
        .outerjoin(City, City.id == primary.c.city_id)
        .outerjoin(Owner, Owner.id == Business.owner_id)
    )
    if q.strip():
        stmt = stmt.where(
            or_(Business.name.ilike(like(q.strip())), Business.name_alt.ilike(like(q.strip())), Business.slug.ilike(like(q.strip())))
        )
    if status:
        stmt = stmt.where(Business.status == status)
    if claimed is not None:
        stmt = stmt.where(Business.owner_id.is_not(None) if claimed else Business.owner_id.is_(None))
    if verified is not None:
        stmt = stmt.where((Business.verification == "verified") if verified else (Business.verification != "verified"))
    if city:
        stmt = stmt.where(Business.id.in_(select(BusinessLocation.business_id).where(BusinessLocation.city_id == city)))
    if category:
        sub = select(BusinessCategory.id).where(or_(BusinessCategory.id == category, BusinessCategory.parent_id == category))
        stmt = stmt.where(Business.id.in_(select(BusinessCategoryLink.business_id).where(BusinessCategoryLink.category_id.in_(sub))))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(Business.updated_at.desc(), Business.id).offset(off).limit(lim))).all()
    counts = {
        "pending": await db.scalar(select(func.count(Business.id)).where(Business.status == "pending")),
        "claims": await db.scalar(select(func.count(BusinessClaim.id)).where(BusinessClaim.status == "pending")),
        "duplicates": await db.scalar(select(func.count(BusinessDuplicate.id)).where(BusinessDuplicate.status == "open")),
    }
    return paged([summary_out(b, city=c, owner=o) for b, c, o in rows], total, page, size) | {"counts": counts}


class VerificationIn(BaseModel):
    verified: bool
    note: str = Field(default="", max_length=1000)


async def set_verified(db, b: Business, verified: bool, *, method: str) -> list[Outgoing]:
    out: list[Outgoing] = []
    if verified and b.verification != "verified":
        b.verification, b.verified_at, b.verified_method = "verified", utcnow(), method
        out = await rv.tell_members(db, b.id, "business.verified", link=rv.business_link(b.id), business=b.name)
    elif not verified:
        b.verification, b.verified_at, b.verified_method = "unverified", None, None
    await d.reindex_business(db, b.id)
    return out


@admin.post("/businesses/{business_id}/verification")
async def admin_verify(business_id: uuid.UUID, body: VerificationIn, request: Request, db: Db, p: Principal = require("businesses.verify")):
    b = await db.get(Business, business_id)
    if b is None:
        raise not_found("Business")
    before = b.verification
    out = await set_verified(db, b, body.verified, method="admin")
    if before != b.verification:
        audit(
            db,
            "directory.business_verified" if body.verified else "directory.business_unverified",
            actor_id=p.user.id,
            target_type="business",
            target_id=b.id,
            ip=client_ip(request),
            note=body.note,
        )
    await db.commit()
    await send_outgoing(out)
    return summary_out(b)


class AssignIn(BaseModel):
    email: EmailStr


@admin.post("/businesses/{business_id}/owner")
async def assign_owner(business_id: uuid.UUID, body: AssignIn, request: Request, db: Db, p: Principal = require("directory.manage")):
    """Gives an unclaimed (or abandoned) listing to an account, e.g. after checking ownership outside the platform."""
    b = await db.get(Business, business_id)
    if b is None:
        raise not_found("Business")
    u = (await db.execute(select(User).where(User.email == str(body.email).lower()))).scalar_one_or_none()
    if u is None or u.status != "active" or not u.is_verified:
        raise ApiError(422, "user_not_found", "No active, confirmed account has this email.", field="email")
    previous = b.owner_id
    await d.set_owner(db, b, u.id, added_by=p.user.id, keep_previous=False)
    audit(
        db,
        "directory.owner_assigned",
        actor_id=p.user.id,
        target_type="business",
        target_id=b.id,
        ip=client_ip(request),
        owner=u.id,
        previous=previous,
    )
    await db.commit()
    return summary_out(b, owner=u)


# ---------- administration: claims ----------


@admin.get("/claims")
async def admin_claims(
    db: Db,
    p: Principal = require("businesses.verify"),
    status: Annotated[str, Query(pattern="^(pending|approved|rejected)$")] = "pending",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    stmt = (
        select(BusinessClaim, Business, User)
        .join(Business, Business.id == BusinessClaim.business_id)
        .join(User, User.id == BusinessClaim.user_id)
        .where(BusinessClaim.status == status, BusinessClaim.method == "documents")
    )
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    order = BusinessClaim.created_at if status == "pending" else BusinessClaim.decided_at.desc()
    rows = (await db.execute(stmt.order_by(order, BusinessClaim.id).offset(off).limit(lim))).all()
    items = []
    for c, b, u in rows:
        docs = [await db.get(Media, uuid.UUID(i)) for i in c.document_ids]
        items.append(
            claim_out(c, business=b, user=u)
            | {
                "documents": [{"id": m.id, "name": m.original_name, "mime": m.mime, "url": f"/api/media/{m.id}/file"} for m in docs if m],
                "claimed": b.owner_id is not None,
            }
        )
    return paged(items, total, page, size)


class DecideIn(BaseModel):
    reason: str | None = Field(default=None, max_length=32)
    note: str = Field(default="", max_length=1000)


async def _pending_claim(db, claim_id: uuid.UUID) -> tuple[BusinessClaim, Business, User]:
    c = await db.get(BusinessClaim, claim_id)
    if c is None:
        raise not_found("Claim")
    if c.status != "pending":
        raise ApiError(409, "claim_closed", "This request is closed.")
    return c, await db.get(Business, c.business_id), await db.get(User, c.user_id)


@admin.post("/claims/{claim_id}/approve")
async def approve_claim(claim_id: uuid.UUID, body: DecideIn, request: Request, db: Db, p: Principal = require("businesses.verify")):
    c, b, u = await _pending_claim(db, claim_id)
    if c.kind == "claim" and b.owner_id is not None and b.owner_id != u.id:
        raise ApiError(409, "already_claimed", "This business already has an owner.")
    if c.kind == "verification" and await d.member_role(db, b.id, u.id) != d.OWNER:
        raise ApiError(409, "claim_closed", "The person asking isn't the owner any more.")
    c.status, c.decided_at, c.reviewed_by, c.note = "approved", utcnow(), p.user.id, body.note.strip()
    if c.kind == "claim":
        await d.set_owner(db, b, u.id, added_by=p.user.id)
    # Documents an administrator checked prove who runs the business, so it is verified as well.
    out = await set_verified(db, b, True, method="documents")
    if c.kind == "claim":
        out = [o for o in out if o.to != u.email]
        out += await notify(db, u, "business.claim_approved", link=rv.business_link(b.id), business=b.name)
    # Other open requests for the same listing can't succeed now.
    if c.kind == "claim":
        await db.execute(
            update(BusinessClaim)
            .where(
                BusinessClaim.business_id == b.id,
                BusinessClaim.id != c.id,
                BusinessClaim.kind == "claim",
                BusinessClaim.status.in_(("pending", "code_sent")),
            )
            .values(status="cancelled", decided_at=utcnow())
        )
    audit(
        db,
        "directory.claim_approved",
        actor_id=p.user.id,
        target_type="business",
        target_id=b.id,
        ip=client_ip(request),
        claim=c.id,
        kind=c.kind,
        user=u.id,
    )
    await db.commit()
    await send_outgoing(out)
    return claim_out(c, business=b, user=u)


@admin.post("/claims/{claim_id}/reject")
async def reject_claim(claim_id: uuid.UUID, body: DecideIn, request: Request, db: Db, p: Principal = require("businesses.verify")):
    c, b, u = await _pending_claim(db, claim_id)
    labels = await mod.check_reason(db, "claim", "reject", body.reason, body.note.strip())
    extra = {"reason_labels": labels} if labels else {}
    c.status, c.decided_at, c.reviewed_by, c.reason, c.note = "rejected", utcnow(), p.user.id, body.reason, body.note.strip()
    link = f"/businesses/{b.slug}" if c.kind == "claim" else rv.business_link(b.id, "verification")
    out = await notify(db, u, "business.claim_rejected", link=link, business=b.name, reason=c.reason, note=c.note, **extra)
    audit(
        db,
        "directory.claim_rejected",
        actor_id=p.user.id,
        target_type="business",
        target_id=b.id,
        ip=client_ip(request),
        claim=c.id,
        reason=c.reason,
    )
    await db.commit()
    await send_outgoing(out)
    return claim_out(c, business=b, user=u)


# ---------- administration: reviews ----------


@admin.get("/reviews")
async def admin_reviews(
    db: Db,
    p: Principal = require("moderation.review"),
    q: Annotated[str, Query(max_length=120)] = "",
    status: Annotated[str | None, Query(pattern="^(draft|pending|published|rejected|suspended|archived)$")] = None,
    rating: Annotated[int | None, Query(ge=1, le=5)] = None,
    business: uuid.UUID | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    """Every review, with its business and author, for review moderation."""
    stmt = select(Review, Business, User).join(Business, Business.id == Review.business_id).join(User, User.id == Review.owner_id)
    if q.strip():
        stmt = stmt.where(or_(Review.body.ilike(like(q.strip())), Business.name.ilike(like(q.strip()))))
    if status:
        stmt = stmt.where(Review.status == status)
    if rating:
        stmt = stmt.where(Review.rating == rating)
    if business:
        stmt = stmt.where(Review.business_id == business)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(Review.created_at.desc(), Review.id).offset(off).limit(lim))).all()
    counts = dict((await db.execute(select(Review.status, func.count()).group_by(Review.status))).all())
    items = [
        {
            "id": r.id,
            "rating": r.rating,
            "body": r.body,
            "lang": r.lang,
            "status": r.status,
            "status_changed_at": r.status_changed_at,
            "created_at": r.created_at,
            "edited_at": r.edited_at,
            "business": {"id": b.id, "slug": b.slug, "name": b.name},
            "author_id": u.id,
            "author_name": u.display_name,
            "author_email": mask_email(u.email),
            "author_flagged": u.risk_flagged_at is not None,
        }
        for r, b, u in rows
    ]
    return paged(items, total, page, size) | {"counts": counts}


# ---------- administration: duplicates ----------


@admin.get("/duplicates")
async def admin_duplicates(
    db: Db,
    p: Principal = require("directory.manage"),
    status: Annotated[str, Query(pattern="^(open|dismissed|confirmed)$")] = "open",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    A, B = aliased(Business), aliased(Business)
    stmt = (
        select(BusinessDuplicate, A, B)
        .join(A, A.id == BusinessDuplicate.business_id)
        .join(B, B.id == BusinessDuplicate.other_id)
        .where(BusinessDuplicate.status == status)
    )
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(BusinessDuplicate.created_at.desc(), BusinessDuplicate.id).offset(off).limit(lim))).all()
    return paged(
        [
            {
                "id": x.id,
                "reasons": x.reasons,
                "score": round(x.score, 2),
                "status": x.status,
                "created_at": x.created_at,
                "a": summary_out(a),
                "b": summary_out(b),
            }
            for x, a, b in rows
        ],
        total,
        page,
        size,
    )


class DuplicateIn(BaseModel):
    archive_id: uuid.UUID | None = None  # confirm: the listing to archive


@admin.post("/duplicates/{dup_id}/{decision}")
async def decide_duplicate(
    dup_id: uuid.UUID,
    decision: Literal["dismiss", "confirm"],
    body: DuplicateIn,
    request: Request,
    db: Db,
    p: Principal = require("directory.manage"),
):
    x = await db.get(BusinessDuplicate, dup_id)
    if x is None:
        raise not_found("Duplicate")
    if x.status != "open":
        raise ApiError(409, "claim_closed", "This is already decided.")
    out: list[Outgoing] = []
    if decision == "confirm":
        if body.archive_id not in (x.business_id, x.other_id):
            raise ApiError(422, "invalid_input", "Choose one of the two listings to archive.", field="archive_id")
        b = await db.get(Business, body.archive_id)
        if b.status != "archived":
            frm = b.status
            b.status, b.status_changed_at = "archived", utcnow()
            db.add(
                ModerationEvent(
                    target_type="business", target_id=str(b.id), from_status=frm, to_status="archived", actor_id=p.user.id, note="duplicate"
                )
            )
            await d.reindex_business(db, b.id)
    x.status, x.decided_by, x.decided_at = ("confirmed" if decision == "confirm" else "dismissed"), p.user.id, utcnow()
    audit(
        db,
        f"directory.duplicate_{'confirmed' if decision == 'confirm' else 'dismissed'}",
        actor_id=p.user.id,
        target_type="business",
        target_id=x.business_id,
        ip=client_ip(request),
        other=x.other_id,
        archived=body.archive_id,
    )
    await db.commit()
    await send_outgoing(out)
    return {"id": x.id, "status": x.status}


# ---------- statistics (shared with the owner router) ----------


async def stats(db, business_id: uuid.UUID, days: int) -> dict:
    since = date.today() - timedelta(days=days - 1)
    rows = list(
        (
            await db.execute(
                select(BusinessStatDay)
                .where(BusinessStatDay.business_id == business_id, BusinessStatDay.day >= since)
                .order_by(BusinessStatDay.day)
            )
        ).scalars()
    )
    by_day = {r.day: r for r in rows}
    series = []
    for i in range(days):
        day = since + timedelta(days=i)
        r = by_day.get(day)
        series.append(
            {
                "day": day,
                "views": r.views if r else 0,
                "calls": r.calls if r else 0,
                "website": r.website if r else 0,
                "directions": r.directions if r else 0,
                "shares": r.shares if r else 0,
            }
        )
    totals = {k: sum(x[k] for x in series) for k in ("views", "calls", "website", "directions", "shares")}
    reviews = await db.scalar(
        select(func.count(Review.id)).where(
            Review.business_id == business_id,
            Review.status == "published",
            Review.created_at >= datetime.combine(since, datetime.min.time()).astimezone(),
        )
    )
    return {"days": days, "totals": totals | {"reviews": reviews or 0}, "series": series}
