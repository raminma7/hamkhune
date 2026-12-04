"""The weekly newsletter (Phase 8; owner's choices: built automatically for each city, with an optional bilingual note
from the editors; sent on a set weekday and hour in each city's own time; an edition with nothing real in it is skipped;
sponsorship is sold as package days of the "newsletter" placement).

An edition is one week for one place: a city (its members and those who chose it) or a country (members of that
country without a city). It holds only published content from the search index: events in the next
`newsletter.events_days` days, businesses listed in the last week, live offers, collections in season, and live
"newsletter" campaigns for the place, always labelled Sponsored. It is sent only to members with a confirmed newsletter
subscription (double opt-in) while marketing email is set up for the law (`consent.marketing_ready`), as marketing mail
with a one-click unsubscribe link. `newsletter_editions` is unique per place and week and every recipient gets a
delivery marker, so a retried or doubled tick never sends twice.
"""

import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import String, and_, any_, cast, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Campaign,
    City,
    Country,
    EventCollection,
    MemberSettings,
    NewsletterEdition,
    NewsletterNote,
    Offer,
    SearchDocument,
    User,
)
from app.models.base import utcnow
from app.services import search
from app.services.notifications import Outgoing
from app.services.registry import get_setting, is_enabled

MAX_ROWS = 8


def week_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _tz(name: str | None) -> ZoneInfo | None:
    try:
        return ZoneInfo(name) if name else None
    except (KeyError, ValueError):
        return None


async def due_places(db: AsyncSession, now: datetime) -> list[tuple[Country, City | None, datetime]]:
    """Places whose send moment (the newsletter weekday and hour in their own time) is now."""
    weekday = int(await get_setting(db, "newsletter.weekday"))
    hour = int(await get_setting(db, "newsletter.hour"))
    out: list[tuple[Country, City | None, datetime]] = []
    countries = {c.id: c for c in (await db.execute(select(Country).where(Country.enabled))).scalars()}
    for c in countries.values():
        tz = _tz(c.default_timezone)
        if tz:
            local = now.astimezone(tz)
            if local.isoweekday() == weekday and local.hour == hour:
                out.append((c, None, local))
    for city in (await db.execute(select(City).where(City.enabled, City.country_id.in_(list(countries))))).scalars():
        tz = _tz(city.timezone or countries[city.country_id].default_timezone)
        if tz:
            local = now.astimezone(tz)
            if local.isoweekday() == weekday and local.hour == hour:
                out.append((countries[city.country_id], city, local))
    return out


def subscribers(country: Country, city: City | None):
    """Members with a confirmed subscription for this place (a select of users)."""
    base = (
        select(User)
        .join(MemberSettings, MemberSettings.user_id == User.id)
        .where(MemberSettings.newsletter == "on", User.status == "active", User.email_verified_at.is_not(None))
    )
    if city is not None:
        return base.where(or_(User.home_city_id == city.id, city.id == any_(MemberSettings.city_ids)))
    no_city = and_(User.home_city_id.is_(None), or_(MemberSettings.city_ids.is_(None), MemberSettings.city_ids == []))
    return base.where(no_city, or_(User.home_country_id == country.id, country.id == any_(MemberSettings.country_ids)))


def _place_filter(country: Country, city: City | None):
    d = SearchDocument
    return d.city_id == city.id if city is not None else d.country_id == country.id


def _row(d: SearchDocument) -> dict:
    return {
        "kind": d.kind,
        "id": d.item_id,
        "title_en": d.title_en,
        "title_fa": d.title_fa,
        "path": d.path,
        "starts_at": d.starts_at.isoformat() if d.starts_at else None,
    }


async def build(db: AsyncSession, country: Country, city: City | None, now: datetime, week: date) -> dict:
    """The edition's content: ids, titles and paths of public items only (no personal data)."""
    d = SearchDocument
    days = int(await get_setting(db, "newsletter.events_days"))
    content: dict = {"events": [], "businesses": [], "offers": [], "collections": [], "sponsored": [], "note": None}
    if await is_enabled(db, "events"):
        events = (
            await db.execute(
                select(d)
                .where(d.kind == "event", _place_filter(country, city), search.visible_documents(), d.starts_at > now)
                .where(d.starts_at <= now + timedelta(days=days))
                .order_by(d.starts_at)
                .limit(MAX_ROWS)
            )
        ).scalars()
        content["events"] = [_row(x) for x in events]
        today = now.date()
        from app.services.events import collection_visible  # noqa: PLC0415

        for c in (await db.execute(select(EventCollection).where(EventCollection.enabled).order_by(EventCollection.sort_order))).scalars():
            if collection_visible(c, today):
                content["collections"].append(
                    {"slug": c.slug, "name_en": c.name_en, "name_fa": c.name_fa, "path": f"/events/collections/{c.slug}"}
                )
    if await is_enabled(db, "directory"):
        businesses = (
            await db.execute(
                select(d)
                .where(
                    d.kind == "business", _place_filter(country, city), search.visible_documents(), d.published_at > now - timedelta(days=7)
                )
                .order_by(d.published_at.desc())
                .limit(MAX_ROWS)
            )
        ).scalars()
        content["businesses"] = [_row(x) for x in businesses]
        listed = select(d.item_id).where(d.kind == "business", _place_filter(country, city), search.visible_documents()).scalar_subquery()
        offers = (
            await db.execute(
                select(Offer, d)
                .join(d, and_(d.kind == "business", d.item_id == cast(Offer.business_id, String)))
                .where(
                    Offer.status == "published", Offer.starts_at <= now, Offer.ends_at > now, cast(Offer.business_id, String).in_(listed)
                )
                .order_by(Offer.starts_at.desc())
                .limit(MAX_ROWS)
            )
        ).all()
        content["offers"] = [
            {
                "id": str(o.id),
                "title_en": o.title_en,
                "title_fa": o.title_fa,
                "business_en": doc.title_en,
                "business_fa": doc.title_fa,
                "path": doc.path,
                "ends_at": o.ends_at.isoformat(),
            }
            for o, doc in offers
        ]
    content["sponsored"] = await sponsored(db, country, city)
    note = await note_for(db, week, country, city)
    if note is not None:
        content["note"] = {
            "id": str(note.id),
            "title_en": note.title_en,
            "title_fa": note.title_fa,
            "body_en": note.body_en,
            "body_fa": note.body_fa,
        }
    return content


async def sponsored(db: AsyncSession, country: Country, city: City | None) -> list[dict]:
    """Live "newsletter" campaigns for this place (or for everywhere / its country), shown with a Sponsored label."""
    from app.services import promotions  # noqa: PLC0415

    st = await promotions.setting(db, "newsletter")
    if not st.enabled:
        return []
    extra = [
        or_(Campaign.target_country_id.is_(None), Campaign.target_country_id == country.id),
        or_(Campaign.target_city_id.is_(None), Campaign.target_city_id == city.id) if city else Campaign.target_city_id.is_(None),
    ]
    rows = await promotions._live(db, ["newsletter"], None, extra)
    out: list[dict] = []
    for c in rows:
        kind, item = promotions._item(c)
        doc = (
            await db.execute(
                select(SearchDocument).where(SearchDocument.kind == kind, SearchDocument.item_id == item, search.visible_documents())
            )
        ).scalar_one_or_none()
        if doc is not None and all(x["id"] != item for x in out):
            out.append(_row(doc) | {"campaign_id": str(c.id)})
    return out[:3]


async def note_for(db: AsyncSession, week: date, country: Country, city: City | None) -> NewsletterNote | None:
    """The most specific editors' note for the week: the city's, else the country's, else the one for everywhere."""
    rows = list((await db.execute(select(NewsletterNote).where(NewsletterNote.week == week))).scalars())
    for match in (
        lambda n: city is not None and n.city_id == city.id,
        lambda n: n.city_id is None and n.country_id == country.id,
        lambda n: n.city_id is None and n.country_id is None,
    ):
        for n in rows:
            if match(n):
                return n
    return None


def has_content(content: dict) -> bool:
    """Something real to say: an event, a new business, an offer or a sponsored item. (A note or a season alone isn't
    worth an email.)"""
    return any(content.get(k) for k in ("events", "businesses", "offers"))


def _when(ts, lang: str, tz: ZoneInfo | None) -> str:
    if not ts:
        return ""
    from app.services.email.templates import fa_num  # noqa: PLC0415

    t = ts if isinstance(ts, datetime) else datetime.fromisoformat(str(ts))
    if tz:
        t = t.astimezone(tz)
    if lang == "fa":
        return fa_num(t.strftime("%Y-%m-%d %H:%M"))
    return t.strftime("%a %d %b, %H:%M")


def render(content: dict, lang: str, tz: ZoneInfo | None) -> tuple[dict, dict | None]:
    """The template's `sections` and `note` in one language (rows: (title, detail, url))."""
    from app.services import email as mail  # noqa: PLC0415

    fa = lang == "fa"

    def title(x: dict, base: str = "title") -> str:
        return (x.get(f"{base}_fa") if fa else x.get(f"{base}_en")) or x.get(f"{base}_en") or x.get(f"{base}_fa") or ""

    sections = {
        "events": [(title(x), _when(x.get("starts_at"), lang, tz), mail.link(x["path"], lang)) for x in content.get("events", [])],
        "businesses": [(title(x), "", mail.link(x["path"], lang)) for x in content.get("businesses", [])],
        "offers": [(title(x), title(x, "business"), mail.link(x["path"], lang)) for x in content.get("offers", [])],
        "collections": [(title(x, "name"), "", mail.link(x["path"], lang)) for x in content.get("collections", [])],
        "sponsored": [(title(x), "", mail.link(x["path"], lang)) for x in content.get("sponsored", [])],
    }
    n = content.get("note")
    note = {"title": title(n), "body": title(n, "body")} if n else None
    return sections, note


async def edition(db: AsyncSession, country: Country, city: City | None, local: datetime, now: datetime) -> NewsletterEdition | None:
    """Claims this week's edition for the place (None when another run already did; the unique key treats a missing
    city as a value, so country editions are claimed once too)."""
    week = week_of(local.date())
    stmt = (
        pg_insert(NewsletterEdition)
        .values(
            id=uuid.uuid4(),
            week=week,
            country_id=country.id,
            city_id=city.id if city else None,
            status="sending",
            content={},
            created_at=now,
        )
        .on_conflict_do_nothing(constraint="uq_newsletter_editions_place_week")
        .returning(NewsletterEdition.id)
    )
    new_id = await db.scalar(stmt)
    if new_id is None:
        return None
    return await db.get(NewsletterEdition, new_id)


async def tick(db: AsyncSession, now: datetime | None = None) -> list[Outgoing]:
    """Hourly: builds and sends the editions that are due now. Returns the email to send after the commit."""
    from app.services import consent  # noqa: PLC0415
    from app.services import email as mail  # noqa: PLC0415
    from app.services.engagement import mark  # noqa: PLC0415

    now = now or utcnow()
    if not await get_setting(db, "newsletter.enabled") or not await consent.marketing_ready(db):
        return []
    out: list[Outgoing] = []
    for country, city, local in await due_places(db, now):
        ed = await edition(db, country, city, local, now)
        if ed is None:
            continue
        content = await build(db, country, city, now, ed.week)
        ed.content = content
        if not has_content(content):
            ed.status, ed.sent_at = "skipped", now
            continue
        tz = _tz((city.timezone if city else None) or country.default_timezone)
        place = {"en": city.name_en if city else country.name_en, "fa": city.name_fa if city else country.name_fa}
        n = 0
        for u in (await db.execute(subscribers(country, city))).scalars():
            if not await mark(db, u.id, f"nl:{ed.id}"):
                continue
            sections, note = render(content, u.locale, tz)
            out.append(
                Outgoing(
                    u.email,
                    "newsletter",
                    u.locale,
                    {
                        "name": u.display_name,
                        "place": place["fa" if u.locale == "fa" else "en"],
                        "sections": sections,
                        "note": note,
                        "link": mail.link("/account/for-you", u.locale),
                    },
                    stream="marketing",
                    unsubscribe=consent.unsubscribe_url(u.id, "newsletter"),
                )
            )
            n += 1
        ed.recipients, ed.status, ed.sent_at = n, "sent", now
        if content["sponsored"]:
            from app.services.promotions import count  # noqa: PLC0415

            await count([x["campaign_id"] for x in content["sponsored"]], "impressions")
    return out


async def preview(db: AsyncSession, country: Country, city: City | None, lang: str, now: datetime | None = None) -> dict:
    """What this week's edition would hold right now (for administrators; nothing is sent or stored)."""
    now = now or utcnow()
    tz = _tz((city.timezone if city else None) or country.default_timezone)
    local = now.astimezone(tz) if tz else now
    content = await build(db, country, city, now, week_of(local.date()))
    sections, note = render(content, lang, tz)
    n = len(list((await db.execute(subscribers(country, city))).scalars()))
    return {"content": content, "sections": sections, "note": note, "has_content": has_content(content), "subscribers": n}
