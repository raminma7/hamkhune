"""Public discovery: search, suggestions, the home page, map pins and the sitemap; and the administration of the home
page and the search index. Everything public here shows only published content in enabled places."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from app.core import ratelimit
from app.core.config import LOCALES, get_settings
from app.core.deps import Db, MaybePrincipal, Principal, client_ip, require
from app.core.errors import ApiError
from app.models import City, Country, HomepageCity, HomepageSection, Region, SearchDocument
from app.models.base import utcnow
from app.services import analytics as an
from app.services import search as s
from app.services.audit import audit
from app.services.homepage import SECTIONS, SECTIONS_BY_KEY, popular_cities, section_items, sections_state

public = APIRouter(tags=["discover"])
admin = APIRouter(prefix="/admin", tags=["admin-discover"])

CODE2 = r"^[A-Za-z]{2}$"
Q = Annotated[str, Query(max_length=120)]


async def _place(db, country: str | None, city: uuid.UUID | None, region: uuid.UUID | None = None):
    """Resolves the place filters to public rows; an unknown or disabled place is a 404 (place_not_found)."""
    co = ci = None
    if country:
        co = (await db.execute(select(Country).where(Country.code == country.upper(), Country.enabled))).scalar_one_or_none()
        if co is None:
            raise ApiError(404, "place_not_found", "This place isn't available.", field="country")
    if region:
        r = (await db.execute(select(Region).where(Region.id == region, Region.enabled))).scalar_one_or_none()
        if r is None or (co and r.country_id != co.id):
            raise ApiError(404, "place_not_found", "This place isn't available.", field="region")
    if city:
        ci = (await db.execute(s.visible_cities().where(City.id == city))).scalar_one_or_none()
        if ci is None or (co and ci.country_id != co.id):
            raise ApiError(404, "place_not_found", "This place isn't available.", field="city")
        if co is None:
            co = await db.get(Country, ci.country_id)
    return co, ci


# A business that works both ways counts for both "in person" and "online".
MODES = {"physical": ["mode:physical", "mode:hybrid"], "online": ["mode:online", "mode:hybrid"], "hybrid": ["mode:hybrid"]}


def _attributes(mode: list[str]) -> list[str]:
    out: list[str] = []
    for m in mode:
        if m not in MODES:
            raise ApiError(422, "invalid_input", "Unknown business type.", field="mode")
        out += [a for a in MODES[m] if a not in out]
    return out


async def _limit(request: Request) -> None:
    await ratelimit.hit(f"search:{client_ip(request)}", get_settings().rl_search)


# ---------- search ----------


@public.get("/search")
async def search(
    request: Request,
    db: Db,
    p: MaybePrincipal,
    q: Q = "",
    kind: Annotated[list[str], Query(max_length=10)] = [],  # noqa: B006 - FastAPI query lists
    country: Annotated[str | None, Query(pattern=CODE2)] = None,
    region: uuid.UUID | None = None,
    city: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    lang: Annotated[list[str], Query(max_length=10)] = [],  # noqa: B006
    category: Annotated[list[str], Query(max_length=20)] = [],  # noqa: B006
    verified: bool | None = None,
    mode: Annotated[list[str], Query(max_length=3)] = [],  # noqa: B006 - businesses: physical | online | hybrid
    open_now: bool = False,
    offers: bool = False,
    price: Annotated[str | None, Query(pattern="^(free|paid)$")] = None,  # events
    collection: Annotated[str | None, Query(max_length=80, pattern=r"^[a-z0-9-]+$")] = None,  # events: a seasonal collection
    lat: Annotated[float | None, Query(ge=-90, le=90)] = None,
    lng: Annotated[float | None, Query(ge=-180, le=180)] = None,
    radius_km: Annotated[float | None, Query(gt=0, le=1000)] = None,
    sort: Annotated[str, Query(pattern="^(" + "|".join(s.SORTS) + ")$")] = "relevance",
    locale: Annotated[str, Query(pattern="^(fa|en)$")] = "en",
    page: Annotated[int, Query(ge=1, le=500)] = 1,
    size: Annotated[int, Query(ge=1, le=50)] = 20,
    track: bool = False,  # the search page asks to be counted; samples and widgets don't
):
    await _limit(request)
    if date_from and date_to and date_to < date_from:
        raise ApiError(422, "invalid_input", "The end date is before the start date.", field="date_to")
    if (lat is None) != (lng is None):
        raise ApiError(422, "invalid_input", "Give both latitude and longitude.", field="lat")
    co, ci = await _place(db, country, city, region)
    f = s.Filters(
        q=q.strip(),
        kinds=[k[:32] for k in kind if k],
        country_id=co.id if co else None,
        region_id=region,
        city_id=ci.id if ci else None,
        date_from=date_from,
        date_to=date_to,
        languages=[x[:8] for x in lang if x],
        categories=[x[:64] for x in category if x],
        verified=verified,
        attributes=_attributes(mode),
        required_attributes=(["offer:active"] if offers else [])
        + ([f"price:{price}"] if price else [])
        + ([f"collection:{collection}"] if collection else []),
        open_now=open_now,
        lat=lat,
        lng=lng,
        radius_km=radius_km,
    )
    out = await s.search(db, f, sort=sort, locale=locale, page=page, size=size, country_code=co.code if co else None)  # type: ignore[arg-type]
    # Analytics (Phase 9): one search, its listed businesses and events, and an id for result clicks (not linked to
    # anyone). None when the request isn't counted (not the search page, Do Not Track, bots, staff, opted out, later
    # pages).
    out["sid"] = (
        await an.record_search(db, request, p, q=q, page=page, city_id=ci.id if ci else None, results=out["results"], total=out["total"])
        if track
        else None
    )
    return out


class SearchClickIn(BaseModel):
    sid: str = Field(min_length=8, max_length=40, pattern=r"^[A-Za-z0-9_\-]+$")
    kind: str = Field(max_length=32)
    id: uuid.UUID


@public.post("/search/click", status_code=204)
async def search_click(body: SearchClickIn, request: Request, db: Db, p: MaybePrincipal):
    """A click on a search result, for search conversion and the item's 'clicks from search'. Never an error for the
    visitor; rate-limited like the other beacons."""
    try:
        await ratelimit.hit(f"track:{client_ip(request)}:search:{body.sid}", get_settings().rl_track)
    except ApiError:
        return None
    await an.record_search_click(db, request, p, sid=body.sid, kind=body.kind, item_id=body.id)
    return None


@public.get("/search/suggest")
async def suggest(
    request: Request,
    db: Db,
    q: Q = "",
    country: Annotated[str | None, Query(pattern=CODE2)] = None,
    city: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=10)] = 8,
):
    await _limit(request)
    co, ci = await _place(db, country, city)
    items = await s.suggest(
        db, q, country_id=co.id if co else None, city_id=ci.id if ci else None, limit=limit, country_code=co.code if co else None
    )
    return {"items": items}


# ---------- home page, map, sitemap ----------


@public.get("/discover/home")
async def home(db: Db, country: Annotated[str | None, Query(pattern=CODE2)] = None, city: uuid.UUID | None = None):
    """The home page's sections, on and in the administrators' order, for the visitor's chosen place (if any)."""
    co, ci = await _place(db, country, city)
    out = []
    for row in await sections_state(db):
        if not row["enabled"]:
            continue
        sec = SECTIONS_BY_KEY[row["key"]]
        available, items = await section_items(
            db, sec, country_id=co.id if co else None, city_id=ci.id if ci else None, country_code=co.code if co else None
        )
        out.append({"key": sec.key, "feature": sec.feature, "available": available, "items": items})
    return {
        "country": {"code": co.code, "name_en": co.name_en, "name_fa": co.name_fa} if co else None,
        "city": {"id": ci.id, "slug": ci.slug, "name_en": ci.name_en, "name_fa": ci.name_fa} if ci else None,
        "sections": out,
    }


@public.get("/discover/map")
async def map_pins(
    db: Db,
    country: Annotated[str | None, Query(pattern=CODE2)] = None,
    city: uuid.UUID | None = None,
    kind: Annotated[list[str], Query(max_length=10)] = [],  # noqa: B006
):
    """Pins for the map: public items that have coordinates (cities now; businesses and events later)."""
    co, ci = await _place(db, country, city)
    kinds = await s.active_kinds(db, co.code if co else None)
    if kind:
        kinds = [k for k in kinds if k in kind]
    d = SearchDocument
    stmt = select(d).where(d.kind.in_(kinds or [""]), s.visible_documents(), d.latitude.is_not(None), d.longitude.is_not(None))
    if ci:
        # Around a city: its own pin and everything in it.
        stmt = stmt.where(d.city_id == ci.id)
    elif co:
        stmt = stmt.where(d.country_id == co.id)
    rows = (await db.execute(stmt.order_by(d.kind, d.title_en).limit(1000))).scalars()
    center = None
    if ci and ci.latitude is not None and ci.longitude is not None:
        center = {"latitude": float(ci.latitude), "longitude": float(ci.longitude), "zoom": 11}
    return {"center": center, "pins": [s.doc_out(x) for x in rows]}


@public.get("/discover/sitemap")
async def sitemap(db: Db):
    """Public places for the sitemap, with when each last changed."""
    countries = (await db.execute(select(Country).where(Country.enabled).order_by(Country.code))).scalars()
    cities = (await db.execute(s.visible_cities().add_columns(Country.code).order_by(Country.code, City.slug))).all()
    docs = (
        await db.execute(
            select(SearchDocument.kind, SearchDocument.path, SearchDocument.updated_at)
            .where(SearchDocument.kind.in_([k for k in await s.active_kinds(db) if k not in s.PLACE_KINDS]), s.visible_documents())
            .order_by(SearchDocument.kind, SearchDocument.path)
            .limit(40000)
        )
    ).all()
    return {
        "locales": list(LOCALES),
        "pages": [{"kind": k, "path": p, "updated_at": u} for k, p, u in docs],
        "countries": [{"code": c.code, "updated_at": c.updated_at} for c in countries],
        "cities": [{"country_code": code, "slug": c.slug, "updated_at": c.updated_at} for c, code in cities],
    }


# ---------- administration ----------


@admin.get("/homepage")
async def get_homepage(db: Db, p: Principal = require("homepage.manage")):
    picked = (
        await db.execute(
            select(City, Country, HomepageCity.sort_order)
            .join(HomepageCity, HomepageCity.city_id == City.id)
            .join(Country, Country.id == City.country_id)
            .order_by(HomepageCity.sort_order)
        )
    ).all()
    public_ids = {c["id"] for c in await popular_cities(db, limit=1000)}
    return {
        "sections": await sections_state(db),
        "cities": [
            {
                "id": c.id,
                "slug": c.slug,
                "name_en": c.name_en,
                "name_fa": c.name_fa,
                "country_code": co.code,
                "country_name_en": co.name_en,
                "country_name_fa": co.name_fa,
                # A chosen city that is disabled (or whose country or region is) is kept but not shown.
                "visible": c.id in public_ids,
            }
            for c, co, _ in picked
        ],
    }


class SectionIn(BaseModel):
    key: str = Field(max_length=64)
    enabled: bool


class SectionsIn(BaseModel):
    # Every movable section, in the new order.
    sections: list[SectionIn] = Field(max_length=50)


@admin.put("/homepage/sections")
async def put_sections(body: SectionsIn, request: Request, db: Db, p: Principal = require("homepage.manage")):
    movable = [x.key for x in SECTIONS if not x.fixed]
    keys = [x.key for x in body.sections]
    if sorted(keys) != sorted(movable) or len(set(keys)) != len(keys):
        raise ApiError(422, "invalid_sections", "Send every section once.", field="sections")
    before = {r["key"]: (r["enabled"], r["sort_order"]) for r in await sections_state(db)}
    rows = {r.key: r for r in (await db.execute(select(HomepageSection))).scalars()}
    changes = {}
    for i, sec in enumerate(body.sections):
        row = rows.get(sec.key)
        if row is None:
            row = HomepageSection(key=sec.key)
            db.add(row)
        if before.get(sec.key) != (sec.enabled, i):
            changes[sec.key] = {"enabled": sec.enabled, "position": i + 1}
        row.enabled, row.sort_order, row.updated_by, row.updated_at = sec.enabled, i, p.user.id, utcnow()
    if changes:
        audit(db, "homepage.sections_updated", actor_id=p.user.id, target_type="homepage", ip=client_ip(request), changes=changes)
    await db.commit()
    return await get_homepage(db, p)


class CitiesIn(BaseModel):
    city_ids: list[uuid.UUID] = Field(max_length=50)


@admin.put("/homepage/cities")
async def put_cities(body: CitiesIn, request: Request, db: Db, p: Principal = require("homepage.manage")):
    ids = list(dict.fromkeys(body.city_ids))
    if ids:
        found = set((await db.execute(s.visible_cities().with_only_columns(City.id).where(City.id.in_(ids)))).scalars())
        missing = [str(i) for i in ids if i not in found]
        if missing:
            raise ApiError(422, "place_not_found", "Choose enabled cities only.", field="city_ids", ids=missing)
    before = list((await db.execute(select(HomepageCity.city_id).order_by(HomepageCity.sort_order))).scalars())
    if before != ids:
        await db.execute(delete(HomepageCity))
        for i, cid in enumerate(ids):
            db.add(HomepageCity(city_id=cid, sort_order=i))
        audit(
            db,
            "homepage.cities_updated",
            actor_id=p.user.id,
            target_type="homepage",
            ip=client_ip(request),
            cities=[str(i) for i in ids],
        )
        await db.commit()
    return await get_homepage(db, p)


@admin.get("/search")
async def search_status(db: Db, p: Principal = require("search.manage")):
    counts = dict((await db.execute(select(SearchDocument.kind, func.count()).group_by(SearchDocument.kind))).all())
    last = await db.scalar(select(func.max(SearchDocument.updated_at)))
    return {"kinds": [{"kind": k, "documents": counts.get(k, 0)} for k in s.SEARCHABLE], "updated_at": last}


@admin.post("/search/reindex")
async def reindex(request: Request, db: Db, p: Principal = require("search.manage")):
    """Rebuilds the search index from the source rows (a safety net; changes are indexed as they happen)."""
    await ratelimit.hit(f"reindex:{p.user.id}", "5/600")
    # The index can grow large with businesses and events, so the rebuild runs in the background worker.
    from app.jobs import enqueue

    await enqueue("reindex_search", key="reindex_search", job_timeout=1800, retries=1, actor_id=str(p.user.id))
    return await search_status(db, p) | {"queued": True}
