"""The business directory: who may manage a business, how a business becomes a search document, opening hours,
duplicate detection and the membership hook.

Access to one business is resource-level: a row in business_members (owner or manager). People who aren't members
get 404, exactly as if the business didn't exist, unless they hold `directory.manage` (administrators).
"""

import re
import secrets
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import Date, Integer, String, Time, and_, cast, func, literal, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import Principal
from app.core.errors import not_found
from app.models import (
    Business,
    BusinessCategory,
    BusinessCategoryLink,
    BusinessDuplicate,
    BusinessHours,
    BusinessLocation,
    BusinessMember,
    BusinessService,
    BusinessServiceArea,
    BusinessSpecialHours,
    City,
    Country,
    Media,
    Offer,
    Region,
    Review,
    Role,
    UserRole,
)
from app.models.base import utcnow
from app.services import search
from app.services.registry import commercial_ready, get_setting
from app.services.textnorm import variants

MODES = ("physical", "online", "hybrid")
OPERATING = ("open", "temporarily_closed", "permanently_closed")
SOCIAL = ("instagram", "facebook", "telegram", "whatsapp", "linkedin", "x", "youtube", "tiktok")
OWNER, MANAGER = "owner", "manager"
LANG = re.compile(r"^[a-z]{2,3}$")
BUSINESS_ROLE = "business_owner"
RESERVED_SLUGS = frozenset({"category", "new", "similar"})  # paths of the web app under /businesses/


# ---------- access ----------


async def member_role(db: AsyncSession, business_id: uuid.UUID, user_id: uuid.UUID) -> str | None:
    return await db.scalar(select(BusinessMember.role).where(BusinessMember.business_id == business_id, BusinessMember.user_id == user_id))


async def managed(db: AsyncSession, business_id: uuid.UUID, p: Principal, *, owner_only: bool = False) -> tuple[Business, str]:
    """The business and the caller's role in it ("owner", "manager" or "admin"); 404 for anyone else, and for managers
    when `owner_only`."""
    b = await db.get(Business, business_id)
    if b is None:
        raise not_found("Business")
    role = await member_role(db, b.id, p.user.id)
    if role is None and p.can("directory.manage"):
        role = "admin"
    if role is None or (owner_only and role == MANAGER):
        raise not_found("Business")
    return b, role


async def sync_role(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Gives the business owner role (the dashboard) to anyone who owns or manages a business."""
    role_id = await db.scalar(select(Role.id).where(Role.key == BUSINESS_ROLE))
    if role_id is None:
        return
    has = await db.scalar(select(UserRole.user_id).where(UserRole.user_id == user_id, UserRole.role_id == role_id))
    if has is None:
        db.add(UserRole(user_id=user_id, role_id=role_id))


async def set_owner(db: AsyncSession, b: Business, user_id: uuid.UUID, *, added_by: uuid.UUID | None, keep_previous: bool = False) -> None:
    """Makes `user_id` the owner. The previous owner becomes a manager (`keep_previous`) or leaves."""
    prev = b.owner_id
    if prev and prev != user_id:
        row = (
            await db.execute(select(BusinessMember).where(BusinessMember.business_id == b.id, BusinessMember.user_id == prev))
        ).scalar_one_or_none()
        if row is not None:
            if keep_previous:
                row.role = MANAGER
            else:
                await db.delete(row)
    row = (
        await db.execute(select(BusinessMember).where(BusinessMember.business_id == b.id, BusinessMember.user_id == user_id))
    ).scalar_one_or_none()
    if row is None:
        db.add(BusinessMember(business_id=b.id, user_id=user_id, role=OWNER, added_by=added_by))
    else:
        row.role = OWNER
    b.owner_id = user_id
    await sync_role(db, user_id)


# ---------- values ----------


def slug_base(*names: str) -> str:
    for n in names:
        t = unicodedata.normalize("NFKD", n or "").encode("ascii", "ignore").decode().lower()
        t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:60].strip("-")
        if len(t) >= 2:
            return t
    return "business"


async def new_slug(db: AsyncSession, *names: str) -> str:
    base = slug_base(*names)
    if base in RESERVED_SLUGS:
        base = f"{base}-{secrets.token_hex(2)}"
    slug = base
    while await db.scalar(select(Business.id).where(Business.slug == slug)) is not None:
        slug = f"{base}-{secrets.token_hex(3)}"
    return slug


def phone_digits(phone: str) -> str:
    return re.sub(r"\D", "", phone or "")


def web_host(url: str) -> str:
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


async def public_media(db: AsyncSession, media_id: uuid.UUID | None) -> Media | None:
    if media_id is None:
        return None
    m = await db.get(Media, media_id)
    return m if m is not None and m.status == "published" and m.visibility == "public" and m.kind == "image" else None


async def membership(db: AsyncSession, b: Business) -> dict:
    """The business's plan (Phase 6). Paid plans exist only once configured; verification and every free listing
    feature never depend on it. The dashboard's Plan tab gets the full detail from `billing.membership`."""
    return {
        "plan": b.plan,
        "paid_available": await commercial_ready(db, "memberships"),
        "promotion_available": await commercial_ready(db, "advertising"),
    }


# ---------- hours ----------


def zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _within(t: time, opens: time, closes: time) -> bool:
    return opens <= t < closes if opens < closes else t >= opens


def open_at(weekly: list[BusinessHours], special: list[BusinessSpecialHours], local: datetime) -> bool:
    """Whether a location with these hours is open at `local` (a time in its city's timezone)."""
    today, t, dow = local.date(), local.time(), local.weekday()
    sp = [s for s in special if s.day == today]
    if sp:
        return any(not s.closed and s.opens and s.closes and _within(t, s.opens, s.closes) for s in sp)
    yesterday = (dow - 1) % 7
    for h in weekly:
        if h.weekday == dow and _within(t, h.opens, h.closes):
            return True
        # Last night's hours that run past midnight.
        if h.weekday == yesterday and h.closes <= h.opens and t < h.closes:
            return True
    return False


def open_now_ids():
    """SQL: the ids (as text) of businesses with at least one location open now, in each city's timezone. Hours for
    the date (holidays) replace the weekly hours of that day."""
    tz = func.coalesce(City.timezone, Country.default_timezone, literal("UTC"))
    local = func.timezone(tz, func.now())  # the wall-clock time in the city
    t = cast(local, Time)
    day = cast(local, Date)
    dow = cast(func.extract("isodow", local), Integer) - 1  # Monday is 0

    def within(o, c):
        return or_(and_(o < c, t >= o, t < c), and_(c <= o, t >= o))

    S, H = BusinessSpecialHours, BusinessHours
    special = select(S.id).where(S.location_id == BusinessLocation.id, S.day == day)
    special_open = special.where(S.closed.is_(False), S.opens.is_not(None), S.closes.is_not(None), within(S.opens, S.closes))
    weekly = select(H.id).where(
        H.location_id == BusinessLocation.id,
        or_(
            and_(H.weekday == dow, within(H.opens, H.closes)),
            and_(H.weekday == func.mod(dow + 6, 7), H.closes <= H.opens, t < H.closes),
        ),
    )
    return (
        select(cast(BusinessLocation.business_id, String))
        .join(City, City.id == BusinessLocation.city_id)
        .join(Country, Country.id == City.country_id)
        .where(or_(special_open.exists(), and_(~special.exists(), weekly.exists())))
    )


def hours_data(tz: str | None, weekly: list[BusinessHours], special: list[BusinessSpecialHours]) -> dict:
    """Compact hours for the search document, so result cards can say "Open now" in the visitor's browser."""
    today = datetime.now(zone(tz)).date()
    return {
        "tz": tz or "UTC",
        "weekly": [
            [h.weekday, h.opens.strftime("%H:%M"), h.closes.strftime("%H:%M")] for h in sorted(weekly, key=lambda h: (h.weekday, h.opens))
        ],
        "special": [
            [s.day.isoformat(), s.closed, s.opens.strftime("%H:%M") if s.opens else None, s.closes.strftime("%H:%M") if s.closes else None]
            for s in sorted(special, key=lambda s: s.day)
            if today - timedelta(days=1) <= s.day <= today + timedelta(days=60)
        ][:30],
    }


# ---------- reading a business ----------


@dataclass
class Place:
    location: BusinessLocation
    city: City
    country: Country
    region: Region | None


async def locations(db: AsyncSession, business_id: uuid.UUID, *, public_only: bool = False) -> list[Place]:
    stmt = (
        select(BusinessLocation, City, Country, Region)
        .join(City, City.id == BusinessLocation.city_id)
        .join(Country, Country.id == City.country_id)
        .outerjoin(Region, Region.id == City.region_id)
        .where(BusinessLocation.business_id == business_id)
        .order_by(BusinessLocation.is_primary.desc(), BusinessLocation.sort_order, BusinessLocation.created_at)
    )
    if public_only:
        stmt = stmt.where(City.enabled, Country.enabled, or_(City.region_id.is_(None), Region.enabled))
    return [Place(*r) for r in (await db.execute(stmt)).all()]


async def hours_for(db: AsyncSession, location_ids: list[uuid.UUID]) -> tuple[dict, dict]:
    weekly: dict[uuid.UUID, list[BusinessHours]] = {i: [] for i in location_ids}
    special: dict[uuid.UUID, list[BusinessSpecialHours]] = {i: [] for i in location_ids}
    if location_ids:
        for h in (await db.execute(select(BusinessHours).where(BusinessHours.location_id.in_(location_ids)))).scalars():
            weekly[h.location_id].append(h)
        for s in (await db.execute(select(BusinessSpecialHours).where(BusinessSpecialHours.location_id.in_(location_ids)))).scalars():
            special[s.location_id].append(s)
    return weekly, special


async def categories_of(
    db: AsyncSession, business_id: uuid.UUID, *, enabled_only: bool = True
) -> list[tuple[BusinessCategory, BusinessCategory | None]]:
    """(category, parent) pairs of a business, in its order; with `enabled_only`, only categories (and parents) that
    are enabled."""
    Parent = BusinessCategory.__table__.alias("parent")
    stmt = (
        select(BusinessCategory, Parent.c.id)
        .join(BusinessCategoryLink, BusinessCategoryLink.category_id == BusinessCategory.id)
        .outerjoin(Parent, Parent.c.id == BusinessCategory.parent_id)
        .where(BusinessCategoryLink.business_id == business_id)
        .order_by(BusinessCategoryLink.sort_order)
    )
    if enabled_only:
        stmt = stmt.where(BusinessCategory.enabled, or_(BusinessCategory.parent_id.is_(None), Parent.c.enabled))
    out = []
    for c, parent_id in (await db.execute(stmt)).all():
        out.append((c, await db.get(BusinessCategory, parent_id) if parent_id else None))
    return out


async def rating(db: AsyncSession, business_id: uuid.UUID) -> dict:
    """Average and count of published reviews; the average only from `directory.rating_min_reviews` reviews."""
    count, avg = (
        await db.execute(
            select(func.count(Review.id), func.avg(Review.rating)).where(Review.business_id == business_id, Review.status == "published")
        )
    ).one()
    minimum = int(await get_setting(db, "directory.rating_min_reviews"))
    shown = (count or 0) >= minimum
    return {"count": count or 0, "average": round(float(avg), 1) if shown and avg is not None else None, "minimum": minimum}


async def active_offers(db: AsyncSession, business_id: uuid.UUID) -> list[Offer]:
    now = utcnow()
    return list(
        (
            await db.execute(
                select(Offer)
                .where(Offer.business_id == business_id, Offer.status == "published", Offer.starts_at <= now, Offer.ends_at > now)
                .order_by(Offer.ends_at)
            )
        ).scalars()
    )


def is_public(b: Business) -> bool:
    return b.status == "published"


# ---------- search documents ----------


async def _load_business(db: AsyncSession, item_id: str) -> search.Document | None:
    b = await db.get(Business, uuid.UUID(item_id))
    if b is None or b.status != "published" or b.operating_status == "permanently_closed":
        return None
    places = await locations(db, b.id, public_only=True)
    primary = next((x for x in places if x.location.is_primary), places[0] if places else None)
    if primary is None:
        return None  # its place isn't public (or it has none yet)
    cats = await categories_of(db, b.id)
    services = list((await db.execute(select(BusinessService).where(BusinessService.business_id == b.id))).scalars())
    areas = list(
        (
            await db.execute(
                select(City.name_en, City.name_fa)
                .join(BusinessServiceArea, BusinessServiceArea.city_id == City.id)
                .where(BusinessServiceArea.business_id == b.id)
            )
        ).all()
    )
    weekly, special = await hours_for(db, [primary.location.id])
    r = await rating(db, b.id)
    logo = await public_media(db, b.logo_id)
    cover = await public_media(db, b.cover_id)
    offers = await active_offers(db, b.id)
    keys: list[str] = []
    for c, parent in cats:
        for k in (c.key, parent.key if parent else None):
            if k and k not in keys:
                keys.append(k)
    first = cats[0][0] if cats else None
    attrs = [f"mode:{b.mode}", f"status:{b.operating_status}"] + (["offer:active"] if offers else [])
    tz = primary.city.timezone or primary.country.default_timezone
    loc = primary.location
    lat = loc.latitude if loc.latitude is not None else (primary.city.latitude if b.mode != "online" else None)
    lng = loc.longitude if loc.longitude is not None else (primary.city.longitude if b.mode != "online" else None)
    return search.Document(
        path=f"/businesses/{b.slug}",
        # The business's own name, the same in both languages; the other script is searchable too.
        title_en=b.name,
        title_fa=b.name,
        subtitle_en=first.name_en if first else "",
        subtitle_fa=first.name_fa if first else "",
        text=[b.name_alt, b.description_en, b.description_fa, loc.address]
        + [x for c, parent in cats for x in (c.name_en, c.name_fa, parent.name_en if parent else "", parent.name_fa if parent else "")]
        + [x for s in services for x in (s.name_en, s.name_fa)]
        + [x for a in areas for x in a],
        country_id=primary.country.id,
        region_id=primary.city.region_id,
        city_id=primary.city.id,
        latitude=lat,
        longitude=lng,
        languages=list(b.languages or []),
        category_keys=keys,
        verified=b.verification == "verified",
        attributes=attrs,
        data={
            "slug": b.slug,
            "name_alt": b.name_alt,
            "logo": str(logo.id) if logo else None,
            "cover": str(cover.id) if cover else None,
            "icon": first.icon if first else "store",
            "mode": b.mode,
            "status": b.operating_status,
            "reopens_on": b.reopens_on.isoformat() if b.reopens_on else None,
            "rating": r["average"],
            "reviews": r["count"],
            "offers": len(offers),
            "hours": hours_data(tz, weekly[loc.id], special[loc.id]),
            "city_en": primary.city.name_en,
            "city_fa": primary.city.name_fa,
        },
        published_at=b.created_at,
    )


async def _all_businesses(db: AsyncSession) -> list[str]:
    return [str(i) for i in (await db.execute(select(Business.id))).scalars()]


async def _load_category(db: AsyncSession, item_id: str) -> search.Document | None:
    c = await db.get(BusinessCategory, uuid.UUID(item_id))
    if c is None or not c.enabled:
        return None
    parent = await db.get(BusinessCategory, c.parent_id) if c.parent_id else None
    if parent is not None and not parent.enabled:
        return None
    # Top-level categories first, in the administrators' order. The weight stays tiny so it never outranks a match.
    boost = -(0.001 * c.sort_order) if parent is None else -(0.1 + 0.001 * parent.sort_order + 0.0001 * c.sort_order)
    return search.Document(
        path=f"/businesses/category/{c.key}",
        title_en=c.name_en,
        title_fa=c.name_fa,
        subtitle_en=parent.name_en if parent else "",
        subtitle_fa=parent.name_fa if parent else "",
        text=[c.description_en, c.description_fa, c.key.replace("-", " ")],
        category_keys=[c.key] + ([parent.key] if parent else []),
        rank_boost=boost,
        data={"key": c.key, "icon": c.icon, "parent": parent.key if parent else None},
        published_at=c.created_at,
    )


async def _all_categories(db: AsyncSession) -> list[str]:
    return [str(i) for i in (await db.execute(select(BusinessCategory.id))).scalars()]


search.SEARCHABLE["business"] = search.Searchable("business", _load_business, _all_businesses, feature="directory")
search.SEARCHABLE["category"] = search.Searchable("category", _load_category, _all_categories, feature="directory")


async def reindex_business(db: AsyncSession, business_id: uuid.UUID) -> None:
    await db.flush()
    await search.index(db, "business", business_id)


async def reindex_category(db: AsyncSession, category_id: uuid.UUID) -> None:
    """A category and every business in it or in its subcategories (names, keys and visibility change)."""
    await db.flush()
    ids = [category_id] + list((await db.execute(select(BusinessCategory.id).where(BusinessCategory.parent_id == category_id))).scalars())
    for cid in ids:
        await search.index(db, "category", cid)
    for bid in set((await db.execute(select(BusinessCategoryLink.business_id).where(BusinessCategoryLink.category_id.in_(ids)))).scalars()):
        await search.index(db, "business", bid)


# ---------- duplicates ----------


async def find_duplicates(db: AsyncSession, b: Business) -> list[tuple[Business, list[str], float]]:
    """Other listings that look like the same business: a very similar name in the same city, the same phone, or the
    same website."""
    out: dict[uuid.UUID, tuple[Business, list[str], float]] = {}
    city_ids = list((await db.execute(select(BusinessLocation.city_id).where(BusinessLocation.business_id == b.id))).scalars())
    others = select(Business).where(Business.id != b.id, Business.status != "archived")
    if b.norm_name and city_ids:
        sim = func.similarity(Business.norm_name, b.norm_name)
        rows = (
            await db.execute(
                others.add_columns(sim)
                .join(BusinessLocation, BusinessLocation.business_id == Business.id)
                .where(BusinessLocation.city_id.in_(city_ids), sim >= 0.55)
                .distinct()
            )
        ).all()
        for o, score in rows:
            out[o.id] = (o, ["name"], float(score))
    digits = phone_digits(b.phone)
    if len(digits) >= 7:
        for o in (await db.execute(others.where(func.regexp_replace(Business.phone, r"\D", "", "g").like(f"%{digits[-9:]}")))).scalars():
            prev = out.get(o.id, (o, [], 0.0))
            out[o.id] = (o, prev[1] + ["phone"], max(prev[2], 0.9))
    host = web_host(b.website)
    if host:
        pattern = func.lower(Business.website)
        cond = or_(pattern.like(f"%://{host}%"), pattern.like(f"%://www.{host}%"))
        for o in (await db.execute(others.where(cond))).scalars():
            if web_host(o.website) == host:
                prev = out.get(o.id, (o, [], 0.0))
                out[o.id] = (o, prev[1] + ["website"], max(prev[2], 0.9))
    return sorted(out.values(), key=lambda x: -x[2])


async def flag_duplicates(db: AsyncSession, b: Business) -> int:
    """Records open duplicate flags for administrators (a pair is flagged once, whichever side changed)."""
    found = await find_duplicates(db, b)
    n = 0
    for other, reasons, score in found:
        a_id, b_id = sorted([b.id, other.id], key=str)
        row = (
            await db.execute(select(BusinessDuplicate).where(BusinessDuplicate.business_id == a_id, BusinessDuplicate.other_id == b_id))
        ).scalar_one_or_none()
        if row is None:
            db.add(BusinessDuplicate(business_id=a_id, other_id=b_id, reasons=reasons, score=score))
            n += 1
        elif row.status == "open":
            row.reasons, row.score = sorted(set(row.reasons) | set(reasons)), max(row.score, score)
    return n


def normalized_name(name: str, alt: str) -> str:
    return variants(name, alt)[:300] if (name or alt) else ""


# ---------- completeness ----------


async def completeness(db: AsyncSession, b: Business) -> dict:
    """What a complete profile has (it is what makes search work), and which parts are missing."""
    loc_ids = list((await db.execute(select(BusinessLocation.id).where(BusinessLocation.business_id == b.id))).scalars())
    has_hours = bool(loc_ids) and (await db.scalar(select(func.count(BusinessHours.id)).where(BusinessHours.location_id.in_(loc_ids)))) > 0
    gallery = await db.scalar(text("SELECT count(*) FROM business_media WHERE business_id = :b").bindparams(b=b.id))
    checks = {
        "description": bool(b.description_en.strip() and b.description_fa.strip()),
        "category": bool(
            await db.scalar(select(func.count()).select_from(BusinessCategoryLink).where(BusinessCategoryLink.business_id == b.id))
        ),
        "location": bool(loc_ids),
        "hours": has_hours or b.mode == "online",
        "contact": bool(b.phone or b.email or b.website),
        "languages": bool(b.languages),
        "logo": b.logo_id is not None,
        "photos": (gallery or 0) >= 3 or b.cover_id is not None,
        "services": bool(await db.scalar(select(func.count(BusinessService.id)).where(BusinessService.business_id == b.id))),
    }
    done = sum(checks.values())
    return {"percent": round(100 * done / len(checks)), "missing": [k for k, v in checks.items() if not v]}
