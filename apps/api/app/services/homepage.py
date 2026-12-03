"""The public home page: which sections exist (in code), and which are on and in what order (rows administrators
change). Sections show only real content: a section whose content kind isn't registered yet (businesses arrive in
Phase 3, events in Phase 4) reports `available: false` and the web app shows an empty state.

The web app names every section `home.section.<key>` in both languages (`npm run i18n` checks).
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import City, Country, HomepageCity, HomepageSection, Region, SearchDocument
from app.services.registry import is_enabled
from app.services.search import PLACE_KINDS, SEARCHABLE, doc_out, visible_cities, visible_documents


@dataclass(frozen=True)
class Section:
    key: str
    # Where the items come from: a SEARCHABLE kind, "cities", or None (a call to action).
    source: str | None = None
    # "recent" (newest first), "upcoming" (events from now on), "featured" (paid or editorial placement, Phase 6),
    # "all" (e.g. categories in their order).
    order: str = "recent"
    # The feature switch the section belongs to; while it is off, a call to action shows "coming soon".
    feature: str | None = None
    # Always shown, first; can't be switched off or moved.
    fixed: bool = False


SECTIONS: tuple[Section, ...] = (
    Section("places", fixed=True),
    Section("categories", "category", "all", "directory"),
    Section("featured_businesses", "business", "featured", "directory"),
    Section("recent_businesses", "business", "recent", "directory"),
    Section("upcoming_events", "event", "upcoming", "events"),
    Section("featured_events", "event", "featured", "events"),
    Section("popular_cities", "cities"),
    Section("register_business", None, "", "directory"),
    Section("publish_event", None, "", "events"),
)
SECTIONS_BY_KEY = {s.key: s for s in SECTIONS}

# Providers of featured (paid) items: async (db, kind, country_id, city_id, limit) -> [doc ids], or None while the
# paid placement isn't available. Registered by app/services/promotions.py (Phase 6).
FEATURED_SOURCES: dict[str, object] = {}

ITEMS_PER_SECTION = 8
CITIES_LIMIT = 12


async def sync_sections(db: AsyncSession) -> None:
    """Adds rows for new sections (on, at the end); called by the seed."""
    have = {r.key: r for r in (await db.execute(select(HomepageSection))).scalars()}
    last = max((r.sort_order for r in have.values()), default=-1)
    for s in SECTIONS:
        if s.key not in have:
            last += 1
            db.add(HomepageSection(key=s.key, enabled=True, sort_order=last))


async def sections_state(db: AsyncSession) -> list[dict]:
    rows = {r.key: r for r in (await db.execute(select(HomepageSection))).scalars()}
    out = []
    for i, s in enumerate(SECTIONS):
        r = rows.get(s.key)
        out.append(
            {
                "key": s.key,
                "fixed": s.fixed,
                "feature": s.feature,
                "enabled": True if s.fixed else (r.enabled if r else True),
                "sort_order": -1 if s.fixed else (r.sort_order if r else i),
                "updated_at": r.updated_at if r else None,
            }
        )
    return sorted(out, key=lambda x: (x["sort_order"], x["key"]))


def city_out(city: City, country: Country, region: Region | None = None) -> dict:
    return {
        "id": city.id,
        "slug": city.slug,
        "name_en": city.name_en,
        "name_fa": city.name_fa,
        "country_code": country.code,
        "country_name_en": country.name_en,
        "country_name_fa": country.name_fa,
        "region_name_en": region.name_en if region else None,
        "region_name_fa": region.name_fa if region else None,
        "timezone": city.timezone,
        "latitude": float(city.latitude) if city.latitude is not None else None,
        "longitude": float(city.longitude) if city.longitude is not None else None,
    }


async def popular_cities(db: AsyncSession, country_id: uuid.UUID | None = None, limit: int = CITIES_LIMIT) -> list[dict]:
    """Administrators' choice first, in their order; then the cities with the most published content (once there is
    any). Only public cities, and only in `country_id` when given."""
    base = visible_cities().add_columns(Country, Region)
    if country_id:
        base = base.where(City.country_id == country_id)
    picked = (await db.execute(base.join(HomepageCity, HomepageCity.city_id == City.id).order_by(HomepageCity.sort_order))).all()
    out = [city_out(c, co, r) for c, co, r in picked]
    seen = {c["id"] for c in out}
    if len(out) < limit:
        counts = (
            select(SearchDocument.city_id, func.count().label("n"))
            .where(SearchDocument.kind.not_in(PLACE_KINDS), SearchDocument.city_id.is_not(None), visible_documents())
            .group_by(SearchDocument.city_id)
            .subquery()
        )
        ranked = (await db.execute(base.join(counts, counts.c.city_id == City.id).order_by(counts.c.n.desc(), City.name_en))).all()
        for c, co, r in ranked:
            if c.id not in seen and len(out) < limit:
                out.append(city_out(c, co, r))
                seen.add(c.id)
    return out[:limit]


async def section_items(
    db: AsyncSession, s: Section, *, country_id: uuid.UUID | None, city_id: uuid.UUID | None, country_code: str | None
) -> tuple[bool, list[dict]]:
    """(available, items) for a content section. Not available: the kind isn't built yet or its feature is off."""
    if s.source == "cities":
        return True, await popular_cities(db, country_id)
    if s.source is None:
        return (s.feature is None or await is_enabled(db, s.feature, country_code)), []
    kind = SEARCHABLE.get(s.source)
    if kind is None or (kind.feature and not await is_enabled(db, kind.feature, country_code)):
        return False, []
    d = SearchDocument
    stmt = select(d).where(d.kind == s.source, visible_documents())
    if city_id:
        stmt = stmt.where(d.city_id == city_id)
    elif country_id:
        stmt = stmt.where(d.country_id == country_id)
    if s.order == "featured":
        source = FEATURED_SOURCES.get(s.source)
        if source is None:
            return False, []
        ids = await source(db, s.source, country_id, city_id, ITEMS_PER_SECTION)  # type: ignore[operator]
        if ids is None:
            return False, []
        rows = (await db.execute(stmt.where(d.item_id.in_(ids or [""])))).scalars().all()
        order = {i: n for n, i in enumerate(ids)}
        items = [doc_out(x, sponsored=True) for x in sorted(rows, key=lambda x: order.get(x.item_id, len(order)))[:ITEMS_PER_SECTION]]
        from app.services.search import SHOWN_HOOKS  # noqa: PLC0415

        for hook in SHOWN_HOOKS:
            await hook(db, items)
        return True, items
    elif s.order == "upcoming":
        stmt = stmt.where(func.coalesce(d.ends_at, d.starts_at) >= datetime.now(UTC)).order_by(d.starts_at)
    elif s.order == "all":
        stmt = stmt.order_by(d.rank_boost.desc(), d.title_en)
    else:
        stmt = stmt.order_by(d.published_at.desc())
    rows = (await db.execute(stmt.limit(ITEMS_PER_SECTION))).scalars()
    return True, [doc_out(x) for x in rows]
