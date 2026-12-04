"""The analytics metrics: one registry, like the settings and permissions.

Each metric has a key, a group, a kind and whether it is identity-linked (`sensitive`): a count of people who followed,
favorited, saved, joined or bought something. Sensitive values below the setting `analytics.min_count` are never
shown as numbers ("fewer than N") and sensitive breakdown rows below it are merged into "Other".

The web app holds every metric's name and a short description of how it is calculated, in both languages
(`metric.<key>` and `metric.<key>.desc`); `npm run i18n` reads this file and refuses a missing one. PLAN.md repeats
the definitions.

Kinds: count (a sum of daily counts), money (minor units, per currency, never added across currencies), ratio (a
share, 0–1), average (a mean per day), rating (1–5), level (a value at the end of the range, e.g. members or MRR).
"""

from dataclasses import dataclass
from typing import Literal

Kind = Literal["count", "money", "ratio", "average", "rating", "level"]


@dataclass(frozen=True)
class Metric:
    key: str
    group: str
    kind: Kind = "count"
    sensitive: bool = False


METRICS: tuple[Metric, ...] = (
    # Members (platform; signed-in accounts only, staff excluded).
    Metric("users.registered", "users", "level"),
    Metric("users.new", "users"),
    Metric("users.active", "users", "average"),
    Metric("users.mau", "users", "level"),
    Metric("users.returning", "users", "level"),
    Metric("users.retention", "users", "ratio"),
    # Content and engagement (platform).
    Metric("businesses.new", "content"),
    Metric("events.new", "content"),
    Metric("organizers.active", "content", "level"),
    Metric("reviews.new", "content"),
    Metric("offers.new", "content"),
    Metric("posts.new", "content", sensitive=True),
    Metric("comments.new", "content", sensitive=True),
    Metric("engagement.views", "content"),
    Metric("engagement.shares", "content"),
    Metric("engagement.follows", "content", sensitive=True),
    Metric("engagement.favorites", "content", sensitive=True),
    Metric("engagement.saves", "content", sensitive=True),
    Metric("places.views", "content"),
    Metric("categories.views", "content"),
    # Search (platform).
    Metric("search.searches", "search"),
    Metric("search.zero", "search"),
    Metric("search.clicks", "search"),
    Metric("search.converted", "search"),
    Metric("search.conversion", "search", "ratio"),
    Metric("search.terms", "search"),
    # One business (its owner and managers; administrators).
    Metric("business.views", "business"),
    Metric("business.contacts", "business"),
    Metric("business.calls", "business"),
    Metric("business.website", "business"),
    Metric("business.directions", "business"),
    Metric("business.shares", "business"),
    Metric("business.search_impressions", "business"),
    Metric("business.search_clicks", "business"),
    Metric("business.search_ctr", "business", "ratio"),
    Metric("business.campaign_impressions", "business"),
    Metric("business.campaign_clicks", "business"),
    Metric("business.campaign_ctr", "business", "ratio"),
    Metric("business.offer_views", "business"),
    Metric("business.offer_code_reveals", "business"),
    Metric("business.favorites", "business", "level", sensitive=True),
    Metric("business.followers", "business", "level", sensitive=True),
    Metric("business.new_favorites", "business", sensitive=True),
    Metric("business.new_followers", "business", sensitive=True),
    Metric("business.reviews", "business"),
    Metric("business.rating", "business", "rating"),
    Metric("business.reply_rate", "business", "ratio"),
    # One event, or every event of an organizer.
    Metric("event.views", "event"),
    Metric("event.ticket_clicks", "event"),
    Metric("event.click_rate", "event", "ratio"),
    Metric("event.saves", "event", sensitive=True),
    Metric("event.saved_now", "event", "level", sensitive=True),
    Metric("event.shares", "event"),
    Metric("event.search_impressions", "event"),
    Metric("event.search_clicks", "event"),
    Metric("event.campaign_impressions", "event"),
    Metric("event.campaign_clicks", "event"),
    Metric("event.orders", "event", sensitive=True),
    Metric("event.tickets_sold", "event", sensitive=True),
    Metric("event.gross", "event", "money", sensitive=True),
    Metric("event.commission", "event", "money", sensitive=True),
    Metric("event.net", "event", "money", sensitive=True),
    Metric("event.checked_in", "event", sensitive=True),
    Metric("event.attendance_rate", "event", "ratio"),
    Metric("event.refunded_tickets", "event", sensitive=True),
    Metric("event.refund_amount", "event", "money", sensitive=True),
    Metric("event.refund_requests", "event", sensitive=True),
    Metric("event.conversion", "event", "ratio"),
    Metric("organizer.views", "event"),
    Metric("organizer.followers", "event", "level", sensitive=True),
    # Money (administrators with analytics.financial). Always per currency.
    Metric("finance.mrr", "finance", "level"),
    Metric("finance.revenue", "finance", "money"),
    Metric("finance.membership", "finance", "money"),
    Metric("finance.advertising", "finance", "money"),
    Metric("finance.event_promotion", "finance", "money"),
    Metric("finance.ticket_commission", "finance", "money"),
    Metric("finance.refunds", "finance", "money"),
    Metric("finance.failed_payments", "finance"),
    Metric("finance.failed_amount", "finance", "money"),
    Metric("finance.payouts_paid", "finance", "money"),
    Metric("finance.payouts_pending", "finance", "money"),
    Metric("finance.new_subscriptions", "finance"),
    Metric("finance.cancellations", "finance"),
    Metric("finance.cancellation_rate", "finance", "ratio"),
    Metric("finance.membership_conversion", "finance", "ratio"),
)
BY_KEY = {m.key: m for m in METRICS}
