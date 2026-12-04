"""Analytics reports: ranges, comparisons, buckets, suppression of small counts, and the reports themselves.

Every report answers the same shape:

    {range, compare, granularity, min_count, currencies, metrics: [...], series: [...], breakdowns: [...], notes: [...]}

- `metrics`: {key, value, previous, change, direction, suppressed, currency}. Money is in minor units of `currency`;
  amounts in different currencies are separate entries and are never added. `previous` is the comparison period's.
- `series`: {key, currency, points: [{d, v, pv}]} bucketed by day (≤ 92 days), week (≤ 366) or month. Series of
  identity-linked metrics are never shown per day.
- `breakdowns`: {key, rows: [{id, label_en, label_fa, value}], other} — sensitive rows below the minimum, and rows
  beyond the first ten, are merged into `other`.
- Identity-linked (`sensitive`) values between 1 and analytics.min_count − 1 come back as value null with
  `suppressed: true` (the screens say "fewer than N").
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import Date, and_, cast, func, literal_column, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.models import (
    AnalyticsCohort,
    AnalyticsCounter,
    AnalyticsDay,
    AnalyticsMonth,
    Business,
    BusinessCategory,
    BusinessFavorite,
    BusinessFollow,
    BusinessStatDay,
    Campaign,
    CampaignStatDay,
    City,
    Country,
    Currency,
    Event,
    EventCategory,
    EventSave,
    EventStatDay,
    Offer,
    OfferStatDay,
    Organizer,
    OrganizerFollow,
    OrganizerStatDay,
    Payment,
    Payout,
    Refund,
    Review,
    ReviewReply,
    SearchTermDay,
    Subscription,
    Ticket,
    TicketOrder,
    TicketOrderItem,
    TicketRequest,
    TicketType,
    User,
)
from app.services.analytics import local_today, platform_zone
from app.services.analytics_metrics import BY_KEY
from app.services.registry import get_setting

MAX_DAYS = 731
TOP = 10


# ---------- ranges ----------


def _minus_year(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:  # 29 February
        return d.replace(year=d.year - 1, day=28)


@dataclass(frozen=True)
class Range:
    start: date
    end: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def dates(self) -> list[date]:
        return [self.start + timedelta(days=i) for i in range(self.days)]

    def out(self) -> dict:
        return {"from": self.start.isoformat(), "to": self.end.isoformat(), "days": self.days}

    def instants(self, tz: ZoneInfo) -> tuple[datetime, datetime]:
        """The range as [start, end) instants in a zone."""
        return datetime.combine(self.start, time.min, tz), datetime.combine(self.end + timedelta(days=1), time.min, tz)


def parse_range(start: date | None, end: date | None, today: date, *, floor: date | None = None) -> Range:
    end = end or today
    start = start or end - timedelta(days=29)
    if start > end:
        raise ApiError(422, "analytics_range_invalid", "The start date is after the end date.", field="from")
    if (end - start).days + 1 > MAX_DAYS:
        raise ApiError(422, "analytics_range_too_long", "Choose at most two years.", field="from")
    if floor is not None and start < floor:
        start = min(floor, end)  # a plan's statistics window
    return Range(start, end)


def compare_of(r: Range, mode: str) -> Range | None:
    if mode == "previous":
        return Range(r.start - timedelta(days=r.days), r.start - timedelta(days=1))
    if mode == "year":
        return Range(_minus_year(r.start), _minus_year(r.end))
    return None


def granularity(r: Range, sensitive: bool = False) -> str:
    g = "day" if r.days <= 92 else "week" if r.days <= 366 else "month"
    return "week" if sensitive and g == "day" else g


def buckets(r: Range, g: str) -> list[tuple[date, date]]:
    out: list[tuple[date, date]] = []
    if g == "month":
        d = r.start
        while d <= r.end:
            nxt = (d.replace(day=1) + timedelta(days=32)).replace(day=1)
            out.append((d, min(nxt - timedelta(days=1), r.end)))
            d = nxt
        return out
    step = 1 if g == "day" else 7
    d = r.start
    while d <= r.end:
        out.append((d, min(d + timedelta(days=step - 1), r.end)))
        d += timedelta(days=step)
    return out


def ratio(a: float | None, b: float | None) -> float | None:
    return None if not b or a is None else round(a / b, 4)


# ---------- the report ----------


@dataclass
class Report:
    range: Range
    compare: Range | None
    min_count: int
    suppress: bool = True
    metrics: list[dict] = field(default_factory=list)
    series_: list[dict] = field(default_factory=list)
    breakdowns: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    currencies: dict[str, int] = field(default_factory=dict)
    extra: dict = field(default_factory=dict)

    def sensitive(self, key: str) -> bool:
        m = BY_KEY.get(key)
        return self.suppress and m is not None and m.sensitive

    def hidden(self, key: str, v) -> bool:
        return self.sensitive(key) and v is not None and 0 < v < self.min_count

    def metric(self, key: str, value, previous=None, *, currency: str | None = None) -> None:
        assert key in BY_KEY, key
        hide = self.hidden(key, value)
        hide_prev = self.hidden(key, previous)
        change = None
        if not hide and not hide_prev and value is not None and previous:
            change = round((value - previous) / previous, 4)
        direction = None
        if not hide and not hide_prev and value is not None and previous is not None and self.compare is not None:
            direction = "up" if value > previous else "down" if value < previous else "same"
        self.metrics.append(
            {
                "key": key,
                "value": None if hide else value,
                "previous": None if hide_prev else previous,
                "change": change,
                "direction": direction,
                "suppressed": hide,
                "previous_suppressed": hide_prev,
                "currency": currency,
            }
        )

    def series(self, key: str, cur: dict[date, float], prev: dict[date, float] | None = None, *, currency: str | None = None) -> None:
        assert key in BY_KEY, key
        g = granularity(self.range, self.sensitive(key))
        points = []
        pb = buckets(self.compare, g) if self.compare and prev is not None else []
        for i, (a, b) in enumerate(buckets(self.range, g)):
            v = sum(val for d, val in cur.items() if a <= d <= b)
            pv = None
            if i < len(pb):
                pa, pz = pb[i]
                pv = sum(val for d, val in (prev or {}).items() if pa <= d <= pz)
            point = {"d": a.isoformat(), "v": None if self.hidden(key, v) else v, "pv": None if self.hidden(key, pv) else pv}
            if self.hidden(key, v) or self.hidden(key, pv):
                point["suppressed"] = True
            points.append(point)
        self.series_.append({"key": key, "currency": currency, "granularity": g, "points": points})

    def breakdown(self, key: str, rows: list[dict], *, currency: str | None = None, top: int = TOP) -> None:
        rows = sorted([r for r in rows if r["value"]], key=lambda r: -r["value"])
        other = 0
        kept = []
        for r in rows:
            if (self.hidden(key, r["value"])) or len(kept) >= top:
                other += r["value"]
            else:
                kept.append(r)
        self.breakdowns.append(
            {
                "key": key,
                "currency": currency,
                "rows": kept,
                "other": None if self.hidden(key, other) else other,
                "other_suppressed": self.hidden(key, other),
            }
        )

    def out(self) -> dict:
        return {
            "range": self.range.out(),
            "compare": self.compare.out() if self.compare else None,
            "granularity": granularity(self.range),
            "min_count": self.min_count,
            "currencies": self.currencies,
            "metrics": self.metrics,
            "series": self.series_,
            "breakdowns": self.breakdowns,
            "notes": self.notes,
        } | self.extra


async def new_report(db: AsyncSession, r: Range, compare: str, *, suppress: bool = True) -> Report:
    return Report(r, compare_of(r, compare), int(await get_setting(db, "analytics.min_count")), suppress)


async def cutoff(db: AsyncSession) -> date:
    """Days before this month start were folded into monthly totals."""
    keep = int(await get_setting(db, "analytics.daily_retention_days"))
    return (local_today(await platform_zone(db)) - timedelta(days=keep)).replace(day=1)


# ---------- readers ----------


def _sum(d: dict[date, float]) -> float:
    return sum(d.values())


async def stat_days(
    db: AsyncSession, model, key_col: str, ids: list, cols: tuple[str, ...], r: Range, source: str
) -> dict[str, dict[date, int]]:
    """Per-day sums of the item counters over `ids`, plus monthly totals for folded months (dated on their first
    day)."""
    out: dict[str, dict[date, int]] = {c: {} for c in cols}
    if not ids:
        return out
    key = getattr(model, key_col)
    rows = (
        await db.execute(
            select(model.day, *[func.sum(getattr(model, c)) for c in cols])
            .where(key.in_(ids), model.day >= r.start, model.day <= r.end)
            .group_by(model.day)
        )
    ).all()
    for row in rows:
        for c, v in zip(cols, row[1:], strict=True):
            out[c][row[0]] = int(v or 0)
    if r.start < await cutoff(db):
        months = (
            await db.execute(
                select(AnalyticsMonth.month, AnalyticsMonth.metric, func.sum(AnalyticsMonth.value))
                .where(
                    AnalyticsMonth.source == source,
                    AnalyticsMonth.item_id.in_(ids),
                    AnalyticsMonth.metric.in_(cols),
                    AnalyticsMonth.month >= r.start.replace(day=1),
                    AnalyticsMonth.month <= r.end,
                )
                .group_by(AnalyticsMonth.month, AnalyticsMonth.metric)
            )
        ).all()
        for m, metric, v in months:
            day = max(m, r.start)
            out[metric][day] = out[metric].get(day, 0) + int(v or 0)
    return out


async def campaign_days(db: AsyncSession, campaign_ids: list, r: Range) -> dict[str, dict[date, int]]:
    out: dict[str, dict[date, int]] = {"impressions": {}, "clicks": {}}
    if not campaign_ids:
        return out
    rows = (
        await db.execute(
            select(CampaignStatDay.day, func.sum(CampaignStatDay.impressions), func.sum(CampaignStatDay.clicks))
            .where(
                CampaignStatDay.campaign_id.in_(campaign_ids),
                CampaignStatDay.day >= r.start.isoformat(),
                CampaignStatDay.day <= r.end.isoformat(),
            )
            .group_by(CampaignStatDay.day)
        )
    ).all()
    for d, imp, clk in rows:
        out["impressions"][date.fromisoformat(d)] = int(imp or 0)
        out["clicks"][date.fromisoformat(d)] = int(clk or 0)
    return out


def local_date(col, tz_name):
    """The local calendar day of a timestamp column in a zone (a name or a column)."""
    return cast(func.timezone(tz_name, col), Date)


async def count_by_day(db: AsyncSession, stmt_col, day_expr, where: list, r: Range) -> dict[date, int]:
    rows = (await db.execute(select(day_expr, func.count(stmt_col)).where(*where).group_by(day_expr))).all()
    return {d: int(n) for d, n in rows if d is not None and r.start <= d <= r.end}


@dataclass(frozen=True)
class Place:
    country_id: uuid.UUID | None = None
    city_id: uuid.UUID | None = None

    def fact_filter(self, model):
        if self.city_id:
            return [model.city_id == self.city_id]
        if self.country_id:
            return [model.country_id == self.country_id, model.city_id.is_not(None)]
        return [model.country_id.is_(None), model.city_id.is_(None)]

    @property
    def any(self) -> bool:
        return bool(self.city_id or self.country_id)


async def facts(db: AsyncSession, metrics: list[str], r: Range, place: Place, *, by_dim: bool = False, by_place: bool = False) -> dict:
    """Rolled-up facts: {(metric, dim|'', currency, city_id|None): {day: value}} (dim and city only when asked)."""
    m = AnalyticsDay
    dim = m.dim if by_dim else func.cast("", m.dim.type)
    city = m.city_id if by_place else func.cast(None, m.city_id.type)
    rows = (
        await db.execute(
            select(m.metric, dim, m.currency, city, m.day, func.sum(m.value))
            .where(m.metric.in_(metrics), m.day >= r.start, m.day <= r.end, *place.fact_filter(m))
            .group_by(m.metric, dim, m.currency, city, m.day)
        )
    ).all()
    out: dict = {}
    for metric, dm, cur, ci, d, v in rows:
        out.setdefault((metric, dm or "", cur or "", ci), {})[d] = int(v or 0)
    if r.start < await cutoff(db):
        a = AnalyticsMonth
        dim2 = a.dim if by_dim else func.cast("", a.dim.type)
        city2 = a.city_id if by_place else func.cast(None, a.city_id.type)
        months = (
            await db.execute(
                select(a.metric, dim2, a.currency, city2, a.month, func.sum(a.value))
                .where(
                    a.source == "daily",
                    a.metric.in_(metrics),
                    a.month >= r.start.replace(day=1),
                    a.month <= r.end,
                    *place.fact_filter(a),
                )
                .group_by(a.metric, dim2, a.currency, city2, a.month)
            )
        ).all()
        for metric, dm, cur, ci, mo, v in months:
            k = (metric, dm or "", cur or "", ci)
            day = max(mo, r.start)
            out.setdefault(k, {})[day] = out.setdefault(k, {}).get(day, 0) + int(v or 0)
    return out


def merged(f: dict, metric: str, currency: str = "") -> dict[date, int]:
    out: dict[date, int] = {}
    for (m, _dim, cur, _ci), days in f.items():
        if m == metric and cur == currency:
            for d, v in days.items():
                out[d] = out.get(d, 0) + v
    return out


def currencies_of(f: dict, metric: str) -> list[str]:
    return sorted({cur for (m, _d, cur, _c) in f if m == metric and cur})


async def minor_units(db: AsyncSession, codes) -> dict[str, int]:
    codes = list(codes)
    if not codes:
        return {}
    return {c: u for c, u in (await db.execute(select(Currency.code, Currency.minor_units).where(Currency.code.in_(codes)))).all()}


async def counters(db: AsyncSession, metric: str, r: Range, dim: str = "") -> dict[date, int]:
    rows = (
        await db.execute(
            select(AnalyticsCounter.day, AnalyticsCounter.value).where(
                AnalyticsCounter.metric == metric,
                AnalyticsCounter.dim == dim,
                AnalyticsCounter.day >= r.start,
                AnalyticsCounter.day <= r.end,
            )
        )
    ).all()
    return {d: int(v) for d, v in rows}


async def monthly_counters(db: AsyncSession, metric: str, r: Range) -> dict[date, int]:
    """Counters stored on the first day of their month (monthly active, returning), for the months the range touches."""
    rows = (
        await db.execute(
            select(AnalyticsCounter.day, AnalyticsCounter.value).where(
                AnalyticsCounter.metric == metric, AnalyticsCounter.day >= r.start.replace(day=1), AnalyticsCounter.day <= r.end
            )
        )
    ).all()
    return {max(d, r.start): int(v) for d, v in rows}


def _last(d: dict[date, int]) -> int | None:
    return d[max(d)] if d else None


# ---------- one business ----------


async def business_report(db: AsyncSession, b: Business, r: Range, compare: str, *, suppress: bool = True) -> dict:
    from app.services.analytics import business_zone  # noqa: PLC0415

    rep = await new_report(db, r, compare, suppress=suppress)
    cmp = rep.compare
    tz = await business_zone(db, b.id)
    cols = ("views", "calls", "website", "directions", "shares", "search_impressions", "search_clicks")
    cur = await stat_days(db, BusinessStatDay, "business_id", [b.id], cols, r, "business")
    prev = await stat_days(db, BusinessStatDay, "business_id", [b.id], cols, cmp, "business") if cmp else None

    def tot(src, c):
        return _sum(src[c]) if src else None

    def contacts(src):
        if src is None:
            return None
        out: dict[date, int] = {}
        for c in ("calls", "website", "directions"):
            for d, v in src[c].items():
                out[d] = out.get(d, 0) + v
        return out

    rep.metric("business.views", tot(cur, "views"), tot(prev, "views"))
    rep.metric("business.contacts", _sum(contacts(cur)), _sum(contacts(prev)) if prev else None)
    for c in ("calls", "website", "directions", "shares", "search_impressions", "search_clicks"):
        rep.metric(f"business.{c}", tot(cur, c), tot(prev, c))
    rep.metric(
        "business.search_ctr",
        ratio(tot(cur, "search_clicks"), tot(cur, "search_impressions")),
        ratio(tot(prev, "search_clicks"), tot(prev, "search_impressions")) if prev else None,
    )
    rep.series("business.views", cur["views"], prev["views"] if prev else None)
    rep.series("business.contacts", contacts(cur), contacts(prev))
    rep.series("business.search_impressions", cur["search_impressions"], prev["search_impressions"] if prev else None)
    rep.breakdown(
        "business.contacts",
        [{"id": c, "label_key": f"metric.business.{c}", "value": int(tot(cur, c) or 0)} for c in ("calls", "website", "directions")],
    )

    # Advertising (Phase 6 campaigns of this business).
    camp_ids = list((await db.execute(select(Campaign.id).where(Campaign.business_id == b.id, Campaign.subject == "business"))).scalars())
    cc = await campaign_days(db, camp_ids, r)
    cp = await campaign_days(db, camp_ids, cmp) if cmp else None
    rep.metric("business.campaign_impressions", _sum(cc["impressions"]), _sum(cp["impressions"]) if cp else None)
    rep.metric("business.campaign_clicks", _sum(cc["clicks"]), _sum(cp["clicks"]) if cp else None)
    rep.metric(
        "business.campaign_ctr",
        ratio(_sum(cc["clicks"]), _sum(cc["impressions"])),
        ratio(_sum(cp["clicks"]), _sum(cp["impressions"])) if cp else None,
    )

    # Offers.
    offers = list((await db.execute(select(Offer).where(Offer.business_id == b.id))).scalars())
    oc = await stat_days(db, OfferStatDay, "offer_id", [o.id for o in offers], ("views", "code_reveals"), r, "offer")
    op = await stat_days(db, OfferStatDay, "offer_id", [o.id for o in offers], ("views", "code_reveals"), cmp, "offer") if cmp else None
    rep.metric("business.offer_views", _sum(oc["views"]), _sum(op["views"]) if op else None)
    rep.metric("business.offer_code_reveals", _sum(oc["code_reveals"]), _sum(op["code_reveals"]) if op else None)
    per_offer = []
    for o in offers:
        one = await stat_days(db, OfferStatDay, "offer_id", [o.id], ("views", "code_reveals"), r, "offer")
        per_offer.append(
            {"id": str(o.id), "label_en": o.title_en or o.title_fa, "label_fa": o.title_fa or o.title_en, "value": _sum(one["views"])}
        )
    rep.breakdown("business.offer_views", per_offer)

    # Favorites and followers: current totals (identity-linked, shown only from the minimum) and new ones per week.
    lo, hi = r.instants(tz)
    for key, model in (("favorites", BusinessFavorite), ("followers", BusinessFollow)):
        now = await db.scalar(select(func.count()).select_from(model).where(model.business_id == b.id))
        rep.metric(f"business.{key}", int(now or 0))
        day = local_date(model.created_at, tz.key)
        new = await count_by_day(db, model.user_id, day, [model.business_id == b.id, model.created_at >= lo, model.created_at < hi], r)
        newp = None
        if cmp:
            plo, phi = cmp.instants(tz)
            newp = await count_by_day(
                db, model.user_id, day, [model.business_id == b.id, model.created_at >= plo, model.created_at < phi], cmp
            )
        rep.metric(f"business.new_{key}", _sum(new), _sum(newp) if newp is not None else None)
        rep.series(f"business.new_{key}", new, newp)

    # Reviews (public anyway): new in the range, the average and stars of all published reviews, the reply rate.
    rq = [Review.business_id == b.id, Review.status == "published"]
    new_reviews = await db.scalar(select(func.count()).where(*rq, Review.created_at >= lo, Review.created_at < hi))
    prev_reviews = None
    if cmp:
        plo, phi = cmp.instants(tz)
        prev_reviews = await db.scalar(select(func.count()).where(*rq, Review.created_at >= plo, Review.created_at < phi))
    rep.metric("business.reviews", int(new_reviews or 0), int(prev_reviews or 0) if cmp else None)
    avg = await db.scalar(select(func.avg(Review.rating)).where(*rq))
    rep.metric("business.rating", round(float(avg), 2) if avg is not None else None)
    replied = await db.scalar(
        select(func.count())
        .select_from(Review)
        .join(ReviewReply, ReviewReply.review_id == Review.id)
        .where(*rq, Review.created_at >= lo, Review.created_at < hi)
    )
    rep.metric("business.reply_rate", ratio(int(replied or 0), int(new_reviews or 0)))
    stars = dict((await db.execute(select(Review.rating, func.count()).where(*rq).group_by(Review.rating))).all())
    rep.breakdowns.append(
        {
            "key": "business.rating",
            "currency": None,
            "rows": [{"id": str(s), "label_en": str(s), "label_fa": str(s), "value": int(stars.get(s, 0))} for s in (5, 4, 3, 2, 1)],
            "other": 0,
        }
    )
    if _sum(cur["views"]) == 0 and not new_reviews:
        rep.notes.append("no_data")
    return rep.out() | {"subject": {"kind": "business", "id": str(b.id), "name": b.name, "timezone": tz.key}}


# ---------- events (one event, or every event of an organizer) ----------


async def events_report(
    db: AsyncSession, events: list[Event], r: Range, compare: str, *, own: bool, organizer: Organizer | None = None, suppress: bool = True
) -> dict:
    """`own`: the organizer's team is looking at its own sales, which it already sees order by order (Phase 7), so
    ticket figures are not hidden for them."""
    rep = await new_report(db, r, compare, suppress=suppress)
    cmp = rep.compare
    ids = [e.id for e in events]
    cols = ("views", "saves", "shares", "ticket_clicks", "search_impressions", "search_clicks")
    cur = await stat_days(db, EventStatDay, "event_id", ids, cols, r, "event")
    prev = await stat_days(db, EventStatDay, "event_id", ids, cols, cmp, "event") if cmp else None

    def tot(src, c):
        return _sum(src[c]) if src else None

    for c in ("views", "ticket_clicks", "saves", "shares", "search_impressions", "search_clicks"):
        rep.metric(f"event.{c}", tot(cur, c), tot(prev, c))
    rep.metric(
        "event.click_rate",
        ratio(tot(cur, "ticket_clicks"), tot(cur, "views")),
        ratio(tot(prev, "ticket_clicks"), tot(prev, "views")) if prev else None,
    )
    saved_now = await db.scalar(select(func.count()).select_from(EventSave).where(EventSave.event_id.in_(ids or [uuid.uuid4()])))
    rep.metric("event.saved_now", int(saved_now or 0))
    rep.series("event.views", cur["views"], prev["views"] if prev else None)
    rep.series("event.ticket_clicks", cur["ticket_clicks"], prev["ticket_clicks"] if prev else None)
    rep.series("event.saves", cur["saves"], prev["saves"] if prev else None)

    camp_ids = list((await db.execute(select(Campaign.id).where(Campaign.event_id.in_(ids or [uuid.uuid4()])))).scalars())
    cc = await campaign_days(db, camp_ids, r)
    cp = await campaign_days(db, camp_ids, cmp) if cmp else None
    rep.metric("event.campaign_impressions", _sum(cc["impressions"]), _sum(cp["impressions"]) if cp else None)
    rep.metric("event.campaign_clicks", _sum(cc["clicks"]), _sum(cp["clicks"]) if cp else None)

    # Ticket sales: orders paid in the range, by the event's local day.
    rep.suppress = suppress and not own
    day = local_date(TicketOrder.paid_at, Event.timezone)

    async def sales(rr: Range):
        rows = (
            await db.execute(
                select(
                    day,
                    Currency.code,
                    func.count(TicketOrder.id),
                    func.sum(TicketOrder.subtotal_minor - TicketOrder.discount_minor),
                    func.sum(TicketOrder.commission_minor - TicketOrder.commission_refunded_minor),
                    func.sum(TicketOrder.organizer_net_minor),
                )
                .join(Event, Event.id == TicketOrder.event_id)
                .join(Currency, Currency.id == TicketOrder.currency_id)
                .where(TicketOrder.event_id.in_(ids or [uuid.uuid4()]), TicketOrder.paid_at.is_not(None))
                .group_by(day, Currency.code)
            )
        ).all()
        rows = [x for x in rows if x[0] is not None and rr.start <= x[0] <= rr.end]
        tickets = (
            await db.execute(
                select(day, func.sum(TicketOrderItem.quantity))
                .join(TicketOrder, TicketOrder.id == TicketOrderItem.order_id)
                .join(Event, Event.id == TicketOrder.event_id)
                .where(TicketOrder.event_id.in_(ids or [uuid.uuid4()]), TicketOrder.paid_at.is_not(None))
                .group_by(day)
            )
        ).all()
        sold = {d: int(n or 0) for d, n in tickets if d is not None and rr.start <= d <= rr.end}
        return rows, sold

    rows, sold = await sales(r)
    prows, psold = await sales(cmp) if cmp else ([], None)
    orders = {}
    for d, _c, n, *_ in rows:
        orders[d] = orders.get(d, 0) + int(n)
    porders = None
    if cmp:
        porders = {}
        for d, _c, n, *_ in prows:
            porders[d] = porders.get(d, 0) + int(n)
    rep.metric("event.orders", _sum(orders), _sum(porders) if porders is not None else None)
    rep.metric("event.tickets_sold", _sum(sold), _sum(psold) if psold is not None else None)
    rep.series("event.tickets_sold", sold, psold)
    codes = sorted({x[1] for x in rows} | {x[1] for x in prows})
    rep.currencies.update(await minor_units(db, codes))
    for code in codes:
        for i, key in ((3, "event.gross"), (4, "event.commission"), (5, "event.net")):
            v = sum(int(x[i] or 0) for x in rows if x[1] == code)
            pv = sum(int(x[i] or 0) for x in prows if x[1] == code) if cmp else None
            rep.metric(key, v, pv, currency=code)
    types = (
        await db.execute(
            select(TicketType.id, TicketType.name_en, TicketType.name_fa, func.sum(TicketOrderItem.quantity))
            .join(TicketOrderItem, TicketOrderItem.ticket_type_id == TicketType.id)
            .join(TicketOrder, TicketOrder.id == TicketOrderItem.order_id)
            .join(Event, Event.id == TicketOrder.event_id)
            .where(TicketOrder.event_id.in_(ids or [uuid.uuid4()]), TicketOrder.paid_at.is_not(None), day >= r.start, day <= r.end)
            .group_by(TicketType.id, TicketType.name_en, TicketType.name_fa)
        )
    ).all()
    rep.breakdown(
        "event.tickets_sold", [{"id": str(t), "label_en": en or fa, "label_fa": fa or en, "value": int(n or 0)} for t, en, fa, n in types]
    )

    # Attendance and refunds (all tickets of these events, whatever the range: an event's attendance is one number).
    valid = await db.scalar(
        select(func.count()).select_from(Ticket).where(Ticket.event_id.in_(ids or [uuid.uuid4()]), Ticket.status == "valid")
    )
    checked = await db.scalar(
        select(func.count())
        .select_from(Ticket)
        .where(Ticket.event_id.in_(ids or [uuid.uuid4()]), Ticket.status == "valid", Ticket.checked_in_at.is_not(None))
    )
    refunded = await db.scalar(
        select(func.count()).select_from(Ticket).where(Ticket.event_id.in_(ids or [uuid.uuid4()]), Ticket.status == "refunded")
    )
    rep.metric("event.checked_in", int(checked or 0))
    rep.metric("event.attendance_rate", ratio(int(checked or 0), int(valid or 0)))
    rep.metric("event.refunded_tickets", int(refunded or 0))
    tz = await platform_zone(db)
    lo, hi = r.instants(tz)
    ref = (
        await db.execute(
            select(Currency.code, func.sum(Refund.amount_minor))
            .join(Payment, Payment.id == Refund.payment_id)
            .join(TicketOrder, TicketOrder.payment_id == Payment.id)
            .join(Currency, Currency.id == Payment.currency_id)
            .where(
                TicketOrder.event_id.in_(ids or [uuid.uuid4()]),
                Refund.status == "succeeded",
                Refund.created_at >= lo,
                Refund.created_at < hi,
            )
            .group_by(Currency.code)
        )
    ).all()
    rep.currencies.update(await minor_units(db, [c for c, _ in ref]))
    for code, amount in ref:
        rep.metric("event.refund_amount", int(amount or 0), currency=code)
    reqs = dict(
        (
            await db.execute(
                select(TicketRequest.status, func.count())
                .where(TicketRequest.event_id.in_(ids or [uuid.uuid4()]), TicketRequest.created_at >= lo, TicketRequest.created_at < hi)
                .group_by(TicketRequest.status)
            )
        ).all()
    )
    rep.metric("event.refund_requests", int(sum(reqs.values())))
    rep.breakdown("event.refund_requests", [{"id": k, "label_key": f"tk.requestStatus.{k}", "value": int(v)} for k, v in reqs.items()])
    rep.suppress = suppress
    rep.metric(
        "event.conversion",
        ratio(_sum(orders), tot(cur, "views")),
        ratio(_sum(porders), tot(prev, "views")) if prev and porders is not None else None,
    )

    if organizer is not None:
        oc = await stat_days(db, OrganizerStatDay, "organizer_id", [organizer.id], ("views",), r, "organizer")
        op = await stat_days(db, OrganizerStatDay, "organizer_id", [organizer.id], ("views",), cmp, "organizer") if cmp else None
        rep.metric("organizer.views", _sum(oc["views"]), _sum(op["views"]) if op else None)
        followers = await db.scalar(select(func.count()).select_from(OrganizerFollow).where(OrganizerFollow.organizer_id == organizer.id))
        rep.metric("organizer.followers", int(followers or 0))
        per = []
        for e in events:
            one = await stat_days(db, EventStatDay, "event_id", [e.id], ("views", "ticket_clicks"), r, "event")
            per.append({"id": str(e.id), "label_en": e.title, "label_fa": e.title_alt or e.title, "value": _sum(one["views"])})
        rep.breakdown("event.views", per)
    if _sum(cur["views"]) == 0 and not orders:
        rep.notes.append("no_data")
    subject = (
        {"kind": "organizer", "id": str(organizer.id), "name": organizer.name}
        if organizer
        else {
            "kind": "event",
            "id": str(events[0].id),
            "name": events[0].title,
            "name_fa": events[0].title_alt or events[0].title,
            "timezone": events[0].timezone,
        }
    )
    return rep.out() | {"subject": subject}


# ---------- administrators: platform ----------


async def _labels(db: AsyncSession, model, ids) -> dict:
    ids = [i for i in ids if i]
    if not ids:
        return {}
    return {x.id: x for x in (await db.execute(select(model).where(model.id.in_(ids)))).scalars()}


async def _place_label(db: AsyncSession, place: Place) -> dict:
    out = {}
    if place.city_id:
        c = await db.get(City, place.city_id)
        if c is None:
            raise ApiError(404, "place_not_found", "This place isn't available.", field="city_id")
        out["city"] = {"id": str(c.id), "name_en": c.name_en, "name_fa": c.name_fa}
    if place.country_id:
        c = await db.get(Country, place.country_id)
        if c is None:
            raise ApiError(404, "place_not_found", "This place isn't available.", field="country_id")
        out["country"] = {"id": str(c.id), "name_en": c.name_en, "name_fa": c.name_fa}
    return out


async def _fact_metric(rep: Report, f: dict, fp: dict | None, key: str, source: str, *, series: bool = True) -> None:
    cur = merged(f, source)
    prev = merged(fp, source) if fp is not None else None
    rep.metric(key, _sum(cur), _sum(prev) if prev is not None else None)
    if series:
        rep.series(key, cur, prev)


async def registered_at(db: AsyncSession, end: date, tz: ZoneInfo) -> int:
    at = datetime.combine(end + timedelta(days=1), time.min, tz)
    return int(
        await db.scalar(select(func.count()).select_from(User).where(User.email_verified_at.is_not(None), User.created_at < at)) or 0
    )


async def active_organizers(db: AsyncSession, r: Range, tz: ZoneInfo, place: Place) -> int:
    lo, hi = r.instants(tz)
    q = (
        select(func.count(func.distinct(Event.organizer_id)))
        .select_from(Event)
        .join(City, City.id == Event.city_id)
        .where(
            Event.status == "published",
            or_(and_(Event.starts_at >= lo, Event.starts_at < hi), and_(Event.first_published_at >= lo, Event.first_published_at < hi)),
        )
    )
    if place.city_id:
        q = q.where(Event.city_id == place.city_id)
    elif place.country_id:
        q = q.where(City.country_id == place.country_id)
    return int(await db.scalar(q) or 0)


async def membership_conversion(db: AsyncSession, r: Range, tz: ZoneInfo) -> float | None:
    """New paid subscriptions in the range ÷ published businesses without a paid subscription when it began."""
    lo, hi = r.instants(tz)
    new = await db.scalar(
        select(func.count())
        .select_from(Subscription)
        .where(Subscription.source == "payment", Subscription.started_at >= lo, Subscription.started_at < hi)
    )
    live_at_start = select(Subscription.business_id).where(
        Subscription.source == "payment", Subscription.started_at < lo, or_(Subscription.ended_at.is_(None), Subscription.ended_at >= lo)
    )
    free = await db.scalar(
        select(func.count()).select_from(Business).where(Business.status == "published", Business.id.not_in(live_at_start))
    )
    return ratio(int(new or 0), int(free or 0))


async def overview_report(db: AsyncSession, r: Range, compare: str, place: Place) -> dict:
    rep = await new_report(db, r, compare)
    cmp = rep.compare
    tz = await platform_zone(db)
    keys = ["users.new", "businesses.new", "events.new", "engagement.views"]
    f = await facts(db, keys, r, place)
    fp = await facts(db, keys, cmp, place) if cmp else None
    rep.metric("users.registered", await registered_at(db, r.end, tz), await registered_at(db, cmp.end, tz) if cmp else None)
    for k in keys:
        await _fact_metric(rep, f, fp, k, k)
    active = await counters(db, "users.active", r)
    pactive = await counters(db, "users.active", cmp) if cmp else None
    rep.metric("users.active", round(_sum(active) / r.days, 1), round(_sum(pactive) / cmp.days, 1) if cmp else None)
    rep.series("users.active", active, pactive)
    rep.metric("organizers.active", await active_organizers(db, r, tz, place), await active_organizers(db, cmp, tz, place) if cmp else None)
    s, c = await counters(db, "search.searches", r), await counters(db, "search.converted", r)
    ps, pc = (await counters(db, "search.searches", cmp), await counters(db, "search.converted", cmp)) if cmp else (None, None)
    rep.metric("search.searches", _sum(s), _sum(ps) if ps is not None else None)
    rep.metric("search.conversion", ratio(_sum(c), _sum(s)), ratio(_sum(pc), _sum(ps)) if ps else None)
    rep.metric(
        "finance.membership_conversion", await membership_conversion(db, r, tz), await membership_conversion(db, cmp, tz) if cmp else None
    )
    if place.any:
        rep.notes.append("platform_only")
    return rep.out() | await _place_label(db, place)


async def users_report(db: AsyncSession, r: Range, compare: str, place: Place) -> dict:
    rep = await new_report(db, r, compare)
    cmp = rep.compare
    tz = await platform_zone(db)
    f = await facts(db, ["users.new"], r, place)
    fp = await facts(db, ["users.new"], cmp, place) if cmp else None
    rep.metric("users.registered", await registered_at(db, r.end, tz), await registered_at(db, cmp.end, tz) if cmp else None)
    await _fact_metric(rep, f, fp, "users.new", "users.new")
    active = await counters(db, "users.active", r)
    pactive = await counters(db, "users.active", cmp) if cmp else None
    rep.metric("users.active", round(_sum(active) / r.days, 1), round(_sum(pactive) / cmp.days, 1) if cmp else None)
    rep.series("users.active", active, pactive)
    mau, ret = await monthly_counters(db, "users.mau", r), await monthly_counters(db, "users.returning", r)
    pmau = await monthly_counters(db, "users.mau", cmp) if cmp else None
    pret = await monthly_counters(db, "users.returning", cmp) if cmp else None
    rep.metric("users.mau", _last(mau) or 0, (_last(pmau) or 0) if cmp else None)
    rep.metric("users.returning", _last(ret) or 0, (_last(pret) or 0) if cmp else None)
    # Retention: the last twelve sign-up months up to the range's end.
    end_month = r.end.replace(day=1)
    months = []
    m = end_month
    for _ in range(12):
        months.append(m)
        m = (m - timedelta(days=1)).replace(day=1)
    months.reverse()
    cells = (
        await db.execute(
            select(AnalyticsCohort).where(AnalyticsCohort.cohort_month >= months[0], AnalyticsCohort.cohort_month <= end_month)
        )
    ).scalars()
    by = {(c.cohort_month, c.active_month): c.members for c in cells}
    cohort = local_date(User.created_at, tz.key)
    sizes_rows = (
        await db.execute(
            select(func.date_trunc(literal_column("'month'"), cohort).cast(Date), func.count())
            .where(User.email_verified_at.is_not(None))
            .group_by(text("1"))
        )
    ).all()
    sizes = {d: int(n) for d, n in sizes_rows if d is not None}
    grid = []
    for cm in months:
        size = sizes.get(cm, 0)
        row = {
            "cohort": cm.isoformat(),
            "size": None if 0 < size < rep.min_count else size,
            "suppressed": 0 < size < rep.min_count,
            "months": [],
        }
        k, am = 0, cm
        while am <= end_month and k <= 12:
            n = by.get((cm, am), 0)
            row["months"].append(None if row["suppressed"] else ratio(n, size))
            k += 1
            am = (am + timedelta(days=32)).replace(day=1)
        grid.append(row)
    rep.extra["retention"] = grid
    if place.any:
        rep.notes.append("platform_only")
    return rep.out() | await _place_label(db, place)


async def content_report(db: AsyncSession, r: Range, compare: str, place: Place) -> dict:
    rep = await new_report(db, r, compare)
    cmp = rep.compare
    keys = [
        "businesses.new",
        "events.new",
        "reviews.new",
        "offers.new",
        "posts.new",
        "comments.new",
        "engagement.views",
        "engagement.shares",
        "engagement.follows",
        "engagement.favorites",
        "engagement.saves",
    ]
    f = await facts(db, keys, r, place)
    fp = await facts(db, keys, cmp, place) if cmp else None
    for k in keys:
        await _fact_metric(rep, f, fp, k, k, series=k in ("businesses.new", "events.new", "engagement.views"))
    rep.metric("organizers.active", await active_organizers(db, r, await platform_zone(db), place))
    cats = await facts(db, ["categories.views"], r, place, by_dim=True)
    totals: dict[str, int] = {}
    for (_m, dim, _c, _ci), days in cats.items():
        totals[dim] = totals.get(dim, 0) + _sum(days)
    bids = [uuid.UUID(k[5:]) for k in totals if k.startswith("bcat:")]
    eids = [uuid.UUID(k[5:]) for k in totals if k.startswith("ecat:")]
    bl, el = await _labels(db, BusinessCategory, bids), await _labels(db, EventCategory, eids)
    rows = []
    for k, v in totals.items():
        x = (bl if k.startswith("bcat:") else el).get(uuid.UUID(k[5:]))
        if x is not None:
            rows.append(
                {
                    "id": k,
                    "label_en": x.name_en,
                    "label_fa": x.name_fa,
                    "kind": "business" if k.startswith("bcat:") else "event",
                    "value": v,
                }
            )
    rep.breakdown("categories.views", rows)
    return rep.out() | await _place_label(db, place)


async def places_report(db: AsyncSession, r: Range, compare: str, place: Place) -> dict:
    """Which countries and cities are most visited (business, event views) and where content is added: totals within
    the chosen place (with the comparison period), then each city (and, platform-wide, each country)."""
    rep = await new_report(db, r, compare)
    cmp = rep.compare

    async def rows_of(rr: Range) -> list:
        return (
            await db.execute(
                select(AnalyticsDay.metric, AnalyticsDay.country_id, AnalyticsDay.city_id, func.sum(AnalyticsDay.value))
                .where(
                    AnalyticsDay.metric.in_(["engagement.views", "businesses.new", "events.new", "users.new"]),
                    AnalyticsDay.day >= rr.start,
                    AnalyticsDay.day <= rr.end,
                    AnalyticsDay.city_id.is_not(None),
                    *([AnalyticsDay.city_id == place.city_id] if place.city_id else []),
                    *([AnalyticsDay.country_id == place.country_id] if place.country_id and not place.city_id else []),
                )
                .group_by(AnalyticsDay.metric, AnalyticsDay.country_id, AnalyticsDay.city_id)
            )
        ).all()

    rows = await rows_of(r)
    prows = await rows_of(cmp) if cmp else None
    cities = await _labels(db, City, {x[2] for x in rows})
    countries = await _labels(db, Country, {x[1] for x in rows})
    pairs = (
        ("engagement.views", "places.views"),
        ("businesses.new", "businesses.new"),
        ("events.new", "events.new"),
        ("users.new", "users.new"),
    )
    for metric, key in pairs:
        total = sum(int(v) for m, _co, _ci, v in rows if m == metric)
        prev = sum(int(v) for m, _co, _ci, v in prows if m == metric) if prows is not None else None
        rep.metric(key, total, prev)
    for metric, key in pairs:
        by_city = [
            {"id": str(ci), "label_en": cities[ci].name_en, "label_fa": cities[ci].name_fa, "value": int(v)}
            for m, _co, ci, v in rows
            if m == metric and ci in cities
        ]
        rep.breakdown(key, by_city)
        rep.breakdowns[-1]["level"] = "city"
        if metric == "engagement.views" and not place.any:
            by_country: dict = {}
            for m, co, _ci, v in rows:
                if m == metric and co in countries:
                    by_country[co] = by_country.get(co, 0) + int(v)
            rep.breakdown(
                "places.views",
                [
                    {"id": str(k), "label_en": countries[k].name_en, "label_fa": countries[k].name_fa, "value": v, "level": "country"}
                    for k, v in by_country.items()
                ],
            )
            rep.breakdowns[-1]["level"] = "country"
    return rep.out() | await _place_label(db, place)


async def search_report(db: AsyncSession, r: Range, compare: str, place: Place) -> dict:
    rep = await new_report(db, r, compare)
    cmp = rep.compare
    dim = f"city:{place.city_id}" if place.city_id else ""
    s = await counters(db, "search.searches", r, dim)
    ps = await counters(db, "search.searches", cmp, dim) if cmp else None
    rep.metric("search.searches", _sum(s), _sum(ps) if ps is not None else None)
    rep.series("search.searches", s, ps)
    for k in ("search.zero", "search.clicks", "search.converted"):
        c = await counters(db, k, r)
        pc = await counters(db, k, cmp) if cmp else None
        rep.metric(k, _sum(c), _sum(pc) if pc is not None else None)
        if k == "search.converted":
            all_s = s if not dim else await counters(db, "search.searches", r)
            all_ps = ps if not dim else (await counters(db, "search.searches", cmp) if cmp else None)
            rep.metric("search.conversion", ratio(_sum(c), _sum(all_s)), ratio(_sum(pc), _sum(all_ps)) if all_ps else None)
            rep.series("search.converted", c, pc)
    t = SearchTermDay
    terms = (
        await db.execute(
            select(t.term, func.sum(t.searches), func.sum(t.zero), func.sum(t.clicks))
            .where(t.day >= r.start, t.day <= r.end)
            .group_by(t.term)
            .having(func.sum(t.searches) >= rep.min_count)
            .order_by(func.sum(t.searches).desc())
            .limit(20)
        )
    ).all()
    rep.extra["terms"] = [{"term": x[0], "searches": int(x[1]), "zero": int(x[2]), "clicks": int(x[3])} for x in terms]
    zero = (
        await db.execute(
            select(t.term, func.sum(t.zero))
            .where(t.day >= r.start, t.day <= r.end)
            .group_by(t.term)
            .having(func.sum(t.zero) >= rep.min_count)
            .order_by(func.sum(t.zero).desc())
            .limit(20)
        )
    ).all()
    rep.extra["zero_terms"] = [{"term": x[0], "searches": int(x[1])} for x in zero]
    if place.any and not place.city_id:
        rep.notes.append("platform_only")
    elif place.city_id:
        rep.notes.append("city_searches_only")
    return rep.out() | await _place_label(db, place)


FINANCE_FACTS = [
    "finance.membership",
    "finance.advertising",
    "finance.event_promotion",
    "finance.ticket_commission",
    "finance.refunds",
    "finance.failed_amount",
    "finance.payouts_paid",
]


async def finance_report(db: AsyncSession, r: Range, compare: str, place: Place, *, business_id=None, event_id=None) -> dict:
    rep = await new_report(db, r, compare)
    cmp = rep.compare
    tz = await platform_zone(db)
    if business_id or event_id:
        return await _finance_item(db, rep, tz, business_id, event_id)
    keys = [*FINANCE_FACTS, "finance.failed_payments", "finance.new_subscriptions", "finance.cancellations", "finance.mrr"]
    f = await facts(db, keys, r, place)
    fp = await facts(db, keys, cmp, place) if cmp else None
    codes = sorted({cur for (m, _d, cur, _c) in f if cur} | ({cur for (m, _d, cur, _c) in fp if cur} if fp else set()))
    rep.currencies.update(await minor_units(db, codes))
    features = ("finance.membership", "finance.advertising", "finance.event_promotion", "finance.ticket_commission")
    for code in codes:
        total = {}
        ptotal: dict | None = {} if fp is not None else None
        for k in features:
            for d, v in merged(f, k, code).items():
                total[d] = total.get(d, 0) + v
            if fp is not None:
                for d, v in merged(fp, k, code).items():
                    ptotal[d] = ptotal.get(d, 0) + v  # type: ignore[index]
        rep.metric("finance.revenue", _sum(total), _sum(ptotal) if ptotal is not None else None, currency=code)
        rep.series("finance.revenue", total, ptotal, currency=code)
        mrr = merged(f, "finance.mrr", code)
        pmrr = merged(fp, "finance.mrr", code) if fp is not None else None
        if mrr or pmrr:
            rep.metric(
                "finance.mrr",
                mrr.get(r.end, _last(mrr) or 0),
                (pmrr.get(cmp.end, _last(pmrr) or 0) if pmrr is not None else None),
                currency=code,
            )
            rep.series("finance.mrr", _levels(mrr, r, rep), _levels(pmrr, cmp, rep) if pmrr is not None and cmp else None, currency=code)
        for k in (*features, "finance.refunds", "finance.failed_amount", "finance.payouts_paid"):
            cur_v = merged(f, k, code)
            prev_v = merged(fp, k, code) if fp is not None else None
            rep.metric(k, _sum(cur_v), _sum(prev_v) if prev_v is not None else None, currency=code)
        rep.breakdown(
            "finance.revenue",
            [{"id": k.split(".")[1], "label_key": f"metric.{k}", "value": _sum(merged(f, k, code))} for k in features],
            currency=code,
        )
        rep.breakdowns[-1]["level"] = "feature"
    # Series of MRR are levels: keep only the bucket's last day.
    for s in rep.series_:
        if s["key"] == "finance.mrr":
            s["level"] = True
    for k in ("finance.failed_payments", "finance.new_subscriptions", "finance.cancellations"):
        c = merged(f, k)
        p = merged(fp, k) if fp is not None else None
        rep.metric(k, _sum(c), _sum(p) if p is not None else None)
    lo, _hi = r.instants(tz)
    live = await db.scalar(
        select(func.count())
        .select_from(Subscription)
        .where(
            Subscription.source == "payment",
            Subscription.started_at < lo,
            or_(Subscription.ended_at.is_(None), Subscription.ended_at >= lo),
        )
    )
    rep.metric("finance.cancellation_rate", ratio(_sum(merged(f, "finance.cancellations")), int(live or 0)))
    rep.metric("finance.membership_conversion", await membership_conversion(db, r, tz))
    pending = (
        await db.execute(
            select(Currency.code, func.sum(Payout.amount_minor))
            .join(Currency, Currency.id == Payout.currency_id)
            .where(Payout.status.in_(["scheduled", "held", "in_transit"]))
            .group_by(Currency.code)
        )
    ).all()
    rep.currencies.update(await minor_units(db, [c for c, _ in pending]))
    for code, v in pending:
        rep.metric("finance.payouts_pending", int(v or 0), currency=code)
    # Revenue by city, per currency (city rows; within the country or city filter).
    q = select(AnalyticsDay.city_id, AnalyticsDay.currency, func.sum(AnalyticsDay.value)).where(
        AnalyticsDay.metric.in_(features), AnalyticsDay.day >= r.start, AnalyticsDay.day <= r.end, AnalyticsDay.city_id.is_not(None)
    )
    if place.city_id:
        q = q.where(AnalyticsDay.city_id == place.city_id)
    elif place.country_id:
        q = q.where(AnalyticsDay.country_id == place.country_id)
    rows = (await db.execute(q.group_by(AnalyticsDay.city_id, AnalyticsDay.currency))).all()
    cities = await _labels(db, City, {x[0] for x in rows})
    for code in codes:
        rep.breakdown(
            "finance.revenue",
            [
                {"id": str(ci), "label_en": cities[ci].name_en, "label_fa": cities[ci].name_fa, "value": int(v)}
                for ci, cur, v in rows
                if cur == code and ci in cities
            ],
            currency=code,
        )
        rep.breakdowns[-1]["level"] = "city"
    rep.notes.append("no_conversion")
    return rep.out() | await _place_label(db, place)


def _levels(days: dict[date, int], rr: Range, rep: Report) -> dict[date, int]:
    """A level (like MRR) per bucket: the value on the bucket's last day with data, placed on that day so the bucket
    sums to it."""
    out: dict[date, int] = {}
    for a, b in buckets(rr, granularity(rr)):
        inside = [d for d in days if a <= d <= b]
        if inside:
            out[max(inside)] = days[max(inside)]
    return out


async def _finance_item(db: AsyncSession, rep: Report, tz: ZoneInfo, business_id, event_id) -> dict:
    """Revenue of one business (membership, advertising) or one event (event promotion, ticketing commission), from the
    payment tables directly."""
    lo, hi = rep.range.instants(tz)
    out: dict[tuple[str, str], int] = {}
    if business_id:
        b = await db.get(Business, business_id)
        if b is None:
            raise ApiError(404, "not_found", "Business not found.", field="business_id")
        rows = (
            await db.execute(
                select(Payment.kind, Currency.code, func.sum(Payment.subtotal_minor - Payment.discount_minor))
                .join(Currency, Currency.id == Payment.currency_id)
                .where(Payment.business_id == b.id, Payment.paid_at >= lo, Payment.paid_at < hi)
                .group_by(Payment.kind, Currency.code)
            )
        ).all()
        for kind, code, v in rows:
            key = (
                "finance.membership"
                if kind in ("subscription", "renewal", "upgrade")
                else "finance.advertising"
                if kind == "promotion"
                else None
            )
            if key:
                out[(key, code)] = out.get((key, code), 0) + int(v or 0)
        rep.extra["subject"] = {"kind": "business", "id": str(b.id), "name": b.name}
    if event_id:
        e = await db.get(Event, event_id)
        if e is None:
            raise ApiError(404, "not_found", "Event not found.", field="event_id")
        rows = (
            await db.execute(
                select(Currency.code, func.sum(TicketOrder.commission_minor - TicketOrder.commission_refunded_minor))
                .join(Currency, Currency.id == TicketOrder.currency_id)
                .where(TicketOrder.event_id == e.id, TicketOrder.paid_at >= lo, TicketOrder.paid_at < hi)
                .group_by(Currency.code)
            )
        ).all()
        for code, v in rows:
            out[("finance.ticket_commission", code)] = int(v or 0)
        promo = (
            await db.execute(
                select(Currency.code, func.sum(Payment.subtotal_minor - Payment.discount_minor))
                .join(Currency, Currency.id == Payment.currency_id)
                .join(Campaign, Campaign.payment_id == Payment.id)
                .where(Campaign.event_id == e.id, Payment.paid_at >= lo, Payment.paid_at < hi)
                .group_by(Currency.code)
            )
        ).all()
        for code, v in promo:
            out[("finance.event_promotion", code)] = int(v or 0)
        rep.extra["subject"] = {"kind": "event", "id": str(e.id), "name": e.title, "name_fa": e.title_alt or e.title}
    codes = sorted({c for _k, c in out})
    rep.currencies.update(await minor_units(db, codes))
    for code in codes:
        rep.metric("finance.revenue", sum(v for (k, c), v in out.items() if c == code), currency=code)
        for (k, c), v in out.items():
            if c == code:
                rep.metric(k, v, currency=code)
    rep.notes.append("no_conversion")
    rep.notes.append("item_live")
    return rep.out()
