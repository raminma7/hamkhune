"""The business owner's side: list and create businesses, and manage one (profile, categories, locations and hours,
media, products and services, team, transfer, offers, reviews, verification, statistics, membership state).

Every route that names a business checks the caller's membership (business_members); anyone else gets 404. Owners do
everything; managers do everything except the team, the transfer and archiving. Administrators (`directory.manage`)
use the same routes for any business.
"""

import re
import uuid
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator
from sqlalchemy import delete, func, select

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import Db, Principal, client_ip, require
from app.core.errors import ApiError, not_found
from app.core.security import hash_token, new_token
from app.models import (
    Business,
    BusinessCategory,
    BusinessCategoryLink,
    BusinessClaim,
    BusinessHours,
    BusinessInvite,
    BusinessLocation,
    BusinessMedia,
    BusinessMember,
    BusinessService,
    BusinessServiceArea,
    BusinessSpecialHours,
    BusinessTransfer,
    City,
    Media,
    ModerationEvent,
    Offer,
    Review,
    User,
)
from app.models.base import utcnow
from app.routers.directory import (
    business_out,
    check_documents,
    claim_out,
    offer_out,
    review_out,
    stats,
    summary_out,
)
from app.schemas import _clean_name
from app.services import billing, search, trust
from app.services import directory as d
from app.services import moderation as mod
from app.services.audit import audit
from app.services.notifications import AfterCommit, Outgoing, notify, send_outgoing
from app.services.registry import get_setting, require_feature

router = APIRouter(prefix="/me", tags=["owner"], dependencies=[require_feature("directory")])
admin = APIRouter(prefix="/admin/directory", tags=["admin-directory"])

PHONE = r"^[+0-9 ()\-.]{0,32}$"
URL = re.compile(r"^https://[^\s/$.?#][^\s<>\"']*$")
INVITE_TTL = timedelta(days=7)
TRANSFER_TTL = timedelta(days=7)
MAX_CATEGORIES = 5
MAX_LOCATIONS = 20
MAX_SERVICES = 50


# ---------- input ----------


def _url(v: str | None) -> str | None:
    if v is None:
        return v
    v = v.strip()
    if v and not URL.match(v):
        raise ValueError("url")
    return v


class ProfileIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    name_alt: str | None = Field(default=None, max_length=150)
    description_en: str | None = Field(default=None, max_length=5000)
    description_fa: str | None = Field(default=None, max_length=5000)
    mode: Literal["physical", "online", "hybrid"] | None = None
    phone: str | None = Field(default=None, pattern=PHONE)
    email: EmailStr | Literal[""] | None = None
    website: str | None = Field(default=None, max_length=500)
    social: dict[str, str] | None = None
    languages: list[str] | None = Field(default=None, max_length=12)

    _n = field_validator("name")(lambda v: None if v is None else _clean_name(v))
    _w = field_validator("website")(_url)

    @field_validator("social")
    @classmethod
    def _social(cls, v: dict[str, str] | None) -> dict[str, str] | None:
        if v is None:
            return v
        out = {}
        for k, url in v.items():
            if k not in d.SOCIAL:
                raise ValueError("platform")
            url = (url or "").strip()
            if url:
                if not URL.match(url) or len(url) > 300:
                    raise ValueError("url")
                out[k] = url
        return out

    @field_validator("languages")
    @classmethod
    def _langs(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        out = []
        for x in v:
            x = x.strip().lower()
            if not d.LANG.match(x):
                raise ValueError("language")
            if x not in out:
                out.append(x)
        return out


class LocationIn(BaseModel):
    city_id: uuid.UUID
    label_en: str = Field(default="", max_length=120)
    label_fa: str = Field(default="", max_length=120)
    address: str = Field(default="", max_length=300)
    postal_code: str = Field(default="", max_length=20)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    phone: str = Field(default="", pattern=PHONE)
    is_primary: bool = False

    @model_validator(mode="after")
    def _both(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("coordinates")
        return self


class CreateIn(ProfileIn):
    name: str = Field(min_length=1, max_length=150)
    location: LocationIn | None = None
    category_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_CATEGORIES)


class Interval(BaseModel):
    weekday: int = Field(ge=0, le=6)
    opens: time
    closes: time


class SpecialIn(BaseModel):
    day: date
    closed: bool = True
    opens: time | None = None
    closes: time | None = None
    note_en: str = Field(default="", max_length=200)
    note_fa: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def _times(self):
        if not self.closed and (self.opens is None or self.closes is None):
            raise ValueError("times")
        return self


class HoursIn(BaseModel):
    weekly: list[Interval] = Field(default_factory=list, max_length=42)
    special: list[SpecialIn] = Field(default_factory=list, max_length=100)


class ServiceIn(BaseModel):
    name_en: str = Field(default="", max_length=150)
    name_fa: str = Field(default="", max_length=150)
    description_en: str = Field(default="", max_length=1000)
    description_fa: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def _named(self):
        if not (self.name_en.strip() or self.name_fa.strip()):
            raise ValueError("name")
        return self


class ServicesIn(BaseModel):
    items: list[ServiceIn] = Field(max_length=MAX_SERVICES)


class IdsIn(BaseModel):
    ids: list[uuid.UUID] = Field(max_length=50)


class MediaIn(BaseModel):
    logo_id: uuid.UUID | None = None
    cover_id: uuid.UUID | None = None
    gallery: list[uuid.UUID] = Field(default_factory=list, max_length=100)


class OperatingIn(BaseModel):
    status: Literal["open", "temporarily_closed", "permanently_closed"]
    reopens_on: date | None = None


class OfferIn(BaseModel):
    title_en: str = Field(default="", max_length=150)
    title_fa: str = Field(default="", max_length=150)
    description_en: str = Field(default="", max_length=2000)
    description_fa: str = Field(default="", max_length=2000)
    terms_en: str = Field(default="", max_length=2000)
    terms_fa: str = Field(default="", max_length=2000)
    code: str = Field(default="", max_length=40, pattern=r"^[A-Za-z0-9\-_]*$")
    starts_at: datetime
    ends_at: datetime

    @model_validator(mode="after")
    def _check(self):
        if not (self.title_en.strip() or self.title_fa.strip()):
            raise ValueError("title")
        if self.starts_at.tzinfo is None or self.ends_at.tzinfo is None:
            raise ValueError("timezone")
        if self.ends_at <= self.starts_at:
            raise ValueError("dates")
        return self


class InviteIn(BaseModel):
    email: EmailStr


class TransferIn(BaseModel):
    email: EmailStr
    keep_as_manager: bool = True


class VerifyIn(BaseModel):
    document_ids: list[uuid.UUID] = Field(max_length=5)
    message: str = Field(default="", max_length=1000)


# ---------- helpers ----------


async def _audit(db, request: Request, p: Principal, action: str, b: Business, **data) -> None:
    audit(db, action, actor_id=p.user.id, target_type="business", target_id=b.id, ip=client_ip(request), **data)


async def _city(db, city_id: uuid.UUID) -> City:
    c = (await db.execute(search.visible_cities().where(City.id == city_id))).scalar_one_or_none()
    if c is None:
        raise ApiError(422, "place_not_found", "Choose an enabled city.", field="city_id")
    return c


async def _changed(db, b: Business, *, duplicates: bool = False) -> None:
    b.updated_at = utcnow()
    if duplicates:
        await db.flush()
        await d.flag_duplicates(db, b)
    await d.reindex_business(db, b.id)


def _apply_profile(b: Business, body: ProfileIn, *, by_admin: bool) -> dict:
    data = body.model_dump(exclude_unset=True)
    changes = {}
    for k, v in data.items():
        if v is None:
            if k == "name":
                raise ApiError(422, "invalid_input", "Required.", field=k)
            continue
        if isinstance(v, str) and k not in ("description_en", "description_fa"):
            v = v.strip()
        if getattr(b, k) != v:
            setattr(b, k, v)
            changes[k] = v if k not in ("description_en", "description_fa") else "…"
    if "phone" in changes:
        # A number an owner typed can't prove a later claim; one an administrator entered from public records can.
        b.phone_by_admin = by_admin and bool(b.phone)
    if "name" in changes or "name_alt" in changes:
        b.norm_name = d.normalized_name(b.name, b.name_alt)
    return changes


async def _add_location(db, b: Business, body: LocationIn) -> BusinessLocation:
    await _city(db, body.city_id)
    count = await db.scalar(select(func.count(BusinessLocation.id)).where(BusinessLocation.business_id == b.id))
    if (count or 0) >= MAX_LOCATIONS:
        raise ApiError(422, "too_many", "This business has the most locations allowed.", max=MAX_LOCATIONS)
    await billing.check_growth(db, b.id, "locations_max", (count or 0) + 1, count or 0)
    primary = body.is_primary or not count
    if primary:
        for x in (await db.execute(select(BusinessLocation).where(BusinessLocation.business_id == b.id))).scalars():
            x.is_primary = False
    loc = BusinessLocation(business_id=b.id, **(body.model_dump() | {"is_primary": primary}), sort_order=count or 0)
    db.add(loc)
    await db.flush()
    return loc


async def _set_categories(db, b: Business, ids: list[uuid.UUID]) -> None:
    ids = list(dict.fromkeys(ids))
    if len(ids) > MAX_CATEGORIES:
        raise ApiError(422, "too_many", "Choose up to five categories.", field="ids", max=MAX_CATEGORIES)
    if ids:
        found = set((await db.execute(select(BusinessCategory.id).where(BusinessCategory.id.in_(ids), BusinessCategory.enabled))).scalars())
        if len(found) != len(ids):
            raise ApiError(422, "invalid_category", "Choose categories from the list.", field="ids")
    await db.execute(delete(BusinessCategoryLink).where(BusinessCategoryLink.business_id == b.id))
    for i, cid in enumerate(ids):
        db.add(BusinessCategoryLink(business_id=b.id, category_id=cid, sort_order=i))


async def _media_ok(db, b: Business, media_id: uuid.UUID, p: Principal, *, image: bool = True) -> Media:
    """A file the caller uploaded, or one already shown on this business (uploaded by another member)."""
    m = await db.get(Media, media_id)
    attached = m is not None and (
        media_id in (b.logo_id, b.cover_id)
        or await db.scalar(select(BusinessMedia.media_id).where(BusinessMedia.business_id == b.id, BusinessMedia.media_id == media_id))
    )
    if m is None or not (m.owner_id == p.user.id or attached) or m.status in ("rejected", "suspended", "archived"):
        raise ApiError(422, "invalid_media", "Choose images you uploaded.", field="media")
    if image and (m.kind != "image" or m.visibility != "public"):
        raise ApiError(422, "invalid_media", "Choose public images.", field="media")
    return m


async def _detail(db, b: Business, role: str) -> dict:
    out = await business_out(db, b, public_only=False)
    reasons = await mod.latest_reasons(db, "business", [str(b.id)])
    reason = reasons.get(str(b.id))
    pending_reviews = await db.scalar(select(func.count(Review.id)).where(Review.business_id == b.id, Review.status == "pending"))
    open_claim = (
        await db.execute(
            select(BusinessClaim)
            .where(BusinessClaim.business_id == b.id, BusinessClaim.kind == "verification")
            .order_by(BusinessClaim.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    transfer = (
        await db.execute(select(BusinessTransfer).where(BusinessTransfer.business_id == b.id, BusinessTransfer.status == "open"))
    ).scalar_one_or_none()
    to_user = await db.get(User, transfer.to_user_id) if transfer else None
    return out | {
        "role": role,
        "status_reason": reason[0] if reason and b.status in mod.NEEDS_REASON else None,
        "status_note": reason[1] if reason and b.status in mod.NEEDS_REASON else "",
        "needs_approval": await mod.needs_approval(db, mod.MODERATABLE["business"]),
        "completeness": await d.completeness(db, b),
        "pending_reviews": pending_reviews or 0,
        "verification_request": claim_out(open_claim) if open_claim else None,
        "transfer": (
            {
                "id": transfer.id,
                "to_email": to_user.email if to_user else None,
                "expires_at": transfer.expires_at,
                "keep_as_manager": transfer.keep_as_manager,
            }
            if transfer and transfer.expires_at > utcnow()
            else None
        ),
    }


# ---------- list and create ----------


@router.get("/businesses")
async def my_businesses(db: Db, p: Principal = require()):
    rows = (
        await db.execute(
            select(Business, BusinessMember.role)
            .join(BusinessMember, BusinessMember.business_id == Business.id)
            .where(BusinessMember.user_id == p.user.id)
            .order_by(Business.created_at.desc())
        )
    ).all()
    items = []
    for b, role in rows:
        places = await d.locations(db, b.id)
        logo = await db.get(Media, b.logo_id) if b.logo_id else None
        items.append(
            summary_out(b, city=places[0].city if places else None)
            | {
                "role": role,
                "logo": {"id": logo.id, "url": f"/api/media/{logo.id}/file"} if logo else None,
                "completeness": (await d.completeness(db, b))["percent"],
                "rating": await d.rating(db, b.id),
            }
        )
    return {"items": items, "can_create": p.can("business.create")}


@router.post("/businesses", status_code=201)
async def create_business(body: CreateIn, request: Request, db: Db, p: Principal = require("business.create")):
    await trust.limit(db, f"business:{p.user.id}", get_settings().rl_business, user=p.user, ip=client_ip(request))
    b = Business(id=uuid.uuid4(), name="", created_by=p.user.id, slug=await d.new_slug(db, body.name, body.name_alt or ""), status="draft")
    _apply_profile(b, ProfileIn(**body.model_dump(exclude={"location", "category_ids"}, exclude_unset=True)), by_admin=False)
    db.add(b)
    await db.flush()
    await d.set_owner(db, b, p.user.id, added_by=p.user.id)
    if body.location is not None:
        await _add_location(db, b, body.location)
    await _set_categories(db, b, body.category_ids)
    db.add(
        ModerationEvent(
            target_type="business", target_id=str(b.id), from_status="draft", to_status="draft", actor_id=p.user.id, note="created"
        )
    )
    await _audit(db, request, p, "business.created", b, name=b.name)
    await db.flush()
    await d.flag_duplicates(db, b)
    await db.commit()
    return await _detail(db, b, d.OWNER)


@router.get("/businesses/{business_id}")
async def get_business(business_id: uuid.UUID, db: Db, p: Principal = require()):
    b, role = await d.managed(db, business_id, p)
    return await _detail(db, b, role)


@router.patch("/businesses/{business_id}")
async def update_business(business_id: uuid.UUID, body: ProfileIn, request: Request, db: Db, p: Principal = require()):
    b, role = await d.managed(db, business_id, p)
    if b.status == "suspended" and role != "admin":
        raise ApiError(409, "business_suspended", "A moderator hid this business; contact us to change it.")
    changes = _apply_profile(b, body, by_admin=role == "admin")
    if changes:
        await _audit(db, request, p, "business.updated", b, changes=changes)
        await _changed(db, b, duplicates=bool({"name", "name_alt", "phone", "website"} & changes.keys()))
    await db.commit()
    return await _detail(db, b, role)


# ---------- status ----------


@router.post("/businesses/{business_id}/submit")
async def submit(business_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    """Sends a draft (or a corrected rejected business) for review, or publishes it when no approval is needed."""
    b, role = await d.managed(db, business_id, p)
    missing = []
    if not await db.scalar(select(BusinessLocation.id).where(BusinessLocation.business_id == b.id).limit(1)):
        missing.append("location")
    if not await db.scalar(select(BusinessCategoryLink.category_id).where(BusinessCategoryLink.business_id == b.id).limit(1)):
        missing.append("category")
    if not (b.description_en.strip() or b.description_fa.strip()):
        missing.append("description")
    if missing:
        raise ApiError(422, "business_incomplete", "Add the missing details first.", missing=missing)
    pre = await mod.must_review(db, "business", p.user)
    pre = await trust.check_text(db, p.user, "business", b.id, b.description_en, b.description_fa) or pre
    to = "pending" if pre or b.status == "rejected" else "published"
    out = await mod.transition(db, "business", b, to, actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    if to == "pending" and role == "admin" and p.can("moderation.review"):
        # An administrator's own listing (e.g. an unclaimed one) needs no second look.
        out += await mod.transition(db, "business", b, "published", actor_id=p.user.id, role=mod.REVIEWER, ip=client_ip(request))
    await db.commit()
    await send_outgoing(out)
    return await _detail(db, b, role)


@router.post("/businesses/{business_id}/archive")
async def archive(business_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    b, role = await d.managed(db, business_id, p, owner_only=True)
    out = await mod.transition(db, "business", b, "archived", actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    await db.commit()
    await send_outgoing(out)
    return await _detail(db, b, role)


@router.post("/businesses/{business_id}/restore")
async def restore(business_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    b, role = await d.managed(db, business_id, p, owner_only=True)
    out = await mod.transition(db, "business", b, "draft", actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    await db.commit()
    await send_outgoing(out)
    return await _detail(db, b, role)


@router.put("/businesses/{business_id}/operating")
async def operating(business_id: uuid.UUID, body: OperatingIn, request: Request, db: Db, p: Principal = require()):
    """Open, temporarily closed (with an optional reopening date) or permanently closed."""
    b, role = await d.managed(db, business_id, p)
    if body.status == "permanently_closed" and role == d.MANAGER:
        raise not_found("Business")
    reopens = body.reopens_on if body.status == "temporarily_closed" else None
    out: list = []
    if (b.operating_status, b.reopens_on) != (body.status, reopens):
        if b.operating_status != body.status:
            # Phase 8: followers hear that it closed, reopened or closed for good.
            out.append(AfterCommit("notify_business_followers", {"business_id": str(b.id), "kind": "update", "change": body.status}))
        b.operating_status, b.reopens_on = body.status, reopens
        await _audit(db, request, p, "business.operating_changed", b, status=body.status, reopens_on=reopens)
        await _changed(db, b)
    await db.commit()
    await send_outgoing(out)
    return await _detail(db, b, role)


# ---------- categories, services, service areas ----------


@router.put("/businesses/{business_id}/categories")
async def put_categories(business_id: uuid.UUID, body: IdsIn, request: Request, db: Db, p: Principal = require()):
    b, role = await d.managed(db, business_id, p)
    await _set_categories(db, b, body.ids)
    await _audit(db, request, p, "business.updated", b, changes={"categories": [str(i) for i in body.ids]})
    await _changed(db, b)
    await db.commit()
    return await _detail(db, b, role)


@router.put("/businesses/{business_id}/services")
async def put_services(business_id: uuid.UUID, body: ServicesIn, request: Request, db: Db, p: Principal = require()):
    b, role = await d.managed(db, business_id, p)
    old = await db.scalar(select(func.count()).select_from(BusinessService).where(BusinessService.business_id == b.id))
    await billing.check_growth(db, b.id, "services_max", len(body.items), old or 0)
    await db.execute(delete(BusinessService).where(BusinessService.business_id == b.id))
    for i, s in enumerate(body.items):
        db.add(BusinessService(business_id=b.id, sort_order=i, **{k: v.strip() for k, v in s.model_dump().items()}))
    await _audit(db, request, p, "business.updated", b, changes={"services": len(body.items)})
    await _changed(db, b)
    await db.commit()
    return await _detail(db, b, role)


@router.put("/businesses/{business_id}/service-areas")
async def put_areas(business_id: uuid.UUID, body: IdsIn, request: Request, db: Db, p: Principal = require()):
    b, role = await d.managed(db, business_id, p)
    ids = list(dict.fromkeys(body.ids))
    for cid in ids:
        await _city(db, cid)
    await db.execute(delete(BusinessServiceArea).where(BusinessServiceArea.business_id == b.id))
    for cid in ids:
        db.add(BusinessServiceArea(business_id=b.id, city_id=cid))
    await _audit(db, request, p, "business.updated", b, changes={"service_areas": [str(i) for i in ids]})
    await _changed(db, b)
    await db.commit()
    return await _detail(db, b, role)


# ---------- locations and hours ----------


async def _location(db, b: Business, location_id: uuid.UUID) -> BusinessLocation:
    loc = await db.get(BusinessLocation, location_id)
    if loc is None or loc.business_id != b.id:
        raise not_found("Location")
    return loc


@router.post("/businesses/{business_id}/locations", status_code=201)
async def add_location(business_id: uuid.UUID, body: LocationIn, request: Request, db: Db, p: Principal = require()):
    b, role = await d.managed(db, business_id, p)
    loc = await _add_location(db, b, body)
    await _audit(db, request, p, "business.location_added", b, location=loc.id, city=body.city_id)
    await _changed(db, b, duplicates=True)
    await db.commit()
    return await _detail(db, b, role)


@router.put("/businesses/{business_id}/locations/{location_id}")
async def update_location(
    business_id: uuid.UUID, location_id: uuid.UUID, body: LocationIn, request: Request, db: Db, p: Principal = require()
):
    b, role = await d.managed(db, business_id, p)
    loc = await _location(db, b, location_id)
    await _city(db, body.city_id)
    if body.is_primary and not loc.is_primary:
        for x in (await db.execute(select(BusinessLocation).where(BusinessLocation.business_id == b.id))).scalars():
            x.is_primary = False
    for k, v in body.model_dump().items():
        if k == "is_primary":
            v = v or loc.is_primary  # the primary stays primary until another one takes over
        setattr(loc, k, v.strip() if isinstance(v, str) else v)
    await _audit(db, request, p, "business.location_updated", b, location=loc.id)
    await _changed(db, b, duplicates=True)
    await db.commit()
    return await _detail(db, b, role)


@router.delete("/businesses/{business_id}/locations/{location_id}")
async def delete_location(business_id: uuid.UUID, location_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    b, role = await d.managed(db, business_id, p)
    loc = await _location(db, b, location_id)
    was_primary = loc.is_primary
    await db.delete(loc)
    await db.flush()
    if was_primary:
        nxt = (
            await db.execute(
                select(BusinessLocation).where(BusinessLocation.business_id == b.id).order_by(BusinessLocation.sort_order).limit(1)
            )
        ).scalar_one_or_none()
        if nxt is not None:
            nxt.is_primary = True
    await _audit(db, request, p, "business.location_deleted", b, location=location_id)
    await _changed(db, b)
    await db.commit()
    return await _detail(db, b, role)


@router.put("/businesses/{business_id}/locations/{location_id}/hours")
async def put_hours(business_id: uuid.UUID, location_id: uuid.UUID, body: HoursIn, request: Request, db: Db, p: Principal = require()):
    """Replaces the weekly hours and the dated (holiday) hours of a location."""
    b, role = await d.managed(db, business_id, p)
    loc = await _location(db, b, location_id)
    days = [s.day for s in body.special]
    if len(set(days)) != len(days):
        raise ApiError(422, "invalid_input", "Each date once.", field="special")
    for w in body.weekly:
        if w.opens == w.closes:
            raise ApiError(422, "invalid_input", "Opening and closing times are the same.", field="weekly")
    await db.execute(delete(BusinessHours).where(BusinessHours.location_id == loc.id))
    await db.execute(delete(BusinessSpecialHours).where(BusinessSpecialHours.location_id == loc.id))
    for w in body.weekly:
        db.add(BusinessHours(location_id=loc.id, weekday=w.weekday, opens=w.opens, closes=w.closes))
    for s in body.special:
        db.add(
            BusinessSpecialHours(
                location_id=loc.id,
                day=s.day,
                closed=s.closed,
                opens=None if s.closed else s.opens,
                closes=None if s.closed else s.closes,
                note_en=s.note_en.strip(),
                note_fa=s.note_fa.strip(),
            )
        )
    await _audit(db, request, p, "business.hours_updated", b, location=loc.id, intervals=len(body.weekly), special=len(body.special))
    await _changed(db, b)
    await db.commit()
    return await _detail(db, b, role)


# ---------- media ----------


@router.put("/businesses/{business_id}/media")
async def put_media(business_id: uuid.UUID, body: MediaIn, request: Request, db: Db, p: Principal = require()):
    """Logo, cover and the gallery, in order. Only images the caller uploaded (or already on this business)."""
    b, role = await d.managed(db, business_id, p)
    limit = int(await get_setting(db, "directory.gallery_max"))
    gallery = list(dict.fromkeys(body.gallery))
    if len(gallery) > limit:
        raise ApiError(422, "too_many", "The gallery is full.", field="gallery", max=limit)
    old = await db.scalar(select(func.count()).select_from(BusinessMedia).where(BusinessMedia.business_id == b.id))
    await billing.check_growth(db, b.id, "gallery_max", len(gallery), old or 0)
    for mid in [x for x in (body.logo_id, body.cover_id) if x] + gallery:
        await _media_ok(db, b, mid, p)
    b.logo_id, b.cover_id = body.logo_id, body.cover_id
    await db.execute(delete(BusinessMedia).where(BusinessMedia.business_id == b.id))
    for i, mid in enumerate(gallery):
        db.add(BusinessMedia(business_id=b.id, media_id=mid, sort_order=i))
    await _audit(db, request, p, "business.media_updated", b, logo=body.logo_id, cover=body.cover_id, gallery=len(gallery))
    await _changed(db, b)
    await db.commit()
    return await _detail(db, b, role)


# ---------- team ----------


@router.get("/businesses/{business_id}/team")
async def team(business_id: uuid.UUID, db: Db, p: Principal = require()):
    b, role = await d.managed(db, business_id, p)
    rows = (
        await db.execute(
            select(BusinessMember, User)
            .join(User, User.id == BusinessMember.user_id)
            .where(BusinessMember.business_id == b.id)
            .order_by(BusinessMember.created_at)
        )
    ).all()
    invites = (
        await db.execute(
            select(BusinessInvite).where(
                BusinessInvite.business_id == b.id, BusinessInvite.status == "open", BusinessInvite.expires_at > utcnow()
            )
        )
    ).scalars()
    return {
        "role": role,
        "members": [{"user_id": u.id, "name": u.display_name, "email": u.email, "role": m.role, "since": m.created_at} for m, u in rows],
        "invites": [{"id": i.id, "email": i.email, "expires_at": i.expires_at, "created_at": i.created_at} for i in invites]
        if role != d.MANAGER
        else [],
    }


@router.post("/businesses/{business_id}/team/invites", status_code=201)
async def invite(business_id: uuid.UUID, body: InviteIn, request: Request, db: Db, p: Principal = require()):
    b, role = await d.managed(db, business_id, p, owner_only=True)
    await ratelimit.hit(f"invite:{p.user.id}", get_settings().rl_email)
    email = str(body.email).lower()
    u = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if u is not None and await d.member_role(db, b.id, u.id):
        raise ApiError(409, "already_member", "This person already manages the business.", field="email")
    token = new_token()
    inv = BusinessInvite(
        business_id=b.id, email=email, token_hash=hash_token(token), invited_by=p.user.id, expires_at=utcnow() + INVITE_TTL
    )
    db.add(inv)
    await db.flush()
    out: list[Outgoing] = []
    link = f"/account/business-invites/{token}"
    if u is not None:
        out = await notify(
            db,
            u,
            "business.invited",
            link=link,
            business=b.name,
            inviter=p.user.display_name,
            email_params={"business": b.name, "inviter": p.user.display_name, "days": INVITE_TTL.days},
        )
    else:
        # No account yet: the invitation goes to the address; they sign up with it and open the link.
        from app.services import email as mail

        out = [
            Outgoing(
                email,
                "business_invite",
                p.user.locale,
                {
                    "name": email,
                    "business": b.name,
                    "inviter": p.user.display_name,
                    "days": INVITE_TTL.days,
                    "link": mail.link(link, p.user.locale),
                },
            )
        ]
    await _audit(db, request, p, "business.manager_invited", b, email=email)
    await db.commit()
    await send_outgoing(out)
    return {"id": inv.id, "email": inv.email, "expires_at": inv.expires_at}


@router.delete("/businesses/{business_id}/team/invites/{invite_id}", status_code=204)
async def cancel_invite(business_id: uuid.UUID, invite_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    b, _ = await d.managed(db, business_id, p, owner_only=True)
    inv = await db.get(BusinessInvite, invite_id)
    if inv is None or inv.business_id != b.id or inv.status != "open":
        raise not_found("Invitation")
    inv.status = "cancelled"
    await _audit(db, request, p, "business.invite_cancelled", b, email=inv.email)
    await db.commit()
    return None


@router.delete("/businesses/{business_id}/team/{user_id}", status_code=204)
async def remove_member(business_id: uuid.UUID, user_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    """The owner removes a manager; a manager can remove themselves (leave). The owner can't leave: transfer first."""
    b, role = await d.managed(db, business_id, p)
    if user_id != p.user.id and role not in (d.OWNER, "admin"):
        raise not_found("Member")
    m = (
        await db.execute(select(BusinessMember).where(BusinessMember.business_id == b.id, BusinessMember.user_id == user_id))
    ).scalar_one_or_none()
    if m is None:
        raise not_found("Member")
    if m.role == d.OWNER:
        raise ApiError(409, "owner_cannot_leave", "Transfer the business to someone else first.")
    await db.delete(m)
    await _audit(db, request, p, "business.manager_removed", b, user=user_id, left=user_id == p.user.id)
    await db.commit()
    return None


async def _invite(db, token: str) -> tuple[BusinessInvite, Business]:
    inv = (await db.execute(select(BusinessInvite).where(BusinessInvite.token_hash == hash_token(token)))).scalar_one_or_none()
    if inv is None or inv.status != "open" or inv.expires_at <= utcnow():
        raise ApiError(410, "invite_invalid", "This invitation has expired or was already used.")
    return inv, await db.get(Business, inv.business_id)


@router.get("/business-invites/{token}")
async def show_invite(token: str, db: Db, p: Principal = require()):
    inv, b = await _invite(db, token)
    return {
        "business": {"id": b.id, "name": b.name, "slug": b.slug},
        "email": inv.email,
        "matches": inv.email == p.user.email,
        "expires_at": inv.expires_at,
    }


@router.post("/business-invites/{token}/accept")
async def accept_invite(token: str, request: Request, db: Db, p: Principal = require()):
    inv, b = await _invite(db, token)
    if inv.email != p.user.email:
        raise ApiError(403, "invite_wrong_account", "This invitation is for another email address.")
    if await d.member_role(db, b.id, p.user.id) is None:
        db.add(BusinessMember(business_id=b.id, user_id=p.user.id, role=d.MANAGER, added_by=inv.invited_by))
        await d.sync_role(db, p.user.id)
    inv.status = "accepted"
    await _audit(db, request, p, "business.manager_joined", b)
    await db.commit()
    return {"business_id": b.id}


# ---------- transfer ----------


@router.post("/businesses/{business_id}/transfer", status_code=201)
async def start_transfer(business_id: uuid.UUID, body: TransferIn, request: Request, db: Db, p: Principal = require()):
    b, role = await d.managed(db, business_id, p, owner_only=True)
    if role == "admin":
        raise not_found("Business")  # administrators assign owners instead
    to = (await db.execute(select(User).where(User.email == str(body.email).lower()))).scalar_one_or_none()
    if to is None or to.status != "active" or not to.is_verified:
        raise ApiError(422, "user_not_found", "No active, confirmed account has this email.", field="email")
    if to.id == p.user.id:
        raise ApiError(422, "invalid_input", "That's you.", field="email")
    for t in (
        await db.execute(select(BusinessTransfer).where(BusinessTransfer.business_id == b.id, BusinessTransfer.status == "open"))
    ).scalars():
        t.status, t.decided_at = "cancelled", utcnow()
    token = new_token()
    t = BusinessTransfer(
        business_id=b.id,
        from_user_id=p.user.id,
        to_user_id=to.id,
        token_hash=hash_token(token),
        keep_as_manager=body.keep_as_manager,
        expires_at=utcnow() + TRANSFER_TTL,
    )
    db.add(t)
    out = await notify(
        db,
        to,
        "business.transfer_offered",
        link=f"/account/business-transfers/{token}",
        business=b.name,
        email_params={"business": b.name, "days": TRANSFER_TTL.days},
    )
    await _audit(db, request, p, "business.transfer_started", b, to=to.id)
    await db.commit()
    await send_outgoing(out)
    return {"id": t.id, "to_email": to.email, "expires_at": t.expires_at}


@router.delete("/businesses/{business_id}/transfer", status_code=204)
async def cancel_transfer(business_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    b, _ = await d.managed(db, business_id, p, owner_only=True)
    n = 0
    for t in (
        await db.execute(select(BusinessTransfer).where(BusinessTransfer.business_id == b.id, BusinessTransfer.status == "open"))
    ).scalars():
        t.status, t.decided_at = "cancelled", utcnow()
        n += 1
    if n:
        await _audit(db, request, p, "business.transfer_cancelled", b)
    await db.commit()
    return None


async def _transfer(db, token: str, p: Principal) -> tuple[BusinessTransfer, Business]:
    t = (await db.execute(select(BusinessTransfer).where(BusinessTransfer.token_hash == hash_token(token)))).scalar_one_or_none()
    if t is None or t.to_user_id != p.user.id:
        raise ApiError(410, "transfer_invalid", "This transfer has expired or isn't for you.")
    if t.status != "open" or t.expires_at <= utcnow():
        raise ApiError(410, "transfer_invalid", "This transfer has expired or isn't for you.")
    b = await db.get(Business, t.business_id)
    if b.owner_id != t.from_user_id:
        raise ApiError(410, "transfer_invalid", "This transfer has expired or isn't for you.")
    return t, b


@router.get("/business-transfers/{token}")
async def show_transfer(token: str, db: Db, p: Principal = require()):
    t, b = await _transfer(db, token, p)
    frm = await db.get(User, t.from_user_id) if t.from_user_id else None
    return {
        "business": {"id": b.id, "name": b.name, "slug": b.slug},
        "from_name": frm.display_name if frm else "",
        "expires_at": t.expires_at,
    }


@router.post("/business-transfers/{token}/{decision}")
async def decide_transfer(token: str, decision: Literal["accept", "decline"], request: Request, db: Db, p: Principal = require()):
    t, b = await _transfer(db, token, p)
    t.decided_at = utcnow()
    out: list[Outgoing] = []
    if decision == "accept":
        t.status = "accepted"
        await d.set_owner(db, b, p.user.id, added_by=t.from_user_id, keep_previous=t.keep_as_manager)
        frm = await db.get(User, t.from_user_id) if t.from_user_id else None
        if frm is not None:
            out = await notify(db, frm, "business.transfer_accepted", link="/account/businesses", business=b.name, to=p.user.display_name)
        await _audit(db, request, p, "business.transferred", b, from_user=t.from_user_id, to_user=p.user.id)
    else:
        t.status = "declined"
        await _audit(db, request, p, "business.transfer_declined", b)
    await db.commit()
    await send_outgoing(out)
    return {"business_id": b.id, "status": t.status}


# ---------- offers ----------


@router.get("/businesses/{business_id}/offers")
async def list_offers(business_id: uuid.UUID, db: Db, p: Principal = require()):
    b, _ = await d.managed(db, business_id, p)
    rows = (
        await db.execute(select(Offer).where(Offer.business_id == b.id, Offer.status != "archived").order_by(Offer.ends_at.desc()))
    ).scalars()
    return {"items": [offer_out(o, full=True) for o in rows]}


def _apply_offer(o: Offer, body: OfferIn) -> None:
    for k, v in body.model_dump().items():
        setattr(o, k, v.strip() if isinstance(v, str) else v)


@router.post("/businesses/{business_id}/offers", status_code=201)
async def create_offer(business_id: uuid.UUID, body: OfferIn, request: Request, db: Db, p: Principal = require()):
    b, _ = await d.managed(db, business_id, p)
    if body.ends_at <= utcnow():
        raise ApiError(422, "invalid_input", "The offer has already ended.", field="ends_at")
    active = len(await d.active_offers(db, b.id))
    await billing.check_growth(db, b.id, "offers_active_max", active + 1, active)
    o = Offer(business_id=b.id, owner_id=p.user.id, status="published", starts_at=body.starts_at, ends_at=body.ends_at)
    _apply_offer(o, body)
    db.add(o)
    await db.flush()
    db.add(ModerationEvent(target_type="offer", target_id=str(o.id), from_status="draft", to_status="published", actor_id=p.user.id))
    await _audit(db, request, p, "business.offer_created", b, offer=o.id)
    await _changed(db, b)
    await db.commit()
    # Phase 8: the business's followers hear about it (promotions category: only with marketing consent).
    await send_outgoing([AfterCommit("notify_business_followers", {"business_id": str(b.id), "kind": "offer", "offer_id": str(o.id)})])
    return offer_out(o, full=True)


async def _offer(db, b: Business, offer_id: uuid.UUID) -> Offer:
    o = await db.get(Offer, offer_id)
    if o is None or o.business_id != b.id or o.status == "archived":
        raise not_found("Offer")
    return o


@router.put("/businesses/{business_id}/offers/{offer_id}")
async def update_offer(business_id: uuid.UUID, offer_id: uuid.UUID, body: OfferIn, request: Request, db: Db, p: Principal = require()):
    b, _ = await d.managed(db, business_id, p)
    o = await _offer(db, b, offer_id)
    if o.status == "suspended":
        raise ApiError(409, "invalid_transition", "A moderator hid this offer; it can't be changed.")
    _apply_offer(o, body)
    await _audit(db, request, p, "business.offer_updated", b, offer=o.id)
    await _changed(db, b)
    await db.commit()
    return offer_out(o, full=True)


@router.delete("/businesses/{business_id}/offers/{offer_id}", status_code=204)
async def delete_offer(business_id: uuid.UUID, offer_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    b, _ = await d.managed(db, business_id, p)
    o = await _offer(db, b, offer_id)
    if o.status == "suspended":
        raise ApiError(409, "invalid_transition", "A moderator hid this offer; it can't be changed.")
    await mod.transition(db, "offer", o, "archived", actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    await db.commit()
    return None


# ---------- reviews of the business ----------


@router.get("/businesses/{business_id}/reviews")
async def business_reviews(
    business_id: uuid.UUID,
    db: Db,
    p: Principal = require(),
    unanswered: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=50)] = 20,
):
    """Published reviews of the business, to answer or report. Members can't change or delete them."""
    from app.models import ReviewReply

    b, _ = await d.managed(db, business_id, p)
    stmt = select(Review, User).join(User, User.id == Review.owner_id).where(Review.business_id == b.id, Review.status == "published")
    if unanswered:
        stmt = stmt.where(~select(ReviewReply.id).where(ReviewReply.review_id == Review.id, ReviewReply.status == "published").exists())
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (await db.execute(stmt.order_by(Review.created_at.desc(), Review.id).offset((page - 1) * size).limit(size))).all()
    items = []
    for r, u in rows:
        x = await review_out(db, r, author=u)
        rep = (await db.execute(select(ReviewReply).where(ReviewReply.review_id == r.id))).scalar_one_or_none()
        x["reply"] = (
            {"id": rep.id, "body": rep.body, "status": rep.status, "updated_at": rep.updated_at}
            if rep and rep.status != "archived"
            else None
        )
        items.append(x)
    return {"items": items, "total": total or 0, "page": page, "size": size, "rating": await d.rating(db, b.id)}


# ---------- verification, statistics ----------


@router.post("/businesses/{business_id}/verification", status_code=201)
async def request_verification(business_id: uuid.UUID, body: VerifyIn, request: Request, db: Db, p: Principal = require()):
    """The owner sends documents; an administrator checks them. Free, and independent of any plan."""
    b, role = await d.managed(db, business_id, p, owner_only=True)
    if role == "admin":
        raise not_found("Business")
    if b.verification == "verified":
        raise ApiError(409, "already_verified", "This business is already verified.")
    await ratelimit.hit(f"claim:{p.user.id}", get_settings().rl_claim)
    for c in (
        await db.execute(
            select(BusinessClaim).where(
                BusinessClaim.business_id == b.id, BusinessClaim.user_id == p.user.id, BusinessClaim.status == "pending"
            )
        )
    ).scalars():
        c.status, c.decided_at = "cancelled", utcnow()
    await db.flush()
    c = BusinessClaim(
        business_id=b.id,
        user_id=p.user.id,
        kind="verification",
        method="documents",
        message=body.message.strip(),
        document_ids=await check_documents(db, body.document_ids, p),
    )
    db.add(c)
    await _audit(db, request, p, "business.verification_requested", b)
    await db.commit()
    return claim_out(c)


@router.get("/businesses/{business_id}/stats")
async def business_stats(business_id: uuid.UUID, db: Db, p: Principal = require(), days: Annotated[int, Query(ge=7, le=365)] = 30):
    b, _ = await d.managed(db, business_id, p)
    allowed = await billing.limit(db, b.id, "stats_days_max")
    if allowed is not None:
        days = max(1, min(days, allowed))
    return await stats(db, b.id, days) | {"rating": await d.rating(db, b.id), "days": days, "days_max": allowed}


# ---------- administrators: unclaimed listings ----------


@admin.post("/businesses", status_code=201)
async def create_unclaimed(body: CreateIn, request: Request, db: Db, p: Principal = require("directory.manage")):
    """A listing created by administrators from public information. It has no owner until someone claims it; its phone
    counts as public information, so a code sent to it can prove a claim."""
    b = Business(id=uuid.uuid4(), name="", created_by=p.user.id, slug=await d.new_slug(db, body.name, body.name_alt or ""), status="draft")
    _apply_profile(b, ProfileIn(**body.model_dump(exclude={"location", "category_ids"}, exclude_unset=True)), by_admin=True)
    db.add(b)
    await db.flush()
    if body.location is not None:
        await _add_location(db, b, body.location)
    await _set_categories(db, b, body.category_ids)
    db.add(
        ModerationEvent(
            target_type="business", target_id=str(b.id), from_status="draft", to_status="draft", actor_id=p.user.id, note="created"
        )
    )
    await _audit(db, request, p, "directory.business_created", b, name=b.name)
    await db.flush()
    await d.flag_duplicates(db, b)
    await db.commit()
    return await _detail(db, b, "admin")
