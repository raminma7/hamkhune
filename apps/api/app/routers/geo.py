"""Countries, regions, cities, currencies and timezones.

Public routes list only what is enabled (and whose parents are enabled). Administration routes manage everything;
each needs its own permission. Nothing is seeded: administrators add what the platform operates with. A row that
something else uses can't be deleted (409 in_use); disable it instead.
"""

import math
import uuid
import zoneinfo
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Select, func, or_, select

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import Db, Principal, client_ip, require
from app.core.errors import ApiError, not_found
from app.models import City, Country, Currency, FeatureFlag, Region, Timezone
from app.models.base import utcnow
from app.routers.common import NamesIn, NamesPatch, like, page_bounds, paged
from app.services import search
from app.services.audit import audit
from app.services.geoip import GeoIp, get_geoip
from app.services.registry import get_setting

public = APIRouter(tags=["geo"])
admin = APIRouter(prefix="/admin", tags=["admin-geo"])

CODE2 = r"^[A-Z]{2}$"
CODE3 = r"^[A-Z]{3}$"
SLUG = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


# ---------- shapes ----------


@lru_cache(maxsize=1)
def available_zones() -> frozenset[str]:
    return frozenset(z for z in zoneinfo.available_timezones() if "/" in z and not z.startswith(("Etc/", "SystemV/", "posix/", "right/")))


def utc_offset(name: str) -> int:
    """Minutes east of UTC right now."""
    off = datetime.now(zoneinfo.ZoneInfo(name)).utcoffset()
    return int(off.total_seconds() // 60) if off else 0


def tz_out(t: Timezone) -> dict:
    return {"name": t.name, "label_en": t.label_en, "label_fa": t.label_fa, "enabled": t.enabled, "offset": utc_offset(t.name)}


def currency_out(c: Currency) -> dict:
    return {
        "id": c.id,
        "code": c.code,
        "name_en": c.name_en,
        "name_fa": c.name_fa,
        "symbol": c.symbol,
        "minor_units": c.minor_units,
        "enabled": c.enabled,
    }


def country_out(c: Country, currency: str | None = None, **extra) -> dict:
    return {
        "id": c.id,
        "code": c.code,
        "name_en": c.name_en,
        "name_fa": c.name_fa,
        "enabled": c.enabled,
        "sort_order": c.sort_order,
        "default_currency_id": c.default_currency_id,
        "default_currency": currency,
        "default_timezone": c.default_timezone,
        **extra,
    }


def region_out(r: Region, **extra) -> dict:
    return {
        "id": r.id,
        "country_id": r.country_id,
        "code": r.code,
        "name_en": r.name_en,
        "name_fa": r.name_fa,
        "enabled": r.enabled,
        "sort_order": r.sort_order,
        **extra,
    }


def city_out(c: City) -> dict:
    return {
        "id": c.id,
        "country_id": c.country_id,
        "region_id": c.region_id,
        "slug": c.slug,
        "name_en": c.name_en,
        "name_fa": c.name_fa,
        "timezone": c.timezone,
        "latitude": float(c.latitude) if c.latitude is not None else None,
        "longitude": float(c.longitude) if c.longitude is not None else None,
        "enabled": c.enabled,
        "sort_order": c.sort_order,
    }


def in_use(what: str, **extra) -> ApiError:
    return ApiError(409, "in_use", f"This {what} is still used; disable it instead.", **extra)


# ---------- public ----------


async def _public_country(db, code: str) -> Country:
    c = (await db.execute(select(Country).where(Country.code == code.upper(), Country.enabled))).scalar_one_or_none()
    if c is None:
        raise not_found("Country")
    return c


@public.get("/geo/countries")
async def public_countries(db: Db):
    rows = (
        await db.execute(
            select(Country, Currency.code)
            .outerjoin(Currency, Currency.id == Country.default_currency_id)
            .where(Country.enabled)
            .order_by(Country.sort_order, Country.name_en)
        )
    ).all()
    return [
        {
            "id": str(c.id),
            "code": c.code,
            "name_en": c.name_en,
            "name_fa": c.name_fa,
            "default_currency": cur,
            "default_timezone": c.default_timezone,
        }
        for c, cur in rows
    ]


@public.get("/geo/countries/{code}/regions")
async def public_regions(code: str, db: Db):
    c = await _public_country(db, code)
    rows = (
        await db.execute(select(Region).where(Region.country_id == c.id, Region.enabled).order_by(Region.sort_order, Region.name_en))
    ).scalars()
    return [{"id": r.id, "code": r.code, "name_en": r.name_en, "name_fa": r.name_fa} for r in rows]


@public.get("/geo/countries/{code}/cities")
async def public_cities(code: str, db: Db, region: uuid.UUID | None = None):
    c = await _public_country(db, code)
    stmt = search.visible_cities().where(City.country_id == c.id).order_by(City.sort_order, City.name_en)
    if region:
        stmt = stmt.where(City.region_id == region)
    return [
        {"id": x.id, "slug": x.slug, "region_id": x.region_id, "name_en": x.name_en, "name_fa": x.name_fa, "timezone": x.timezone}
        for x in (await db.execute(stmt)).scalars()
    ]


@public.get("/geo/countries/{code}")
async def public_country(code: Annotated[str, Path(pattern=r"^[A-Za-z]{2}$")], db: Db):
    """One country's public page: names, currency, timezone, regions and the number of public cities."""
    c = await _public_country(db, code)
    cur = (await db.get(Currency, c.default_currency_id)) if c.default_currency_id else None
    regions = (
        await db.execute(select(Region).where(Region.country_id == c.id, Region.enabled).order_by(Region.sort_order, Region.name_en))
    ).scalars()
    cities = await db.scalar(select(func.count()).select_from(search.visible_cities().where(City.country_id == c.id).subquery()))
    return {
        "code": c.code,
        "name_en": c.name_en,
        "name_fa": c.name_fa,
        "default_currency": cur.code if cur and cur.enabled else None,
        "default_timezone": c.default_timezone,
        "regions": [{"id": r.id, "code": r.code, "name_en": r.name_en, "name_fa": r.name_fa} for r in regions],
        "cities": cities or 0,
        "updated_at": c.updated_at,
    }


def city_public(city: City, country: Country, region: Region | None) -> dict:
    return {
        "id": city.id,
        "slug": city.slug,
        "name_en": city.name_en,
        "name_fa": city.name_fa,
        "timezone": city.timezone,
        "latitude": float(city.latitude) if city.latitude is not None else None,
        "longitude": float(city.longitude) if city.longitude is not None else None,
        "country": {"code": country.code, "name_en": country.name_en, "name_fa": country.name_fa},
        "region": {"id": region.id, "name_en": region.name_en, "name_fa": region.name_fa} if region else None,
    }


@public.get("/geo/countries/{code}/cities/{slug}")
async def public_city(
    code: Annotated[str, Path(pattern=r"^[A-Za-z]{2}$")],
    slug: Annotated[str, Path(max_length=80, pattern=r"^[A-Za-z0-9-]+$")],
    db: Db,
):
    row = (
        await db.execute(
            search.visible_cities().add_columns(Country, Region).where(Country.code == code.upper(), City.slug == slug.lower())
        )
    ).first()
    if row is None:
        raise not_found("City")
    city, country, region = row
    return city_public(city, country, region) | {"updated_at": city.updated_at}


def haversine(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(a)))


async def nearest(db, lat: float, lng: float, country: str | None = None) -> dict | None:
    """The public city with coordinates nearest to (lat, lng), optionally within one country."""
    stmt = search.visible_cities().add_columns(Country, Region).where(City.latitude.is_not(None), City.longitude.is_not(None))
    if country:
        stmt = stmt.where(Country.code == country)
    best, best_d = None, None
    for city, co, r in (await db.execute(stmt)).all():
        d = haversine(lat, lng, float(city.latitude), float(city.longitude))
        if best_d is None or d < best_d:
            best, best_d = city_public(city, co, r), d
    if best is None or best_d is None:
        return None
    return best | {"distance_km": round(best_d, 1)}


@public.get("/geo/nearest")
async def nearest_city(db: Db, lat: Annotated[float, Query(ge=-90, le=90)], lng: Annotated[float, Query(ge=-180, le=180)]):
    """The public city nearest to the point the visitor's browser gave, with their consent. Nothing is stored."""
    city = await nearest(db, lat, lng)
    if city is None:
        raise ApiError(404, "no_nearby_city", "No city with a location is available yet.")
    return city


@public.post("/geo/locate")
async def locate_by_ip(request: Request, db: Db, reader: Annotated[GeoIp | None, Depends(get_geoip)]):
    """An approximate city from the visitor's internet address, only when they ask for it (a deliberate POST). Uses a
    local database; the address and the answer are neither stored nor logged."""
    if reader is None or not await get_setting(db, "discovery.ip_location"):
        raise ApiError(404, "geoip_unavailable", "Finding a city from the internet address isn't available.")
    ip = client_ip(request) or ""
    await ratelimit.hit(f"locate:{ip}", get_settings().rl_locate)
    found = reader.lookup(ip)
    country = None
    if found is not None and found.country_code:
        country = (await db.execute(select(Country).where(Country.code == found.country_code, Country.enabled))).scalar_one_or_none()
    if found is None or country is None:
        raise ApiError(404, "location_unknown", "We couldn't tell where this address is.")
    city = None
    if found.latitude is not None and found.longitude is not None:
        city = await nearest(db, found.latitude, found.longitude, country.code)
    return {"country": {"code": country.code, "name_en": country.name_en, "name_fa": country.name_fa}, "city": city}


@public.get("/currencies")
async def public_currencies(db: Db):
    rows = (await db.execute(select(Currency).where(Currency.enabled).order_by(Currency.code))).scalars()
    return [
        {"id": c.id, "code": c.code, "name_en": c.name_en, "name_fa": c.name_fa, "symbol": c.symbol, "minor_units": c.minor_units}
        for c in rows
    ]


@public.get("/timezones")
async def public_timezones(db: Db):
    rows = (await db.execute(select(Timezone).where(Timezone.enabled).order_by(Timezone.name))).scalars()
    return [tz_out(t) for t in rows]


# ---------- shared checks ----------


async def _enabled_timezone(db, name: str | None, field: str) -> str | None:
    if not name:
        return None
    t = await db.get(Timezone, name)
    if t is None or not t.enabled:
        raise ApiError(422, "unknown_timezone", "Choose one of the enabled timezones.", field=field)
    return name


async def _enabled_currency(db, cid: uuid.UUID | None) -> uuid.UUID | None:
    if cid is None:
        return None
    c = await db.get(Currency, cid)
    if c is None or not c.enabled:
        raise ApiError(422, "unknown_currency", "Choose one of the enabled currencies.", field="default_currency_id")
    return cid


def _apply(row, changes: dict) -> dict:
    """Sets changed attributes and returns {field: [before, after]} for the activity log."""
    diff = {}
    for k, v in changes.items():
        before = getattr(row, k)
        if before != v:
            diff[k] = [before if not isinstance(before, Decimal) else float(before), v if not isinstance(v, Decimal) else float(v)]
            setattr(row, k, v)
    return diff


# ---------- countries ----------


class CountryIn(NamesIn):
    code: str = Field(pattern=CODE2)
    enabled: bool = False
    sort_order: int = Field(default=0, ge=-10000, le=10000)
    default_currency_id: uuid.UUID | None = None
    default_timezone: str | None = Field(default=None, max_length=64)

    @field_validator("code", mode="before")
    @classmethod
    def _upper(cls, v):
        return v.strip().upper() if isinstance(v, str) else v


class CountryPatch(NamesPatch):
    enabled: bool | None = None
    sort_order: int | None = Field(default=None, ge=-10000, le=10000)
    default_currency_id: uuid.UUID | None = None
    default_timezone: str | None = Field(default=None, max_length=64)


async def _country(db, cid: uuid.UUID) -> Country:
    c = await db.get(Country, cid)
    if c is None:
        raise not_found("Country")
    return c


async def _country_full(db, c: Country) -> dict:
    cur = (await db.get(Currency, c.default_currency_id)).code if c.default_currency_id else None
    regions = await db.scalar(select(func.count(Region.id)).where(Region.country_id == c.id))
    cities = await db.scalar(select(func.count(City.id)).where(City.country_id == c.id))
    return country_out(c, cur, regions=regions, cities=cities)


@admin.get("/geo/countries")
async def list_countries(
    db: Db,
    p: Principal = require("geo.manage"),
    q: Annotated[str | None, Query(max_length=120)] = None,
    enabled: bool | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
):
    regions = select(Region.country_id, func.count(Region.id).label("n")).group_by(Region.country_id).subquery()
    cities = select(City.country_id, func.count(City.id).label("n")).group_by(City.country_id).subquery()
    stmt: Select = (
        select(Country, Currency.code, func.coalesce(regions.c.n, 0), func.coalesce(cities.c.n, 0))
        .outerjoin(Currency, Currency.id == Country.default_currency_id)
        .outerjoin(regions, regions.c.country_id == Country.id)
        .outerjoin(cities, cities.c.country_id == Country.id)
    )
    if q and q.strip():
        pat = like(q.strip())
        stmt = stmt.where(
            or_(Country.name_en.ilike(pat, escape="\\"), Country.name_fa.ilike(pat, escape="\\"), Country.code.ilike(pat, escape="\\"))
        )
    if enabled is not None:
        stmt = stmt.where(Country.enabled.is_(enabled))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(Country.sort_order, Country.name_en).offset(off).limit(lim))).all()
    return paged([country_out(c, cur, regions=nr, cities=nc) for c, cur, nr, nc in rows], total, page, size)


@admin.post("/geo/countries", status_code=201)
async def create_country(body: CountryIn, request: Request, db: Db, p: Principal = require("geo.manage")):
    if await db.scalar(select(Country.id).where(Country.code == body.code)):
        raise ApiError(409, "code_taken", "This code is already used.", field="code")
    c = Country(
        code=body.code,
        name_en=body.name_en,
        name_fa=body.name_fa,
        enabled=body.enabled,
        sort_order=body.sort_order,
        default_currency_id=await _enabled_currency(db, body.default_currency_id),
        default_timezone=await _enabled_timezone(db, body.default_timezone, "default_timezone"),
    )
    db.add(c)
    await db.flush()
    audit(db, "geo.country_created", actor_id=p.user.id, target_type="country", target_id=c.id, ip=client_ip(request), code=c.code)
    await search.index_places(db, country_id=c.id)
    await db.commit()
    return await _country_full(db, c)


@admin.get("/geo/countries/{country_id}")
async def get_country(country_id: uuid.UUID, db: Db, p: Principal = require("geo.manage")):
    return await _country_full(db, await _country(db, country_id))


@admin.patch("/geo/countries/{country_id}")
async def update_country(country_id: uuid.UUID, body: CountryPatch, request: Request, db: Db, p: Principal = require("geo.manage")):
    c = await _country(db, country_id)
    changes = body.model_dump(exclude_unset=True)
    for k in ("name_en", "name_fa", "enabled", "sort_order"):
        if k in changes and changes[k] is None:
            del changes[k]
    if "default_currency_id" in changes and changes["default_currency_id"] != c.default_currency_id:
        changes["default_currency_id"] = await _enabled_currency(db, changes["default_currency_id"])
    if "default_timezone" in changes and changes["default_timezone"] != c.default_timezone:
        changes["default_timezone"] = await _enabled_timezone(db, changes["default_timezone"], "default_timezone")
    diff = _apply(c, changes)
    if diff:
        audit(
            db,
            "geo.country_updated",
            actor_id=p.user.id,
            target_type="country",
            target_id=c.id,
            ip=client_ip(request),
            code=c.code,
            changes=diff,
        )
        await search.index_places(db, country_id=c.id)
        await db.commit()
    return await _country_full(db, c)


@admin.delete("/geo/countries/{country_id}", status_code=204)
async def delete_country(country_id: uuid.UUID, request: Request, db: Db, p: Principal = require("geo.manage")):
    c = await _country(db, country_id)
    if await db.scalar(select(func.count(Region.id)).where(Region.country_id == c.id)) or await db.scalar(
        select(func.count(City.id)).where(City.country_id == c.id)
    ):
        raise in_use("country")
    flags = (await db.execute(select(FeatureFlag).where(FeatureFlag.country_codes.contains([c.code])))).scalars().first()
    if flags is not None:
        raise in_use("country", feature=flags.key)
    audit(db, "geo.country_deleted", actor_id=p.user.id, target_type="country", target_id=c.id, ip=client_ip(request), code=c.code)
    await db.delete(c)
    await db.commit()


# ---------- regions ----------


class RegionIn(NamesIn):
    code: str = Field(default="", max_length=16, pattern=r"^[A-Za-z0-9-]*$")
    enabled: bool = True
    sort_order: int = Field(default=0, ge=-10000, le=10000)


class RegionPatch(NamesPatch):
    code: str | None = Field(default=None, max_length=16, pattern=r"^[A-Za-z0-9-]*$")
    enabled: bool | None = None
    sort_order: int | None = Field(default=None, ge=-10000, le=10000)


@admin.get("/geo/countries/{country_id}/regions")
async def list_regions(country_id: uuid.UUID, db: Db, p: Principal = require("geo.manage")):
    c = await _country(db, country_id)
    counts = dict((await db.execute(select(City.region_id, func.count()).where(City.country_id == c.id).group_by(City.region_id))).all())
    rows = (await db.execute(select(Region).where(Region.country_id == c.id).order_by(Region.sort_order, Region.name_en))).scalars()
    return [region_out(r, cities=counts.get(r.id, 0)) for r in rows]


@admin.post("/geo/countries/{country_id}/regions", status_code=201)
async def create_region(country_id: uuid.UUID, body: RegionIn, request: Request, db: Db, p: Principal = require("geo.manage")):
    c = await _country(db, country_id)
    r = Region(
        country_id=c.id, code=body.code, name_en=body.name_en, name_fa=body.name_fa, enabled=body.enabled, sort_order=body.sort_order
    )
    db.add(r)
    await db.flush()
    audit(
        db,
        "geo.region_created",
        actor_id=p.user.id,
        target_type="region",
        target_id=r.id,
        ip=client_ip(request),
        country=c.code,
        name=r.name_en,
    )
    await db.commit()
    return region_out(r, cities=0)


async def _region(db, rid: uuid.UUID) -> Region:
    r = await db.get(Region, rid)
    if r is None:
        raise not_found("Region")
    return r


@admin.patch("/geo/regions/{region_id}")
async def update_region(region_id: uuid.UUID, body: RegionPatch, request: Request, db: Db, p: Principal = require("geo.manage")):
    r = await _region(db, region_id)
    diff = _apply(r, body.model_dump(exclude_none=True))
    if diff:
        audit(db, "geo.region_updated", actor_id=p.user.id, target_type="region", target_id=r.id, ip=client_ip(request), changes=diff)
        await search.index_places(db, region_id=r.id)
        await db.commit()
    cities = await db.scalar(select(func.count(City.id)).where(City.region_id == r.id))
    return region_out(r, cities=cities)


@admin.delete("/geo/regions/{region_id}", status_code=204)
async def delete_region(region_id: uuid.UUID, request: Request, db: Db, p: Principal = require("geo.manage")):
    r = await _region(db, region_id)
    if await db.scalar(select(func.count(City.id)).where(City.region_id == r.id)):
        raise in_use("region")
    audit(db, "geo.region_deleted", actor_id=p.user.id, target_type="region", target_id=r.id, ip=client_ip(request), name=r.name_en)
    await db.delete(r)
    await db.commit()


# ---------- cities ----------


class CityIn(NamesIn):
    slug: str = Field(min_length=1, max_length=80, pattern=SLUG)
    region_id: uuid.UUID | None = None
    timezone: str | None = Field(default=None, max_length=64)
    latitude: Decimal | None = Field(default=None, ge=-90, le=90, max_digits=9, decimal_places=6)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180, max_digits=9, decimal_places=6)
    enabled: bool = True
    sort_order: int = Field(default=0, ge=-10000, le=10000)


class CityPatch(NamesPatch):
    slug: str | None = Field(default=None, min_length=1, max_length=80, pattern=SLUG)
    region_id: uuid.UUID | None = None
    timezone: str | None = Field(default=None, max_length=64)
    latitude: Decimal | None = Field(default=None, ge=-90, le=90, max_digits=9, decimal_places=6)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180, max_digits=9, decimal_places=6)
    enabled: bool | None = None
    sort_order: int | None = Field(default=None, ge=-10000, le=10000)


async def _region_of(db, country: Country | uuid.UUID, region_id: uuid.UUID | None) -> uuid.UUID | None:
    if region_id is None:
        return None
    cid = country.id if isinstance(country, Country) else country
    r = await db.get(Region, region_id)
    if r is None or r.country_id != cid:
        raise ApiError(422, "region_mismatch", "The region must belong to the same country.", field="region_id")
    return r.id


async def _slug_free(db, country_id: uuid.UUID, slug: str, but: uuid.UUID | None = None) -> None:
    stmt = select(City.id).where(City.country_id == country_id, City.slug == slug)
    if but:
        stmt = stmt.where(City.id != but)
    if await db.scalar(stmt):
        raise ApiError(409, "slug_taken", "Another city in this country has this address name.", field="slug")


@admin.get("/geo/countries/{country_id}/cities")
async def list_cities(
    country_id: uuid.UUID,
    db: Db,
    p: Principal = require("geo.manage"),
    q: Annotated[str | None, Query(max_length=120)] = None,
    region: uuid.UUID | None = None,
    enabled: bool | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
):
    c = await _country(db, country_id)
    stmt: Select = select(City).where(City.country_id == c.id)
    if q and q.strip():
        pat = like(q.strip())
        stmt = stmt.where(
            or_(City.name_en.ilike(pat, escape="\\"), City.name_fa.ilike(pat, escape="\\"), City.slug.ilike(pat, escape="\\"))
        )
    if region:
        stmt = stmt.where(City.region_id == region)
    if enabled is not None:
        stmt = stmt.where(City.enabled.is_(enabled))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(City.sort_order, City.name_en).offset(off).limit(lim))).scalars()
    return paged([city_out(x) for x in rows], total, page, size)


@admin.post("/geo/countries/{country_id}/cities", status_code=201)
async def create_city(country_id: uuid.UUID, body: CityIn, request: Request, db: Db, p: Principal = require("geo.manage")):
    c = await _country(db, country_id)
    await _slug_free(db, c.id, body.slug)
    x = City(
        country_id=c.id,
        region_id=await _region_of(db, c, body.region_id),
        slug=body.slug,
        name_en=body.name_en,
        name_fa=body.name_fa,
        timezone=await _enabled_timezone(db, body.timezone, "timezone"),
        latitude=body.latitude,
        longitude=body.longitude,
        enabled=body.enabled,
        sort_order=body.sort_order,
    )
    db.add(x)
    await db.flush()
    audit(
        db, "geo.city_created", actor_id=p.user.id, target_type="city", target_id=x.id, ip=client_ip(request), country=c.code, slug=x.slug
    )
    await search.index_places(db, city_id=x.id)
    await db.commit()
    return city_out(x)


async def _city(db, cid: uuid.UUID) -> City:
    x = await db.get(City, cid)
    if x is None:
        raise not_found("City")
    return x


@admin.patch("/geo/cities/{city_id}")
async def update_city(city_id: uuid.UUID, body: CityPatch, request: Request, db: Db, p: Principal = require("geo.manage")):
    x = await _city(db, city_id)
    changes = body.model_dump(exclude_unset=True)
    for k in ("name_en", "name_fa", "slug", "enabled", "sort_order"):
        if k in changes and changes[k] is None:
            del changes[k]
    if "slug" in changes:
        await _slug_free(db, x.country_id, changes["slug"], but=x.id)
    if "region_id" in changes:
        changes["region_id"] = await _region_of(db, x.country_id, changes["region_id"])
    if "timezone" in changes and changes["timezone"] != x.timezone:
        changes["timezone"] = await _enabled_timezone(db, changes["timezone"], "timezone")
    diff = _apply(x, changes)
    if diff:
        audit(db, "geo.city_updated", actor_id=p.user.id, target_type="city", target_id=x.id, ip=client_ip(request), changes=jsonish(diff))
        await search.index_places(db, city_id=x.id)
        await db.commit()
    return city_out(x)


def jsonish(diff: dict) -> dict:
    return {k: [str(v) if isinstance(v, uuid.UUID) else v for v in pair] for k, pair in diff.items()}


@admin.delete("/geo/cities/{city_id}", status_code=204)
async def delete_city(city_id: uuid.UUID, request: Request, db: Db, p: Principal = require("geo.manage")):
    x = await _city(db, city_id)
    audit(db, "geo.city_deleted", actor_id=p.user.id, target_type="city", target_id=x.id, ip=client_ip(request), slug=x.slug)
    await db.delete(x)
    await db.commit()


# ---------- currencies ----------


class CurrencyIn(NamesIn):
    code: str = Field(pattern=CODE3)
    symbol: str = Field(default="", max_length=8)
    minor_units: int = Field(default=2, ge=0, le=4)
    enabled: bool = True

    @field_validator("code", mode="before")
    @classmethod
    def _upper(cls, v):
        return v.strip().upper() if isinstance(v, str) else v


class CurrencyPatch(NamesPatch):
    symbol: str | None = Field(default=None, max_length=8)
    minor_units: int | None = Field(default=None, ge=0, le=4)
    enabled: bool | None = None


@admin.get("/currencies")
async def list_currencies(db: Db, p: Principal = require("currencies.manage")):
    used = dict((await db.execute(select(Country.default_currency_id, func.count()).group_by(Country.default_currency_id))).all())
    rows = (await db.execute(select(Currency).order_by(Currency.code))).scalars()
    return [currency_out(c) | {"countries": used.get(c.id, 0)} for c in rows]


@admin.post("/currencies", status_code=201)
async def create_currency(body: CurrencyIn, request: Request, db: Db, p: Principal = require("currencies.manage")):
    if await db.scalar(select(Currency.id).where(Currency.code == body.code)):
        raise ApiError(409, "code_taken", "This code is already used.", field="code")
    c = Currency(**body.model_dump())
    c.symbol = c.symbol.strip()
    db.add(c)
    await db.flush()
    audit(db, "currency.created", actor_id=p.user.id, target_type="currency", target_id=c.id, ip=client_ip(request), code=c.code)
    await db.commit()
    return currency_out(c) | {"countries": 0}


async def _currency(db, cid: uuid.UUID) -> Currency:
    c = await db.get(Currency, cid)
    if c is None:
        raise not_found("Currency")
    return c


@admin.patch("/currencies/{currency_id}")
async def update_currency(
    currency_id: uuid.UUID, body: CurrencyPatch, request: Request, db: Db, p: Principal = require("currencies.manage")
):
    c = await _currency(db, currency_id)
    changes = body.model_dump(exclude_none=True)
    if "symbol" in changes:
        changes["symbol"] = changes["symbol"].strip()
    diff = _apply(c, changes)
    if diff:
        audit(
            db,
            "currency.updated",
            actor_id=p.user.id,
            target_type="currency",
            target_id=c.id,
            ip=client_ip(request),
            code=c.code,
            changes=diff,
        )
        await db.commit()
    used = await db.scalar(select(func.count(Country.id)).where(Country.default_currency_id == c.id))
    return currency_out(c) | {"countries": used}


@admin.delete("/currencies/{currency_id}", status_code=204)
async def delete_currency(currency_id: uuid.UUID, request: Request, db: Db, p: Principal = require("currencies.manage")):
    c = await _currency(db, currency_id)
    if await db.scalar(select(func.count(Country.id)).where(Country.default_currency_id == c.id)):
        raise in_use("currency")
    audit(db, "currency.deleted", actor_id=p.user.id, target_type="currency", target_id=c.id, ip=client_ip(request), code=c.code)
    await db.delete(c)
    await db.commit()


# ---------- timezones ----------


class TimezoneIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    label_en: str = Field(default="", max_length=120)
    label_fa: str = Field(default="", max_length=120)
    enabled: bool = True


class TimezonePatch(BaseModel):
    label_en: str | None = Field(default=None, max_length=120)
    label_fa: str | None = Field(default=None, max_length=120)
    enabled: bool | None = None


async def _tz_usage(db, name: str) -> int:
    a = await db.scalar(select(func.count(Country.id)).where(Country.default_timezone == name))
    b = await db.scalar(select(func.count(City.id)).where(City.timezone == name))
    return (a or 0) + (b or 0)


@admin.get("/timezones")
async def list_timezones(db: Db, p: Principal = require("timezones.manage")):
    rows = list((await db.execute(select(Timezone).order_by(Timezone.name))).scalars())
    a = dict((await db.execute(select(Country.default_timezone, func.count()).group_by(Country.default_timezone))).all())
    b = dict((await db.execute(select(City.timezone, func.count()).group_by(City.timezone))).all())
    return [tz_out(t) | {"used": a.get(t.name, 0) + b.get(t.name, 0)} for t in rows]


@admin.get("/timezones/available")
async def available_timezones(db: Db, p: Principal = require("timezones.manage"), q: Annotated[str | None, Query(max_length=64)] = None):
    """IANA timezones from the server's timezone database that haven't been added yet (at most 50 per search)."""
    added = set((await db.execute(select(Timezone.name))).scalars())
    needle = (q or "").strip().lower().replace(" ", "_")
    names = sorted(z for z in available_zones() if z not in added and needle in z.lower())[:50]
    return [{"name": z, "offset": utc_offset(z)} for z in names]


@admin.post("/timezones", status_code=201)
async def add_timezone(body: TimezoneIn, request: Request, db: Db, p: Principal = require("timezones.manage")):
    if body.name not in available_zones():
        raise ApiError(422, "unknown_timezone", "This isn't a timezone in the IANA database.", field="name")
    if await db.get(Timezone, body.name):
        raise ApiError(409, "code_taken", "This timezone is already added.", field="name")
    t = Timezone(name=body.name, label_en=body.label_en.strip(), label_fa=body.label_fa.strip(), enabled=body.enabled, created_at=utcnow())
    db.add(t)
    audit(db, "timezone.added", actor_id=p.user.id, target_type="timezone", target_id=t.name, ip=client_ip(request))
    await db.commit()
    return tz_out(t) | {"used": 0}


async def _timezone(db, name: str) -> Timezone:
    t = await db.get(Timezone, name)
    if t is None:
        raise not_found("Timezone")
    return t


@admin.patch("/timezones/{name:path}")
async def update_timezone(name: str, body: TimezonePatch, request: Request, db: Db, p: Principal = require("timezones.manage")):
    t = await _timezone(db, name)
    changes = {k: (v.strip() if isinstance(v, str) else v) for k, v in body.model_dump(exclude_none=True).items()}
    diff = _apply(t, changes)
    if diff:
        audit(db, "timezone.updated", actor_id=p.user.id, target_type="timezone", target_id=t.name, ip=client_ip(request), changes=diff)
        await db.commit()
    return tz_out(t) | {"used": await _tz_usage(db, t.name)}


@admin.delete("/timezones/{name:path}", status_code=204)
async def remove_timezone(name: str, request: Request, db: Db, p: Principal = require("timezones.manage")):
    t = await _timezone(db, name)
    if await _tz_usage(db, t.name):
        raise in_use("timezone")
    audit(db, "timezone.removed", actor_id=p.user.id, target_type="timezone", target_id=t.name, ip=client_ip(request))
    await db.delete(t)
    await db.commit()
