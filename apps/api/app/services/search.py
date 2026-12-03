"""Search: one index for every kind of public content, in Persian and English.

Each searchable content type registers a `Searchable` in `SEARCHABLE` (like `MODERATABLE` for moderation):
how to load one item *only if it may be public*, and how to turn it into a search document. The index
(`search_documents`) is then kept up to date by calling `index(db, kind, item_id)` whenever an item changes, in the
same transaction (for moderated content: after every status change). `reindex()` rebuilds everything.

Phase 2 registers the places: countries and cities. Phase 3 adds `business` and `category` (feature "directory",
app/services/directory.py), Phase 4 `event` and `organizer` (feature "events", app/services/events.py). A new kind:
write a loader that returns None unless the
item is `published` and its place is enabled, a `document()` function, and call `index()` from the routes that change
it. The search API, suggestions, filters, map pins, place pages and the home page sections then include it.

Ranking uses PostgreSQL only: trigram similarity (`pg_trgm`) on the normalized title and text, full-text rank on a
`simple` tsvector, an exact and prefix bonus, and an editorial weight. Sponsored results (Phase 6) are a separate list,
limited by a setting, and only items that match the same query and filters can appear in it.
"""

import math
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from sqlalchemy import Date, Float, and_, case, cast, delete, func, literal, literal_column, or_, select, true
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement

from app.models import City, Country, Region, SearchDocument
from app.models.base import utcnow
from app.services.registry import get_setting, is_enabled
from app.services.textnorm import joined, normalize, variants

Sort = Literal["relevance", "newest", "name", "date", "distance"]
SORTS: tuple[str, ...] = ("relevance", "newest", "name", "date", "distance")

# A result must be at least this similar to the query (or contain it, or match it as full text).
MATCH_THRESHOLD = 0.45


@dataclass
class Document:
    """What a content type gives the index for one public item."""

    path: str
    title_en: str
    title_fa: str
    subtitle_en: str = ""
    subtitle_fa: str = ""
    text: list[str] = field(default_factory=list)  # further words to be found by (descriptions, keywords, aliases)
    country_id: uuid.UUID | None = None
    region_id: uuid.UUID | None = None
    city_id: uuid.UUID | None = None
    latitude: Decimal | float | None = None
    longitude: Decimal | float | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    languages: list[str] = field(default_factory=list)
    category_keys: list[str] = field(default_factory=list)
    attributes: list[str] = field(default_factory=list)  # kind-specific filter facts, "name:value"
    verified: bool = False
    rank_boost: float = 0.0
    data: dict = field(default_factory=dict)
    published_at: datetime | None = None


@dataclass(frozen=True)
class Searchable:
    kind: str
    # Returns the item's document, or None when it isn't public (not published, or its place is disabled).
    load: Callable[[AsyncSession, str], Awaitable[Document | None]]
    # Every item id that might be public, for a full rebuild.
    all_ids: Callable[[AsyncSession], Awaitable[list[str]]]
    # The feature switch that must be on for this kind to be searchable (None: always).
    feature: str | None = None
    # Has a date (events): enables the date filter and the "date" sort.
    dated: bool = False


# ---------- places ----------


def visible_cities():
    """Enabled cities whose country is enabled and whose region (if any) is enabled. Use this everywhere places are
    shown to the public."""
    return (
        select(City)
        .join(Country, Country.id == City.country_id)
        .outerjoin(Region, Region.id == City.region_id)
        .where(City.enabled, Country.enabled, or_(City.region_id.is_(None), Region.enabled))
    )


async def _load_city(db: AsyncSession, item_id: str) -> Document | None:
    row = (
        await db.execute(
            select(City, Country, Region)
            .join(Country, Country.id == City.country_id)
            .outerjoin(Region, Region.id == City.region_id)
            .where(City.id == uuid.UUID(item_id), City.enabled, Country.enabled, or_(City.region_id.is_(None), Region.enabled))
        )
    ).first()
    if row is None:
        return None
    city, country, region = row
    where_en = ", ".join(x for x in (region.name_en if region else "", country.name_en) if x)
    where_fa = "، ".join(x for x in (region.name_fa if region else "", country.name_fa) if x)
    return Document(
        path=f"/places/{country.code.lower()}/{city.slug}",
        title_en=city.name_en,
        title_fa=city.name_fa,
        subtitle_en=where_en,
        subtitle_fa=where_fa,
        text=[city.slug.replace("-", " "), country.name_en, country.name_fa, country.code]
        + ([region.name_en, region.name_fa] if region else []),
        country_id=country.id,
        region_id=city.region_id,
        city_id=city.id,
        latitude=city.latitude,
        longitude=city.longitude,
        rank_boost=0.0,
        data={"country_code": country.code, "slug": city.slug, "timezone": city.timezone},
        published_at=city.created_at,
    )


async def _all_cities(db: AsyncSession) -> list[str]:
    return [str(i) for i in (await db.execute(select(City.id))).scalars()]


async def _load_country(db: AsyncSession, item_id: str) -> Document | None:
    c = (await db.execute(select(Country).where(Country.id == uuid.UUID(item_id), Country.enabled))).scalar_one_or_none()
    if c is None:
        return None
    return Document(
        path=f"/places/{c.code.lower()}",
        title_en=c.name_en,
        title_fa=c.name_fa,
        text=[c.code],
        country_id=c.id,
        data={"country_code": c.code},
        published_at=c.created_at,
    )


async def _all_countries(db: AsyncSession) -> list[str]:
    return [str(i) for i in (await db.execute(select(Country.id))).scalars()]


SEARCHABLE: dict[str, Searchable] = {
    "city": Searchable("city", _load_city, _all_cities),
    "country": Searchable("country", _load_country, _all_countries),
}
PLACE_KINDS = ("city", "country")

# Phase 6 adds sources of paid placements here: async (db, kinds, country_id, city_id) -> [(kind, item_id), ...].
# Whatever they return is shown only if it also matches the visitor's query and filters.
SPONSORED_SOURCES: list[Callable[..., Awaitable[list[tuple[str, str]]]]] = []
# Called with the sponsored or featured items about to be shown (Phase 6 counts impressions and adds campaign ids).
SHOWN_HOOKS: list[Callable[..., Awaitable[None]]] = []


# ---------- keeping the index up to date ----------


async def index(db: AsyncSession, kind: str, item_id: str | uuid.UUID) -> bool:
    """Adds, updates or removes one item's document. Call it in the transaction that changed the item.
    Returns whether the item is now in the index."""
    s = SEARCHABLE[kind]
    item_id = str(item_id)
    doc = await s.load(db, item_id)
    if doc is None:
        await db.execute(delete(SearchDocument).where(SearchDocument.kind == kind, SearchDocument.item_id == item_id))
        return False
    title = variants(doc.title_en, doc.title_fa)
    values = {
        "kind": kind,
        "item_id": item_id,
        "title_en": doc.title_en[:300],
        "title_fa": doc.title_fa[:300],
        "subtitle_en": doc.subtitle_en[:300],
        "subtitle_fa": doc.subtitle_fa[:300],
        "path": doc.path,
        "norm_title": title[:1200],
        "norm_text": " ".join(x for x in (title, variants(doc.subtitle_en, doc.subtitle_fa, *doc.text)) if x)[:8000],
        "country_id": doc.country_id,
        "region_id": doc.region_id,
        "city_id": doc.city_id,
        "latitude": doc.latitude,
        "longitude": doc.longitude,
        "starts_at": doc.starts_at,
        "ends_at": doc.ends_at,
        "languages": doc.languages,
        "category_keys": doc.category_keys,
        "attributes": doc.attributes,
        "verified": doc.verified,
        "rank_boost": doc.rank_boost,
        "data": doc.data,
        "published_at": doc.published_at or utcnow(),
        "updated_at": utcnow(),
    }
    stmt = insert(SearchDocument).values(id=uuid.uuid4(), **values)
    await db.execute(stmt.on_conflict_do_update(constraint="uq_search_documents_kind_item", set_=values))
    return True


async def unindex(db: AsyncSession, kind: str, item_id: str | uuid.UUID) -> None:
    await db.execute(delete(SearchDocument).where(SearchDocument.kind == kind, SearchDocument.item_id == str(item_id)))


async def index_places(
    db: AsyncSession, *, country_id: uuid.UUID | None = None, region_id: uuid.UUID | None = None, city_id: uuid.UUID | None = None
) -> None:
    """Reindexes a place and everything under it (a country's or region's switch changes whether its cities are
    public)."""
    await db.flush()
    if country_id is not None:
        await index(db, "country", country_id)
        for cid in (await db.execute(select(City.id).where(City.country_id == country_id))).scalars():
            await index(db, "city", cid)
    if region_id is not None:
        for cid in (await db.execute(select(City.id).where(City.region_id == region_id))).scalars():
            await index(db, "city", cid)
    if city_id is not None:
        await index(db, "city", city_id)
    # Content in those places (businesses, Phase 3; events, Phase 4) appears or disappears with them.
    cities = select(City.id)
    if country_id is not None:
        cities = cities.where(City.country_id == country_id)
    elif region_id is not None:
        cities = cities.where(City.region_id == region_id)
    elif city_id is not None:
        cities = cities.where(City.id == city_id)
    else:
        return
    city_ids = list((await db.execute(cities)).scalars())
    if "business" in SEARCHABLE:
        from app.models import BusinessLocation

        stmt = select(BusinessLocation.business_id).where(BusinessLocation.city_id.in_(city_ids or [uuid.uuid4()]))
        for bid in set((await db.execute(stmt)).scalars()):
            await index(db, "business", bid)
    if "event" in SEARCHABLE and city_ids:
        from app.services.events import index_places as index_event_places

        await index_event_places(db, city_ids)


async def reindex(db: AsyncSession, kind: str | None = None) -> dict[str, int]:
    """Rebuilds the index for one kind or all of them; removes documents of kinds that no longer exist."""
    kinds = [kind] if kind else list(SEARCHABLE)
    if kind is None:
        await db.execute(delete(SearchDocument).where(SearchDocument.kind.not_in(list(SEARCHABLE))))
    counts: dict[str, int] = {}
    for k in kinds:
        ids = await SEARCHABLE[k].all_ids(db)
        kept = 0
        for i in ids:
            kept += await index(db, k, i)
        await db.execute(delete(SearchDocument).where(SearchDocument.kind == k, SearchDocument.item_id.not_in(ids or [""])))
        counts[k] = kept
    return counts


# ---------- querying ----------


def distance_km(lat: float, lng: float) -> ColumnElement:
    """Great-circle distance from (lat, lng) to each document, in kilometres (null without coordinates)."""
    d = SearchDocument
    rlat, rlng = math.radians(lat), math.radians(lng)
    dlat = func.radians(d.latitude.cast(Float))
    dlng = func.radians(d.longitude.cast(Float))
    cosine = func.cos(rlat) * func.cos(dlat) * func.cos(dlng - rlng) + func.sin(rlat) * func.sin(dlat)
    return 6371.0 * func.acos(func.least(1.0, func.greatest(-1.0, cosine)))


@dataclass
class Filters:
    q: str = ""
    kinds: list[str] = field(default_factory=list)
    country_id: uuid.UUID | None = None
    region_id: uuid.UUID | None = None
    city_id: uuid.UUID | None = None
    date_from: date | None = None
    date_to: date | None = None
    languages: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    verified: bool | None = None
    # Any of these "name:value" facts (businesses: "mode:online", "offer:active").
    attributes: list[str] = field(default_factory=list)
    # All of these facts.
    required_attributes: list[str] = field(default_factory=list)
    # Businesses with a location open right now.
    open_now: bool = False
    lat: float | None = None
    lng: float | None = None
    radius_km: float | None = None


async def active_kinds(db: AsyncSession, country_code: str | None = None) -> list[str]:
    """Kinds that may be searched now: registered, and their feature switch (if any) is on."""
    out = []
    for k, s in SEARCHABLE.items():
        if s.feature is None or await is_enabled(db, s.feature, country_code):
            out.append(k)
    return out


def visible_documents() -> ColumnElement:
    """Second guard, besides the index hooks: a document is shown only while its places are public."""
    d = SearchDocument
    country_ok = or_(d.country_id.is_(None), select(Country.id).where(Country.id == d.country_id, Country.enabled).exists())
    region_ok = or_(d.region_id.is_(None), select(Region.id).where(Region.id == d.region_id, Region.enabled).exists())
    city_ok = or_(d.city_id.is_(None), select(City.id).where(City.id == d.city_id, City.enabled).exists())
    return and_(country_ok, region_ok, city_ok)


def _match(q: str) -> tuple[ColumnElement, ColumnElement]:
    """(condition, score) for a normalized query."""
    d = SearchDocument
    q1, q2 = normalize(q), joined(q)
    title_sim = func.greatest(func.word_similarity(q1, d.norm_title), func.word_similarity(q2, d.norm_title))
    text_sim = func.greatest(func.word_similarity(q1, d.norm_text), func.word_similarity(q2, d.norm_text))
    tsq = func.plainto_tsquery(literal_column("'simple'::regconfig"), q1)
    fts = d.tsv.op("@@")(tsq)
    contains = or_(d.norm_text.contains(q1, autoescape=True), d.norm_text.contains(q2, autoescape=True))
    exact = or_(d.norm_title == q1, d.norm_title.startswith(q1 + " ", autoescape=True), d.norm_title.endswith(" " + q1, autoescape=True))
    prefix = or_(d.norm_title.startswith(q1, autoescape=True), d.norm_title.contains(" " + q1, autoescape=True))
    cond = or_(contains, fts, text_sim >= MATCH_THRESHOLD)
    score = (
        title_sim * 3.0
        + text_sim
        + func.ts_rank(d.tsv, tsq)
        + case((exact, 2.0), else_=0.0)
        + case((prefix, 1.0), else_=0.0)
        + d.rank_boost
    )
    return cond, score


def _where(f: Filters, kinds: list[str]) -> list[ColumnElement]:
    d = SearchDocument
    conds: list[ColumnElement] = [d.kind.in_(kinds or [""]), visible_documents()]
    if f.country_id:
        conds.append(d.country_id == f.country_id)
    if f.region_id:
        conds.append(d.region_id == f.region_id)
    if f.city_id:
        conds.append(d.city_id == f.city_id)
    if f.date_from or f.date_to:
        # Days are the item's own local days (an event's city's timezone, `data.tz`), not the server's.
        conds.append(d.starts_at.is_not(None))
        tz = func.coalesce(d.data["tz"].astext, literal("UTC"))
        if f.date_from:
            # Ongoing events still count: they end on or after the first day.
            conds.append(cast(func.timezone(tz, func.coalesce(d.ends_at, d.starts_at)), Date) >= f.date_from)
        if f.date_to:
            conds.append(cast(func.timezone(tz, d.starts_at), Date) <= f.date_to)
    if f.languages:
        conds.append(d.languages.overlap(f.languages))
    if f.categories:
        conds.append(d.category_keys.overlap(f.categories))
    if f.verified is not None:
        conds.append(d.verified.is_(f.verified))
    if f.attributes:
        conds.append(d.attributes.overlap(f.attributes))
    if f.required_attributes:
        conds.append(d.attributes.contains(f.required_attributes))
    if f.open_now:
        from app.services.directory import open_now_ids  # the directory registers itself here; imported lazily

        conds.append(and_(d.kind == "business", d.item_id.in_(open_now_ids())))
    if f.lat is not None and f.lng is not None and f.radius_km:
        conds.append(d.latitude.is_not(None))
        conds.append(distance_km(f.lat, f.lng) <= f.radius_km)
    return conds


def doc_out(d: SearchDocument, distance: float | None = None, sponsored: bool = False) -> dict:
    return {
        "kind": d.kind,
        "id": d.item_id,
        "title_en": d.title_en,
        "title_fa": d.title_fa,
        "subtitle_en": d.subtitle_en,
        "subtitle_fa": d.subtitle_fa,
        "path": d.path,
        "latitude": float(d.latitude) if d.latitude is not None else None,
        "longitude": float(d.longitude) if d.longitude is not None else None,
        "starts_at": d.starts_at,
        "ends_at": d.ends_at,
        "languages": d.languages or [],
        "categories": d.category_keys or [],
        "attributes": d.attributes or [],
        "verified": d.verified,
        "data": d.data or {},
        "distance_km": round(distance, 1) if distance is not None else None,
        "sponsored": sponsored,
    }


async def search(
    db: AsyncSession,
    f: Filters,
    *,
    sort: Sort = "relevance",
    locale: str = "en",
    page: int = 1,
    size: int = 20,
    country_code: str | None = None,
) -> dict:
    d = SearchDocument
    allowed = await active_kinds(db, country_code)
    # Asking only for kinds that aren't available (businesses before Phase 3) finds nothing, rather than everything.
    kinds = [k for k in f.kinds if k in allowed] if f.kinds else allowed
    conds = _where(f, kinds)
    q = normalize(f.q)
    score: ColumnElement = d.rank_boost
    if q:
        cond, score = _match(f.q)
        conds.append(cond)
    near = f.lat is not None and f.lng is not None
    dist = distance_km(f.lat, f.lng) if near else literal(None, type_=Float)

    title = d.title_fa if locale == "fa" else d.title_en
    other = d.title_en if locale == "fa" else d.title_fa
    by_name = func.coalesce(func.nullif(title, ""), other)
    if sort == "distance" and not near:
        sort = "relevance"
    order = {
        "relevance": [score.desc(), d.published_at.desc()],
        "newest": [d.published_at.desc()],
        "name": [by_name.asc()],
        "date": [d.starts_at.asc().nulls_last()],
        "distance": [dist.asc().nulls_last()],
    }[sort] + [d.id]

    total = await db.scalar(select(func.count()).select_from(d).where(*conds))
    rows = (await db.execute(select(d, dist.label("distance")).where(*conds).order_by(*order).offset((page - 1) * size).limit(size))).all()
    results = [doc_out(r[0], r[1]) for r in rows]

    # How many results each kind would have, for the type filter.
    facet_conds = _where(Filters(**{**f.__dict__, "kinds": []}), allowed)
    if q:
        facet_conds.append(_match(f.q)[0])
    facets = dict((await db.execute(select(d.kind, func.count()).where(*facet_conds).group_by(d.kind))).all())

    return {
        "results": results,
        "sponsored": await sponsored(db, conds, dist, kinds, f),
        "total": total or 0,
        "page": page,
        "size": size,
        "sort": sort,
        "kinds": allowed,
        "facets": {k: facets.get(k, 0) for k in allowed},
    }


async def sponsored(db: AsyncSession, conds: list[ColumnElement], dist: ColumnElement, kinds: list[str], f: Filters) -> list[dict]:
    """Paid placements that also match the query and filters, at most `search.sponsored_per_page`. Always empty
    until Phase 6 registers a source; never mixed into the ranked results."""
    if not SPONSORED_SOURCES:
        return []
    limit = int(await get_setting(db, "search.sponsored_per_page"))
    if limit <= 0:
        return []
    wanted: list[tuple[str, str]] = []
    for source in SPONSORED_SOURCES:
        wanted += await source(db, kinds, f.country_id, f.city_id, filters=f)
    if not wanted:
        return []
    d = SearchDocument
    pairs = or_(*[and_(d.kind == k, d.item_id == i) for k, i in wanted])
    rows = (await db.execute(select(d, dist).where(*conds, pairs))).all()
    order = {p: i for i, p in enumerate(dict.fromkeys(wanted))}
    rows = sorted(rows, key=lambda r: order.get((r[0].kind, r[0].item_id), len(order)))[:limit]
    items = [doc_out(r[0], r[1], sponsored=True) for r in rows]
    for hook in SHOWN_HOOKS:
        await hook(db, items)
    return items


async def suggest(
    db: AsyncSession, q: str, *, country_id=None, city_id=None, limit: int = 8, country_code: str | None = None
) -> list[dict]:
    """Titles that start like, or look like, what is being typed. Places in the chosen country come first."""
    q1, q2 = normalize(q), joined(q)
    if not q1:
        return []
    d = SearchDocument
    kinds = await active_kinds(db, country_code)
    sim = func.greatest(func.word_similarity(q1, d.norm_title), func.word_similarity(q2, d.norm_title))
    starts = or_(
        d.norm_title.startswith(q1, autoescape=True),
        d.norm_title.contains(" " + q1, autoescape=True),
        d.norm_title.startswith(q2, autoescape=True),
    )
    local = true()
    if city_id:
        local = d.city_id == city_id
    elif country_id:
        local = d.country_id == country_id
    rows = (
        await db.execute(
            select(d)
            .where(d.kind.in_(kinds or [""]), visible_documents(), or_(starts, sim >= 0.5))
            .order_by(case((starts, 0), else_=1), case((local, 0), else_=1), sim.desc(), d.rank_boost.desc(), d.title_en)
            .limit(limit)
        )
    ).scalars()
    return [
        {
            "kind": x.kind,
            "id": x.item_id,
            "title_en": x.title_en,
            "title_fa": x.title_fa,
            "subtitle_en": x.subtitle_en,
            "subtitle_fa": x.subtitle_fa,
            "path": x.path,
        }
        for x in rows
    ]
