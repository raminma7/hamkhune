"""Analytics (Phase 9): a business's, an organizer's and an event's own analytics for their teams, and the
administration's reports.

- Owners and managers see only their businesses (business_members), organizer teams only their organizers and events
  (organizer_members); anyone else gets 404, as on every dashboard route.
- Reports need `analytics.read`; money reports `analytics.financial` (administrative permissions already need the
  emailed sign-in code); exports `analytics.export` with a fresh code. Every export is audited and rate-limited.
"""

import uuid
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import Db, Principal, client_ip, require, require_fresh
from app.core.errors import ApiError, forbidden
from app.models import Business, Event, Organizer
from app.routers.common import like
from app.services import analytics as an
from app.services import analytics_reports as rp
from app.services import billing
from app.services import directory as d
from app.services import events as ev
from app.services.audit import audit
from app.services.registry import require_feature

me = APIRouter(prefix="/me", tags=["analytics"])
admin = APIRouter(prefix="/admin/analytics", tags=["admin-analytics"])

Compare = Literal["none", "previous", "year"]
From = Annotated[date | None, Query(alias="from")]
To = Annotated[date | None, Query(alias="to")]


# ---------- a business ----------


async def _business(db, business_id: uuid.UUID, p: Principal, start, end, compare) -> dict:
    b, _ = await d.managed(db, business_id, p)
    today = an.local_today(await an.business_zone(db, b.id))
    allowed = await billing.limit(db, b.id, "stats_days_max")
    floor = today - timedelta(days=allowed - 1) if allowed else None
    r = rp.parse_range(start, end, today, floor=floor)
    return await rp.business_report(db, b, r, compare) | {"days_max": allowed}


@me.get("/businesses/{business_id}/analytics", dependencies=[require_feature("directory")])
async def business_analytics(
    business_id: uuid.UUID, db: Db, p: Principal = require(), start: From = None, end: To = None, compare: Compare = "none"
):
    return await _business(db, business_id, p, start, end, compare)


class ExportIn(BaseModel):
    start: date | None = Field(default=None, alias="from")
    end: date | None = Field(default=None, alias="to")
    compare: Compare = "none"


async def _export_limit(p: Principal) -> None:
    await ratelimit.hit(f"export:{p.user.id}", get_settings().rl_export)


@me.post("/businesses/{business_id}/analytics/export", dependencies=[require_feature("directory")])
async def business_export(business_id: uuid.UUID, body: ExportIn, request: Request, db: Db, p: Principal = require()):
    """The same report, for a CSV the browser builds. Rate-limited and audited."""
    await d.managed(db, business_id, p)
    await _export_limit(p)
    out = await _business(db, business_id, p, body.start, body.end, body.compare)
    audit(
        db,
        "analytics.exported",
        actor_id=p.user.id,
        target_type="business",
        target_id=str(business_id),
        ip=client_ip(request),
        report="business",
        range=out["range"],
    )
    await db.commit()
    return out


# ---------- an organizer and its events ----------


async def _organizer(db, organizer_id: uuid.UUID, p: Principal, start, end, compare) -> dict:
    o, _ = await ev.managed_organizer(db, organizer_id, p)
    events = list((await db.execute(select(Event).where(Event.organizer_id == o.id).order_by(Event.starts_at.desc()))).scalars())
    r = rp.parse_range(start, end, await an.platform_today(db))
    return await rp.events_report(db, events, r, compare, own=True, organizer=o)


async def _event(db, event_id: uuid.UUID, p: Principal, start, end, compare) -> dict:
    e, _, _ = await ev.managed_event(db, event_id, p)
    today = an.local_today(an.zone(e.timezone, await an.platform_zone(db)))
    r = rp.parse_range(start, end, today)
    return await rp.events_report(db, [e], r, compare, own=True)


@me.get("/organizers/{organizer_id}/analytics", dependencies=[require_feature("events")])
async def organizer_analytics(
    organizer_id: uuid.UUID, db: Db, p: Principal = require(), start: From = None, end: To = None, compare: Compare = "none"
):
    return await _organizer(db, organizer_id, p, start, end, compare)


@me.post("/organizers/{organizer_id}/analytics/export", dependencies=[require_feature("events")])
async def organizer_export(organizer_id: uuid.UUID, body: ExportIn, request: Request, db: Db, p: Principal = require()):
    await ev.managed_organizer(db, organizer_id, p)
    await _export_limit(p)
    out = await _organizer(db, organizer_id, p, body.start, body.end, body.compare)
    audit(
        db,
        "analytics.exported",
        actor_id=p.user.id,
        target_type="organizer",
        target_id=str(organizer_id),
        ip=client_ip(request),
        report="organizer",
        range=out["range"],
    )
    await db.commit()
    return out


@me.get("/events/{event_id}/analytics", dependencies=[require_feature("events")])
async def event_analytics(
    event_id: uuid.UUID, db: Db, p: Principal = require(), start: From = None, end: To = None, compare: Compare = "none"
):
    return await _event(db, event_id, p, start, end, compare)


@me.post("/events/{event_id}/analytics/export", dependencies=[require_feature("events")])
async def event_export(event_id: uuid.UUID, body: ExportIn, request: Request, db: Db, p: Principal = require()):
    await ev.managed_event(db, event_id, p)
    await _export_limit(p)
    out = await _event(db, event_id, p, body.start, body.end, body.compare)
    audit(
        db,
        "analytics.exported",
        actor_id=p.user.id,
        target_type="event",
        target_id=str(event_id),
        ip=client_ip(request),
        report="event",
        range=out["range"],
    )
    await db.commit()
    return out


# ---------- administrators ----------

Report = Literal["overview", "users", "content", "places", "search", "finance", "business", "event", "organizer"]
PLATFORM = {
    "overview": rp.overview_report,
    "users": rp.users_report,
    "content": rp.content_report,
    "places": rp.places_report,
    "search": rp.search_report,
}


class Filters(BaseModel):
    start: date | None = Field(default=None, alias="from")
    end: date | None = Field(default=None, alias="to")
    compare: Compare = "none"
    country_id: uuid.UUID | None = None
    city_id: uuid.UUID | None = None
    business_id: uuid.UUID | None = None
    event_id: uuid.UUID | None = None
    organizer_id: uuid.UUID | None = None


async def _admin_report(db, report: str, f: Filters, p: Principal) -> dict:
    if report == "finance" and not p.can("analytics.financial"):
        raise forbidden(missing=["analytics.financial"])
    r = rp.parse_range(f.start, f.end, await an.platform_today(db))
    place = rp.Place(country_id=f.country_id, city_id=f.city_id)
    if report in PLATFORM:
        return await PLATFORM[report](db, r, f.compare, place)
    if report == "finance":
        return await rp.finance_report(db, r, f.compare, place, business_id=f.business_id, event_id=f.event_id)
    if report == "business":
        b = await db.get(Business, f.business_id) if f.business_id else None
        if b is None:
            raise ApiError(404, "not_found", "Business not found.", field="business_id")
        return await rp.business_report(db, b, r, f.compare)
    if report == "event":
        e = await db.get(Event, f.event_id) if f.event_id else None
        if e is None:
            raise ApiError(404, "not_found", "Event not found.", field="event_id")
        return await rp.events_report(db, [e], r, f.compare, own=False)
    o = await db.get(Organizer, f.organizer_id) if f.organizer_id else None
    if o is None:
        raise ApiError(404, "not_found", "Organizer not found.", field="organizer_id")
    events = list((await db.execute(select(Event).where(Event.organizer_id == o.id).order_by(Event.starts_at.desc()))).scalars())
    return await rp.events_report(db, events, r, f.compare, own=False, organizer=o)


@admin.get("/lookup")
async def lookup(db: Db, q: Annotated[str, Query(min_length=2, max_length=80)], p: Principal = require("analytics.read")):
    """Businesses, organizers and events by name, to open their analytics."""
    pat = like(q.strip())
    bs = (
        await db.execute(
            select(Business).where(or_(Business.name.ilike(pat), Business.name_alt.ilike(pat))).order_by(Business.name).limit(8)
        )
    ).scalars()
    os_ = (await db.execute(select(Organizer).where(Organizer.name.ilike(pat)).order_by(Organizer.name).limit(8))).scalars()
    es = (
        await db.execute(
            select(Event).where(or_(Event.title.ilike(pat), Event.title_alt.ilike(pat))).order_by(Event.starts_at.desc()).limit(8)
        )
    ).scalars()
    return {
        "items": [{"kind": "business", "id": str(b.id), "name": b.name, "status": b.status} for b in bs]
        + [{"kind": "organizer", "id": str(o.id), "name": o.name, "status": o.status} for o in os_]
        + [{"kind": "event", "id": str(e.id), "name": e.title, "name_fa": e.title_alt or e.title, "status": e.status} for e in es]
    }


@admin.get("/{report}")
async def admin_report(
    report: Report,
    db: Db,
    start: From = None,
    end: To = None,
    compare: Compare = "none",
    country_id: uuid.UUID | None = None,
    city_id: uuid.UUID | None = None,
    business_id: uuid.UUID | None = None,
    event_id: uuid.UUID | None = None,
    organizer_id: uuid.UUID | None = None,
    p: Principal = require("analytics.read"),
):
    f = Filters.model_validate(
        {
            "from": start,
            "to": end,
            "compare": compare,
            "country_id": country_id,
            "city_id": city_id,
            "business_id": business_id,
            "event_id": event_id,
            "organizer_id": organizer_id,
        }
    )
    return await _admin_report(db, report, f, p)


class AdminExportIn(Filters):
    report: Report


@admin.post("/export")
async def admin_export(body: AdminExportIn, request: Request, db: Db, p: Principal = require_fresh("analytics.read", "analytics.export")):
    """A report for a CSV the browser builds: a fresh code, a rate limit and an audit row with the filters."""
    await _export_limit(p)
    out = await _admin_report(db, body.report, body, p)
    audit(
        db,
        "analytics.exported",
        actor_id=p.user.id,
        target_type="analytics",
        ip=client_ip(request),
        report=body.report,
        range=out["range"],
        compare=body.compare,
        filters={
            k: str(v) for k, v in body.model_dump(include={"country_id", "city_id", "business_id", "event_id", "organizer_id"}).items() if v
        },
    )
    await db.commit()
    return out


class RecalcIn(BaseModel):
    start: date = Field(alias="from")
    end: date = Field(alias="to")


@admin.post("/recalculate", status_code=202)
async def recalculate(body: RecalcIn, request: Request, db: Db, p: Principal = require_fresh("analytics.read")):
    """Recomputes the platform facts of a past range (at most 400 days) in the background."""
    from app.jobs import enqueue  # noqa: PLC0415

    if body.end < body.start:
        raise ApiError(422, "analytics_range_invalid", "The start date is after the end date.", field="from")
    if (body.end - body.start).days + 1 > 400:
        raise ApiError(422, "analytics_range_too_long", "Choose at most 400 days.", field="from")
    audit(
        db,
        "analytics.recalculated",
        actor_id=p.user.id,
        target_type="analytics",
        ip=client_ip(request),
        range={"from": body.start.isoformat(), "to": body.end.isoformat()},
    )
    await db.commit()
    await enqueue("analytics_rollup", key=f"rollup:{body.start}:{body.end}", day_from=body.start.isoformat(), day_to=body.end.isoformat())
    return {"from": body.start.isoformat(), "to": body.end.isoformat()}
