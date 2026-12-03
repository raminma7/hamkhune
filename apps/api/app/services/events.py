"""Events and organizers: who may manage what, times in the venue's timezone, recurrence, search documents,
seasonal collections, and the moderation hooks.

Access to one organizer is resource-level: a row in organizer_members (owner or manager). An event belongs to one
organizer and is managed by its members. Everyone else gets 404, exactly as if it didn't exist, unless they hold
`events.manage` (administrators).

An event is public when it is published, its organizer is published and its city (with its region and country) is
enabled. Ended events ("past") keep their public page and leave search and upcoming lists.
"""

import calendar
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import Principal
from app.core.errors import ApiError, not_found
from app.models import (
    City,
    CollectionEvent,
    Country,
    Currency,
    Event,
    EventCategory,
    EventCollection,
    EventPerformer,
    EventPrice,
    Organizer,
    OrganizerFollow,
    OrganizerMember,
    Region,
    Role,
    User,
    UserRole,
)
from app.models.base import utcnow
from app.services import jalali, search
from app.services import moderation as mod
from app.services.directory import public_media, slug_base
from app.services.notifications import AfterCommit, Outgoing, notify
from app.services.registry import commercial_ready, get_setting
from app.services.textnorm import variants

OWNER, MANAGER = "owner", "manager"
ORGANIZER_ROLE = "event_organizer"
SOCIAL = ("instagram", "facebook", "telegram", "whatsapp", "linkedin", "x", "youtube", "tiktok")
SCHEDULE = ("scheduled", "rescheduled", "postponed", "cancelled")
LANG = re.compile(r"^[a-z]{2,3}$")
# Paths of the web app under /events/ and /organizers/ that a slug must not take.
RESERVED_SLUGS = frozenset({"calendar", "category", "collections", "new", "publish"})
MAX_HORIZON = timedelta(days=3 * 366)  # how far ahead an event may be scheduled


# ---------- access ----------


async def member_role(db: AsyncSession, organizer_id: uuid.UUID, user_id: uuid.UUID) -> str | None:
    return await db.scalar(
        select(OrganizerMember.role).where(OrganizerMember.organizer_id == organizer_id, OrganizerMember.user_id == user_id)
    )


async def managed_organizer(db: AsyncSession, organizer_id: uuid.UUID, p: Principal, *, owner_only: bool = False) -> tuple[Organizer, str]:
    """The organizer and the caller's role ("owner", "manager" or "admin"); 404 for anyone else, and for managers
    when `owner_only`."""
    o = await db.get(Organizer, organizer_id)
    if o is None:
        raise not_found("Organizer")
    role = await member_role(db, o.id, p.user.id)
    if role is None and p.can("events.manage"):
        role = "admin"
    if role is None or (owner_only and role == MANAGER):
        raise not_found("Organizer")
    return o, role


async def managed_event(db: AsyncSession, event_id: uuid.UUID, p: Principal) -> tuple[Event, Organizer, str]:
    e = await db.get(Event, event_id)
    if e is None:
        raise not_found("Event")
    o = await db.get(Organizer, e.organizer_id)
    role = await member_role(db, o.id, p.user.id)
    if role is None and p.can("events.manage"):
        role = "admin"
    if role is None:
        raise not_found("Event")
    return e, o, role


async def sync_role(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Gives the event organizer role (the organizer dashboard) to anyone who owns or manages an organizer."""
    role_id = await db.scalar(select(Role.id).where(Role.key == ORGANIZER_ROLE))
    if role_id is None:
        return
    has = await db.scalar(select(UserRole.user_id).where(UserRole.user_id == user_id, UserRole.role_id == role_id))
    if has is None:
        db.add(UserRole(user_id=user_id, role_id=role_id))


async def set_owner(db: AsyncSession, o: Organizer, user_id: uuid.UUID, *, added_by: uuid.UUID | None, keep_previous: bool = False) -> None:
    """Makes `user_id` the owner; the previous owner becomes a manager (`keep_previous`) or leaves. The organizer's
    events follow (their `owner_id` is who the moderators' notices go to)."""
    prev = o.owner_id
    if prev and prev != user_id:
        row = (
            await db.execute(select(OrganizerMember).where(OrganizerMember.organizer_id == o.id, OrganizerMember.user_id == prev))
        ).scalar_one_or_none()
        if row is not None:
            if keep_previous:
                row.role = MANAGER
            else:
                await db.delete(row)
    row = (
        await db.execute(select(OrganizerMember).where(OrganizerMember.organizer_id == o.id, OrganizerMember.user_id == user_id))
    ).scalar_one_or_none()
    if row is None:
        db.add(OrganizerMember(organizer_id=o.id, user_id=user_id, role=OWNER, added_by=added_by))
    else:
        row.role = OWNER
    o.owner_id = user_id
    for e in (await db.execute(select(Event).where(Event.organizer_id == o.id))).scalars():
        e.owner_id = user_id
    await sync_role(db, user_id)


async def members(db: AsyncSession, organizer_id: uuid.UUID) -> list[User]:
    return list(
        (
            await db.execute(
                select(User)
                .join(OrganizerMember, OrganizerMember.user_id == User.id)
                .where(OrganizerMember.organizer_id == organizer_id, User.status == "active")
            )
        ).scalars()
    )


async def tell_members(db: AsyncSession, organizer_id: uuid.UUID, kind: str, *, link: str, **params) -> list[Outgoing]:
    out: list[Outgoing] = []
    for u in await members(db, organizer_id):
        out += await notify(db, u, kind, link=link, **params)
    return out


def organizer_link(organizer_id: uuid.UUID, section: str = "") -> str:
    return f"/account/organizers/{organizer_id}{'/' + section if section else ''}"


def event_link(event_id: uuid.UUID, section: str = "") -> str:
    return f"/account/events/{event_id}{'/' + section if section else ''}"


# ---------- values ----------


async def new_slug(db: AsyncSession, model, *names: str, fallback: str) -> str:
    base = slug_base(*names)
    if base == "business":  # slug_base's own fallback
        base = fallback
    if base in RESERVED_SLUGS:
        base = f"{base}-{secrets.token_hex(2)}"
    slug = base
    while await db.scalar(select(model.id).where(model.slug == slug)) is not None:
        slug = f"{base}-{secrets.token_hex(3)}"
    return slug


def normalized(name: str, alt: str) -> str:
    return variants(name, alt)[:300] if (name or alt) else ""


# ---------- time ----------


def zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


async def city_zone(db: AsyncSession, city: City) -> str:
    if city.timezone:
        return city.timezone
    country = await db.get(Country, city.country_id)
    return (country.default_timezone if country else None) or "UTC"


def to_utc(local: datetime, tz: str, *, field: str = "starts_at") -> datetime:
    """A wall-clock time in the venue's timezone as a UTC instant. A time skipped by a daylight-saving change (it
    never happens on that day) is refused; an ambiguous one (it happens twice) is the first."""
    z = zone(tz)
    aware = local.replace(tzinfo=z, fold=0)
    back = aware.astimezone(UTC).astimezone(z)
    if back.replace(tzinfo=None) != local.replace(tzinfo=None):
        raise ApiError(422, "time_skipped", "The clocks change at that time in this city; choose another time.", field=field)
    return aware.astimezone(UTC)


def to_local(at: datetime | None, tz: str) -> datetime | None:
    return at.astimezone(zone(tz)).replace(tzinfo=None) if at else None


def local_iso(at: datetime | None, tz: str) -> str | None:
    loc = to_local(at, tz)
    return loc.strftime("%Y-%m-%dT%H:%M") if loc else None


def ends(e: Event, default_hours: int) -> datetime | None:
    """When the event is over: its end, or its start plus the default duration."""
    if e.ends_at:
        return e.ends_at
    return e.starts_at + timedelta(hours=default_hours) if e.starts_at else None


LIFECYCLES = ("upcoming", "ongoing", "completed")


def lifecycle(e: Event, default_hours: int = 3, now: datetime | None = None) -> str | None:
    """Where the event is in time, computed from its dates (owner's choice: never stored, so never stale):
    upcoming before it starts, ongoing until it ends (or start + the default duration), completed after.
    Separate from the moderation status and from `schedule_status` (postponed, rescheduled, cancelled)."""
    if e.starts_at is None:
        return None
    now = now or datetime.now(UTC)
    if now < e.starts_at:
        return "upcoming"
    return "ongoing" if now < ends(e, default_hours) else "completed"


def lifecycle_clause(name: str, default_hours: int, now: datetime):
    """SQL for the same rule, for filters."""
    end = func.coalesce(Event.ends_at, Event.starts_at + timedelta(hours=default_hours))
    if name == "upcoming":
        return Event.starts_at > now
    if name == "ongoing":
        return (Event.starts_at <= now) & (end > now)
    return end <= now


def when_text(e: Event, lang: str) -> str:
    loc = to_local(e.starts_at, e.timezone)
    if loc is None:
        return ""
    return jalali.format_fa(loc) if lang == "fa" else jalali.format_en(loc)


# ---------- recurrence ----------


@dataclass
class Pattern:
    kind: str  # weekly | monthly | dates
    weekdays: list[int]  # weekly: 0 = Monday
    interval: int  # weekly: every n weeks
    by: str  # monthly: "day" | "weekday"
    day: int  # monthly by day: 1-31 (months without that day are skipped)
    nth: int  # monthly by weekday: 1-4, or -1 for the last
    weekday: int  # monthly by weekday
    until: date | None
    count: int | None  # occurrences including the first event
    dates: list[date]


def occurrences(first: date, p: Pattern, *, limit: int) -> list[date]:
    """The dates of the further occurrences after `first` (which is the existing event), at most `limit`."""
    out: list[date] = []
    horizon = first + MAX_HORIZON
    until = min(p.until or horizon, horizon)
    want = (p.count - 1) if p.count else limit
    want = min(want, limit)
    if p.kind == "dates":
        for d in sorted(set(p.dates)):
            if d != first and first < d <= horizon:
                out.append(d)
        return out[:limit]
    if p.kind == "weekly":
        week0 = first - timedelta(days=first.weekday())
        d = first + timedelta(days=1)
        while d <= until and len(out) < want:
            weeks = (d - timedelta(days=d.weekday()) - week0).days // 7
            if d.weekday() in p.weekdays and weeks % p.interval == 0:
                out.append(d)
            d += timedelta(days=1)
        return out
    # monthly
    y, m = first.year, first.month
    while len(out) < want:
        m += 1
        if m > 12:
            y, m = y + 1, 1
        if p.by == "day":
            if p.day > calendar.monthrange(y, m)[1]:
                continue
            d = date(y, m, p.day)
        else:
            days = [x for x in range(1, calendar.monthrange(y, m)[1] + 1) if date(y, m, x).weekday() == p.weekday]
            d = date(y, m, days[-1] if p.nth == -1 else days[p.nth - 1])
        if d > until:
            break
        out.append(d)
    return out


# ---------- visibility ----------


async def public_city(db: AsyncSession, city_id: uuid.UUID | None) -> tuple[City, Country, Region | None] | None:
    if city_id is None:
        return None
    row = (
        await db.execute(
            select(City, Country, Region)
            .join(Country, Country.id == City.country_id)
            .outerjoin(Region, Region.id == City.region_id)
            .where(City.id == city_id, City.enabled, Country.enabled, or_(City.region_id.is_(None), Region.enabled))
        )
    ).first()
    return tuple(row) if row else None  # type: ignore[return-value]


def organizer_public(o: Organizer | None) -> bool:
    return o is not None and o.status == "published"


async def event_public(db: AsyncSession, e: Event, o: Organizer | None = None) -> bool:
    """Published, by a published organizer, in a public place (past events included)."""
    if e.status != "published":
        return False
    o = o or await db.get(Organizer, e.organizer_id)
    return organizer_public(o) and await public_city(db, e.city_id) is not None


async def promotion_state(db: AsyncSession, e: Event) -> dict:
    """Paid promotion of an event (Phase 6): available once a provider and an enabled, priced event package exist."""
    return {"promotion": e.promotion, "available": await commercial_ready(db, "event_promotion")}


async def ticketing_state(db: AsyncSession, e: Event) -> dict:
    """Native ticketing (Phase 7): `available` when the platform's ticketing is on for the event's country; `native`
    when this event sells its tickets here (external ticket links stay possible)."""
    from app.services import ticketing  # noqa: PLC0415

    available = await commercial_ready(db, "ticketing") and await ticketing.feature_on(db, e)
    t = await ticketing.settings_of(db, e.id)
    return {"native": bool(available and t is not None and t.on_sale), "available": available}


# ---------- collections ----------


def collection_visible(c: EventCollection, today: date | None = None) -> bool:
    today = today or date.today()
    return c.enabled and (c.display_from is None or c.display_from <= today) and (c.display_to is None or today <= c.display_to)


def in_window(c: EventCollection, e: Event) -> bool:
    loc = to_local(e.starts_at, e.timezone)
    if loc is None:
        return False
    d = loc.date()
    return (c.events_from is None or c.events_from <= d) and (c.events_to is None or d <= c.events_to)


def rule_matches(c: EventCollection, e: Event) -> bool:
    return bool(c.category_ids) and e.category_id is not None and str(e.category_id) in c.category_ids and in_window(c, e)


async def collections_of(db: AsyncSession, e: Event) -> list[tuple[EventCollection, str | None]]:
    """The enabled collections the event is in: (collection, explicit state or None for the automatic rule)."""
    explicit = {
        r.collection_id: r.state for r in (await db.execute(select(CollectionEvent).where(CollectionEvent.event_id == e.id))).scalars()
    }
    out = []
    for c in (await db.execute(select(EventCollection).where(EventCollection.enabled).order_by(EventCollection.sort_order))).scalars():
        state = explicit.get(c.id)
        if state in ("approved", "pinned") or (state is None and rule_matches(c, e)):
            out.append((c, state))
    return out


async def collection_event_ids(db: AsyncSession, c: EventCollection) -> tuple[list[str], set[str]]:
    """Ids of the public upcoming events in a collection, pinned first; and which are pinned."""
    rows = {r.event_id: r.state for r in (await db.execute(select(CollectionEvent).where(CollectionEvent.collection_id == c.id))).scalars()}
    ids: set[uuid.UUID] = {i for i, s in rows.items() if s in ("approved", "pinned")}
    if c.category_ids:
        stmt = select(Event).where(
            Event.status == "published", Event.phase == "upcoming", Event.category_id.in_([uuid.UUID(x) for x in c.category_ids])
        )
        for e in (await db.execute(stmt)).scalars():
            if rows.get(e.id) != "excluded" and in_window(c, e):
                ids.add(e.id)
    pinned = {str(i) for i, s in rows.items() if s == "pinned"}
    return [str(i) for i in ids], pinned


# ---------- search documents ----------


async def _load_event(db: AsyncSession, item_id: str) -> search.Document | None:
    e = await db.get(Event, uuid.UUID(item_id))
    if e is None or e.status != "published" or e.phase != "upcoming" or e.starts_at is None:
        return None
    o = await db.get(Organizer, e.organizer_id)
    if not organizer_public(o):
        return None
    place = await public_city(db, e.city_id)
    if place is None:
        return None
    city, country, region = place
    cat = await db.get(EventCategory, e.category_id) if e.category_id else None
    if cat is not None and not cat.enabled:
        cat = None
    performers = list((await db.execute(select(EventPerformer).where(EventPerformer.event_id == e.id))).scalars())
    prices = list(
        (
            await db.execute(
                select(EventPrice, Currency.code)
                .join(Currency, Currency.id == EventPrice.currency_id)
                .where(EventPrice.event_id == e.id)
                .order_by(EventPrice.amount)
            )
        ).all()
    )
    cols = await collections_of(db, e)
    cover = await public_media(db, e.cover_id)
    logo = await public_media(db, o.logo_id)
    low = prices[0] if prices and not e.is_free else None
    attrs = [f"price:{'free' if e.is_free else 'paid'}", f"schedule:{e.schedule_status}"] + [f"collection:{c.slug}" for c, _ in cols]
    return search.Document(
        path=f"/events/{e.slug}",
        title_en=e.title,  # the event's own title, the same in both languages; the other script is searchable too
        title_fa=e.title,
        subtitle_en=cat.name_en if cat else "",
        subtitle_fa=cat.name_fa if cat else "",
        text=[e.title_alt, e.description_en, e.description_fa, e.venue_name, e.address, o.name, o.name_alt]
        + ([cat.name_en, cat.name_fa] if cat else [])
        + [x for pf in performers for x in (pf.name, pf.role_en, pf.role_fa)],
        country_id=country.id,
        region_id=city.region_id,
        city_id=city.id,
        latitude=e.latitude if e.latitude is not None else city.latitude,
        longitude=e.longitude if e.longitude is not None else city.longitude,
        starts_at=e.starts_at,
        ends_at=e.ends_at,
        languages=list(e.languages or []),
        category_keys=[cat.key] if cat else [],
        verified=o.verification == "verified",
        attributes=attrs,
        data={
            "slug": e.slug,
            "title_alt": e.title_alt,
            "tz": e.timezone,
            "cover": str(cover.id) if cover else None,
            "icon": cat.icon if cat else "calendar",
            "category": cat.key if cat else None,
            "venue": e.venue_name,
            "city_en": city.name_en,
            "city_fa": city.name_fa,
            "organizer": o.name,
            "organizer_slug": o.slug,
            "organizer_logo": str(logo.id) if logo else None,
            "schedule": e.schedule_status,
            "free": e.is_free,
            "price_from": str(low[0].amount) if low else None,
            "currency": low[1] if low else None,
            "series": str(e.series_id) if e.series_id else None,
        },
        published_at=e.first_published_at or e.created_at,
    )


async def _all_events(db: AsyncSession) -> list[str]:
    return [str(i) for i in (await db.execute(select(Event.id))).scalars()]


async def _load_organizer(db: AsyncSession, item_id: str) -> search.Document | None:
    o = await db.get(Organizer, uuid.UUID(item_id))
    if not organizer_public(o):
        return None
    logo = await public_media(db, o.logo_id)
    upcoming = await db.scalar(
        select(func.count(Event.id)).where(Event.organizer_id == o.id, Event.status == "published", Event.phase == "upcoming")
    )
    followers = await db.scalar(select(func.count()).select_from(OrganizerFollow).where(OrganizerFollow.organizer_id == o.id))
    return search.Document(
        path=f"/organizers/{o.slug}",
        title_en=o.name,
        title_fa=o.name,
        text=[o.name_alt, o.description_en, o.description_fa],
        languages=list(o.languages or []),
        verified=o.verification == "verified",
        data={
            "slug": o.slug,
            "name_alt": o.name_alt,
            "logo": str(logo.id) if logo else None,
            "upcoming": upcoming or 0,
            "followers": followers or 0,
        },
        published_at=o.created_at,
    )


async def _all_organizers(db: AsyncSession) -> list[str]:
    return [str(i) for i in (await db.execute(select(Organizer.id))).scalars()]


search.SEARCHABLE["event"] = search.Searchable("event", _load_event, _all_events, feature="events", dated=True)
search.SEARCHABLE["organizer"] = search.Searchable("organizer", _load_organizer, _all_organizers, feature="events")


async def reindex_event(db: AsyncSession, event_id: uuid.UUID) -> None:
    await db.flush()
    await search.index(db, "event", event_id)


async def reindex_organizer(db: AsyncSession, organizer_id: uuid.UUID, *, events: bool = True) -> None:
    """An organizer and (its name, verification and visibility are in them) its events."""
    await db.flush()
    await search.index(db, "organizer", organizer_id)
    if events:
        for eid in (await db.execute(select(Event.id).where(Event.organizer_id == organizer_id))).scalars():
            await search.index(db, "event", eid)


async def reindex_category(db: AsyncSession, category_id: uuid.UUID) -> None:
    await db.flush()
    for eid in (await db.execute(select(Event.id).where(Event.category_id == category_id))).scalars():
        await search.index(db, "event", eid)


async def reindex_collection(db: AsyncSession, c: EventCollection, old_categories: list[str] | None = None) -> None:
    """Every event whose membership may have changed (its category is or was in the rule, or it is listed)."""
    await db.flush()
    cats = {uuid.UUID(x) for x in (c.category_ids or []) + (old_categories or [])}
    ids = set((await db.execute(select(CollectionEvent.event_id).where(CollectionEvent.collection_id == c.id))).scalars())
    if cats:
        ids |= set((await db.execute(select(Event.id).where(Event.category_id.in_(cats)))).scalars())
    for eid in ids:
        await search.index(db, "event", eid)


async def index_places(db: AsyncSession, city_ids: list[uuid.UUID]) -> None:
    """Events in these cities appear or disappear with them (called from search.index_places)."""
    for eid in set((await db.execute(select(Event.id).where(Event.city_id.in_(city_ids)))).scalars()):
        await search.index(db, "event", eid)


# ---------- moderation ----------


async def _event_changed(db: AsyncSession, item: Event, frm: str, to: str, role: str) -> list:
    await reindex_event(db, item.id)
    out: list = []
    if to == "published" and item.first_published_at is None:
        item.first_published_at = utcnow()
        # Followers hear about an event once, the first time it goes public (a background job, after the commit).
        out.append(AfterCommit("notify_followers", {"event_id": str(item.id)}))
    return out


async def _organizer_changed(db: AsyncSession, item: Organizer, frm: str, to: str, role: str) -> list:
    await reindex_organizer(db, item.id)
    if to == "published":
        # Events approved while the organizer waited go public now: their followers (none yet) and search follow.
        for e in (await db.execute(select(Event).where(Event.organizer_id == item.id, Event.status == "published"))).scalars():
            if e.first_published_at is None:
                e.first_published_at = utcnow()
    return []


async def _event_reported(db: AsyncSession, item: Event, reason: str) -> list:
    if reason != "wrong_info":
        return []
    return await tell_members(db, item.organizer_id, "event.info_reported", link=event_link(item.id), event=item.title)


async def _organizer_reported(db: AsyncSession, item: Organizer, reason: str) -> list:
    if reason != "wrong_info":
        return []
    return await tell_members(db, item.id, "event.info_reported", link=organizer_link(item.id), event=item.name)


mod.MODERATABLE["event"] = mod.Adapter(
    Event,
    lambda e: e.title,
    lambda e: e.owner_id,
    "/account/organizers",
    "events.event_pre_approval",
    on_change=_event_changed,
    summary=lambda e: {
        "slug": e.slug,
        "url": f"/events/{e.slug}",
        "starts_at": e.starts_at,
        "timezone": e.timezone,
        "schedule": e.schedule_status,
        "organizer_id": str(e.organizer_id),
    },
    on_report=_event_reported,
)
mod.MODERATABLE["organizer"] = mod.Adapter(
    Organizer,
    lambda o: o.name,
    lambda o: o.owner_id,
    "/account/organizers",
    "events.organizer_pre_approval",
    on_change=_organizer_changed,
    summary=lambda o: {"slug": o.slug, "url": f"/organizers/{o.slug}", "verification": o.verification},
    on_report=_organizer_reported,
)


# ---------- the archive (past events) ----------


async def archive_past(db: AsyncSession, *, now: datetime | None = None) -> int:
    """Marks ended events as past (never deletes them); postponed events wait for their new date. Returns how many."""
    now = now or utcnow()
    hours = int(await get_setting(db, "events.default_duration_hours"))
    over = func.coalesce(Event.ends_at, Event.starts_at + timedelta(hours=hours))
    rows = list(
        (
            await db.execute(
                select(Event)
                .where(Event.phase == "upcoming", Event.starts_at.is_not(None), Event.schedule_status != "postponed", over < now)
                .limit(2000)
            )
        ).scalars()
    )
    for e in rows:
        e.phase, e.past_at = "past", now
        await search.unindex(db, "event", e.id)
    for oid in {e.organizer_id for e in rows}:
        await search.index(db, "organizer", oid)
    return len(rows)


def day_bounds(d: date, tz: str) -> tuple[datetime, datetime]:
    """The UTC instants of the start of day `d` and of the next day in timezone `tz`."""
    z = zone(tz)
    start = datetime.combine(d, time.min, tzinfo=z).astimezone(UTC)
    end = datetime.combine(d + timedelta(days=1), time.min, tzinfo=z).astimezone(UTC)
    return start, end
