"""Rolling up the platform facts (`analytics_daily`) from the source tables, and folding old daily rows into monthly
totals (`analytics_monthly`).

`rollup(db, d0, d1)` deletes every fact of the days d0…d1 and computes them again in SQL, so running it twice (or
again after a correction) gives the same rows. City rows use each city's own zone (its timezone, else its country's
default, else the platform's); platform rows (no country, no city) use the platform zone (setting analytics.timezone).
Rows of the per-item counter tables (business, event, organizer statistics) already carry the item's local day and
are summed as they are. Money rows keep their currency's ISO code and are never added across currencies.

Live counters (active members, searches) and the retention cohorts are not facts: there is no visit log to recompute
them from, by design.
"""

from datetime import date, timedelta

from sqlalchemy import delete, func, literal_column, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AnalyticsDay,
    AnalyticsMonth,
    BusinessStatDay,
    CampaignStatDay,
    EventStatDay,
    OfferStatDay,
    OrganizerStatDay,
    SearchTermDay,
)
from app.services.analytics import platform_zone
from app.services.registry import get_setting

# The business's city: its primary location (else its first one).
BL = "(SELECT DISTINCT ON (business_id) business_id, city_id FROM business_locations ORDER BY business_id, is_primary DESC, sort_order) bl"
PLACE = BL[: -len(" bl")] + " place"
CITY_TZ = "COALESCE(ci.timezone, co.default_timezone, :ptz)"
FEATURE = (
    "CASE WHEN p.kind IN ('subscription','renewal','upgrade') THEN 'membership' WHEN p.kind = 'ticket' THEN 'ticketing' "
    "WHEN p.kind = 'promotion' THEN 'promotion' ELSE p.kind END"
)


class Source:
    """One fact from timestamped rows: `frm` is the FROM clause (with a LEFT JOIN for the city, aliased `place`), `ts`
    the instant, `value` what is summed, `where` the filter."""

    def __init__(self, metric: str, frm: str, ts: str, value: str = "1", where: str = "TRUE", dim: str = "''", currency: str = "''"):
        self.metric, self.frm, self.ts, self.value, self.where, self.dim, self.currency = metric, frm, ts, value, where, dim, currency


TIMED: tuple[Source, ...] = (
    Source(
        "users.new",
        "users u LEFT JOIN LATERAL (SELECT u.home_city_id AS city_id) place ON TRUE",
        "u.created_at",
        where="u.email_verified_at IS NOT NULL",
    ),
    Source(
        "businesses.new",
        "(SELECT target_id, MIN(created_at) AS ts FROM moderation_events WHERE target_type = 'business' AND to_status = 'published' "
        f"GROUP BY target_id) m LEFT JOIN {PLACE} ON place.business_id::text = m.target_id",
        "m.ts",
    ),
    Source(
        "events.new",
        "events e LEFT JOIN LATERAL (SELECT e.city_id) place ON TRUE",
        "e.first_published_at",
        where="e.first_published_at IS NOT NULL",
    ),
    Source(
        "reviews.new",
        f"reviews r LEFT JOIN {PLACE} ON place.business_id = r.business_id",
        "r.created_at",
        where="r.status = 'published'",
    ),
    Source(
        "offers.new",
        f"offers o LEFT JOIN {PLACE} ON place.business_id = o.business_id",
        "o.created_at",
        where="o.status IN ('published', 'archived')",
    ),
    Source(
        "posts.new",
        "group_posts x JOIN community_groups g ON g.id = x.group_id LEFT JOIN LATERAL (SELECT g.city_id) place ON TRUE",
        "x.created_at",
        where="x.status = 'published'",
    ),
    Source(
        "comments.new",
        "group_comments x JOIN community_groups g ON g.id = x.group_id LEFT JOIN LATERAL (SELECT g.city_id) place ON TRUE",
        "x.created_at",
        where="x.status = 'published'",
    ),
    Source(
        "engagement.follows",
        f"business_follows f LEFT JOIN {PLACE} ON place.business_id = f.business_id",
        "f.created_at",
        dim="'business'",
    ),
    Source(
        "engagement.follows",
        "organizer_follows f LEFT JOIN LATERAL (SELECT NULL::uuid AS city_id) place ON TRUE",
        "f.created_at",
        dim="'organizer'",
    ),
    Source(
        "engagement.favorites",
        f"business_favorites f LEFT JOIN {PLACE} ON place.business_id = f.business_id",
        "f.created_at",
    ),
    Source(
        "engagement.saves",
        "event_saves s JOIN events e ON e.id = s.event_id LEFT JOIN LATERAL (SELECT e.city_id) place ON TRUE",
        "s.created_at",
    ),
    # Money. Revenue is what was charged without tax (subtotal less discount), on the day it was paid.
    Source(
        "finance.membership",
        f"payments p JOIN currencies cur ON cur.id = p.currency_id LEFT JOIN {PLACE} ON place.business_id = p.business_id",
        "p.paid_at",
        "p.subtotal_minor - p.discount_minor",
        "p.paid_at IS NOT NULL AND p.kind IN ('subscription', 'renewal', 'upgrade')",
        currency="cur.code",
    ),
    Source(
        "finance.advertising",
        "payments p JOIN currencies cur ON cur.id = p.currency_id JOIN campaigns ca ON ca.payment_id = p.id AND ca.subject = 'business' "
        f"LEFT JOIN {PLACE} ON place.business_id = ca.business_id",
        "p.paid_at",
        "p.subtotal_minor - p.discount_minor",
        "p.paid_at IS NOT NULL AND p.kind = 'promotion'",
        currency="cur.code",
    ),
    Source(
        "finance.event_promotion",
        "payments p JOIN currencies cur ON cur.id = p.currency_id JOIN campaigns ca ON ca.payment_id = p.id AND ca.subject = 'event' "
        "LEFT JOIN events ev ON ev.id = ca.event_id LEFT JOIN LATERAL (SELECT ev.city_id) place ON TRUE",
        "p.paid_at",
        "p.subtotal_minor - p.discount_minor",
        "p.paid_at IS NOT NULL AND p.kind = 'promotion'",
        currency="cur.code",
    ),
    Source(
        "finance.ticket_commission",
        "ticket_orders o JOIN currencies cur ON cur.id = o.currency_id JOIN events ev ON ev.id = o.event_id "
        "LEFT JOIN LATERAL (SELECT ev.city_id) place ON TRUE",
        "o.paid_at",
        "o.commission_minor - o.commission_refunded_minor",
        "o.paid_at IS NOT NULL",
        currency="cur.code",
    ),
    Source(
        "finance.refunds",
        "refunds r JOIN payments p ON p.id = r.payment_id JOIN currencies cur ON cur.id = p.currency_id "
        f"LEFT JOIN {PLACE} ON place.business_id = p.business_id",
        "r.created_at",
        "r.amount_minor",
        "r.status = 'succeeded'",
        dim=FEATURE,
        currency="cur.code",
    ),
    Source(
        "finance.failed_payments",
        f"payments p LEFT JOIN {PLACE} ON place.business_id = p.business_id",
        "p.created_at",
        where="p.status = 'failed'",
        dim=FEATURE,
    ),
    Source(
        "finance.failed_amount",
        f"payments p JOIN currencies cur ON cur.id = p.currency_id LEFT JOIN {PLACE} ON place.business_id = p.business_id",
        "p.created_at",
        "p.total_minor",
        "p.status = 'failed'",
        dim=FEATURE,
        currency="cur.code",
    ),
    Source(
        "finance.payouts_paid",
        "payouts po JOIN currencies cur ON cur.id = po.currency_id LEFT JOIN events ev ON ev.id = po.event_id "
        "LEFT JOIN LATERAL (SELECT ev.city_id) place ON TRUE",
        "po.paid_at",
        "po.amount_minor",
        "po.status = 'paid' AND po.paid_at IS NOT NULL",
        currency="cur.code",
    ),
    Source(
        "finance.new_subscriptions",
        f"subscriptions s LEFT JOIN {PLACE} ON place.business_id = s.business_id",
        "s.started_at",
        where="s.source = 'payment'",
    ),
    Source(
        "finance.cancellations",
        f"subscriptions s LEFT JOIN {PLACE} ON place.business_id = s.business_id",
        "s.ended_at",
        where="s.source = 'payment' AND s.ended_at IS NOT NULL",
    ),
)

INS = "INSERT INTO analytics_daily (day, metric, country_id, city_id, dim, currency, value) "


def _timed_sql(s: Source) -> tuple[str, str]:
    window = f"{s.ts} >= :lo AND {s.ts} < :hi AND {s.where}"
    city = (
        f"{INS}SELECT d, :metric, country_id, city_id, dim, cur, SUM(v) FROM ("
        f"SELECT ({s.ts} AT TIME ZONE {CITY_TZ})::date AS d, ci.country_id, ci.id AS city_id, "
        f"{s.dim} AS dim, {s.currency} AS cur, {s.value} AS v "
        f"FROM {s.frm} JOIN cities ci ON ci.id = place.city_id JOIN countries co ON co.id = ci.country_id WHERE {window}"
        ") x WHERE d BETWEEN :d0 AND :d1 GROUP BY d, country_id, city_id, dim, cur"
    )
    platform = (
        f"{INS}SELECT d, :metric, NULL, NULL, dim, cur, SUM(v) FROM ("
        f"SELECT ({s.ts} AT TIME ZONE :ptz)::date AS d, {s.dim} AS dim, {s.currency} AS cur, {s.value} AS v FROM {s.frm} WHERE {window}"
        ") x WHERE d BETWEEN :d0 AND :d1 GROUP BY d, dim, cur"
    )
    return city, platform


# Facts summed from the per-item daily counters (their day is already the item's local day).
COUNTED: tuple[tuple[str, str, str, str], ...] = (
    # metric, dim, FROM … (with `place`), value
    (
        "engagement.views",
        "'business'",
        f"business_stats_daily s LEFT JOIN {PLACE} ON place.business_id = s.business_id",
        "s.views",
    ),
    (
        "engagement.views",
        "'event'",
        "event_stats_daily s JOIN events e ON e.id = s.event_id LEFT JOIN LATERAL (SELECT e.city_id) place ON TRUE",
        "s.views",
    ),
    (
        "engagement.views",
        "'organizer'",
        "organizer_stats_daily s LEFT JOIN LATERAL (SELECT NULL::uuid AS city_id) place ON TRUE",
        "s.views",
    ),
    (
        "engagement.shares",
        "'business'",
        f"business_stats_daily s LEFT JOIN {PLACE} ON place.business_id = s.business_id",
        "s.shares",
    ),
    (
        "engagement.shares",
        "'event'",
        "event_stats_daily s JOIN events e ON e.id = s.event_id LEFT JOIN LATERAL (SELECT e.city_id) place ON TRUE",
        "s.shares",
    ),
    (
        "categories.views",
        "'bcat:' || l.category_id::text",
        "business_stats_daily s JOIN business_category_links l ON l.business_id = s.business_id "
        f"LEFT JOIN {PLACE} ON place.business_id = s.business_id",
        "s.views",
    ),
    (
        "categories.views",
        "'ecat:' || e.category_id::text",
        "event_stats_daily s JOIN events e ON e.id = s.event_id LEFT JOIN LATERAL (SELECT e.city_id) place ON TRUE",
        "s.views",
    ),
)


def _counted_sql(metric: str, dim: str, frm: str, value: str) -> tuple[str, str]:
    city = (
        f"{INS}SELECT s.day, :metric, ci.country_id, ci.id, {dim}, '', SUM({value}) FROM {frm} "
        "JOIN cities ci ON ci.id = place.city_id WHERE s.day BETWEEN :d0 AND :d1 "
        f"GROUP BY 1, 3, 4, 5 HAVING SUM({value}) > 0"
    )
    platform = (
        f"{INS}SELECT s.day, :metric, NULL, NULL, {dim}, '', SUM({value}) FROM {frm} "
        f"WHERE s.day BETWEEN :d0 AND :d1 GROUP BY 1, 5 HAVING SUM({value}) > 0"
    )
    return city, platform


# Monthly recurring revenue at the end of each day: live paid subscriptions (not admin grants, not in a trial),
# yearly prices divided by 12 (rounded). City rows use the platform day for this snapshot.
MRR = (
    f"{INS}SELECT g.d::date, 'finance.mrr', ci.country_id, ci.id, '', cur.code, "
    "SUM(CASE WHEN pp.interval = 'year' THEN ROUND(pp.amount_minor / 12.0) ELSE pp.amount_minor END) "
    "FROM generate_series(CAST(:d0 AS date), CAST(:d1 AS date), interval '1 day') g(d) "
    "JOIN subscriptions s ON s.source = 'payment' AND s.started_at < ((g.d::date + 1)::timestamp AT TIME ZONE :ptz) "
    "AND (s.ended_at IS NULL OR s.ended_at >= ((g.d::date + 1)::timestamp AT TIME ZONE :ptz)) "
    "AND (s.trial_end IS NULL OR s.trial_end < ((g.d::date + 1)::timestamp AT TIME ZONE :ptz)) "
    "JOIN plan_prices pp ON pp.id = s.price_id JOIN currencies cur ON cur.id = pp.currency_id "
    f"{{join}} GROUP BY 1, 3, 4, 6"
)
MRR_CITY = MRR.replace("{join}", f"JOIN {BL} ON bl.business_id = s.business_id JOIN cities ci ON ci.id = bl.city_id")
MRR_PLATFORM = (
    MRR.replace("ci.country_id, ci.id", "NULL::uuid, NULL::uuid").replace("{join}", "").replace("GROUP BY 1, 3, 4, 6", "GROUP BY 1, 6")
)


async def rollup(db: AsyncSession, d0: date, d1: date) -> dict:
    """Recomputes every fact of the days d0…d1 (inclusive). Idempotent."""
    if d1 < d0:
        d0, d1 = d1, d0
    tz = (await platform_zone(db)).key
    lo = d0 - timedelta(days=2)
    hi = d1 + timedelta(days=2)
    params = {"d0": d0, "d1": d1, "ptz": tz, "lo": lo, "hi": hi}
    await db.execute(delete(AnalyticsDay).where(AnalyticsDay.day >= d0, AnalyticsDay.day <= d1))
    for s in TIMED:
        for sql in _timed_sql(s):
            await db.execute(text(sql), params | {"metric": s.metric})
    for metric, dim, frm, value in COUNTED:
        for sql in _counted_sql(metric, dim, frm, value):
            await db.execute(text(sql), params | {"metric": metric})
    await db.execute(text(MRR_CITY), params)
    await db.execute(text(MRR_PLATFORM), params)
    n = await db.scalar(select(func.count()).select_from(AnalyticsDay).where(AnalyticsDay.day >= d0, AnalyticsDay.day <= d1))
    return {"from": d0.isoformat(), "to": d1.isoformat(), "rows": n or 0}


# ---------- keeping data: daily rows → monthly totals ----------

FOLD: tuple[tuple[str, type, str, tuple[str, ...]], ...] = (
    (
        "business",
        BusinessStatDay,
        "business_id",
        ("views", "calls", "website", "directions", "shares", "search_impressions", "search_clicks"),
    ),
    ("event", EventStatDay, "event_id", ("views", "saves", "shares", "ticket_clicks", "search_impressions", "search_clicks")),
    ("organizer", OrganizerStatDay, "organizer_id", ("views", "follows")),
    ("offer", OfferStatDay, "offer_id", ("views", "code_reveals")),
)


async def _add_month(db: AsyncSession, **row) -> None:
    stmt = insert(AnalyticsMonth).values(**row)
    await db.execute(
        stmt.on_conflict_do_update(constraint="uq_analytics_monthly", set_={"value": AnalyticsMonth.value + stmt.excluded.value})
    )


async def purge(db: AsyncSession, today: date) -> dict:
    """Folds daily rows older than analytics.daily_retention_days into monthly totals, whole months at a time (the
    month of the cutoff stays daily), and deletes search terms older than analytics.search_terms_days."""
    keep = int(await get_setting(db, "analytics.daily_retention_days"))
    cutoff = (today - timedelta(days=keep)).replace(day=1)  # only whole months before this are folded
    folded = 0
    for source, model, key, cols in FOLD:
        month = func.date_trunc(literal_column("'month'"), model.day).cast(AnalyticsDay.day.type)
        sums = [func.sum(getattr(model, c)) for c in cols]
        rows = (
            await db.execute(select(getattr(model, key), month, *sums).where(model.day < cutoff).group_by(getattr(model, key), month))
        ).all()
        for r in rows:
            for c, v in zip(cols, r[2:], strict=True):
                if v:
                    await _add_month(db, month=r[1], source=source, item_id=r[0], metric=c, dim="", currency="", value=int(v))
        folded += len(rows)
        await db.execute(delete(model).where(model.day < cutoff))
    # Campaign counters keep their day as text.
    camp = (
        await db.execute(
            select(
                CampaignStatDay.campaign_id,
                func.substr(CampaignStatDay.day, literal_column("1"), literal_column("7")),
                func.sum(CampaignStatDay.impressions),
                func.sum(CampaignStatDay.clicks),
            )
            .where(CampaignStatDay.day < cutoff.isoformat())
            .group_by(text("1"), text("2"))
        )
    ).all()
    for cid, ym, imp, clk in camp:
        m = date.fromisoformat(f"{ym}-01")
        for metric, v in (("impressions", imp), ("clicks", clk)):
            if v:
                await _add_month(db, month=m, source="campaign", item_id=cid, metric=metric, dim="", currency="", value=int(v))
    await db.execute(delete(CampaignStatDay).where(CampaignStatDay.day < cutoff.isoformat()))
    # Platform facts.
    facts = (
        await db.execute(
            select(
                func.date_trunc(literal_column("'month'"), AnalyticsDay.day).cast(AnalyticsDay.day.type),
                AnalyticsDay.metric,
                AnalyticsDay.country_id,
                AnalyticsDay.city_id,
                AnalyticsDay.dim,
                AnalyticsDay.currency,
                func.sum(AnalyticsDay.value),
            )
            .where(AnalyticsDay.day < cutoff, AnalyticsDay.metric != "finance.mrr")
            .group_by(*[text(str(i)) for i in range(1, 7)])
        )
    ).all()
    for m, metric, co, ci, dim, cur, v in facts:
        await _add_month(
            db, month=m, source="daily", item_id=None, metric=metric, country_id=co, city_id=ci, dim=dim, currency=cur, value=int(v)
        )
    # MRR is a level, not a sum: keep the month's last day.
    mrr = (
        await db.execute(
            text(
                "SELECT DISTINCT ON (date_trunc('month', day), country_id, city_id, currency) date_trunc('month', day)::date, "
                "country_id, city_id, currency, value FROM analytics_daily WHERE metric = 'finance.mrr' AND day < :c "
                "ORDER BY date_trunc('month', day), country_id, city_id, currency, day DESC"
            ),
            {"c": cutoff},
        )
    ).all()
    for m, co, ci, cur, v in mrr:
        await _add_month(
            db, month=m, source="daily", item_id=None, metric="finance.mrr", country_id=co, city_id=ci, dim="", currency=cur, value=int(v)
        )
    await db.execute(delete(AnalyticsDay).where(AnalyticsDay.day < cutoff))
    terms_days = int(await get_setting(db, "analytics.search_terms_days"))
    await db.execute(delete(SearchTermDay).where(SearchTermDay.day < today - timedelta(days=terms_days)))
    return {"cutoff": cutoff.isoformat(), "folded": folded + len(camp) + len(facts) + len(mrr)}
