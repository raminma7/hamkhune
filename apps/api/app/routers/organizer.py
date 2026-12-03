"""The organizer's side: list and create organizer profiles, manage one (profile, media, team, transfer, verification,
statistics), and its events (details, times in the venue's timezone, performers, the organizer's own prices, external
ticket links, media, collections, submit and publish, duplicate, recurrence, reschedule, postpone, cancel, statistics).

Every route that names an organizer or an event checks the caller's membership (organizer_members); anyone else gets
404. Owners do everything; managers do everything except the team, the transfer, verification and archiving the
organizer. Administrators (`events.manage`) use the same routes for any organizer.
"""

import re
import secrets
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator
from sqlalchemy import delete, func, or_, select

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import Db, Principal, client_ip, require
from app.core.errors import ApiError, not_found
from app.core.security import hash_token, new_token
from app.models import (
    Business,
    BusinessLocation,
    City,
    CollectionEvent,
    Currency,
    Event,
    EventCategory,
    EventCollection,
    EventMedia,
    EventPerformer,
    EventPrice,
    EventSave,
    EventSeries,
    EventStatDay,
    EventTicketLink,
    Media,
    ModerationEvent,
    Organizer,
    OrganizerFollow,
    OrganizerInvite,
    OrganizerMember,
    OrganizerStatDay,
    OrganizerTransfer,
    OrganizerVerification,
    TicketOrder,
    User,
)
from app.models.base import utcnow
from app.routers.common import like, page_bounds, paged
from app.routers.events import collection_out, event_out, event_summary, organizer_out, verification_out
from app.schemas import _clean_name
from app.services import directory, search, sms, trust
from app.services import events as ev
from app.services import moderation as mod
from app.services import ticketing as tk
from app.services.audit import audit
from app.services.notifications import AfterCommit, Outgoing, notify, send_outgoing
from app.services.registry import get_setting, require_feature

router = APIRouter(prefix="/me", tags=["organizer"], dependencies=[require_feature("events")])

PHONE = r"^[+0-9 ()\-.]{0,32}$"
URL = re.compile(r"^https://[^\s/$.?#][^\s<>\"']*$")
TICKET_URL = re.compile(r"^https?://[^\s/$.?#][^\s<>\"']*$")
INVITE_TTL = timedelta(days=7)
TRANSFER_TTL = timedelta(days=7)
CODE_TTL = timedelta(minutes=10)
CODE_ATTEMPTS = 5
MAX_PERFORMERS = 50
MAX_PRICES = 20
MAX_LINKS = 10
MAX_DURATION = timedelta(days=31)


# ---------- input ----------


def _url(v: str | None) -> str | None:
    if v is None:
        return v
    v = v.strip()
    if v and not URL.match(v):
        raise ValueError("url")
    return v


def _langs(v: list[str] | None) -> list[str] | None:
    if v is None:
        return v
    out = []
    for x in v:
        x = x.strip().lower()
        if not ev.LANG.match(x):
            raise ValueError("language")
        if x not in out:
            out.append(x)
    return out


class OrganizerIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    name_alt: str | None = Field(default=None, max_length=150)
    description_en: str | None = Field(default=None, max_length=5000)
    description_fa: str | None = Field(default=None, max_length=5000)
    email: EmailStr | Literal[""] | None = None
    phone: str | None = Field(default=None, pattern=PHONE)
    website: str | None = Field(default=None, max_length=500)
    social: dict[str, str] | None = None
    languages: list[str] | None = Field(default=None, max_length=12)
    business_id: uuid.UUID | None = None

    _n = field_validator("name")(lambda v: None if v is None else _clean_name(v))
    _w = field_validator("website")(_url)
    _l = field_validator("languages")(_langs)

    @field_validator("social")
    @classmethod
    def _social(cls, v: dict[str, str] | None) -> dict[str, str] | None:
        if v is None:
            return v
        out = {}
        for k, url in v.items():
            if k not in ev.SOCIAL:
                raise ValueError("platform")
            url = (url or "").strip()
            if url:
                if not URL.match(url) or len(url) > 300:
                    raise ValueError("url")
                out[k] = url
        return out


class OrganizerCreateIn(OrganizerIn):
    name: str = Field(min_length=1, max_length=150)


class OrganizerMediaIn(BaseModel):
    logo_id: uuid.UUID | None = None
    cover_id: uuid.UUID | None = None


class EventIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    title_alt: str | None = Field(default=None, max_length=200)
    description_en: str | None = Field(default=None, max_length=10000)
    description_fa: str | None = Field(default=None, max_length=10000)
    category_id: uuid.UUID | None = None
    city_id: uuid.UUID | None = None
    # Wall-clock times in the city's timezone ("2026-12-21T19:30"), never with an offset.
    starts_local: datetime | None = None
    ends_local: datetime | None = None
    venue_name: str | None = Field(default=None, max_length=200)
    address: str | None = Field(default=None, max_length=300)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    venue_location_id: uuid.UUID | None = None
    capacity: int | None = Field(default=None, ge=1, le=1_000_000)
    is_free: bool | None = None
    age_min: int | None = Field(default=None, ge=0, le=99)
    age_note_en: str | None = Field(default=None, max_length=300)
    age_note_fa: str | None = Field(default=None, max_length=300)
    accessibility_en: str | None = Field(default=None, max_length=2000)
    accessibility_fa: str | None = Field(default=None, max_length=2000)
    contact_email: EmailStr | Literal[""] | None = None
    contact_phone: str | None = Field(default=None, pattern=PHONE)
    contact_website: str | None = Field(default=None, max_length=500)
    cancellation_policy_en: str | None = Field(default=None, max_length=3000)
    cancellation_policy_fa: str | None = Field(default=None, max_length=3000)
    languages: list[str] | None = Field(default=None, max_length=12)

    _t = field_validator("title")(lambda v: None if v is None else _clean_name(v))
    _w = field_validator("contact_website")(_url)
    _l = field_validator("languages")(_langs)

    @field_validator("starts_local", "ends_local")
    @classmethod
    def _naive(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is not None:
            raise ValueError("local time without an offset")
        return v.replace(second=0, microsecond=0) if v else v


class EventCreateIn(EventIn):
    title: str = Field(min_length=1, max_length=200)


class PerformerIn(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    role_en: str = Field(default="", max_length=120)
    role_fa: str = Field(default="", max_length=120)

    _n = field_validator("name")(_clean_name)


class PerformersIn(BaseModel):
    items: list[PerformerIn] = Field(max_length=MAX_PERFORMERS)


class PriceIn(BaseModel):
    label_en: str = Field(default="", max_length=120)
    label_fa: str = Field(default="", max_length=120)
    amount: Decimal = Field(ge=0, le=Decimal("9999999999.99"))
    currency_id: uuid.UUID
    note_en: str = Field(default="", max_length=300)
    note_fa: str = Field(default="", max_length=300)


class PricesIn(BaseModel):
    is_free: bool
    items: list[PriceIn] = Field(default_factory=list, max_length=MAX_PRICES)


class LinkIn(BaseModel):
    label_en: str = Field(default="", max_length=120)
    label_fa: str = Field(default="", max_length=120)
    url: str = Field(max_length=500)

    @field_validator("url")
    @classmethod
    def _u(cls, v: str) -> str:
        v = v.strip()
        if not TICKET_URL.match(v):
            raise ValueError("url")
        return v


class LinksIn(BaseModel):
    items: list[LinkIn] = Field(max_length=MAX_LINKS)


class EventMediaIn(BaseModel):
    cover_id: uuid.UUID | None = None
    gallery: list[uuid.UUID] = Field(default_factory=list, max_length=100)


class ScheduleIn(BaseModel):
    action: Literal["reschedule", "postpone", "cancel", "restore"]
    starts_local: datetime | None = None
    ends_local: datetime | None = None
    note_en: str = Field(default="", max_length=1000)
    note_fa: str = Field(default="", max_length=1000)

    _naive = field_validator("starts_local", "ends_local")(EventIn._naive.__func__)  # type: ignore[attr-defined]


class DuplicateIn(BaseModel):
    starts_local: datetime | None = None
    ends_local: datetime | None = None

    _naive = field_validator("starts_local", "ends_local")(EventIn._naive.__func__)  # type: ignore[attr-defined]


class RecurrenceIn(BaseModel):
    kind: Literal["weekly", "monthly", "dates"]
    weekdays: list[int] = Field(default_factory=list, max_length=7)
    interval: int = Field(default=1, ge=1, le=4)
    by: Literal["day", "weekday"] = "day"
    day: int = Field(default=1, ge=1, le=31)
    nth: int = Field(default=1, ge=-1, le=4)
    weekday: int = Field(default=0, ge=0, le=6)
    until: date | None = None
    count: int | None = Field(default=None, ge=2, le=366)
    dates: list[date] = Field(default_factory=list, max_length=366)

    @model_validator(mode="after")
    def _check(self):
        if self.kind == "weekly" and (not self.weekdays or any(not 0 <= w <= 6 for w in self.weekdays)):
            raise ValueError("weekdays")
        if self.kind == "monthly" and self.by == "weekday" and self.nth == 0:
            raise ValueError("nth")
        if self.kind == "dates" and not self.dates:
            raise ValueError("dates")
        if self.kind != "dates" and self.until is None and self.count is None:
            raise ValueError("until")
        return self


class TagsIn(BaseModel):
    ids: list[uuid.UUID] = Field(max_length=20)


class InviteIn(BaseModel):
    email: EmailStr


class TransferIn(BaseModel):
    email: EmailStr
    keep_as_manager: bool = True


class VerificationIn(BaseModel):
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=5)
    message: str = Field(default="", max_length=1000)
    phone: str = Field(default="", pattern=PHONE)


class CodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


# ---------- helpers ----------


def _audit(db, request: Request, p: Principal, action: str, target_type: str, target_id, **data) -> None:
    audit(db, action, actor_id=p.user.id, target_type=target_type, target_id=target_id, ip=client_ip(request), **data)


async def _city(db, city_id: uuid.UUID) -> City:
    c = (await db.execute(search.visible_cities().where(City.id == city_id))).scalar_one_or_none()
    if c is None:
        raise ApiError(422, "place_not_found", "Choose an enabled city.", field="city_id")
    return c


async def _image(db, media_id: uuid.UUID, p: Principal, *, attached: bool) -> Media:
    """An image the caller uploaded, or one already shown on this organizer or event (uploaded by another member)."""
    m = await db.get(Media, media_id)
    if m is None or not (m.owner_id == p.user.id or attached) or m.status in ("rejected", "suspended", "archived"):
        raise ApiError(422, "invalid_media", "Choose images you uploaded.", field="media")
    if m.kind != "image" or m.visibility != "public":
        raise ApiError(422, "invalid_media", "Choose public images.", field="media")
    return m


def _editable(status: str, role: str) -> None:
    if status == "suspended" and role != "admin":
        raise ApiError(409, "content_suspended", "A moderator hid this; contact us to change it.")


async def _organizer_detail(db, o: Organizer, role: str) -> dict:
    reasons = await mod.latest_reasons(db, "organizer", [str(o.id)])
    reason = reasons.get(str(o.id))
    counts = dict(
        (
            await db.execute(
                select(Event.status, func.count()).where(Event.organizer_id == o.id, Event.phase == "upcoming").group_by(Event.status)
            )
        ).all()
    )
    transfer = (
        await db.execute(select(OrganizerTransfer).where(OrganizerTransfer.organizer_id == o.id, OrganizerTransfer.status == "open"))
    ).scalar_one_or_none()
    to_user = await db.get(User, transfer.to_user_id) if transfer else None
    return await organizer_out(db, o, public_only=False) | {
        "role": role,
        "status_reason": reason[0] if reason and o.status in mod.NEEDS_REASON else None,
        "status_note": reason[1] if reason and o.status in mod.NEEDS_REASON else "",
        "needs_approval": await mod.needs_approval(db, mod.MODERATABLE["organizer"]),
        "event_counts": counts,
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


async def _event_detail(db, e: Event, o: Organizer, role: str) -> dict:
    reasons = await mod.latest_reasons(db, "event", [str(e.id)])
    reason = reasons.get(str(e.id))
    series = []
    if e.series_id:
        series = [
            event_summary(x)
            for x in (await db.execute(select(Event).where(Event.series_id == e.series_id).order_by(Event.starts_at))).scalars()
            if x.status != "archived"
        ]
    return await event_out(db, e, public_only=False) | {
        "role": role,
        "organizer_status": o.status,
        "status_reason": reason[0] if reason and e.status in mod.NEEDS_REASON else None,
        "status_note": reason[1] if reason and e.status in mod.NEEDS_REASON else "",
        "needs_approval": await mod.needs_approval(db, mod.MODERATABLE["event"]),
        "public": await ev.event_public(db, e, o),
        "series": series,
        "missing": await _missing(db, e),
        "default_duration_hours": int(await get_setting(db, "events.default_duration_hours")),
    }


# ---------- organizers: list, create, profile ----------


@router.get("/organizers")
async def my_organizers(db: Db, p: Principal = require()):
    from app.routers.events import organizer_card

    rows = (
        await db.execute(
            select(Organizer, OrganizerMember.role)
            .join(OrganizerMember, OrganizerMember.organizer_id == Organizer.id)
            .where(OrganizerMember.user_id == p.user.id)
            .order_by(Organizer.created_at.desc())
        )
    ).all()
    items = []
    for o, role in rows:
        drafts = await db.scalar(select(func.count(Event.id)).where(Event.organizer_id == o.id, Event.status.in_(("draft", "rejected"))))
        items.append(await organizer_card(db, o, public_only=False) | {"role": role, "drafts": drafts or 0})
    return {"items": items, "can_create": p.can("organizer.create")}


async def _link_business(db, o: Organizer, business_id: uuid.UUID | None, p: Principal, role: str) -> None:
    if business_id is None:
        o.business_id = None
        return
    b = await db.get(Business, business_id)
    if b is None or (role != "admin" and await directory.member_role(db, b.id, p.user.id) is None):
        raise ApiError(422, "invalid_business", "Choose a business you manage.", field="business_id")
    o.business_id = b.id


async def _apply_organizer(db, o: Organizer, body: OrganizerIn, p: Principal, role: str) -> dict:
    data = body.model_dump(exclude_unset=True)
    changes = {}
    if "business_id" in data:
        before = o.business_id
        await _link_business(db, o, data.pop("business_id"), p, role)
        if before != o.business_id:
            changes["business_id"] = str(o.business_id) if o.business_id else None
    for k, v in data.items():
        if v is None:
            if k == "name":
                raise ApiError(422, "invalid_input", "Required.", field=k)
            continue
        if isinstance(v, str) and k not in ("description_en", "description_fa"):
            v = v.strip()
        if getattr(o, k) != v:
            setattr(o, k, v)
            changes[k] = v if k not in ("description_en", "description_fa") else "…"
    if "name" in changes or "name_alt" in changes:
        o.norm_name = ev.normalized(o.name, o.name_alt)
    return changes


@router.get("/organizers/similar")
async def similar_organizers(db: Db, p: Principal = require("organizer.create"), name: Annotated[str, Query(max_length=150)] = ""):
    """Before creating an organizer: published ones with a very similar name (to join their team instead)."""
    norm = ev.normalized(name, "")
    if not norm:
        return {"items": []}
    sim = func.similarity(Organizer.norm_name, norm)
    rows = (await db.execute(select(Organizer).where(Organizer.status == "published", sim >= 0.45).order_by(sim.desc()).limit(5))).scalars()
    return {"items": [{"id": o.id, "slug": o.slug, "name": o.name, "name_alt": o.name_alt} for o in rows]}


@router.post("/organizers", status_code=201)
async def create_organizer(body: OrganizerCreateIn, request: Request, db: Db, p: Principal = require("organizer.create")):
    await trust.limit(db, f"organizer:{p.user.id}", get_settings().rl_organizer, user=p.user, ip=client_ip(request))
    o = Organizer(
        id=uuid.uuid4(),
        name="",
        created_by=p.user.id,
        slug=await ev.new_slug(db, Organizer, body.name, body.name_alt or "", fallback="organizer"),
        status="draft",
    )
    await _apply_organizer(db, o, body, p, ev.OWNER)
    db.add(o)
    await db.flush()
    await ev.set_owner(db, o, p.user.id, added_by=p.user.id)
    db.add(
        ModerationEvent(
            target_type="organizer", target_id=str(o.id), from_status="draft", to_status="draft", actor_id=p.user.id, note="created"
        )
    )
    _audit(db, request, p, "organizer.created", "organizer", o.id, name=o.name)
    await db.commit()
    return await _organizer_detail(db, o, ev.OWNER)


@router.get("/organizers/{organizer_id}")
async def get_organizer(organizer_id: uuid.UUID, db: Db, p: Principal = require()):
    o, role = await ev.managed_organizer(db, organizer_id, p)
    return await _organizer_detail(db, o, role)


@router.patch("/organizers/{organizer_id}")
async def update_organizer(organizer_id: uuid.UUID, body: OrganizerIn, request: Request, db: Db, p: Principal = require()):
    o, role = await ev.managed_organizer(db, organizer_id, p)
    _editable(o.status, role)
    changes = await _apply_organizer(db, o, body, p, role)
    if changes:
        o.updated_at = utcnow()
        _audit(db, request, p, "organizer.updated", "organizer", o.id, changes=changes)
        await ev.reindex_organizer(db, o.id)
    await db.commit()
    return await _organizer_detail(db, o, role)


@router.put("/organizers/{organizer_id}/media")
async def organizer_media(organizer_id: uuid.UUID, body: OrganizerMediaIn, request: Request, db: Db, p: Principal = require()):
    o, role = await ev.managed_organizer(db, organizer_id, p)
    _editable(o.status, role)
    for mid in (body.logo_id, body.cover_id):
        if mid:
            await _image(db, mid, p, attached=mid in (o.logo_id, o.cover_id))
    o.logo_id, o.cover_id = body.logo_id, body.cover_id
    _audit(db, request, p, "organizer.media_updated", "organizer", o.id, logo=body.logo_id, cover=body.cover_id)
    await ev.reindex_organizer(db, o.id)
    await db.commit()
    return await _organizer_detail(db, o, role)


@router.post("/organizers/{organizer_id}/submit")
async def submit_organizer(organizer_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    o, role = await ev.managed_organizer(db, organizer_id, p)
    missing = [
        k
        for k, ok in (("name", bool(o.name.strip())), ("description", bool(o.description_en.strip() or o.description_fa.strip())))
        if not ok
    ]
    if missing:
        raise ApiError(422, "organizer_incomplete", "Add the missing details first.", missing=missing)
    pre = await mod.must_review(db, "organizer", p.user)
    pre = await trust.check_text(db, p.user, "organizer", o.id, o.description_en, o.description_fa) or pre
    to = "pending" if pre or o.status == "rejected" else "published"
    out = await mod.transition(db, "organizer", o, to, actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    if to == "pending" and role == "admin" and p.can("moderation.review"):
        out += await mod.transition(db, "organizer", o, "published", actor_id=p.user.id, role=mod.REVIEWER, ip=client_ip(request))
    await db.commit()
    await send_outgoing(out)
    return await _organizer_detail(db, o, role)


@router.post("/organizers/{organizer_id}/archive")
async def archive_organizer(organizer_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    o, role = await ev.managed_organizer(db, organizer_id, p, owner_only=True)
    out = await mod.transition(db, "organizer", o, "archived", actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    await db.commit()
    await send_outgoing(out)
    return await _organizer_detail(db, o, role)


@router.post("/organizers/{organizer_id}/restore")
async def restore_organizer(organizer_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    o, role = await ev.managed_organizer(db, organizer_id, p, owner_only=True)
    out = await mod.transition(db, "organizer", o, "draft", actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    await db.commit()
    await send_outgoing(out)
    return await _organizer_detail(db, o, role)


@router.get("/organizers/{organizer_id}/stats")
async def organizer_stats(organizer_id: uuid.UUID, db: Db, p: Principal = require(), days: Annotated[int, Query(ge=7, le=365)] = 30):
    o, _ = await ev.managed_organizer(db, organizer_id, p)
    since = date.today() - timedelta(days=days - 1)
    org_rows = {
        r.day: r
        for r in (
            await db.execute(select(OrganizerStatDay).where(OrganizerStatDay.organizer_id == o.id, OrganizerStatDay.day >= since))
        ).scalars()
    }
    agg = (
        select(
            EventStatDay.day,
            func.sum(EventStatDay.views),
            func.sum(EventStatDay.saves),
            func.sum(EventStatDay.shares),
            func.sum(EventStatDay.ticket_clicks),
        )
        .join(Event, Event.id == EventStatDay.event_id)
        .where(Event.organizer_id == o.id, EventStatDay.day >= since)
        .group_by(EventStatDay.day)
    )
    ev_rows = {r[0]: r[1:] for r in (await db.execute(agg)).all()}
    series = []
    for i in range(days):
        day = since + timedelta(days=i)
        orow = org_rows.get(day)
        erow = ev_rows.get(day, (0, 0, 0, 0))
        series.append(
            {
                "day": day,
                "profile_views": orow.views if orow else 0,
                "follows": orow.follows if orow else 0,
                "event_views": int(erow[0] or 0),
                "saves": int(erow[1] or 0),
                "shares": int(erow[2] or 0),
                "ticket_clicks": int(erow[3] or 0),
            }
        )
    totals = {k: sum(x[k] for x in series) for k in ("profile_views", "follows", "event_views", "saves", "shares", "ticket_clicks")}
    followers = await db.scalar(select(func.count()).select_from(OrganizerFollow).where(OrganizerFollow.organizer_id == o.id))
    upcoming = await db.scalar(
        select(func.count(Event.id)).where(Event.organizer_id == o.id, Event.status == "published", Event.phase == "upcoming")
    )
    return {"days": days, "totals": totals | {"followers": followers or 0, "upcoming": upcoming or 0}, "series": series}


# ---------- organizers: team ----------


@router.get("/organizers/{organizer_id}/team")
async def team(organizer_id: uuid.UUID, db: Db, p: Principal = require()):
    o, role = await ev.managed_organizer(db, organizer_id, p)
    rows = (
        await db.execute(
            select(OrganizerMember, User)
            .join(User, User.id == OrganizerMember.user_id)
            .where(OrganizerMember.organizer_id == o.id)
            .order_by(OrganizerMember.created_at)
        )
    ).all()
    invites = (
        await db.execute(
            select(OrganizerInvite).where(
                OrganizerInvite.organizer_id == o.id, OrganizerInvite.status == "open", OrganizerInvite.expires_at > utcnow()
            )
        )
    ).scalars()
    return {
        "role": role,
        "members": [{"user_id": u.id, "name": u.display_name, "email": u.email, "role": m.role, "since": m.created_at} for m, u in rows],
        "invites": [{"id": i.id, "email": i.email, "expires_at": i.expires_at, "created_at": i.created_at} for i in invites]
        if role != ev.MANAGER
        else [],
    }


@router.post("/organizers/{organizer_id}/team/invites", status_code=201)
async def invite(organizer_id: uuid.UUID, body: InviteIn, request: Request, db: Db, p: Principal = require()):
    o, _ = await ev.managed_organizer(db, organizer_id, p, owner_only=True)
    await ratelimit.hit(f"invite:{p.user.id}", get_settings().rl_email)
    email = str(body.email).lower()
    u = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if u is not None and await ev.member_role(db, o.id, u.id):
        raise ApiError(409, "already_member", "This person is already in the team.", field="email")
    token = new_token()
    inv = OrganizerInvite(
        organizer_id=o.id, email=email, token_hash=hash_token(token), invited_by=p.user.id, expires_at=utcnow() + INVITE_TTL
    )
    db.add(inv)
    await db.flush()
    link = f"/account/organizer-invites/{token}"
    params = {"organizer": o.name, "inviter": p.user.display_name, "days": INVITE_TTL.days}
    if u is not None:
        out: list[Outgoing] = await notify(
            db, u, "organizer.invited", link=link, organizer=o.name, inviter=p.user.display_name, email_params=params
        )
    else:
        from app.services import email as mail

        out = [Outgoing(email, "organizer_invite", p.user.locale, {"name": email, **params, "link": mail.link(link, p.user.locale)})]
    _audit(db, request, p, "organizer.manager_invited", "organizer", o.id, email=email)
    await db.commit()
    await send_outgoing(out)
    return {"id": inv.id, "email": inv.email, "expires_at": inv.expires_at}


@router.delete("/organizers/{organizer_id}/team/invites/{invite_id}", status_code=204)
async def cancel_invite(organizer_id: uuid.UUID, invite_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    o, _ = await ev.managed_organizer(db, organizer_id, p, owner_only=True)
    inv = await db.get(OrganizerInvite, invite_id)
    if inv is None or inv.organizer_id != o.id or inv.status != "open":
        raise not_found("Invitation")
    inv.status = "cancelled"
    _audit(db, request, p, "organizer.invite_cancelled", "organizer", o.id, email=inv.email)
    await db.commit()
    return None


@router.delete("/organizers/{organizer_id}/team/{user_id}", status_code=204)
async def remove_member(organizer_id: uuid.UUID, user_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    o, role = await ev.managed_organizer(db, organizer_id, p)
    if user_id != p.user.id and role not in (ev.OWNER, "admin"):
        raise not_found("Member")
    m = (
        await db.execute(select(OrganizerMember).where(OrganizerMember.organizer_id == o.id, OrganizerMember.user_id == user_id))
    ).scalar_one_or_none()
    if m is None:
        raise not_found("Member")
    if m.role == ev.OWNER:
        raise ApiError(409, "owner_cannot_leave", "Transfer the organizer to someone else first.")
    await db.delete(m)
    _audit(db, request, p, "organizer.manager_removed", "organizer", o.id, user=user_id, left=user_id == p.user.id)
    await db.commit()
    return None


async def _invite(db, token: str) -> tuple[OrganizerInvite, Organizer]:
    inv = (await db.execute(select(OrganizerInvite).where(OrganizerInvite.token_hash == hash_token(token)))).scalar_one_or_none()
    if inv is None or inv.status != "open" or inv.expires_at <= utcnow():
        raise ApiError(410, "invite_invalid", "This invitation has expired or was already used.")
    return inv, await db.get(Organizer, inv.organizer_id)


@router.get("/organizer-invites/{token}")
async def show_invite(token: str, db: Db, p: Principal = require()):
    inv, o = await _invite(db, token)
    return {
        "organizer": {"id": o.id, "name": o.name, "slug": o.slug},
        "email": inv.email,
        "matches": inv.email == p.user.email,
        "expires_at": inv.expires_at,
    }


@router.post("/organizer-invites/{token}/accept")
async def accept_invite(token: str, request: Request, db: Db, p: Principal = require()):
    inv, o = await _invite(db, token)
    if inv.email != p.user.email:
        raise ApiError(403, "invite_wrong_account", "This invitation is for another email address.")
    if await ev.member_role(db, o.id, p.user.id) is None:
        db.add(OrganizerMember(organizer_id=o.id, user_id=p.user.id, role=ev.MANAGER, added_by=inv.invited_by))
        await ev.sync_role(db, p.user.id)
    inv.status = "accepted"
    _audit(db, request, p, "organizer.manager_joined", "organizer", o.id)
    await db.commit()
    return {"organizer_id": o.id}


@router.post("/organizers/{organizer_id}/transfer", status_code=201)
async def start_transfer(organizer_id: uuid.UUID, body: TransferIn, request: Request, db: Db, p: Principal = require()):
    o, role = await ev.managed_organizer(db, organizer_id, p, owner_only=True)
    if role == "admin":
        raise not_found("Organizer")  # administrators assign owners instead
    to = (await db.execute(select(User).where(User.email == str(body.email).lower()))).scalar_one_or_none()
    if to is None or to.status != "active" or not to.is_verified:
        raise ApiError(422, "user_not_found", "No active, confirmed account has this email.", field="email")
    if to.id == p.user.id:
        raise ApiError(422, "invalid_input", "That's you.", field="email")
    for t in (
        await db.execute(select(OrganizerTransfer).where(OrganizerTransfer.organizer_id == o.id, OrganizerTransfer.status == "open"))
    ).scalars():
        t.status, t.decided_at = "cancelled", utcnow()
    token = new_token()
    t = OrganizerTransfer(
        organizer_id=o.id,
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
        "organizer.transfer_offered",
        link=f"/account/organizer-transfers/{token}",
        organizer=o.name,
        email_params={"organizer": o.name, "days": TRANSFER_TTL.days},
    )
    _audit(db, request, p, "organizer.transfer_started", "organizer", o.id, to=to.id)
    await db.commit()
    await send_outgoing(out)
    return {"id": t.id, "to_email": to.email, "expires_at": t.expires_at}


@router.delete("/organizers/{organizer_id}/transfer", status_code=204)
async def cancel_transfer(organizer_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    o, _ = await ev.managed_organizer(db, organizer_id, p, owner_only=True)
    n = 0
    for t in (
        await db.execute(select(OrganizerTransfer).where(OrganizerTransfer.organizer_id == o.id, OrganizerTransfer.status == "open"))
    ).scalars():
        t.status, t.decided_at = "cancelled", utcnow()
        n += 1
    if n:
        _audit(db, request, p, "organizer.transfer_cancelled", "organizer", o.id)
    await db.commit()
    return None


async def _transfer(db, token: str, p: Principal) -> tuple[OrganizerTransfer, Organizer]:
    t = (await db.execute(select(OrganizerTransfer).where(OrganizerTransfer.token_hash == hash_token(token)))).scalar_one_or_none()
    if t is None or t.to_user_id != p.user.id or t.status != "open" or t.expires_at <= utcnow():
        raise ApiError(410, "transfer_invalid", "This transfer has expired or isn't for you.")
    o = await db.get(Organizer, t.organizer_id)
    if o.owner_id != t.from_user_id:
        raise ApiError(410, "transfer_invalid", "This transfer has expired or isn't for you.")
    return t, o


@router.get("/organizer-transfers/{token}")
async def show_transfer(token: str, db: Db, p: Principal = require()):
    t, o = await _transfer(db, token, p)
    frm = await db.get(User, t.from_user_id) if t.from_user_id else None
    return {
        "organizer": {"id": o.id, "name": o.name, "slug": o.slug},
        "from_name": frm.display_name if frm else "",
        "expires_at": t.expires_at,
    }


@router.post("/organizer-transfers/{token}/{decision}")
async def decide_transfer(token: str, decision: Literal["accept", "decline"], request: Request, db: Db, p: Principal = require()):
    t, o = await _transfer(db, token, p)
    t.decided_at = utcnow()
    out: list[Outgoing] = []
    if decision == "accept":
        t.status = "accepted"
        await ev.set_owner(db, o, p.user.id, added_by=t.from_user_id, keep_previous=t.keep_as_manager)
        frm = await db.get(User, t.from_user_id) if t.from_user_id else None
        if frm is not None:
            out = await notify(db, frm, "organizer.transfer_accepted", link="/account/organizers", organizer=o.name, to=p.user.display_name)
        _audit(db, request, p, "organizer.transferred", "organizer", o.id, from_user=t.from_user_id, to_user=p.user.id)
    else:
        t.status = "declined"
        _audit(db, request, p, "organizer.transfer_declined", "organizer", o.id)
    await db.commit()
    await send_outgoing(out)
    return {"organizer_id": o.id, "status": t.status}


# ---------- organizers: verification ----------


async def _open_verification(db, o: Organizer) -> OrganizerVerification | None:
    return (
        await db.execute(
            select(OrganizerVerification)
            .where(OrganizerVerification.organizer_id == o.id)
            .order_by(OrganizerVerification.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


@router.get("/organizers/{organizer_id}/verification")
async def get_verification(organizer_id: uuid.UUID, db: Db, p: Principal = require()):
    o, _ = await ev.managed_organizer(db, organizer_id, p, owner_only=True)
    v = await _open_verification(db, o)
    return {"verification": o.verification, "request": verification_out(v) if v else None, "sms_available": sms.available()}


async def _draft(db, o: Organizer, p: Principal) -> OrganizerVerification:
    v = await _open_verification(db, o)
    if v is not None and v.status == "draft":
        return v
    if v is not None and v.status == "pending":
        raise ApiError(409, "verification_pending", "Your request is with a reviewer.")
    v = OrganizerVerification(id=uuid.uuid4(), organizer_id=o.id, user_id=p.user.id, phone=o.phone)
    db.add(v)
    await db.flush()
    return v


@router.put("/organizers/{organizer_id}/verification")
async def save_verification(organizer_id: uuid.UUID, body: VerificationIn, request: Request, db: Db, p: Principal = require()):
    """The owner prepares a request: documents (private files), a message, and the phone that gets the code."""
    o, role = await ev.managed_organizer(db, organizer_id, p, owner_only=True)
    if role == "admin":
        raise not_found("Organizer")
    if o.verification == "verified":
        raise ApiError(409, "already_verified", "This organizer is already verified.")
    v = await _draft(db, o, p)
    if body.document_ids:
        from app.routers.directory import check_documents

        v.document_ids = await check_documents(db, body.document_ids, p)
    else:
        v.document_ids = []
    v.message = body.message.strip()
    phone = body.phone.strip()
    if phone != v.phone:
        v.phone, v.phone_checked_at, v.code_hash, v.code_expires_at, v.attempts = phone, None, None, None, 0
    await db.commit()
    return verification_out(v)


@router.post("/organizers/{organizer_id}/verification/code")
async def send_code(organizer_id: uuid.UUID, db: Db, p: Principal = require()):
    o, role = await ev.managed_organizer(db, organizer_id, p, owner_only=True)
    if role == "admin":
        raise not_found("Organizer")
    if not sms.available():
        raise ApiError(409, "sms_unavailable", "Text messages aren't available yet.")
    v = await _draft(db, o, p)
    if sms.e164(v.phone) is None:
        raise ApiError(422, "invalid_phone", "Enter the phone number with its country code (+1 …).", field="phone")
    await ratelimit.hit(f"sms:{p.user.id}", get_settings().rl_sms)
    await ratelimit.hit(f"sms:organizer:{o.id}", get_settings().rl_sms)
    code = f"{secrets.randbelow(1_000_000):06d}"
    v.code_hash, v.code_expires_at, v.attempts = hash_token(f"{v.id}:{code}"), utcnow() + CODE_TTL, 0
    try:
        await sms.send(v.phone, sms.code_text(code, p.user.locale))
    except sms.SmsError:
        raise ApiError(503, "sms_failed", "We couldn't send the text message. Try again later.") from None
    await db.commit()
    return verification_out(v)


@router.post("/organizers/{organizer_id}/verification/check")
async def check_code(organizer_id: uuid.UUID, body: CodeIn, request: Request, db: Db, p: Principal = require()):
    o, role = await ev.managed_organizer(db, organizer_id, p, owner_only=True)
    if role == "admin":
        raise not_found("Organizer")
    v = await _open_verification(db, o)
    if v is None or v.status != "draft" or v.code_hash is None:
        raise ApiError(409, "claim_closed", "Ask for a code first.")
    if v.attempts >= CODE_ATTEMPTS or not v.code_expires_at or v.code_expires_at <= utcnow():
        raise ApiError(410, "code_expired", "The code has expired. Ask for a new one.")
    v.attempts += 1
    if hash_token(f"{v.id}:{body.code}") != v.code_hash:
        await trust.record_failure(db, p.user, "code_failed")
        await db.commit()
        raise ApiError(422, "wrong_code", "That code isn't right.", field="code", attempts_left=max(CODE_ATTEMPTS - v.attempts, 0))
    v.code_hash, v.phone_checked_at = None, utcnow()
    _audit(db, request, p, "organizer.phone_checked", "organizer", o.id)
    await db.commit()
    return verification_out(v)


@router.post("/organizers/{organizer_id}/verification/submit")
async def submit_verification(organizer_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    """Sends the request to a reviewer: documents are required, and the phone code too while text messages work."""
    o, role = await ev.managed_organizer(db, organizer_id, p, owner_only=True)
    if role == "admin":
        raise not_found("Organizer")
    await ratelimit.hit(f"claim:{p.user.id}", get_settings().rl_claim)
    v = await _open_verification(db, o)
    if v is None or v.status != "draft":
        raise ApiError(409, "claim_closed", "Prepare a request first.")
    if not v.document_ids:
        raise ApiError(422, "documents_required", "Add at least one document.", field="document_ids")
    if sms.available() and v.phone_checked_at is None:
        raise ApiError(422, "phone_unchecked", "Confirm the phone number with the code first.", field="phone")
    v.status, v.submitted_at = "pending", utcnow()
    _audit(db, request, p, "organizer.verification_requested", "organizer", o.id, phone_checked=v.phone_checked_at is not None)
    await db.commit()
    return verification_out(v)


# ---------- events: list and create ----------


@router.get("/organizers/{organizer_id}/events")
async def organizer_events(
    organizer_id: uuid.UUID,
    db: Db,
    p: Principal = require(),
    when: Literal["upcoming", "past", "all"] = "upcoming",
    status: Annotated[str | None, Query(pattern="^(draft|pending|published|rejected|suspended|archived)$")] = None,
    q: Annotated[str, Query(max_length=120)] = "",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    o, _ = await ev.managed_organizer(db, organizer_id, p)
    stmt = select(Event, City).outerjoin(City, City.id == Event.city_id).where(Event.organizer_id == o.id)
    if when != "all":
        stmt = stmt.where(Event.phase == when)
    if status:
        stmt = stmt.where(Event.status == status)
    elif when != "all":
        stmt = stmt.where(Event.status != "archived")
    if q.strip():
        stmt = stmt.where(or_(Event.title.ilike(like(q.strip())), Event.title_alt.ilike(like(q.strip()))))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    order = Event.starts_at.desc().nulls_first() if when == "past" else Event.starts_at.asc().nulls_first()
    rows = (await db.execute(stmt.order_by(order, Event.id).offset(off).limit(lim))).all()
    ids = [e.id for e, _ in rows]
    saves = dict(
        (
            await db.execute(
                select(EventSave.event_id, func.count()).where(EventSave.event_id.in_(ids or [uuid.uuid4()])).group_by(EventSave.event_id)
            )
        ).all()
    )
    views = dict(
        (
            await db.execute(
                select(EventStatDay.event_id, func.sum(EventStatDay.views))
                .where(EventStatDay.event_id.in_(ids or [uuid.uuid4()]))
                .group_by(EventStatDay.event_id)
            )
        ).all()
    )
    items = [event_summary(e, city=c) | {"saves": saves.get(e.id, 0), "views": int(views.get(e.id) or 0)} for e, c in rows]
    return paged(items, total, page, size)


async def _check_category(db, category_id: uuid.UUID | None) -> None:
    if category_id is not None and not await db.scalar(
        select(EventCategory.id).where(EventCategory.id == category_id, EventCategory.enabled)
    ):
        raise ApiError(422, "invalid_category", "Choose a category from the list.", field="category_id")


async def _check_venue(db, location_id: uuid.UUID, city_id: uuid.UUID | None) -> None:
    row = (
        await db.execute(
            select(BusinessLocation, Business)
            .join(Business, Business.id == BusinessLocation.business_id)
            .where(BusinessLocation.id == location_id)
        )
    ).first()
    if row is None or row[1].status != "published" or (city_id is not None and row[0].city_id != city_id):
        raise ApiError(422, "invalid_venue", "Choose a published business in the event's city.", field="venue_location_id")


def _check_times(starts: datetime | None, ends: datetime | None) -> None:
    if starts is None:
        if ends is not None:
            raise ApiError(422, "invalid_input", "Set the start first.", field="starts_local")
        return
    if starts > utcnow() + ev.MAX_HORIZON:
        raise ApiError(422, "too_far", "Events can be scheduled up to three years ahead.", field="starts_local")
    if ends is not None:
        if ends <= starts:
            raise ApiError(422, "invalid_dates", "The end is before the start.", field="ends_local")
        if ends - starts > MAX_DURATION:
            raise ApiError(422, "too_long", "An event can last up to 31 days.", field="ends_local")


async def _apply_event(db, e: Event, data: dict, *, times: bool = True) -> dict:
    """Applies validated fields to an event; returns what changed. Times are local to the city; changing the city
    keeps the wall-clock time."""
    changes: dict = {}
    if "category_id" in data:
        await _check_category(db, data["category_id"])
    if "city_id" in data and data["city_id"] != e.city_id:
        if data["city_id"] is None:
            raise ApiError(422, "invalid_input", "Required.", field="city_id")
        city = await _city(db, data["city_id"])
        tz = await ev.city_zone(db, city)
        if tz != e.timezone:
            local_start, local_end, local_prev = (
                ev.to_local(e.starts_at, e.timezone),
                ev.to_local(e.ends_at, e.timezone),
                ev.to_local(e.previous_starts_at, e.timezone),
            )
            e.timezone = tz
            e.starts_at = ev.to_utc(local_start, tz) if local_start else None
            e.ends_at = ev.to_utc(local_end, tz, field="ends_local") if local_end else None
            e.previous_starts_at = ev.to_utc(local_prev, tz) if local_prev else None
        e.city_id = city.id
        changes["city_id"] = str(city.id)
        if e.venue_location_id and "venue_location_id" not in data:
            await _check_venue(db, e.venue_location_id, city.id)
    if times and ("starts_local" in data or "ends_local" in data):
        if e.first_published_at is not None:
            raise ApiError(409, "use_reschedule", "This event has been public: change its date with Reschedule.", field="starts_local")
        if e.city_id is None and data.get("starts_local") is not None:
            raise ApiError(422, "invalid_input", "Choose the city first.", field="city_id")
        if "starts_local" in data:
            e.starts_at = ev.to_utc(data["starts_local"], e.timezone) if data["starts_local"] else None
        if "ends_local" in data:
            e.ends_at = ev.to_utc(data["ends_local"], e.timezone, field="ends_local") if data["ends_local"] else None
        _check_times(e.starts_at, e.ends_at)
        changes["starts_local"] = ev.local_iso(e.starts_at, e.timezone)
        changes["ends_local"] = ev.local_iso(e.ends_at, e.timezone)
    if data.get("venue_location_id"):
        await _check_venue(db, data["venue_location_id"], e.city_id)
    if ("latitude" in data) != ("longitude" in data) or (data.get("latitude") is None) != (data.get("longitude") is None):
        raise ApiError(422, "invalid_input", "Give both coordinates.", field="latitude")
    for k, v in data.items():
        if k in ("city_id", "starts_local", "ends_local"):
            continue
        if k == "title" and v is None:
            raise ApiError(422, "invalid_input", "Required.", field=k)
        if k == "is_free" and v is None:
            continue
        if isinstance(v, str) and not k.startswith("description"):
            v = v.strip()
        if getattr(e, k) != v:
            setattr(e, k, v)
            changes[k] = "…" if k.startswith("description") or isinstance(v, float) else (str(v) if isinstance(v, uuid.UUID) else v)
    if "title" in changes or "title_alt" in changes:
        e.norm_title = ev.normalized(e.title, e.title_alt)[:400]
    if changes:
        e.updated_at = utcnow()
    return changes


async def _siblings(db, e: Event) -> list[Event]:
    """The other upcoming events of the same series (for edits applied to the whole series)."""
    if e.series_id is None:
        return []
    return list(
        (
            await db.execute(
                select(Event).where(
                    Event.series_id == e.series_id,
                    Event.id != e.id,
                    Event.phase == "upcoming",
                    Event.status.not_in(("archived", "suspended")),
                )
            )
        ).scalars()
    )


@router.post("/organizers/{organizer_id}/events", status_code=201)
async def create_event(organizer_id: uuid.UUID, body: EventCreateIn, request: Request, db: Db, p: Principal = require()):
    o, role = await ev.managed_organizer(db, organizer_id, p)
    if o.status in ("archived", "suspended"):
        raise ApiError(409, "organizer_unavailable", "Restore the organizer first.")
    await trust.limit(db, f"event:{p.user.id}", get_settings().rl_event, user=p.user, ip=client_ip(request))
    e = Event(
        id=uuid.uuid4(),
        title="",
        organizer_id=o.id,
        owner_id=o.owner_id,
        created_by=p.user.id,
        slug=await ev.new_slug(db, Event, body.title, body.title_alt or "", fallback="event"),
        status="draft",
    )
    data = body.model_dump(exclude_unset=True)
    city_id = data.pop("city_id", None)
    db.add(e)
    if city_id:
        await _apply_event(db, e, {"city_id": city_id}, times=False)
    await _apply_event(db, e, data)
    await db.flush()
    db.add(
        ModerationEvent(
            target_type="event", target_id=str(e.id), from_status="draft", to_status="draft", actor_id=p.user.id, note="created"
        )
    )
    _audit(db, request, p, "event.created", "event", e.id, title=e.title, organizer=o.id)
    await db.commit()
    return await _event_detail(db, e, o, role)


@router.get("/events/{event_id}")
async def get_event(event_id: uuid.UUID, db: Db, p: Principal = require()):
    e, o, role = await ev.managed_event(db, event_id, p)
    return await _event_detail(db, e, o, role)


@router.patch("/events/{event_id}")
async def update_event(
    event_id: uuid.UUID, body: EventIn, request: Request, db: Db, p: Principal = require(), scope: Literal["one", "series"] = "one"
):
    e, o, role = await ev.managed_event(db, event_id, p)
    _editable(e.status, role)
    data = body.model_dump(exclude_unset=True)
    changes = await _apply_event(db, e, dict(data))
    if changes:
        _audit(db, request, p, "event.updated", "event", e.id, changes=changes)
        await ev.reindex_event(db, e.id)
    if scope == "series":
        rest = {k: v for k, v in data.items() if k not in ("starts_local", "ends_local")}
        for x in await _siblings(db, e):
            if await _apply_event(db, x, dict(rest), times=False):
                await ev.reindex_event(db, x.id)
    await db.commit()
    return await _event_detail(db, e, o, role)


async def _replace_children(db, events: list[Event], model, rows: list[dict]) -> None:
    for x in events:
        await db.execute(delete(model).where(model.event_id == x.id))
        for i, r in enumerate(rows):
            db.add(model(event_id=x.id, sort_order=i, **r))
        x.updated_at = utcnow()


async def _targets(db, e: Event, scope: str) -> list[Event]:
    return [e] + (await _siblings(db, e) if scope == "series" else [])


@router.put("/events/{event_id}/performers")
async def put_performers(
    event_id: uuid.UUID, body: PerformersIn, request: Request, db: Db, p: Principal = require(), scope: Literal["one", "series"] = "one"
):
    e, o, role = await ev.managed_event(db, event_id, p)
    _editable(e.status, role)
    targets = await _targets(db, e, scope)
    await _replace_children(db, targets, EventPerformer, [{k: v.strip() for k, v in x.model_dump().items()} for x in body.items])
    _audit(db, request, p, "event.updated", "event", e.id, changes={"performers": len(body.items)}, scope=scope)
    for x in targets:
        await ev.reindex_event(db, x.id)
    await db.commit()
    return await _event_detail(db, e, o, role)


@router.put("/events/{event_id}/prices")
async def put_prices(
    event_id: uuid.UUID, body: PricesIn, request: Request, db: Db, p: Principal = require(), scope: Literal["one", "series"] = "one"
):
    """Free, or the organizer's own ticket prices in the currencies they choose. Shown as entered; nothing is sold."""
    e, o, role = await ev.managed_event(db, event_id, p)
    _editable(e.status, role)
    items = [] if body.is_free else body.items
    for x in items:
        cur = await db.get(Currency, x.currency_id)
        if cur is None or not cur.enabled:
            raise ApiError(422, "invalid_currency", "Choose a currency from the list.", field="currency_id")
        if x.amount != round(x.amount, cur.minor_units):
            raise ApiError(422, "invalid_amount", "Too many decimal places for this currency.", field="amount")
    targets = await _targets(db, e, scope)
    for x in targets:
        x.is_free = body.is_free
    await _replace_children(
        db, targets, EventPrice, [{**x.model_dump(), "label_en": x.label_en.strip(), "label_fa": x.label_fa.strip()} for x in items]
    )
    _audit(db, request, p, "event.prices_updated", "event", e.id, free=body.is_free, prices=len(items), scope=scope)
    for x in targets:
        await ev.reindex_event(db, x.id)
    await db.commit()
    return await _event_detail(db, e, o, role)


@router.put("/events/{event_id}/links")
async def put_links(
    event_id: uuid.UUID, body: LinksIn, request: Request, db: Db, p: Principal = require(), scope: Literal["one", "series"] = "one"
):
    e, o, role = await ev.managed_event(db, event_id, p)
    _editable(e.status, role)
    targets = await _targets(db, e, scope)
    await _replace_children(
        db,
        targets,
        EventTicketLink,
        [{**x.model_dump(), "label_en": x.label_en.strip(), "label_fa": x.label_fa.strip()} for x in body.items],
    )
    _audit(db, request, p, "event.links_updated", "event", e.id, links=len(body.items), scope=scope)
    await db.commit()
    return await _event_detail(db, e, o, role)


@router.put("/events/{event_id}/media")
async def put_media(event_id: uuid.UUID, body: EventMediaIn, request: Request, db: Db, p: Principal = require()):
    e, o, role = await ev.managed_event(db, event_id, p)
    _editable(e.status, role)
    limit = int(await get_setting(db, "events.gallery_max"))
    gallery = list(dict.fromkeys(body.gallery))
    if len(gallery) > limit:
        raise ApiError(422, "too_many", "The gallery is full.", field="gallery", max=limit)
    current = set((await db.execute(select(EventMedia.media_id).where(EventMedia.event_id == e.id))).scalars()) | {e.cover_id}
    for mid in [x for x in (body.cover_id,) if x] + gallery:
        await _image(db, mid, p, attached=mid in current)
    e.cover_id = body.cover_id
    await db.execute(delete(EventMedia).where(EventMedia.event_id == e.id))
    for i, mid in enumerate(gallery):
        db.add(EventMedia(event_id=e.id, media_id=mid, sort_order=i))
    e.updated_at = utcnow()
    _audit(db, request, p, "event.media_updated", "event", e.id, cover=body.cover_id, gallery=len(gallery))
    await ev.reindex_event(db, e.id)
    await db.commit()
    return await _event_detail(db, e, o, role)


# ---------- events: status ----------


async def _missing(db, e: Event) -> list[str]:
    checks = {
        "title": bool(e.title.strip()),
        "category": e.category_id is not None,
        "city": e.city_id is not None,
        "date": e.starts_at is not None,
        "description": bool(e.description_en.strip() or e.description_fa.strip()),
        "venue": bool(e.venue_name.strip() or e.address.strip()),
    }
    return [k for k, ok in checks.items() if not ok]


async def _submit(db, e: Event, o: Organizer, p: Principal, role: str, ip: str | None) -> list:
    if o.status in ("archived", "suspended"):
        raise ApiError(409, "organizer_unavailable", "Restore the organizer first.")
    missing = await _missing(db, e)
    if missing:
        raise ApiError(422, "event_incomplete", "Add the missing details first.", missing=missing)
    hours = int(await get_setting(db, "events.default_duration_hours"))
    if ev.ends(e, hours) <= utcnow():
        raise ApiError(422, "event_in_past", "This event has already ended.", field="starts_local")
    pre = await mod.must_review(db, "event", p.user)
    pre = await trust.check_text(db, p.user, "event", e.id, e.description_en, e.description_fa) or pre
    to = "pending" if pre or e.status == "rejected" else "published"
    if to == "published" and o.status != "published":
        raise ApiError(409, "organizer_not_published", "Publish the organizer profile first.")
    out = await mod.transition(db, "event", e, to, actor_id=p.user.id, role=mod.OWNER, ip=ip)
    if to == "pending" and role == "admin" and p.can("moderation.review"):
        out += await mod.transition(db, "event", e, "published", actor_id=p.user.id, role=mod.REVIEWER, ip=ip)
    return out


@router.post("/events/{event_id}/submit")
async def submit_event(event_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    """Sends a draft (or a corrected rejected event) for review, or publishes it when no approval is needed."""
    e, o, role = await ev.managed_event(db, event_id, p)
    out = await _submit(db, e, o, p, role, client_ip(request))
    await db.commit()
    await send_outgoing(out)
    return await _event_detail(db, e, o, role)


@router.post("/events/{event_id}/archive")
async def archive_event(event_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    """Takes an event off the site (unpublishes it). It is kept and can be restored as a draft; ended events are
    archived automatically as "past" instead."""
    e, o, role = await ev.managed_event(db, event_id, p)
    out = await mod.transition(db, "event", e, "archived", actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    await db.commit()
    await send_outgoing(out)
    return await _event_detail(db, e, o, role)


@router.post("/events/{event_id}/restore")
async def restore_event(event_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    e, o, role = await ev.managed_event(db, event_id, p)
    out = await mod.transition(db, "event", e, "draft", actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    await db.commit()
    await send_outgoing(out)
    return await _event_detail(db, e, o, role)


@router.post("/events/{event_id}/schedule")
async def schedule(event_id: uuid.UUID, body: ScheduleIn, request: Request, db: Db, p: Principal = require()):
    """Reschedule, postpone, cancel or restore an event that has been public. It shows at once (no second review)
    and everyone who saved it is told."""
    e, o, role = await ev.managed_event(db, event_id, p)
    _editable(e.status, role)
    if e.first_published_at is None:
        raise ApiError(409, "use_edit", "This event hasn't been public yet: change the date in its details.")
    note_en, note_fa = body.note_en.strip(), body.note_fa.strip()
    change = {"reschedule": "rescheduled", "postpone": "postponed", "cancel": "cancelled", "restore": "restored"}[body.action]
    if body.action == "reschedule":
        if body.starts_local is None:
            raise ApiError(422, "invalid_input", "Choose the new date.", field="starts_local")
        if e.schedule_status == "cancelled":
            raise ApiError(409, "invalid_transition", "Restore the event first.")
        starts = ev.to_utc(body.starts_local, e.timezone)
        ends = ev.to_utc(body.ends_local, e.timezone, field="ends_local") if body.ends_local else None
        _check_times(starts, ends)
        if (ends or starts + timedelta(hours=int(await get_setting(db, "events.default_duration_hours")))) <= utcnow():
            raise ApiError(422, "event_in_past", "Choose a date in the future.", field="starts_local")
        e.previous_starts_at = e.starts_at
        e.starts_at, e.ends_at = starts, ends
        e.schedule_status, e.phase, e.past_at = "rescheduled", "upcoming", None
    elif body.action == "postpone":
        if e.phase == "past" or e.schedule_status == "cancelled":
            raise ApiError(409, "invalid_transition", "This event can't be postponed now.")
        e.schedule_status = "postponed"
    elif body.action == "cancel":
        if e.schedule_status == "cancelled":
            raise ApiError(409, "invalid_transition", "This event is already cancelled.")
        e.schedule_status = "cancelled"
    else:
        if e.schedule_status not in ("cancelled", "postponed"):
            raise ApiError(409, "invalid_transition", "This event isn't cancelled or postponed.")
        e.schedule_status = "rescheduled" if e.previous_starts_at else "scheduled"
    e.status_note_en, e.status_note_fa = note_en, note_fa
    e.updated_at = utcnow()
    _audit(db, request, p, f"event.{change}", "event", e.id, starts_at=e.starts_at, note=note_en or note_fa)
    await ev.reindex_event(db, e.id)
    out: list = []
    if await ev.event_public(db, e, o):
        out.append(AfterCommit("notify_savers", {"event_id": str(e.id), "change": change}))
    if await db.scalar(select(TicketOrder.id).where(TicketOrder.event_id == e.id).limit(1)):
        # Ticket holders are told (and refunded in full when it is cancelled), whatever the event's visibility.
        out.append(AfterCommit("ticket_holders_changed", {"event_id": str(e.id), "change": change}))
    if body.action == "cancel":
        t = await tk.settings_of(db, e.id)
        if t is not None:
            t.on_sale = False
    await db.commit()
    await send_outgoing(out)
    return await _event_detail(db, e, o, role)


async def _copy(db, src: Event, p: Principal, *, starts: datetime | None, ends: datetime | None, series_id: uuid.UUID | None) -> Event:
    skip = set(
        [
            "id",
            "slug",
            "status",
            "status_changed_at",
            "starts_at",
            "ends_at",
            "series_id",
            "schedule_status",
            "status_note_en",
            "status_note_fa",
            "previous_starts_at",
            "phase",
            "past_at",
            "first_published_at",
            "created_at",
            "updated_at",
            "created_by",
            "promotion",
            "native_ticketing",
        ]
    )
    values = {c.key: getattr(src, c.key) for c in Event.__table__.columns if c.key not in skip}
    e = Event(
        id=uuid.uuid4(),
        **values,
        slug=await ev.new_slug(db, Event, src.title, src.title_alt, fallback="event"),
        status="draft",
        starts_at=starts,
        ends_at=ends,
        series_id=series_id,
        created_by=p.user.id,
    )
    db.add(e)
    await db.flush()
    for model, cols in (
        (EventPerformer, ("name", "role_en", "role_fa", "sort_order")),
        (EventPrice, ("label_en", "label_fa", "amount", "currency_id", "note_en", "note_fa", "sort_order")),
        (EventTicketLink, ("label_en", "label_fa", "url", "sort_order")),
        (EventMedia, ("media_id", "sort_order")),
    ):
        for r in (await db.execute(select(model).where(model.event_id == src.id))).scalars():
            db.add(model(event_id=e.id, **{c: getattr(r, c) for c in cols}))
    db.add(
        ModerationEvent(
            target_type="event", target_id=str(e.id), from_status="draft", to_status="draft", actor_id=p.user.id, note="created"
        )
    )
    return e


@router.post("/events/{event_id}/duplicate", status_code=201)
async def duplicate(event_id: uuid.UUID, body: DuplicateIn, request: Request, db: Db, p: Principal = require()):
    """A new draft with everything of this event (not its date status or statistics), optionally on a new date."""
    e, o, role = await ev.managed_event(db, event_id, p)
    await trust.limit(db, f"event:{p.user.id}", get_settings().rl_event, user=p.user, ip=client_ip(request))
    starts, ends = e.starts_at, e.ends_at
    if body.starts_local is not None:
        starts = ev.to_utc(body.starts_local, e.timezone)
        if body.ends_local is not None:
            ends = ev.to_utc(body.ends_local, e.timezone, field="ends_local")
        elif e.starts_at and e.ends_at:
            ends = starts + (e.ends_at - e.starts_at)
        else:
            ends = None
        _check_times(starts, ends)
    copy = await _copy(db, e, p, starts=starts, ends=ends, series_id=None)
    _audit(db, request, p, "event.duplicated", "event", copy.id, source=e.id)
    await db.commit()
    return await _event_detail(db, copy, o, role)


@router.post("/events/{event_id}/recurrence", status_code=201)
async def recurrence(event_id: uuid.UUID, body: RecurrenceIn, request: Request, db: Db, p: Principal = require()):
    """Creates the further occurrences of a recurring event (weekly, monthly or on chosen dates), each its own event
    in one series, at the same local time. They follow this event's path: drafts while it is a draft, otherwise sent
    for review (or published) like it."""
    e, o, role = await ev.managed_event(db, event_id, p)
    _editable(e.status, role)
    if e.starts_at is None or e.city_id is None:
        raise ApiError(422, "event_incomplete", "Set the city and the date first.", missing=["date"])
    if e.phase == "past" or e.status == "archived":
        raise ApiError(409, "invalid_transition", "Choose an upcoming event.")
    await trust.limit(db, f"event:{p.user.id}", get_settings().rl_event, user=p.user, ip=client_ip(request))
    limit = int(await get_setting(db, "events.recurrence_max"))
    first_local = ev.to_local(e.starts_at, e.timezone)
    pattern = ev.Pattern(**body.model_dump())
    dates = ev.occurrences(first_local.date(), pattern, limit=limit)
    if not dates:
        raise ApiError(422, "no_occurrences", "These settings create no further dates.", field="kind")
    if body.kind == "dates" and len([d for d in set(body.dates) if d != first_local.date()]) > limit:
        raise ApiError(422, "too_many", "Too many dates.", field="dates", max=limit)
    if e.series_id is None:
        series = EventSeries(id=uuid.uuid4(), organizer_id=o.id, pattern=body.model_dump(mode="json"), created_by=p.user.id)
        db.add(series)
        await db.flush()
        e.series_id = series.id
    duration = (ev.to_local(e.ends_at, e.timezone) - first_local) if e.ends_at else None
    created: list[Event] = []
    for d in dates:
        local = datetime.combine(d, first_local.time())
        try:
            starts = ev.to_utc(local, e.timezone)
        except ApiError:
            starts = ev.to_utc(local + timedelta(hours=1), e.timezone)  # the clocks skip that hour on that day
        ends = ev.to_utc(local + duration, e.timezone, field="ends_local") if duration is not None else None
        created.append(await _copy(db, e, p, starts=starts, ends=ends, series_id=e.series_id))
    out: list = []
    if e.status in ("pending", "published"):
        for x in created:
            out += await _submit(db, x, o, p, role, client_ip(request))
    _audit(db, request, p, "event.recurrence_created", "event", e.id, series=e.series_id, occurrences=len(created), kind=body.kind)
    await db.commit()
    await send_outgoing(out)
    return {"series_id": e.series_id, "created": [event_summary(x) for x in created]}


# ---------- events: collections ----------


@router.get("/events/{event_id}/collections")
async def event_collections(event_id: uuid.UUID, db: Db, p: Principal = require()):
    """Collections the organizer can tag this event with (enabled, open to tags, not over), and the event's state in
    each."""
    e, _, _ = await ev.managed_event(db, event_id, p)
    today = date.today()
    rows = {r.collection_id: r for r in (await db.execute(select(CollectionEvent).where(CollectionEvent.event_id == e.id))).scalars()}
    out = []
    for c in (await db.execute(select(EventCollection).where(EventCollection.enabled).order_by(EventCollection.sort_order))).scalars():
        if c.display_to is not None and c.display_to < today:
            continue
        r = rows.get(c.id)
        if not c.accept_tags and r is None and not ev.rule_matches(c, e):
            continue
        out.append(
            collection_out(c)
            | {
                "state": r.state if r else None,
                "source": r.source if r else None,
                "rule": ev.rule_matches(c, e),
                "fits": ev.in_window(c, e),
            }
        )
    return {"items": out}


@router.put("/events/{event_id}/collections")
async def tag_collections(event_id: uuid.UUID, body: TagsIn, request: Request, db: Db, p: Principal = require()):
    """The organizer's tags: the event asks to join these collections (an administrator approves when the collection
    says so). Tags the organizer removes go; administrators' decisions stay."""
    e, o, role = await ev.managed_event(db, event_id, p)
    _editable(e.status, role)
    wanted = set(body.ids)
    rows = {r.collection_id: r for r in (await db.execute(select(CollectionEvent).where(CollectionEvent.event_id == e.id))).scalars()}
    today = date.today()
    for cid in wanted:
        c = await db.get(EventCollection, cid)
        if c is None or not c.enabled or not c.accept_tags or (c.display_to is not None and c.display_to < today):
            raise ApiError(422, "invalid_collection", "This collection doesn't take events now.", field="ids")
        if not ev.in_window(c, e):
            raise ApiError(422, "collection_dates", "The event's date is outside this collection's dates.", field="ids")
        if cid not in rows:
            db.add(
                CollectionEvent(
                    collection_id=c.id, event_id=e.id, source="organizer", state="pending" if c.tags_need_approval else "approved"
                )
            )
    for cid, r in rows.items():
        if cid not in wanted and r.source == "organizer" and r.state in ("pending", "approved"):
            await db.delete(r)
    _audit(db, request, p, "event.collections_tagged", "event", e.id, collections=[str(x) for x in wanted])
    await ev.reindex_event(db, e.id)
    await db.commit()
    return await event_collections(event_id, db, p)


# ---------- events: statistics, venues ----------


@router.get("/events/{event_id}/stats")
async def event_stats(event_id: uuid.UUID, db: Db, p: Principal = require(), days: Annotated[int, Query(ge=7, le=365)] = 30):
    e, _, _ = await ev.managed_event(db, event_id, p)
    since = date.today() - timedelta(days=days - 1)
    rows = {
        r.day: r for r in (await db.execute(select(EventStatDay).where(EventStatDay.event_id == e.id, EventStatDay.day >= since))).scalars()
    }
    keys = ("views", "saves", "shares", "ticket_clicks")
    series = [
        {"day": since + timedelta(days=i)} | {k: getattr(rows.get(since + timedelta(days=i)), k, 0) or 0 for k in keys} for i in range(days)
    ]
    saved_now = await db.scalar(select(func.count()).select_from(EventSave).where(EventSave.event_id == e.id))
    return {"days": days, "totals": {k: sum(x[k] for x in series) for k in keys} | {"saved_now": saved_now or 0}, "series": series}


@router.get("/venues")
async def venues(db: Db, city: uuid.UUID, p: Principal = require(), q: Annotated[str, Query(max_length=120)] = ""):
    """Published businesses in a city whose location can be an event's venue (the caller's own first)."""
    stmt = (
        select(Business, BusinessLocation)
        .join(BusinessLocation, BusinessLocation.business_id == Business.id)
        .where(Business.status == "published", BusinessLocation.city_id == city)
    )
    if q.strip():
        stmt = stmt.where(or_(Business.name.ilike(like(q.strip())), Business.name_alt.ilike(like(q.strip()))))
    rows = (await db.execute(stmt.order_by(Business.name).limit(40))).all()
    mine = set()
    from app.models import BusinessMember

    if rows:
        mine = set(
            (
                await db.execute(
                    select(BusinessMember.business_id).where(
                        BusinessMember.user_id == p.user.id, BusinessMember.business_id.in_([b.id for b, _ in rows])
                    )
                )
            ).scalars()
        )
    items = [
        {
            "location_id": loc.id,
            "business_id": b.id,
            "slug": b.slug,
            "name": b.name,
            "address": loc.address,
            "latitude": float(loc.latitude) if loc.latitude is not None else None,
            "longitude": float(loc.longitude) if loc.longitude is not None else None,
            "mine": b.id in mine,
        }
        for b, loc in rows
    ]
    items.sort(key=lambda x: (not x["mine"], x["name"].lower()))
    return {"items": items[:20]}
