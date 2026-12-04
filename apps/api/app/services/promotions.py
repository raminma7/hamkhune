"""Paid placements (Phase 6): featured businesses and events on the home page, country, city and category pages and
above search results, and sponsorship of the weekly newsletter (Phase 8, app/services/newsletter.py).

Placements are defined here; administrators enable them, set how many campaigns may run at once for the same target
(`max_live`) and sell packages (placement × days × price rows). A buyer picks a start day with a free slot and pays; the
slot is held while the checkout is open; once the provider confirms the payment the campaign waits for a reviewer
(content type "campaign" in the moderation queue); a rejection refunds it in full. Plans may include promotion days
(credits) that book a campaign without paying. Campaigns are always shown with a Featured/Sponsored label, never mixed
into the ranked results, and stop by themselves at their end.
"""

import contextvars
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError, not_found
from app.models import (
    Business,
    BusinessCategory,
    Campaign,
    CampaignStatDay,
    City,
    Country,
    Currency,
    Event,
    EventCategory,
    Organizer,
    PackagePrice,
    Payment,
    PlacementSetting,
    PromotionCredit,
    PromotionPackage,
    User,
)
from app.models.base import utcnow
from app.services import homepage, search
from app.services import moderation as mod
from app.services.notifications import Outgoing, notify


@dataclass(frozen=True)
class Placement:
    key: str
    target: str  # none | country | city | category: what a campaign must name
    subjects: tuple[str, ...] = ("business", "event")
    available: bool = True  # False: defined, but nothing can be sold or shown yet


PLACEMENTS: tuple[Placement, ...] = (
    Placement("home", "none"),  # the home page's Featured sections (optionally only for one country or city)
    Placement("country", "country"),  # listings of a country page
    Placement("city", "city"),  # listings of a city page
    Placement("category", "category"),  # a category's listings (optionally in one city)
    Placement("search", "none"),  # above search results that match (optionally in one country or city)
    # Newsletter sponsorship (Phase 8): a Sponsored item in the weekly editions sent while the campaign is live
    # (optionally only in one country's or city's editions).
    Placement("newsletter", "none"),
)
PLACEMENTS_BY_KEY = {p.key: p for p in PLACEMENTS}
SUBJECT_FEATURE = {"business": "advertising", "event": "event_promotion"}
SLOT_STATUSES = ("pending", "published")


def placement(key: str) -> Placement:
    p = PLACEMENTS_BY_KEY.get(key)
    if p is None:
        raise not_found("Placement")
    return p


async def setting(db: AsyncSession, key: str) -> PlacementSetting:
    row = await db.get(PlacementSetting, key)
    return row or PlacementSetting(key=key, enabled=False, max_live=1, priority=0)


def live_clause(now: datetime | None = None):
    now = now or utcnow()
    return and_(Campaign.status == "published", Campaign.paused.is_(False), Campaign.starts_at <= now, Campaign.ends_at > now)


def is_live(c: Campaign, now: datetime | None = None) -> bool:
    now = now or utcnow()
    return c.status == "published" and not c.paused and c.starts_at <= now < c.ends_at


def state(c: Campaign, now: datetime | None = None) -> str:
    """What the owner sees: awaiting_payment, in_review, scheduled, live, ended, rejected, suspended, paused."""
    now = now or utcnow()
    if c.status == "draft":
        return "awaiting_payment"
    if c.status == "pending":
        return "in_review"
    if c.status in ("rejected", "suspended", "archived"):
        return c.status
    if c.ends_at <= now:
        return "ended"
    if c.paused:
        return "paused"
    return "live" if c.starts_at <= now else "scheduled"


# ---------- targets and slots ----------


@dataclass
class Target:
    country_id: uuid.UUID | None = None
    city_id: uuid.UUID | None = None
    category: str | None = None


async def check_target(db: AsyncSession, p: Placement, subject: str, t: Target) -> Target:
    """Validates the target a placement needs (enabled places, an existing category of the subject's kind)."""
    if t.city_id is not None:
        city = await db.get(City, t.city_id)
        if city is None or not city.enabled:
            raise ApiError(422, "invalid_target", "Choose an available city.", field="city_id")
        t.country_id = city.country_id
    if t.country_id is not None:
        c = await db.get(Country, t.country_id)
        if c is None or not c.enabled:
            raise ApiError(422, "invalid_target", "Choose an available country.", field="country_id")
    if t.category:
        model = BusinessCategory if subject == "business" else EventCategory
        if not await db.scalar(select(model.id).where(model.key == t.category, model.enabled)):
            raise ApiError(422, "invalid_target", "Choose an available category.", field="category")
    need = {"country": t.country_id, "city": t.city_id, "category": t.category}.get(p.target, True)
    if not need:
        raise ApiError(422, "target_required", "Choose where the promotion appears.", field=p.target)
    if p.target == "country":
        t.city_id = None
    return t


def _same_target(p: str, t: Target):
    conds = [Campaign.placement == p]
    for col, v in (
        (Campaign.target_country_id, t.country_id),
        (Campaign.target_city_id, t.city_id),
        (Campaign.target_category, t.category),
    ):
        conds.append(col.is_(None) if v is None else col == v)
    return and_(*conds)


def _occupying(now: datetime):
    return or_(Campaign.status.in_(SLOT_STATUSES), and_(Campaign.status == "draft", Campaign.hold_until > now))


async def taken(db: AsyncSession, p: str, t: Target, start: datetime, end: datetime) -> int:
    """The most campaigns that run at the same moment within [start, end) for this placement and target. Only from now
    on: a campaign that already ended (early, after a refund, or earlier today) frees its slot."""
    now = utcnow()
    start = max(start, now)
    if start >= end:
        return 0
    rows = (
        await db.execute(
            select(Campaign.starts_at, Campaign.ends_at).where(
                _same_target(p, t), _occupying(now), Campaign.paused.is_(False), Campaign.starts_at < end, Campaign.ends_at > start
            )
        )
    ).all()
    if not rows:
        return 0
    points = sorted({max(s, start) for s, _ in rows} | {start})
    return max(sum(1 for s, e in rows if s <= x < e) for x in points)


def day_start(d: date) -> datetime:
    return datetime.combine(d, time(0, 0), UTC)


async def available_starts(db: AsyncSession, p: str, t: Target, days: int, horizon: int = 90) -> list[str]:
    """Start days (UTC) within the horizon whose whole run has a free slot."""
    st = await setting(db, p)
    today = utcnow().date()
    out = []
    for i in range(horizon):
        d = today + timedelta(days=i)
        if await taken(db, p, t, day_start(d), day_start(d + timedelta(days=days))) < st.max_live:
            out.append(d.isoformat())
    return out


async def lock_slot(db: AsyncSession, p: str, t: Target) -> None:
    """Serialises bookings of one placement and target, so two buyers can't take the last slot together."""
    key = f"{p}|{t.country_id}|{t.city_id}|{t.category}"
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))").bindparams(k=key))


async def subject_ok(db: AsyncSession, subject: str, business: Business | None, event: Event | None, start: datetime) -> None:
    if subject == "business":
        if business is None or business.status != "published" or business.operating_status == "permanently_closed":
            raise ApiError(409, "subject_not_promotable", "Only published, open businesses can be promoted.")
    else:
        end = event.ends_at or event.starts_at if event else None
        if event is None or event.status != "published" or event.schedule_status == "cancelled" or end is None or end <= start:
            raise ApiError(409, "subject_not_promotable", "Only published, upcoming events can be promoted, before they end.")


async def book(
    db: AsyncSession,
    *,
    user: User,
    p: Placement,
    subject: str,
    business: Business | None,
    event: Event | None,
    organizer: Organizer | None,
    t: Target,
    start_day: date,
    days: int,
    source: str,
    package: PromotionPackage | None = None,
) -> Campaign:
    """Reserves a slot: a draft held for the checkout (purchase) or a campaign waiting for review (credit, admin)."""
    if not p.available:
        raise ApiError(409, "placement_unavailable", "This placement isn't available yet.")
    st = await setting(db, p.key)
    if not st.enabled and source != "admin":
        raise ApiError(409, "placement_unavailable", "This placement isn't available yet.")
    if subject not in p.subjects:
        raise ApiError(422, "invalid_input", "This placement isn't for this kind of item.", field="placement")
    if start_day < utcnow().date():
        raise ApiError(422, "invalid_input", "Choose a start day from today on.", field="starts_on")
    if days < 1 or days > 366:
        raise ApiError(422, "invalid_input", "Choose between 1 and 366 days.", field="days")
    t = await check_target(db, p, subject, t)
    start, end = day_start(start_day), day_start(start_day + timedelta(days=days))
    await subject_ok(db, subject, business, event, start)
    await lock_slot(db, p.key, t)
    if await taken(db, p.key, t, start, end) >= st.max_live:
        raise ApiError(409, "slot_unavailable", "There's no free slot for these days. Choose another start day.")
    from app.services.registry import get_setting  # noqa: PLC0415

    hold = int(await get_setting(db, "billing.slot_hold_minutes"))
    c = Campaign(
        id=uuid.uuid4(),
        package_id=package.id if package else None,
        placement=p.key,
        subject=subject,
        business_id=business.id if business else None,
        event_id=event.id if event else None,
        organizer_id=organizer.id if organizer else None,
        owner_id=user.id,
        target_country_id=t.country_id,
        target_city_id=t.city_id,
        target_category=t.category,
        starts_at=start,
        ends_at=end,
        source=source,
        status="draft" if source == "purchase" else ("published" if source == "admin" else "pending"),
        hold_until=utcnow() + timedelta(minutes=hold) if source == "purchase" else None,
        created_by=user.id,
    )
    db.add(c)
    await db.flush()
    return c


async def package_price(db: AsyncSession, package: PromotionPackage, country: Country | None) -> tuple[PackagePrice, Currency] | None:
    """The package's price for `country` (a country-specific price wins), in an enabled currency."""
    rows = (
        await db.execute(
            select(PackagePrice, Currency)
            .join(Currency, Currency.id == PackagePrice.currency_id)
            .where(PackagePrice.package_id == package.id, PackagePrice.enabled, Currency.enabled)
        )
    ).all()
    from app.services.billing import _pick_prices  # noqa: PLC0415

    picked = _pick_prices(rows, country.id if country else None, lambda pr: (pr.package_id, pr.currency_id))
    return sorted(picked, key=lambda r: (r[0].country_id is None, r[1].code))[0] if picked else None


async def offers(db: AsyncSession, subject: str, country: Country | None) -> list[dict]:
    """Enabled packages for businesses or events, in enabled placements, with their price for `country`."""
    rows = (
        (
            await db.execute(
                select(PromotionPackage)
                .join(PlacementSetting, PlacementSetting.key == PromotionPackage.placement)
                .where(PromotionPackage.enabled, PromotionPackage.subject == subject, PlacementSetting.enabled)
                .order_by(PromotionPackage.sort_order, PromotionPackage.name_en)
            )
        )
        .scalars()
        .all()
    )
    out = []
    for pkg in rows:
        if not PLACEMENTS_BY_KEY.get(pkg.placement, Placement("x", "none", available=False)).available:
            continue
        pp = await package_price(db, pkg, country)
        if pp is None:
            continue
        pr, cur = pp
        out.append(
            package_out(pkg)
            | {"price": {"id": pr.id, "amount_minor": pr.amount_minor, "currency": cur.code, "minor_units": cur.minor_units}}
        )
    return out


def package_out(pkg: PromotionPackage) -> dict:
    return {
        "id": pkg.id,
        "placement": pkg.placement,
        "target": PLACEMENTS_BY_KEY[pkg.placement].target if pkg.placement in PLACEMENTS_BY_KEY else "none",
        "subject": pkg.subject,
        "name_en": pkg.name_en,
        "name_fa": pkg.name_fa,
        "description_en": pkg.description_en,
        "description_fa": pkg.description_fa,
        "duration_days": pkg.duration_days,
        "enabled": pkg.enabled,
        "sort_order": pkg.sort_order,
    }


async def campaign_out(db: AsyncSession, c: Campaign, *, stats: bool = True) -> dict:
    pkg = await db.get(PromotionPackage, c.package_id) if c.package_id else None
    city = await db.get(City, c.target_city_id) if c.target_city_id else None
    country = await db.get(Country, c.target_country_id) if c.target_country_id else None
    subject_name = ""
    if c.business_id:
        b = await db.get(Business, c.business_id)
        subject_name = b.name if b else ""
    elif c.event_id:
        e = await db.get(Event, c.event_id)
        subject_name = e.title if e else ""
    out = {
        "id": c.id,
        "placement": c.placement,
        "subject": c.subject,
        "subject_name": subject_name,
        "business_id": c.business_id,
        "event_id": c.event_id,
        "organizer_id": c.organizer_id,
        "package": package_out(pkg) if pkg else None,
        "target": {
            "country": {"id": country.id, "code": country.code, "name_en": country.name_en, "name_fa": country.name_fa}
            if country
            else None,
            "city": {"id": city.id, "name_en": city.name_en, "name_fa": city.name_fa} if city else None,
            "category": c.target_category,
        },
        "starts_at": c.starts_at,
        "ends_at": c.ends_at,
        "source": c.source,
        "status": c.status,
        "state": state(c),
        "paused": c.paused,
        "payment_id": c.payment_id,
        "note": c.note,
        "created_at": c.created_at,
    }
    if stats:
        out["stats"] = await totals(db, c.id)
    return out


async def credit_book(db: AsyncSession, c: Campaign, days: int) -> None:
    if c.business_id is None:
        raise ApiError(409, "no_credits", "Promotion days come with a business plan.")
    from app.services.billing import credit_balance  # noqa: PLC0415

    bal = (await credit_balance(db, c.business_id)).get(c.placement, 0)
    if bal < days:
        raise ApiError(409, "no_credits", "There aren't enough promotion days left.", balance=bal)
    c.credit_days = days
    db.add(PromotionCredit(business_id=c.business_id, placement=c.placement, days=-days, reason="used", campaign_id=c.id))


# ---------- payment confirmed ----------


async def paid(db: AsyncSession, pay: Payment) -> list[Outgoing] | None:
    """The provider confirmed the payment: the campaign goes to review. None when the campaign no longer waits for
    this payment (its hold was released): the caller refunds it."""
    cid = (pay.purpose or {}).get("campaign_id")
    c = await db.get(Campaign, uuid.UUID(cid)) if cid else None
    if c is None or c.status != "draft" or c.payment_id != pay.id:
        return None
    c.hold_until = None
    return await mod.transition(db, "campaign", c, "pending", actor_id=pay.payer_id, role=mod.OWNER)


async def _campaign_changed(db: AsyncSession, c: Campaign, frm: str, to: str, role: str) -> list[Outgoing]:
    """A rejected campaign is refunded in full (or its promotion days returned)."""
    out: list[Outgoing] = []
    if to == "rejected" and frm == "pending":
        if c.source == "credit" and c.credit_days:
            db.add(
                PromotionCredit(business_id=c.business_id, placement=c.placement, days=c.credit_days, reason="restored", campaign_id=c.id)
            )
        elif c.payment_id:
            from app.services import billing  # noqa: PLC0415

            pay = await db.get(Payment, c.payment_id)
            if pay is not None and pay.status in ("succeeded", "partially_refunded") and pay.total_minor - pay.refunded_minor > 0:
                out += await billing.refund(
                    db, pay, pay.total_minor - pay.refunded_minor, reason="campaign_rejected", note="", actor_id=None
                )
    if c.event_id:
        await sync_event(db, c.event_id)
    return out


def _label(c: Campaign) -> str:
    return f"{c.placement} · {c.starts_at.date().isoformat()}"


mod.MODERATABLE["campaign"] = mod.Adapter(
    Campaign,
    _label,
    lambda c: c.owner_id,
    "/account/billing",
    None,
    on_change=_campaign_changed,
    summary=lambda c: {
        "placement": c.placement,
        "subject": c.subject,
        "business_id": str(c.business_id) if c.business_id else None,
        "event_id": str(c.event_id) if c.event_id else None,
        "starts_at": c.starts_at.isoformat(),
        "ends_at": c.ends_at.isoformat(),
        "source": c.source,
    },
)


# ---------- showing campaigns ----------

# Campaigns behind the items a request is about to show: (kind, item id) -> campaign ids, for counting impressions.
_served: contextvars.ContextVar[dict | None] = contextvars.ContextVar("hk_promo_served", default=None)


def _remember(pairs: dict[tuple[str, str], list[str]]) -> None:
    cur = _served.get() or {}
    for k, v in pairs.items():
        cur.setdefault(k, []).extend(v)
    _served.set(cur)


async def _live(db: AsyncSession, placements: list[str], subject: str | None, extra=()) -> list[Campaign]:
    q = select(Campaign).where(live_clause(), Campaign.placement.in_(placements), *extra)
    if subject:
        q = q.where(Campaign.subject == subject)
    rows = list((await db.execute(q.order_by(Campaign.starts_at))).scalars())
    prio = {r.key: r.priority for r in (await db.execute(select(PlacementSetting))).scalars()}
    return sorted(rows, key=lambda c: -prio.get(c.placement, 0))


def _item(c: Campaign) -> tuple[str, str]:
    return (c.subject, str(c.business_id if c.subject == "business" else c.event_id))


def _collect(rows: list[Campaign]) -> list[tuple[str, str]]:
    pairs: dict[tuple[str, str], list[str]] = {}
    for c in rows:
        pairs.setdefault(_item(c), []).append(str(c.id))
    _remember(pairs)
    return list(pairs.keys())


async def featured_source(db: AsyncSession, kind: str, country_id, city_id, limit: int) -> list[str]:
    """Home page Featured sections: live "home" campaigns for the visitor's place (or for everywhere)."""
    extra = [
        or_(Campaign.target_country_id.is_(None), Campaign.target_country_id == country_id)
        if country_id
        else Campaign.target_country_id.is_(None),
        or_(Campaign.target_city_id.is_(None), Campaign.target_city_id == city_id) if city_id else Campaign.target_city_id.is_(None),
    ]
    rows = await _live(db, ["home"], kind, extra)
    if not rows:
        from app.services.registry import is_enabled  # noqa: PLC0415

        return [] if await is_enabled(db, SUBJECT_FEATURE[kind]) else None
    return [i for _, i in _collect(rows)][: limit * 2]


async def sponsored_source(db: AsyncSession, kinds: list[str], country_id, city_id, filters=None) -> list[tuple[str, str]]:
    """Above search results and on country, city and category listings (all served by search with filters)."""
    cats = list(getattr(filters, "categories", None) or [])
    rows: list[Campaign] = []
    kinds = [k for k in kinds if k in ("business", "event")] if kinds else ["business", "event"]
    for subject in kinds:
        place = [
            or_(Campaign.target_country_id.is_(None), Campaign.target_country_id == country_id)
            if country_id
            else Campaign.target_country_id.is_(None),
            or_(Campaign.target_city_id.is_(None), Campaign.target_city_id == city_id) if city_id else Campaign.target_city_id.is_(None),
        ]
        rows += await _live(db, ["search"], subject, place)
        if country_id and not city_id:
            rows += await _live(db, ["country"], subject, [Campaign.target_country_id == country_id])
        if city_id:
            rows += await _live(db, ["city"], subject, [Campaign.target_city_id == city_id])
        if cats:
            cat_place = (
                [or_(Campaign.target_city_id.is_(None), Campaign.target_city_id == city_id)]
                if city_id
                else [Campaign.target_city_id.is_(None)]
            )
            rows += await _live(db, ["category"], subject, [Campaign.target_category.in_(cats), *cat_place])
    return _collect(rows)


async def mark_shown(db: AsyncSession, items: list[dict]) -> None:
    """Counts an impression for the campaigns behind items actually shown, and adds their campaign id (for clicks)."""
    served = _served.get() or {}
    ids: list[str] = []
    for it in items:
        cids = served.get((it.get("kind"), str(it.get("id"))))
        if cids:
            it["campaign_id"] = cids[0]
            ids.append(cids[0])
    _served.set(None)
    if ids:
        await count(ids, "impressions")


def _redis_key(cid: str, field: str, day: str) -> str:
    return f"hk:promo:{field}:{cid}:{day}"


async def count(ids: list[str], field: str) -> None:
    from app.core.ratelimit import get_redis  # noqa: PLC0415

    day = utcnow().date().isoformat()
    try:
        r = get_redis()
        for cid in ids:
            await r.incr(_redis_key(cid, field, day))
            await r.expire(_redis_key(cid, field, day), 8 * 86400)
    except Exception:  # noqa: BLE001 - statistics never break a page
        return


async def flush_stats(db: AsyncSession) -> int:
    """Moves the counters from Redis into campaign_stats_daily (hourly job)."""
    from app.core.ratelimit import get_redis  # noqa: PLC0415

    r = get_redis()
    moved = 0
    for field in ("impressions", "clicks"):
        async for key in r.scan_iter(match=f"hk:promo:{field}:*"):
            _, _, _, cid, day = key.split(":", 4)
            n = int(await r.getdel(key) or 0)
            if not n:
                continue
            try:
                camp = uuid.UUID(cid)
            except ValueError:
                continue
            if await db.get(Campaign, camp) is None:
                continue
            stmt = pg_insert(CampaignStatDay).values(campaign_id=camp, day=day, **{"impressions": 0, "clicks": 0, field: n})
            stmt = stmt.on_conflict_do_update(index_elements=["campaign_id", "day"], set_={field: getattr(CampaignStatDay, field) + n})
            await db.execute(stmt)
            moved += n
    return moved


async def totals(db: AsyncSession, cid: uuid.UUID) -> dict:
    row = (
        await db.execute(
            select(func.coalesce(func.sum(CampaignStatDay.impressions), 0), func.coalesce(func.sum(CampaignStatDay.clicks), 0)).where(
                CampaignStatDay.campaign_id == cid
            )
        )
    ).one()
    imp, clk = int(row[0]), int(row[1])
    from app.core.ratelimit import get_redis  # noqa: PLC0415

    try:
        r = get_redis()
        day = utcnow().date().isoformat()
        imp += int(await r.get(_redis_key(str(cid), "impressions", day)) or 0)
        clk += int(await r.get(_redis_key(str(cid), "clicks", day)) or 0)
    except Exception:  # noqa: BLE001
        pass
    return {"impressions": imp, "clicks": clk}


# ---------- lifecycle ----------


async def sync_event(db: AsyncSession, event_id: uuid.UUID) -> None:
    """Keeps `events.promotion` ("featured" while a campaign is live) for the event page and dashboards."""
    e = await db.get(Event, event_id)
    if e is None:
        return
    live = await db.scalar(select(Campaign.id).where(Campaign.event_id == event_id, live_clause()).limit(1))
    e.promotion = "featured" if live else "none"


async def tick(db: AsyncSession) -> list[Outgoing]:
    """Hourly: ends campaigns of past or cancelled events, tells owners when campaigns start and end, keeps event
    flags, releases holds of abandoned checkouts and moves the counters into the database."""
    now = utcnow()
    out: list[Outgoing] = []
    # Events that are over end their campaigns.
    rows = (
        await db.execute(
            select(Campaign, Event)
            .join(Event, Event.id == Campaign.event_id)
            .where(
                Campaign.ends_at > now,
                Campaign.status.in_(SLOT_STATUSES),
                or_(func.coalesce(Event.ends_at, Event.starts_at) <= now, Event.schedule_status == "cancelled"),
            )
        )
    ).all()
    for c, _ in rows:
        c.ends_at = now
    for c in (await db.execute(select(Campaign).where(Campaign.status == "draft", Campaign.hold_until <= now))).scalars().all():
        pay = await db.get(Payment, c.payment_id) if c.payment_id else None
        if pay is None or pay.status != "pending":
            await db.delete(c)
    for c in (await db.execute(select(Campaign).where(live_clause(now), Campaign.started_notified.is_(False)))).scalars().all():
        c.started_notified = True
        out += await _notice(db, c, "campaign.started")
    for c in (
        (
            await db.execute(
                select(Campaign).where(Campaign.status == "published", Campaign.ends_at <= now, Campaign.ended_notified.is_(False))
            )
        )
        .scalars()
        .all()
    ):
        c.ended_notified = True
        out += await _notice(db, c, "campaign.ended")
    events = set((await db.execute(select(Campaign.event_id).where(Campaign.event_id.is_not(None)))).scalars())
    for eid in events:
        await sync_event(db, eid)
    await flush_stats(db)
    return out


async def _notice(db: AsyncSession, c: Campaign, kind: str) -> list[Outgoing]:
    user = await db.get(User, c.owner_id) if c.owner_id else None
    if user is None:
        return []
    o = await campaign_out(db, c, stats=False)
    return await notify(db, user, kind, link="/account/billing", item=o["subject_name"], placement=c.placement)


# Registered once at import: home page Featured sections and the sponsored block of search, place and category pages.
homepage.FEATURED_SOURCES["business"] = featured_source
homepage.FEATURED_SOURCES["event"] = featured_source
search.SPONSORED_SOURCES.append(sponsored_source)
search.SHOWN_HOOKS.append(mark_shown)
