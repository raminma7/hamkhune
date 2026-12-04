"""Events, public side: categories, event pages, related events, the calendar, seasonal collections, organizer
profiles, saving events and following organizers; and the administration of events (categories, collections, lists,
organizer verification).

Everything public needs the "events" feature and shows only published events by published organizers in public
places. Members of the organizer's team, moderators and administrators also see an event before it is published.
"""

import uuid
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Request
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator
from sqlalchemy import Date, cast, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import aliased

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import Db, MaybePrincipal, Principal, client_ip, require
from app.core.errors import ApiError, not_found
from app.models import (
    Business,
    BusinessLocation,
    City,
    CollectionEvent,
    Country,
    Currency,
    Event,
    EventCategory,
    EventCollection,
    EventMedia,
    EventPerformer,
    EventPrice,
    EventSave,
    EventStatDay,
    EventTicketLink,
    Media,
    Organizer,
    OrganizerFollow,
    OrganizerStatDay,
    OrganizerVerification,
    SearchDocument,
    User,
)
from app.models.base import utcnow
from app.routers.common import like, page_bounds, paged
from app.routers.directory import ICONS, media_ref
from app.schemas import _clean_name
from app.services import analytics as an
from app.services import events as ev
from app.services import moderation as mod
from app.services import search
from app.services.audit import audit
from app.services.directory import public_media
from app.services.notifications import Outgoing, notify, send_outgoing
from app.services.privacy import mask_email, mask_phone
from app.services.registry import get_setting, require_feature

public = APIRouter(tags=["events"], dependencies=[require_feature("events")])
admin = APIRouter(prefix="/admin/events", tags=["admin-events"])

KEY = r"^[a-z0-9][a-z0-9-]{0,62}[a-z0-9]$"
CALENDAR_MAX_DAYS = 62


# ---------- output ----------


def category_out(c: EventCategory) -> dict:
    return {
        "id": c.id,
        "key": c.key,
        "name_en": c.name_en,
        "name_fa": c.name_fa,
        "description_en": c.description_en,
        "description_fa": c.description_fa,
        "icon": c.icon,
        "sort_order": c.sort_order,
        "enabled": c.enabled,
    }


def collection_out(c: EventCollection, *, cover: Media | None = None) -> dict:
    return {
        "id": c.id,
        "slug": c.slug,
        "name_en": c.name_en,
        "name_fa": c.name_fa,
        "description_en": c.description_en,
        "description_fa": c.description_fa,
        "cover": media_ref(cover),
        "display_from": c.display_from,
        "display_to": c.display_to,
        "events_from": c.events_from,
        "events_to": c.events_to,
        "category_ids": c.category_ids or [],
        "accept_tags": c.accept_tags,
        "tags_need_approval": c.tags_need_approval,
        "enabled": c.enabled,
        "sort_order": c.sort_order,
        "visible": ev.collection_visible(c),
    }


async def organizer_card(db, o: Organizer, *, public_only: bool = True) -> dict:
    logo = await public_media(db, o.logo_id) if public_only else (await db.get(Media, o.logo_id) if o.logo_id else None)
    followers = await db.scalar(select(func.count()).select_from(OrganizerFollow).where(OrganizerFollow.organizer_id == o.id))
    upcoming = await db.scalar(
        select(func.count(Event.id)).where(Event.organizer_id == o.id, Event.status == "published", Event.phase == "upcoming")
    )
    past = await db.scalar(
        select(func.count(Event.id)).where(Event.organizer_id == o.id, Event.status == "published", Event.phase == "past")
    )
    return {
        "id": o.id,
        "slug": o.slug,
        "name": o.name,
        "name_alt": o.name_alt,
        "logo": media_ref(logo),
        "verification": o.verification,
        "followers": followers or 0,
        "upcoming": upcoming or 0,
        "past": past or 0,
        "status": o.status,
    }


async def organizer_out(db, o: Organizer, *, public_only: bool) -> dict:
    if public_only:
        cover = await public_media(db, o.cover_id)
    else:
        cover = await db.get(Media, o.cover_id) if o.cover_id else None
    business = None
    if o.business_id:
        b = await db.get(Business, o.business_id)
        if b is not None and (b.status == "published" or not public_only):
            business = {"id": b.id, "slug": b.slug, "name": b.name, "status": b.status}
    return await organizer_card(db, o, public_only=public_only) | {
        "description_en": o.description_en,
        "description_fa": o.description_fa,
        "cover": media_ref(cover),
        "email": o.email,
        "phone": o.phone,
        "website": o.website,
        "social": o.social or {},
        "languages": o.languages or [],
        "business": business,
        "verified_at": o.verified_at,
        "created_at": o.created_at,
        "updated_at": o.updated_at,
    }


def _place(city: City | None, country: Country | None) -> dict | None:
    if city is None:
        return None
    return {
        "city_id": city.id,
        "city_slug": city.slug,
        "city_en": city.name_en,
        "city_fa": city.name_fa,
        "country_code": country.code if country else None,
        "country_en": country.name_en if country else None,
        "country_fa": country.name_fa if country else None,
    }


async def event_out(db, e: Event, *, public_only: bool) -> dict:
    """Everything an event page shows (`public_only`: only what visitors may see)."""
    o = await db.get(Organizer, e.organizer_id)
    cat = await db.get(EventCategory, e.category_id) if e.category_id else None
    if public_only and cat is not None and not cat.enabled:
        cat = None
    city = await db.get(City, e.city_id) if e.city_id else None
    country = await db.get(Country, city.country_id) if city else None
    performers = (
        await db.execute(select(EventPerformer).where(EventPerformer.event_id == e.id).order_by(EventPerformer.sort_order))
    ).scalars()
    prices = (
        await db.execute(
            select(EventPrice, Currency)
            .join(Currency, Currency.id == EventPrice.currency_id)
            .where(EventPrice.event_id == e.id)
            .order_by(EventPrice.sort_order)
        )
    ).all()
    links = (
        await db.execute(select(EventTicketLink).where(EventTicketLink.event_id == e.id).order_by(EventTicketLink.sort_order))
    ).scalars()
    gallery_rows = list(
        (
            await db.execute(
                select(Media)
                .join(EventMedia, EventMedia.media_id == Media.id)
                .where(EventMedia.event_id == e.id)
                .order_by(EventMedia.sort_order)
            )
        ).scalars()
    )
    if public_only:
        cover = await public_media(db, e.cover_id)
        gallery = [m for m in gallery_rows if m.status == "published" and m.visibility == "public" and m.kind == "image"]
    else:
        cover = await db.get(Media, e.cover_id) if e.cover_id else None
        gallery = gallery_rows
    venue_business = None
    if e.venue_location_id:
        row = (
            await db.execute(
                select(Business, BusinessLocation)
                .join(BusinessLocation, BusinessLocation.business_id == Business.id)
                .where(BusinessLocation.id == e.venue_location_id)
            )
        ).first()
        if row is not None and (row[0].status == "published" or not public_only):
            venue_business = {"id": row[0].id, "slug": row[0].slug, "name": row[0].name, "location_id": row[1].id}
    cols = await ev.collections_of(db, e)
    saves = await db.scalar(select(func.count()).select_from(EventSave).where(EventSave.event_id == e.id))
    return {
        "id": e.id,
        "slug": e.slug,
        "title": e.title,
        "title_alt": e.title_alt,
        "description_en": e.description_en,
        "description_fa": e.description_fa,
        "category": category_out(cat) if cat else None,
        "organizer": await organizer_card(db, o, public_only=public_only),
        "cover": media_ref(cover),
        "gallery": [media_ref(m) | ({"status": m.status} if not public_only else {}) for m in gallery],
        "starts_at": e.starts_at,
        "ends_at": e.ends_at,
        "timezone": e.timezone,
        "starts_local": ev.local_iso(e.starts_at, e.timezone),
        "ends_local": ev.local_iso(e.ends_at, e.timezone),
        "place": _place(city, country),
        "venue_name": e.venue_name,
        "address": e.address,
        "latitude": float(e.latitude) if e.latitude is not None else None,
        "longitude": float(e.longitude) if e.longitude is not None else None,
        "venue_business": venue_business,
        "capacity": e.capacity,
        "is_free": e.is_free,
        "prices": [
            {
                "id": pr.id,
                "label_en": pr.label_en,
                "label_fa": pr.label_fa,
                "amount": str(pr.amount),
                "currency": cur.code,
                "currency_id": cur.id,
                "minor_units": cur.minor_units,
                "note_en": pr.note_en,
                "note_fa": pr.note_fa,
            }
            for pr, cur in prices
        ]
        if not e.is_free
        else [],
        "ticket_links": [{"id": x.id, "label_en": x.label_en, "label_fa": x.label_fa, "url": x.url} for x in links],
        "performers": [{"id": x.id, "name": x.name, "role_en": x.role_en, "role_fa": x.role_fa} for x in performers],
        "age_min": e.age_min,
        "age_note_en": e.age_note_en,
        "age_note_fa": e.age_note_fa,
        "accessibility_en": e.accessibility_en,
        "accessibility_fa": e.accessibility_fa,
        "contact_email": e.contact_email,
        "contact_phone": e.contact_phone,
        "contact_website": e.contact_website,
        "cancellation_policy_en": e.cancellation_policy_en,
        "cancellation_policy_fa": e.cancellation_policy_fa,
        "languages": e.languages or [],
        "schedule_status": e.schedule_status,
        "status_note_en": e.status_note_en,
        "status_note_fa": e.status_note_fa,
        "previous_starts_at": e.previous_starts_at,
        "previous_starts_local": ev.local_iso(e.previous_starts_at, e.timezone),
        "phase": e.phase,
        "lifecycle": ev.lifecycle(e, int(await get_setting(db, "events.default_duration_hours"))),
        "status": e.status,
        "series_id": e.series_id,
        "collections": [
            {"id": c.id, "slug": c.slug, "name_en": c.name_en, "name_fa": c.name_fa} for c, _ in cols if ev.collection_visible(c)
        ],
        "saves": saves or 0,
        "promotion": await ev.promotion_state(db, e),
        "ticketing": await ev.ticketing_state(db, e),
        "first_published_at": e.first_published_at,
        "created_at": e.created_at,
        "updated_at": e.updated_at,
    }


def event_summary(e: Event, *, city: City | None = None, hours: int = 3) -> dict:
    return {
        "id": e.id,
        "slug": e.slug,
        "title": e.title,
        "title_alt": e.title_alt,
        "status": e.status,
        "schedule_status": e.schedule_status,
        "phase": e.phase,
        "lifecycle": ev.lifecycle(e, hours),
        "starts_at": e.starts_at,
        "ends_at": e.ends_at,
        "timezone": e.timezone,
        "starts_local": ev.local_iso(e.starts_at, e.timezone),
        "city_en": city.name_en if city else None,
        "city_fa": city.name_fa if city else None,
        "series_id": e.series_id,
        "organizer_id": e.organizer_id,
        "created_at": e.created_at,
        "updated_at": e.updated_at,
    }


async def docs(db, ids: list[str], *, order_pinned: set[str] | None = None) -> list[dict]:
    """Search documents of these events (public, upcoming ones only), by date; pinned first."""
    if not ids:
        return []
    d = SearchDocument
    rows = list(
        (
            await db.execute(select(d).where(d.kind == "event", d.item_id.in_(ids), search.visible_documents()).order_by(d.starts_at, d.id))
        ).scalars()
    )
    out = [search.doc_out(x) for x in rows]
    if order_pinned:
        out.sort(key=lambda x: 0 if x["id"] in order_pinned else 1)
    return out


# ---------- public: categories ----------


@public.get("/events/categories")
async def categories(db: Db):
    rows = (
        await db.execute(select(EventCategory).where(EventCategory.enabled).order_by(EventCategory.sort_order, EventCategory.name_en))
    ).scalars()
    return {"items": [category_out(c) for c in rows]}


@public.get("/events/categories/{key}")
async def category(key: Annotated[str, Path(max_length=64)], db: Db):
    c = (await db.execute(select(EventCategory).where(EventCategory.key == key, EventCategory.enabled))).scalar_one_or_none()
    if c is None:
        raise not_found("Category")
    return category_out(c)


# ---------- public: collections ----------


@public.get("/events/collections")
async def collections(db: Db):
    rows = (
        await db.execute(
            select(EventCollection).where(EventCollection.enabled).order_by(EventCollection.sort_order, EventCollection.name_en)
        )
    ).scalars()
    out = []
    for c in rows:
        if not ev.collection_visible(c):
            continue
        ids, _ = await ev.collection_event_ids(db, c)
        out.append(collection_out(c, cover=await public_media(db, c.cover_id)) | {"events": len(await docs(db, ids))})
    return {"items": out}


@public.get("/events/collections/{slug}")
async def collection(slug: Annotated[str, Path(max_length=80)], db: Db):
    c = (await db.execute(select(EventCollection).where(EventCollection.slug == slug))).scalar_one_or_none()
    if c is None or not ev.collection_visible(c):
        raise not_found("Collection")
    ids, pinned = await ev.collection_event_ids(db, c)
    items = await docs(db, ids, order_pinned=pinned)
    return collection_out(c, cover=await public_media(db, c.cover_id)) | {
        "items": items,
        "pinned": sorted(pinned & {x["id"] for x in items}),
    }


# ---------- public: calendar ----------


@public.get("/events/calendar")
async def calendar(
    db: Db,
    date_from: Annotated[date, Query(alias="from")],
    date_to: Annotated[date, Query(alias="to")],
    country: Annotated[str | None, Query(pattern=r"^[A-Za-z]{2}$")] = None,
    city: uuid.UUID | None = None,
    category: Annotated[list[str], Query(max_length=20)] = [],  # noqa: B006
    price: Literal["free", "paid"] | None = None,
):
    """Public upcoming events by local day (each event's own city's day) between two dates, at most 62 days."""
    if date_to < date_from or (date_to - date_from).days >= CALENDAR_MAX_DAYS:
        raise ApiError(422, "invalid_input", "Choose up to 62 days.", field="to")
    d = SearchDocument
    tz = func.coalesce(d.data["tz"].astext, "UTC")
    start_day = cast(func.timezone(tz, d.starts_at), Date)
    end_day = cast(func.timezone(tz, func.coalesce(d.ends_at, d.starts_at)), Date)
    stmt = select(d, start_day, end_day).where(
        d.kind == "event", search.visible_documents(), d.starts_at.is_not(None), end_day >= date_from, start_day <= date_to
    )
    if country:
        co = (await db.execute(select(Country).where(Country.code == country.upper(), Country.enabled))).scalar_one_or_none()
        if co is None:
            raise ApiError(404, "place_not_found", "This place isn't available.", field="country")
        stmt = stmt.where(d.country_id == co.id)
    if city:
        stmt = stmt.where(d.city_id == city)
    if category:
        stmt = stmt.where(d.category_keys.overlap([x[:64] for x in category]))
    if price:
        stmt = stmt.where(d.attributes.contains([f"price:{price}"]))
    days: dict[str, list[dict]] = {}
    for doc, first, last in (await db.execute(stmt.order_by(d.starts_at, d.id).limit(2000))).all():
        day = max(first, date_from)
        item = search.doc_out(doc)
        n = 0
        while day <= min(last, date_to) and n < 31:  # a long festival shows on each of its days (at most a month)
            days.setdefault(day.isoformat(), []).append(item | {"continues": day != first})
            day += timedelta(days=1)
            n += 1
    return {"from": date_from, "to": date_to, "days": days}


# ---------- public: events ----------


async def _viewer_role(db, e: Event, p: Principal | None) -> str | None:
    if p is None:
        return None
    role = await ev.member_role(db, e.organizer_id, p.user.id)
    if role is None and (p.can("events.manage") or p.can("moderation.review")):
        role = "admin"
    return role


async def _public_event(db, slug: str, p: Principal | None) -> tuple[Event, str | None]:
    e = (await db.execute(select(Event).where(Event.slug == slug))).scalar_one_or_none()
    if e is None:
        raise not_found("Event")
    role = await _viewer_role(db, e, p)
    if role is None and not await ev.event_public(db, e):
        raise not_found("Event")
    return e, role


@public.get("/events/{slug}")
async def event_page(slug: Annotated[str, Path(max_length=110)], db: Db, p: MaybePrincipal):
    e, role = await _public_event(db, slug, p)
    saved = following = False
    if p is not None:
        saved = bool(await db.scalar(select(EventSave.event_id).where(EventSave.event_id == e.id, EventSave.user_id == p.user.id)))
        following = bool(
            await db.scalar(
                select(OrganizerFollow.organizer_id).where(
                    OrganizerFollow.organizer_id == e.organizer_id, OrganizerFollow.user_id == p.user.id
                )
            )
        )
    return await event_out(db, e, public_only=True) | {
        "preview": not await ev.event_public(db, e),
        "viewer_role": role,
        "saved": saved,
        "following": following,
    }


@public.get("/events/{slug}/related")
async def related(slug: Annotated[str, Path(max_length=110)], db: Db, p: MaybePrincipal, limit: Annotated[int, Query(ge=1, le=12)] = 6):
    """Upcoming public events like this one: same organizer, or same category in the same city (then country)."""
    e, _ = await _public_event(db, slug, p)
    cat = await db.get(EventCategory, e.category_id) if e.category_id else None
    city = await db.get(City, e.city_id) if e.city_id else None
    d = SearchDocument
    base = select(d).where(d.kind == "event", d.item_id != str(e.id), search.visible_documents())
    if e.series_id:
        base = base.where(or_(d.data["series"].astext.is_(None), d.data["series"].astext != str(e.series_id)))
    same_org = d.data["organizer_slug"].astext == (await db.get(Organizer, e.organizer_id)).slug
    same_cat = d.category_keys.overlap([cat.key]) if cat else None
    conds = [same_org]
    if same_cat is not None and city is not None:
        conds.append(same_cat)
    stmt = base.where(or_(*conds))
    order = [d.starts_at, d.id]
    if city is not None:
        stmt = stmt.where(d.country_id == city.country_id)
        order = [(d.city_id == city.id).desc(), *order]  # the same city first
    rows = list((await db.execute(stmt.order_by(*order).limit(limit))).scalars())
    return {"items": [search.doc_out(x) for x in rows]}


class TrackIn(BaseModel):
    event: Literal["view", "share", "ticket"]


async def _count(db, model, key: str, item_id: uuid.UUID, col: str, tz: str | None = None) -> None:
    """+1 on today's row, in the item's zone (the event's city), else the platform's."""
    day = an.local_today(an.zone(tz, await an.platform_zone(db)))
    await an.bump_row(db, model, key, item_id, day, col)


@public.post("/events/{event_id}/track", status_code=204)
async def track(event_id: uuid.UUID, body: TrackIn, request: Request, db: Db, p: MaybePrincipal):
    """Counts a page view, a share or a click on a ticket link, for the organizer's statistics. Nothing about the
    visitor is stored; bots, Do Not Track / Global Privacy Control, staff and the organizer's team are not counted,
    nor the same action repeated within half an hour."""
    try:
        await ratelimit.hit(f"track:{client_ip(request)}:{event_id}:{body.event}", get_settings().rl_track)
    except ApiError:
        return None
    e = await db.get(Event, event_id)
    if e is None or not await ev.event_public(db, e):
        return None
    if not await an.countable(db, request, p) or await an.in_organizer_team(db, e.organizer_id, p):
        return None
    if not await an.first_time(request, f"e:{e.id}:{body.event}"):
        return None
    await _count(
        db, EventStatDay, "event_id", e.id, {"view": "views", "share": "shares", "ticket": "ticket_clicks"}[body.event], e.timezone
    )
    await db.commit()
    return None


@public.put("/events/{event_id}/save", status_code=204)
async def save(event_id: uuid.UUID, db: Db, p: Principal = require()):
    await ratelimit.hit(f"follow:{p.user.id}", get_settings().rl_follow)
    e = await db.get(Event, event_id)
    if e is None or not await ev.event_public(db, e):
        raise not_found("Event")
    stmt = insert(EventSave).values(event_id=e.id, user_id=p.user.id).on_conflict_do_nothing()
    res = await db.execute(stmt)
    if res.rowcount:
        await _count(db, EventStatDay, "event_id", e.id, "saves", e.timezone)
    await db.commit()
    return None


@public.delete("/events/{event_id}/save", status_code=204)
async def unsave(event_id: uuid.UUID, db: Db, p: Principal = require()):
    await db.execute(delete(EventSave).where(EventSave.event_id == event_id, EventSave.user_id == p.user.id))
    await db.commit()
    return None


@public.get("/me/saved-events")
async def saved_events(db: Db, p: Principal = require(), when: Literal["upcoming", "past"] = "upcoming"):
    """The member's saved events that are still public (upcoming or past), with their date and status."""
    rows = (
        await db.execute(
            select(Event, City)
            .join(EventSave, EventSave.event_id == Event.id)
            .outerjoin(City, City.id == Event.city_id)
            .where(EventSave.user_id == p.user.id, Event.phase == when)
            .order_by(Event.starts_at.asc() if when == "upcoming" else Event.starts_at.desc())
            .limit(200)
        )
    ).all()
    items = []
    for e, city in rows:
        if await ev.event_public(db, e):
            cover = await public_media(db, e.cover_id)
            items.append(event_summary(e, city=city) | {"cover": media_ref(cover)})
    return {"items": items}


# ---------- public: organizers ----------


async def _public_organizer(db, slug: str, p: Principal | None) -> tuple[Organizer, str | None]:
    o = (await db.execute(select(Organizer).where(Organizer.slug == slug))).scalar_one_or_none()
    if o is None:
        raise not_found("Organizer")
    role = await ev.member_role(db, o.id, p.user.id) if p else None
    if role is None and p is not None and (p.can("events.manage") or p.can("moderation.review")):
        role = "admin"
    if role is None and not ev.organizer_public(o):
        raise not_found("Organizer")
    return o, role


async def _organizer_events(db, o: Organizer, when: str, page: int, size: int) -> dict:
    stmt = select(Event).where(Event.organizer_id == o.id, Event.status == "published", Event.phase == when)
    rows = list((await db.execute(stmt)).scalars())
    public = [e for e in rows if await ev.public_city(db, e.city_id) is not None]
    public.sort(key=lambda e: e.starts_at or utcnow(), reverse=when == "past")
    off, lim = page_bounds(page, size)
    items = []
    for e in public[off : off + lim]:
        city = await db.get(City, e.city_id) if e.city_id else None
        cover = await public_media(db, e.cover_id)
        items.append(event_summary(e, city=city) | {"cover": media_ref(cover)})
    return paged(items, len(public), page, size)


@public.get("/organizers/{slug}")
async def organizer_page(slug: Annotated[str, Path(max_length=100)], db: Db, p: MaybePrincipal):
    o, role = await _public_organizer(db, slug, p)
    following = False
    if p is not None:
        following = bool(
            await db.scalar(
                select(OrganizerFollow.organizer_id).where(OrganizerFollow.organizer_id == o.id, OrganizerFollow.user_id == p.user.id)
            )
        )
    return await organizer_out(db, o, public_only=True) | {
        "preview": not ev.organizer_public(o),
        "viewer_role": role,
        "following": following,
        "upcoming_events": await _organizer_events(db, o, "upcoming", 1, 12),
        "past_events": await _organizer_events(db, o, "past", 1, 12),
    }


@public.get("/organizers/{slug}/events")
async def organizer_events(
    slug: Annotated[str, Path(max_length=100)],
    db: Db,
    p: MaybePrincipal,
    when: Literal["upcoming", "past"] = "upcoming",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=50)] = 12,
):
    o, _ = await _public_organizer(db, slug, p)
    return await _organizer_events(db, o, when, page, size)


@public.post("/organizers/{organizer_id}/track", status_code=204)
async def track_organizer(organizer_id: uuid.UUID, request: Request, db: Db, p: MaybePrincipal):
    try:
        await ratelimit.hit(f"track:{client_ip(request)}:{organizer_id}:view", get_settings().rl_track)
    except ApiError:
        return None
    o = await db.get(Organizer, organizer_id)
    if not ev.organizer_public(o):
        return None
    if not await an.countable(db, request, p) or await an.in_organizer_team(db, o.id, p):
        return None
    if not await an.first_time(request, f"g:{o.id}:view"):
        return None
    await _count(db, OrganizerStatDay, "organizer_id", o.id, "views")
    await db.commit()
    return None


@public.put("/organizers/{organizer_id}/follow", status_code=204)
async def follow(organizer_id: uuid.UUID, db: Db, p: Principal = require()):
    await ratelimit.hit(f"follow:{p.user.id}", get_settings().rl_follow)
    o = await db.get(Organizer, organizer_id)
    if not ev.organizer_public(o):
        raise not_found("Organizer")
    res = await db.execute(insert(OrganizerFollow).values(organizer_id=o.id, user_id=p.user.id).on_conflict_do_nothing())
    if res.rowcount:
        await _count(db, OrganizerStatDay, "organizer_id", o.id, "follows")
        await ev.reindex_organizer(db, o.id, events=False)
    await db.commit()
    return None


@public.delete("/organizers/{organizer_id}/follow", status_code=204)
async def unfollow(organizer_id: uuid.UUID, db: Db, p: Principal = require()):
    res = await db.execute(
        delete(OrganizerFollow).where(OrganizerFollow.organizer_id == organizer_id, OrganizerFollow.user_id == p.user.id)
    )
    if res.rowcount:
        await ev.reindex_organizer(db, organizer_id, events=False)
    await db.commit()
    return None


@public.get("/me/following")
async def following(db: Db, p: Principal = require()):
    rows = (
        await db.execute(
            select(Organizer)
            .join(OrganizerFollow, OrganizerFollow.organizer_id == Organizer.id)
            .where(OrganizerFollow.user_id == p.user.id)
            .order_by(Organizer.name)
        )
    ).scalars()
    return {"items": [await organizer_card(db, o) for o in rows if ev.organizer_public(o)]}


# ---------- administration: categories ----------


class CategoryIn(BaseModel):
    key: str = Field(pattern=KEY)
    name_en: str = Field(min_length=1, max_length=120)
    name_fa: str = Field(min_length=1, max_length=120)
    description_en: str = Field(default="", max_length=500)
    description_fa: str = Field(default="", max_length=500)
    icon: str = Field(default="calendar", max_length=32)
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


def _audit(db, request: Request, p: Principal, action: str, target_type: str, target_id, **data) -> None:
    audit(db, action, actor_id=p.user.id, target_type=target_type, target_id=target_id, ip=client_ip(request), **data)


@admin.get("/categories")
async def admin_categories(db: Db, p: Principal = require("events.manage")):
    rows = (await db.execute(select(EventCategory).order_by(EventCategory.sort_order, EventCategory.name_en))).scalars()
    used = dict((await db.execute(select(Event.category_id, func.count()).group_by(Event.category_id))).all())
    return {"items": [category_out(c) | {"events": used.get(c.id, 0)} for c in rows], "icons": list(ICONS)}


@admin.post("/categories", status_code=201)
async def create_category(body: CategoryIn, request: Request, db: Db, p: Principal = require("events.manage")):
    _icon(body.icon)
    if await db.scalar(select(EventCategory.id).where(EventCategory.key == body.key)):
        raise ApiError(409, "key_taken", "Another category uses this key.", field="key")
    last = await db.scalar(select(func.max(EventCategory.sort_order)))
    c = EventCategory(**body.model_dump(), sort_order=(last if last is not None else -1) + 1)
    db.add(c)
    await db.flush()
    _audit(db, request, p, "events.category_created", "event_category", c.id, key=c.key)
    await db.commit()
    return category_out(c)


@admin.patch("/categories/{category_id}")
async def update_category(category_id: uuid.UUID, body: CategoryPatch, request: Request, db: Db, p: Principal = require("events.manage")):
    c = await db.get(EventCategory, category_id)
    if c is None:
        raise not_found("Category")
    _icon(body.icon)
    data = body.model_dump(exclude_unset=True)
    for k in ("name_en", "name_fa"):
        if k in data:
            if data[k] is None:
                raise ApiError(422, "invalid_input", "Required.", field=k)
            data[k] = _clean_name(data[k])
    if data.get("key") and data["key"] != c.key and await db.scalar(select(EventCategory.id).where(EventCategory.key == data["key"])):
        raise ApiError(409, "key_taken", "Another category uses this key.", field="key")
    changes = {k: v for k, v in data.items() if v is not None and getattr(c, k) != v}
    for k, v in changes.items():
        setattr(c, k, v)
    if changes:
        action = "events.category_disabled" if changes.get("enabled") is False else "events.category_updated"
        _audit(db, request, p, action, "event_category", c.id, changes=changes)
        await ev.reindex_category(db, c.id)
    await db.commit()
    return category_out(c)


@admin.delete("/categories/{category_id}", status_code=204)
async def delete_category(category_id: uuid.UUID, request: Request, db: Db, p: Principal = require("events.manage")):
    c = await db.get(EventCategory, category_id)
    if c is None:
        raise not_found("Category")
    if await db.scalar(select(func.count(Event.id)).where(Event.category_id == c.id)):
        raise ApiError(409, "in_use", "This category is in use. Disable it instead.")
    await db.delete(c)
    _audit(db, request, p, "events.category_deleted", "event_category", category_id, key=c.key)
    await db.commit()
    return None


class OrderIn(BaseModel):
    ids: list[uuid.UUID] = Field(max_length=500)


@admin.put("/categories/order")
async def order_categories(body: OrderIn, request: Request, db: Db, p: Principal = require("events.manage")):
    rows = {c.id: c for c in (await db.execute(select(EventCategory))).scalars()}
    if sorted(rows, key=str) != sorted(body.ids, key=str) or len(set(body.ids)) != len(body.ids):
        raise ApiError(422, "invalid_order", "Send every category once.", field="ids")
    for i, cid in enumerate(body.ids):
        rows[cid].sort_order = i
    _audit(db, request, p, "events.categories_reordered", "event_category", None)
    await db.commit()
    return await admin_categories(db, p)


# ---------- administration: collections ----------


class CollectionIn(BaseModel):
    slug: str = Field(pattern=KEY, max_length=80)
    name_en: str = Field(min_length=1, max_length=120)
    name_fa: str = Field(min_length=1, max_length=120)
    description_en: str = Field(default="", max_length=1000)
    description_fa: str = Field(default="", max_length=1000)
    cover_id: uuid.UUID | None = None
    display_from: date | None = None
    display_to: date | None = None
    events_from: date | None = None
    events_to: date | None = None
    category_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    accept_tags: bool = True
    tags_need_approval: bool = True
    enabled: bool = True

    _n = field_validator("name_en", "name_fa")(_clean_name)

    @model_validator(mode="after")
    def _dates(self):
        if self.display_from and self.display_to and self.display_to < self.display_from:
            raise ValueError("display_to")
        if self.events_from and self.events_to and self.events_to < self.events_from:
            raise ValueError("events_to")
        return self


async def _collection_values(db, body: CollectionIn, p: Principal) -> dict:
    data = body.model_dump()
    if body.category_ids:
        found = set((await db.execute(select(EventCategory.id).where(EventCategory.id.in_(body.category_ids)))).scalars())
        if len(found) != len(set(body.category_ids)):
            raise ApiError(422, "invalid_category", "Choose categories from the list.", field="category_ids")
    if body.cover_id is not None:
        m = await db.get(Media, body.cover_id)
        if m is None or m.kind != "image" or m.visibility != "public" or m.status in ("rejected", "suspended", "archived"):
            raise ApiError(422, "invalid_media", "Choose a public image.", field="cover_id")
    data["category_ids"] = [str(x) for x in dict.fromkeys(body.category_ids)]
    return data


async def _admin_collection_out(db, c: EventCollection) -> dict:
    counts = dict(
        (
            await db.execute(
                select(CollectionEvent.state, func.count()).where(CollectionEvent.collection_id == c.id).group_by(CollectionEvent.state)
            )
        ).all()
    )
    ids, _ = await ev.collection_event_ids(db, c)
    cover = await db.get(Media, c.cover_id) if c.cover_id else None
    return collection_out(c, cover=cover) | {"counts": counts, "events": len(await docs(db, ids))}


@admin.get("/collections")
async def admin_collections(db: Db, p: Principal = require("events.manage")):
    rows = (await db.execute(select(EventCollection).order_by(EventCollection.sort_order, EventCollection.name_en))).scalars()
    return {"items": [await _admin_collection_out(db, c) for c in rows]}


@admin.post("/collections", status_code=201)
async def create_collection(body: CollectionIn, request: Request, db: Db, p: Principal = require("events.manage")):
    if await db.scalar(select(EventCollection.id).where(EventCollection.slug == body.slug)):
        raise ApiError(409, "key_taken", "Another collection uses this address.", field="slug")
    last = await db.scalar(select(func.max(EventCollection.sort_order)))
    c = EventCollection(**await _collection_values(db, body, p), sort_order=(last if last is not None else -1) + 1)
    db.add(c)
    await db.flush()
    _audit(db, request, p, "events.collection_created", "event_collection", c.id, slug=c.slug)
    await ev.reindex_collection(db, c)
    await db.commit()
    return await _admin_collection_out(db, c)


@admin.put("/collections/{collection_id}")
async def update_collection(
    collection_id: uuid.UUID, body: CollectionIn, request: Request, db: Db, p: Principal = require("events.manage")
):
    c = await db.get(EventCollection, collection_id)
    if c is None:
        raise not_found("Collection")
    if body.slug != c.slug and await db.scalar(select(EventCollection.id).where(EventCollection.slug == body.slug)):
        raise ApiError(409, "key_taken", "Another collection uses this address.", field="slug")
    old = list(c.category_ids or [])
    for k, v in (await _collection_values(db, body, p)).items():
        setattr(c, k, v)
    _audit(db, request, p, "events.collection_updated", "event_collection", c.id, slug=c.slug)
    await ev.reindex_collection(db, c, old)
    await db.commit()
    return await _admin_collection_out(db, c)


@admin.delete("/collections/{collection_id}", status_code=204)
async def delete_collection(collection_id: uuid.UUID, request: Request, db: Db, p: Principal = require("events.manage")):
    c = await db.get(EventCollection, collection_id)
    if c is None:
        raise not_found("Collection")
    c.enabled = False
    await ev.reindex_collection(db, c)
    await db.delete(c)
    _audit(db, request, p, "events.collection_deleted", "event_collection", collection_id, slug=c.slug)
    await db.flush()
    await db.commit()
    return None


@admin.put("/collections/order")
async def order_collections(body: OrderIn, request: Request, db: Db, p: Principal = require("events.manage")):
    rows = {c.id: c for c in (await db.execute(select(EventCollection))).scalars()}
    if sorted(rows, key=str) != sorted(body.ids, key=str) or len(set(body.ids)) != len(body.ids):
        raise ApiError(422, "invalid_order", "Send every collection once.", field="ids")
    for i, cid in enumerate(body.ids):
        rows[cid].sort_order = i
    _audit(db, request, p, "events.collections_reordered", "event_collection", None)
    await db.commit()
    return await admin_collections(db, p)


@admin.get("/collections/{collection_id}/events")
async def collection_members(collection_id: uuid.UUID, db: Db, p: Principal = require("events.manage")):
    """Every event that is or could be in the collection: explicit rows (tagged, added, pinned, excluded) and the
    automatic matches, with where each comes from."""
    c = await db.get(EventCollection, collection_id)
    if c is None:
        raise not_found("Collection")
    rows = {r.event_id: r for r in (await db.execute(select(CollectionEvent).where(CollectionEvent.collection_id == c.id))).scalars()}
    ids = set(rows)
    if c.category_ids:
        for e in (
            await db.execute(select(Event).where(Event.phase == "upcoming", Event.category_id.in_([uuid.UUID(x) for x in c.category_ids])))
        ).scalars():
            if ev.in_window(c, e):
                ids.add(e.id)
    items = []
    for eid in ids:
        e = await db.get(Event, eid)
        if e is None:
            continue
        r = rows.get(eid)
        city = await db.get(City, e.city_id) if e.city_id else None
        o = await db.get(Organizer, e.organizer_id)
        items.append(
            event_summary(e, city=city)
            | {
                "organizer": o.name,
                "source": r.source if r else "rule",
                "state": r.state if r else "auto",
                "rule": ev.rule_matches(c, e),
                "public": await ev.event_public(db, e),
            }
        )
    order = {"pending": 0, "pinned": 1, "approved": 2, "auto": 3, "excluded": 4}
    items.sort(key=lambda x: (order.get(x["state"], 9), x["starts_at"] or utcnow()))
    return {"items": items, "collection": collection_out(c)}


class MemberIn(BaseModel):
    event_id: uuid.UUID
    state: Literal["approved", "pinned", "excluded", "remove"]


@admin.post("/collections/{collection_id}/events")
async def set_member(collection_id: uuid.UUID, body: MemberIn, request: Request, db: Db, p: Principal = require("events.manage")):
    """Administrators approve an organizer's tag, add, pin or exclude an event, or remove its explicit row (the
    automatic rule then applies again)."""
    c = await db.get(EventCollection, collection_id)
    e = await db.get(Event, body.event_id)
    if c is None or e is None:
        raise not_found("Collection")
    row = (
        await db.execute(select(CollectionEvent).where(CollectionEvent.collection_id == c.id, CollectionEvent.event_id == e.id))
    ).scalar_one_or_none()
    out: list[Outgoing] = []
    was = row.state if row else None
    if body.state == "remove":
        if row is not None:
            await db.delete(row)
    elif row is None:
        db.add(CollectionEvent(collection_id=c.id, event_id=e.id, source="admin", state=body.state, decided_by=p.user.id))
    else:
        row.state, row.decided_by = body.state, p.user.id
    if row is not None and row.source == "organizer" and was == "pending" and body.state in ("approved", "pinned", "excluded", "remove"):
        decision = "approved" if body.state in ("approved", "pinned") else "declined"
        out = await ev.tell_members(
            db,
            e.organizer_id,
            "collection.tag_decided",
            link=ev.event_link(e.id, "collections"),
            event=e.title,
            collection_en=c.name_en,
            collection_fa=c.name_fa,
            decision=decision,
        )
    _audit(db, request, p, "events.collection_member_set", "event_collection", c.id, event=e.id, state=body.state)
    await ev.reindex_event(db, e.id)
    await db.commit()
    await send_outgoing(out)
    return await collection_members(collection_id, db, p)


# ---------- administration: events and organizers ----------


@admin.get("/list")
async def admin_events(
    db: Db,
    p: Principal = require("events.manage"),
    q: Annotated[str, Query(max_length=120)] = "",
    status: Annotated[str | None, Query(pattern="^(draft|pending|published|rejected|suspended|archived)$")] = None,
    phase: Literal["upcoming", "past"] | None = None,
    lifecycle: Literal["upcoming", "ongoing", "completed"] | None = None,
    schedule: Literal["scheduled", "rescheduled", "postponed", "cancelled"] | None = None,
    city: uuid.UUID | None = None,
    category: uuid.UUID | None = None,
    organizer: uuid.UUID | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    hours = int(await get_setting(db, "events.default_duration_hours"))
    stmt = select(Event, City, Organizer).outerjoin(City, City.id == Event.city_id).join(Organizer, Organizer.id == Event.organizer_id)
    if q.strip():
        stmt = stmt.where(
            or_(Event.title.ilike(like(q.strip())), Event.title_alt.ilike(like(q.strip())), Event.slug.ilike(like(q.strip())))
        )
    if status:
        stmt = stmt.where(Event.status == status)
    if phase:
        stmt = stmt.where(Event.phase == phase)
    if lifecycle:
        stmt = stmt.where(ev.lifecycle_clause(lifecycle, hours, utcnow()))
    if schedule:
        stmt = stmt.where(Event.schedule_status == schedule)
    if city:
        stmt = stmt.where(Event.city_id == city)
    if category:
        stmt = stmt.where(Event.category_id == category)
    if organizer:
        stmt = stmt.where(Event.organizer_id == organizer)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(Event.updated_at.desc(), Event.id).offset(off).limit(lim))).all()
    counts = {
        "pending_events": await db.scalar(select(func.count(Event.id)).where(Event.status == "pending")),
        "pending_organizers": await db.scalar(select(func.count(Organizer.id)).where(Organizer.status == "pending")),
        "verifications": await db.scalar(select(func.count(OrganizerVerification.id)).where(OrganizerVerification.status == "pending")),
    }
    items = [event_summary(e, city=c, hours=hours) | {"organizer": o.name, "organizer_slug": o.slug} for e, c, o in rows]
    return paged(items, total, page, size) | {"counts": counts}


@admin.get("/organizers")
async def admin_organizers(
    db: Db,
    p: Principal = require("events.manage"),
    q: Annotated[str, Query(max_length=120)] = "",
    status: Annotated[str | None, Query(pattern="^(draft|pending|published|rejected|suspended|archived)$")] = None,
    verified: bool | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    Owner = aliased(User)
    stmt = select(Organizer, Owner).outerjoin(Owner, Owner.id == Organizer.owner_id)
    if q.strip():
        stmt = stmt.where(
            or_(Organizer.name.ilike(like(q.strip())), Organizer.name_alt.ilike(like(q.strip())), Organizer.slug.ilike(like(q.strip())))
        )
    if status:
        stmt = stmt.where(Organizer.status == status)
    if verified is not None:
        stmt = stmt.where((Organizer.verification == "verified") if verified else (Organizer.verification != "verified"))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(Organizer.updated_at.desc(), Organizer.id).offset(off).limit(lim))).all()
    items = [
        await organizer_card(db, o, public_only=False)
        | {
            "owner_id": u.id if u else None,
            "owner_email": mask_email(u.email) if u else None,
            "owner_name": u.display_name if u else None,
            "created_at": o.created_at,
        }
        for o, u in rows
    ]
    return paged(items, total, page, size)


class AdminVerifyIn(BaseModel):
    verified: bool
    note: str = Field(default="", max_length=1000)


async def set_verified(db, o: Organizer, verified: bool, *, method: str) -> list[Outgoing]:
    out: list[Outgoing] = []
    if verified and o.verification != "verified":
        o.verification, o.verified_at, o.verified_method = "verified", utcnow(), method
        out = await ev.tell_members(db, o.id, "organizer.verified", link=ev.organizer_link(o.id), organizer=o.name)
    elif not verified:
        o.verification, o.verified_at, o.verified_method = "unverified", None, None
    await ev.reindex_organizer(db, o.id)
    return out


@admin.post("/organizers/{organizer_id}/verification")
async def admin_verify(organizer_id: uuid.UUID, body: AdminVerifyIn, request: Request, db: Db, p: Principal = require("organizers.verify")):
    o = await db.get(Organizer, organizer_id)
    if o is None:
        raise not_found("Organizer")
    before = o.verification
    out = await set_verified(db, o, body.verified, method="admin")
    if before != o.verification:
        _audit(
            db,
            request,
            p,
            "events.organizer_verified" if body.verified else "events.organizer_unverified",
            "organizer",
            o.id,
            note=body.note,
        )
    await db.commit()
    await send_outgoing(out)
    return await organizer_card(db, o, public_only=False)


class AssignIn(BaseModel):
    email: EmailStr


@admin.post("/organizers/{organizer_id}/owner")
async def assign_owner(organizer_id: uuid.UUID, body: AssignIn, request: Request, db: Db, p: Principal = require("events.manage")):
    o = await db.get(Organizer, organizer_id)
    if o is None:
        raise not_found("Organizer")
    u = (await db.execute(select(User).where(User.email == str(body.email).lower()))).scalar_one_or_none()
    if u is None or u.status != "active" or not u.is_verified:
        raise ApiError(422, "user_not_found", "No active, confirmed account has this email.", field="email")
    await ev.set_owner(db, o, u.id, added_by=p.user.id, keep_previous=True)
    _audit(db, request, p, "events.organizer_owner_assigned", "organizer", o.id, user=u.id)
    await db.commit()
    return await organizer_card(db, o, public_only=False)


def verification_out(v: OrganizerVerification, *, organizer: Organizer | None = None, user: User | None = None) -> dict:
    from app.routers.organizer import CODE_ATTEMPTS
    from app.services import sms

    out = {
        "id": v.id,
        "organizer_id": v.organizer_id,
        "status": v.status,
        "document_ids": v.document_ids,
        "message": v.message,
        "phone": v.phone,
        "phone_masked": sms.mask(v.phone),
        "phone_checked": v.phone_checked_at is not None,
        "phone_checked_at": v.phone_checked_at,
        "code_sent": v.code_hash is not None,
        "code_expires_at": v.code_expires_at,
        "attempts_left": max(CODE_ATTEMPTS - v.attempts, 0),
        "reason": v.reason,
        "note": v.note,
        "created_at": v.created_at,
        "submitted_at": v.submitted_at,
        "decided_at": v.decided_at,
    }
    if organizer is not None:
        out["organizer"] = {"id": organizer.id, "slug": organizer.slug, "name": organizer.name, "status": organizer.status}
    if user is not None:
        # Reviewers see the requester's address and phone masked (holders of pii.reveal can reveal them).
        out["user"] = {"id": user.id, "email": mask_email(user.email), "name": user.display_name}
        out["phone"] = mask_phone(v.phone)
    return out


@admin.get("/verifications")
async def admin_verifications(
    db: Db,
    p: Principal = require("organizers.verify"),
    status: Literal["pending", "approved", "rejected"] = "pending",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    stmt = (
        select(OrganizerVerification, Organizer, User)
        .join(Organizer, Organizer.id == OrganizerVerification.organizer_id)
        .join(User, User.id == OrganizerVerification.user_id)
        .where(OrganizerVerification.status == status)
    )
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(OrganizerVerification.submitted_at, OrganizerVerification.id).offset(off).limit(lim))).all()
    items = []
    for v, o, u in rows:
        docs = [await db.get(Media, uuid.UUID(i)) for i in v.document_ids]
        items.append(
            verification_out(v, organizer=o, user=u)
            | {"documents": [{"id": m.id, "name": m.original_name, "mime": m.mime, "url": f"/api/media/{m.id}/file"} for m in docs if m]}
        )
    return paged(items, total, page, size)


class DecideIn(BaseModel):
    reason: str | None = None
    note: str = Field(default="", max_length=1000)


async def _pending_verification(db, verification_id: uuid.UUID) -> tuple[OrganizerVerification, Organizer]:
    v = await db.get(OrganizerVerification, verification_id)
    if v is None or v.status != "pending":
        raise not_found("Request")
    return v, await db.get(Organizer, v.organizer_id)


@admin.post("/verifications/{verification_id}/approve")
async def approve_verification(
    verification_id: uuid.UUID, body: DecideIn, request: Request, db: Db, p: Principal = require("organizers.verify")
):
    v, o = await _pending_verification(db, verification_id)
    v.status, v.decided_at, v.reviewed_by, v.note = "approved", utcnow(), p.user.id, body.note.strip()
    out = await set_verified(db, o, True, method="documents")
    _audit(db, request, p, "events.verification_approved", "organizer", o.id, request_id=v.id, phone_checked=v.phone_checked_at is not None)
    await db.commit()
    await send_outgoing(out)
    return verification_out(v, organizer=o)


@admin.post("/verifications/{verification_id}/reject")
async def reject_verification(
    verification_id: uuid.UUID, body: DecideIn, request: Request, db: Db, p: Principal = require("organizers.verify")
):
    v, o = await _pending_verification(db, verification_id)
    labels = await mod.check_reason(db, "verification", "reject", body.reason, body.note.strip())
    extra = {"reason_labels": labels} if labels else {}
    v.status, v.decided_at, v.reviewed_by, v.reason, v.note = "rejected", utcnow(), p.user.id, body.reason, body.note.strip()
    out: list[Outgoing] = []
    u = await db.get(User, v.user_id)
    if u is not None:
        out = await notify(
            db,
            u,
            "organizer.verification_rejected",
            link=ev.organizer_link(o.id, "verification"),
            organizer=o.name,
            reason=body.reason,
            note=v.note,
            **extra,
        )
    _audit(db, request, p, "events.verification_rejected", "organizer", o.id, request_id=v.id, reason=body.reason)
    await db.commit()
    await send_outgoing(out)
    return verification_out(v, organizer=o)


async def default_hours(db) -> int:
    return int(await get_setting(db, "events.default_duration_hours"))
