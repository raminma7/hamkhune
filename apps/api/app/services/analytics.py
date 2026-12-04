"""First-party analytics: what is counted and when (Phase 9).

Everything here ends as an aggregate counter. Nothing about a visitor is written to the database: a request is either
counted (+1 on a per-day row) or not. Not counted:
- requests that send Do Not Track (`DNT: 1`) or Global Privacy Control (`Sec-GPC: 1`);
- requests without a browser user agent, or from a crawler, link previewer, script or monitor;
- staff (accounts that hold `admin.access`, signed-in code or not) and members who switched analytics off;
- the item's own team (a business's owner and managers, an organizer's team) looking at their own pages;
- the same visitor repeating the same action on the same item within half an hour (a key derived from the address and
  browser with a daily-rotating HMAC lives in Redis for that half hour only).

Days are the item's local day (its city's zone) for business, event, offer and organizer counters, and the platform
zone (setting analytics.timezone) for platform counters (active members, searches).

High-volume counts (search impressions, searches, search terms, result clicks) go to a Redis buffer that the
`analytics_flush` job moves to the database; each buffered count moves exactly once (the buffer is renamed first).
"""

import hashlib
import hmac
import json
import re
import secrets
import time
import uuid
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from fastapi import Request
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from app.core.config import get_settings
from app.core.ratelimit import get_redis
from app.models import (
    AnalyticsCohort,
    AnalyticsCounter,
    BusinessLocation,
    BusinessMember,
    BusinessStatDay,
    City,
    Country,
    EventStatDay,
    MemberSettings,
    OrganizerMember,
    SearchTermDay,
)
from app.services.registry import get_setting
from app.services.textnorm import normalize

BOT = re.compile(
    r"bot\b|bot/|crawl|spider|slurp|scrape|preview|fetch|curl|wget|python|httpx|aiohttp|libwww|java/|go-http|okhttp|"
    r"axios|node-fetch|headless|phantom|lighthouse|pagespeed|monitor|uptime|pingdom|facebookexternalhit|embedly|"
    r"whatsapp|telegram|discord|slack|skype|vkshare|quora link|bingpreview",
    re.I,
)
DEDUPE_SECONDS = 1800
BUFFER = "hk:an:buf"
SEP = "\x1f"


# ---------- who is counted ----------


def privacy_signal(request: Request) -> bool:
    """The browser asks not to be tracked (Do Not Track or Global Privacy Control)."""
    return request.headers.get("dnt", "").strip() == "1" or request.headers.get("sec-gpc", "").strip() == "1"


def is_bot(request: Request) -> bool:
    ua = request.headers.get("user-agent", "")
    return len(ua) < 12 or not ua.startswith("Mozilla/") or bool(BOT.search(ua))


def is_staff(p) -> bool:
    return p is not None and (p.mfa_pending or p.can("admin.access"))


async def member_opted_out(db: AsyncSession, user_id: uuid.UUID) -> bool:
    on = await db.scalar(select(MemberSettings.analytics).where(MemberSettings.user_id == user_id))
    return on is False


async def countable(db: AsyncSession, request: Request, p=None) -> bool:
    """Whether this request may be counted at all (see the module's docstring)."""
    if privacy_signal(request) or is_bot(request) or is_staff(p):
        return False
    return not (p is not None and await member_opted_out(db, p.user.id))


async def in_business_team(db: AsyncSession, business_id: uuid.UUID, p) -> bool:
    if p is None:
        return False
    return bool(
        await db.scalar(select(BusinessMember.id).where(BusinessMember.business_id == business_id, BusinessMember.user_id == p.user.id))
    )


async def in_organizer_team(db: AsyncSession, organizer_id: uuid.UUID, p) -> bool:
    if p is None:
        return False
    return bool(
        await db.scalar(
            select(OrganizerMember.id).where(OrganizerMember.organizer_id == organizer_id, OrganizerMember.user_id == p.user.id)
        )
    )


def _visitor(request: Request) -> str:
    """A key for the visitor that changes every day and can't be turned back into an address (HMAC with a secret)."""
    from app.core.deps import client_ip  # noqa: PLC0415 - deps imports services

    day = datetime.now(UTC).strftime("%Y-%m-%d")
    salt = hmac.new(get_settings().secret_key.encode(), f"analytics:{day}".encode(), hashlib.sha256).digest()
    raw = f"{client_ip(request) or ''}|{request.headers.get('user-agent', '')[:300]}"
    return hmac.new(salt, raw.encode(), hashlib.sha256).hexdigest()[:32]


async def first_time(request: Request, what: str) -> bool:
    """True once per visitor, item and action within half an hour (repeats are not counted). Redis failures count."""
    try:
        return bool(await get_redis().set(f"hk:an:seen:{_visitor(request)}:{what}", "1", nx=True, ex=DEDUPE_SECONDS))
    except Exception:  # noqa: BLE001
        return True


# ---------- days and zones ----------

_TZ_CACHE: dict[str, tuple[float, str]] = {}


async def platform_zone(db: AsyncSession) -> ZoneInfo:
    hit = _TZ_CACHE.get("platform")
    if hit is None or hit[0] < time.monotonic():
        name = str(await get_setting(db, "analytics.timezone") or "UTC")
        hit = (time.monotonic() + 60, name)
        _TZ_CACHE["platform"] = hit
    try:
        return ZoneInfo(hit[1])
    except Exception:  # noqa: BLE001
        return ZoneInfo("UTC")


def forget_zone() -> None:
    _TZ_CACHE.clear()


def zone(name: str | None, fallback: ZoneInfo) -> ZoneInfo:
    if not name:
        return fallback
    try:
        return ZoneInfo(name)
    except Exception:  # noqa: BLE001
        return fallback


def local_today(tz: ZoneInfo) -> date:
    return datetime.now(tz).date()


async def platform_today(db: AsyncSession) -> date:
    return local_today(await platform_zone(db))


async def business_zone(db: AsyncSession, business_id: uuid.UUID) -> ZoneInfo:
    """The zone of the business's primary location's city (or its country's default), else the platform's."""
    row = (
        await db.execute(
            select(City.timezone, Country.default_timezone)
            .select_from(BusinessLocation)
            .join(City, City.id == BusinessLocation.city_id)
            .join(Country, Country.id == City.country_id)
            .where(BusinessLocation.business_id == business_id)
            .order_by(BusinessLocation.is_primary.desc(), BusinessLocation.sort_order)
            .limit(1)
        )
    ).first()
    fallback = await platform_zone(db)
    return zone((row[0] or row[1]) if row else None, fallback)


async def item_today(db: AsyncSession, kind: str, item_id: uuid.UUID) -> date:
    """Today in a business's or event's own zone."""
    from app.models import Event  # noqa: PLC0415

    if kind == "business":
        return local_today(await business_zone(db, item_id))
    tz_name = await db.scalar(select(Event.timezone).where(Event.id == item_id)) if kind == "event" else None
    return local_today(zone(tz_name, await platform_zone(db)))


# ---------- writing counters ----------


async def bump_row(db: AsyncSession, model, key: str, item_id: uuid.UUID, day: date, col: str, n: int = 1) -> None:
    """+n on one column of a per-item daily row (business, event, organizer, offer statistics)."""
    stmt = insert(model).values(**{key: item_id, "day": day, col: n})
    await db.execute(stmt.on_conflict_do_update(index_elements=[key, "day"], set_={col: getattr(model, col) + n}))


async def bump_counter(db: AsyncSession, day: date, metric: str, dim: str = "", n: int = 1) -> None:
    stmt = insert(AnalyticsCounter).values(day=day, metric=metric, dim=dim, value=n)
    await db.execute(stmt.on_conflict_do_update(index_elements=["day", "metric", "dim"], set_={"value": AnalyticsCounter.value + n}))


async def buffer(*fields: tuple[str, int]) -> None:
    """Adds counts to the Redis buffer (moved to the database by `flush`). Errors are swallowed: analytics never break
    a page."""
    if not fields:
        return
    try:
        pipe = get_redis().pipeline()
        for f, n in fields:
            pipe.hincrby(BUFFER, f, n)
        await pipe.execute()
    except Exception:  # noqa: BLE001
        return


def _f(*parts) -> str:
    return SEP.join(str(x).replace(SEP, " ") for x in parts)


STAT_TABLES = {"business": (BusinessStatDay, "business_id"), "event": (EventStatDay, "event_id")}


async def flush(db: AsyncSession) -> int:
    """Moves the buffered counts to the database. The buffer is renamed first, so counts added meanwhile wait for the
    next run and none is moved twice; a batch left by a failed run is picked up again."""
    r = get_redis()
    batch = f"{BUFFER}:{uuid.uuid4().hex}"
    try:
        if await r.exists(BUFFER):
            await r.rename(BUFFER, batch)
    except Exception:  # noqa: BLE001
        return 0
    moved = 0
    async for key in r.scan_iter(match=f"{BUFFER}:*"):
        data = await r.hgetall(key)
        for field, value in data.items():
            n = int(value)
            parts = field.split(SEP)
            if parts[0] == "stat" and parts[1] in STAT_TABLES:
                model, col_key = STAT_TABLES[parts[1]]
                try:
                    async with db.begin_nested():  # the item may have been deleted meanwhile
                        await bump_row(db, model, col_key, uuid.UUID(parts[2]), date.fromisoformat(parts[3]), parts[4], n)
                except IntegrityError:
                    continue
            elif parts[0] == "ctr":
                await bump_counter(db, date.fromisoformat(parts[1]), parts[2], parts[3], n)
            elif parts[0] == "term":
                stmt = insert(SearchTermDay).values(day=date.fromisoformat(parts[1]), term=parts[2], **{parts[3]: n})
                await db.execute(
                    stmt.on_conflict_do_update(index_elements=["day", "term"], set_={parts[3]: getattr(SearchTermDay, parts[3]) + n})
                )
            moved += n
        await db.commit()
        await r.delete(key)
    return moved


# ---------- search ----------

PERSONAL = re.compile(r"@|https?://|www\.|\d[\d\s\-()+]{5,}\d")


def term_of(q: str) -> str:
    """The normalized search text kept for 'top searches', or '' when it shouldn't be kept (empty, too short, or it
    looks like an email address, a link or a phone number)."""
    t = " ".join(normalize(q or "").split())[:80].strip()
    if len(t) < 2 or PERSONAL.search(t) or sum(c.isdigit() for c in t) >= 6:
        return ""
    return t


async def record_search(db: AsyncSession, request: Request, p, *, q: str, page: int, city_id, results: list[dict], total: int):
    """Counts one search (first pages only) and its listed businesses and events, and returns a search id for result
    clicks (not linked to anyone; it expires after 30 minutes). None when the request isn't counted."""
    if page != 1 or not await countable(db, request, p):
        return None
    day = await platform_today(db)
    sid = secrets.token_urlsafe(12)
    term = term_of(q)
    fields: list[tuple[str, int]] = [(_f("ctr", day, "search.searches", ""), 1)]
    if city_id:
        fields.append((_f("ctr", day, "search.searches", f"city:{city_id}"), 1))
    if total == 0:
        fields.append((_f("ctr", day, "search.zero", ""), 1))
    if term:
        fields.append((_f("term", day, term, "searches"), 1))
        if total == 0:
            fields.append((_f("term", day, term, "zero"), 1))
    tz = await platform_zone(db)
    for x in results:
        if x.get("kind") in STAT_TABLES:
            local = local_today(zone((x.get("data") or {}).get("tz"), tz))
            fields.append((_f("stat", x["kind"], x["id"], local, "search_impressions"), 1))
    await buffer(*fields)
    try:
        items = [f"{x.get('kind')}:{x.get('id')}" for x in results]
        await get_redis().set(f"hk:an:sid:{sid}", json.dumps({"day": day.isoformat(), "term": term, "items": items}), ex=1800)
    except Exception:  # noqa: BLE001
        return None
    return sid


async def record_search_click(db: AsyncSession, request: Request, p, *, sid: str, kind: str, item_id: uuid.UUID) -> None:
    """A click on a search result: the item's click, and the search's conversion (once per search id)."""
    if not await countable(db, request, p):
        return
    r = get_redis()
    try:
        raw = await r.get(f"hk:an:sid:{sid}")
    except Exception:  # noqa: BLE001
        return
    if not raw:
        return
    info = json.loads(raw)
    if f"{kind}:{item_id}" not in info.get("items", []):
        return  # only results this search listed can be clicked from it
    day = info["day"]
    fields: list[tuple[str, int]] = [(_f("ctr", day, "search.clicks", ""), 1)]
    if kind in STAT_TABLES:
        fields.append((_f("stat", kind, item_id, await item_today(db, kind, item_id), "search_clicks"), 1))
    if await r.set(f"hk:an:sidc:{sid}", "1", nx=True, ex=1800):
        fields.append((_f("ctr", day, "search.converted", ""), 1))
        if info.get("term"):
            fields.append((_f("term", day, info["term"], "clicks"), 1))
    await buffer(*fields)


# ---------- active members ----------


def month_start(d: date) -> date:
    return d.replace(day=1)


async def note_activity(request: Request, user, sess) -> None:
    """Counts a signed-in member as active once per day (platform zone), and once per month for monthly active,
    returning and retention. Only users.last_active_on is kept."""
    from app.core.db import SessionLocal  # noqa: PLC0415

    if privacy_signal(request) or is_bot(request):
        return
    try:
        async with SessionLocal() as db:
            tz = await platform_zone(db)
            today = local_today(tz)
            if user.last_active_on is not None and user.last_active_on >= today:
                return
            from app.services.rbac import effective_permissions  # noqa: PLC0415

            perms, _roles, pending = await effective_permissions(db, user, sess)
            if pending or "admin.access" in perms or await member_opted_out(db, user.id):
                return
            row = (
                await db.execute(
                    text(
                        "UPDATE users u SET last_active_on = :d FROM (SELECT id, last_active_on AS old FROM users "
                        "WHERE id = :id FOR UPDATE) o WHERE u.id = o.id AND (o.old IS NULL OR o.old < :d) "
                        "RETURNING o.old, u.created_at"
                    ),
                    {"d": today, "id": user.id},
                )
            ).first()
            if row is not None:
                old, created = row
                month = month_start(today)
                await bump_counter(db, today, "users.active")
                if old is None or month_start(old) < month:
                    await bump_counter(db, month, "users.mau")
                    cohort = month_start(created.astimezone(tz).date())
                    stmt = insert(AnalyticsCohort).values(cohort_month=cohort, active_month=month, members=1)
                    await db.execute(
                        stmt.on_conflict_do_update(
                            index_elements=["cohort_month", "active_month"], set_={"members": AnalyticsCohort.members + 1}
                        )
                    )
                    if old is not None:
                        await bump_counter(db, month, "users.returning")
            await db.commit()
        set_committed_value(user, "last_active_on", today)
    except Exception:  # noqa: BLE001 - analytics never break a request
        return
