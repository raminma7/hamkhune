"""Platform settings and feature switches.

Both are registries in code, so the server knows each key's type, default and limits; administrators change the
stored values. The web app holds every key's name in both languages (`setting.<key>`, `feature.<key>`).

Paid features (memberships, advertising, event promotion, ticketing) can't be switched on until their commercial
configuration exists: `commercial_ready()` answers yes only when a payment provider is configured and at least one
enabled offer with an enabled price exists for the feature (Phase 6). Native ticketing (Phase 7) needs a provider that
can pay organizers (Stripe Connect) and at least one enabled commission rule.
"""

import re
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import ApiError
from app.models import FeatureFlag, PlatformSetting

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
URL = re.compile(r"^https://[^\s/$.?#][^\s<>\"']*$")


@dataclass(frozen=True)
class Setting:
    key: str
    type: Literal["bool", "int", "email", "text", "url"]
    default: object
    group: str
    public: bool = False  # shown to everyone through GET /api/config
    min: int | None = None
    max: int | None = None
    max_length: int = 300


SETTINGS: tuple[Setting, ...] = (
    Setting("registration.open", "bool", True, "accounts", public=True),
    Setting("contact.email", "email", "", "general", public=True),
    Setting("media.max_upload_mb", "int", 10, "media", public=True, min=1, max=50),
    Setting("media.user_quota_mb", "int", 200, "media", min=1, max=100_000),
    Setting("moderation.media_pre_approval", "bool", False, "moderation"),
    Setting("reports.max_per_day", "int", 20, "moderation", min=1, max=1000),
    Setting("notifications.email_enabled", "bool", True, "notifications"),
    # A MapLibre style URL from the tile provider the owner chooses. Empty: maps stay off.
    Setting("map.style_url", "url", "", "discovery", public=True, max_length=500),
    # Paid placements shown above search results (Phase 6 fills them); never mixed into the ranking.
    Setting("search.sponsored_per_page", "int", 2, "discovery", min=0, max=5),
    # Offer "find my city from my internet address" when the browser's location isn't available. Needs HK_GEOIP_DB.
    Setting("discovery.ip_location", "bool", False, "discovery", public=True),
    # Directory (Phase 3). New businesses and reviews wait for a moderator while these are on.
    Setting("directory.business_pre_approval", "bool", True, "directory"),
    Setting("directory.review_pre_approval", "bool", True, "directory"),
    # A business's average rating is shown only from this many published reviews.
    Setting("directory.rating_min_reviews", "int", 3, "directory", public=True, min=1, max=100),
    # An account must be this old before it can review (against throwaway accounts).
    Setting("directory.review_min_account_hours", "int", 24, "directory", min=0, max=24 * 365),
    Setting("directory.gallery_max", "int", 20, "directory", public=True, min=1, max=100),
    # Events (Phase 4). New events and organizers wait for a moderator while these are on; edits to published ones,
    # and date changes (reschedule, postpone, cancel), go live at once.
    Setting("events.event_pre_approval", "bool", True, "events"),
    Setting("events.organizer_pre_approval", "bool", True, "events"),
    # An event without an end time counts as over this many hours after it starts (then it is archived as past).
    Setting("events.default_duration_hours", "int", 3, "events", public=True, min=1, max=72),
    # The most occurrences one recurrence can create.
    Setting("events.recurrence_max", "int", 52, "events", min=1, max=366),
    Setting("events.gallery_max", "int", 12, "events", public=True, min=1, max=100),
    # Appeals (Phase 5): days after a decision during which its owner may ask for another look.
    Setting("moderation.appeal_days", "int", 30, "moderation", public=True, min=1, max=365),
    # Suspicious activity (Phase 5). Signals are shown to administrators; nothing suspends an account by itself.
    Setting("trust.window_hours", "int", 24, "trust", min=1, max=24 * 30),
    Setting("trust.signup_burst", "int", 5, "trust", min=2, max=1000),
    Setting("trust.repeat_threshold", "int", 3, "trust", min=2, max=100),
    Setting("trust.max_links", "int", 2, "trust", min=0, max=50),
    Setting("trust.failure_threshold", "int", 10, "trust", min=3, max=1000),
    Setting("trust.rejection_threshold", "int", 5, "trust", min=2, max=1000),
    Setting("trust.rate_factor", "int", 4, "trust", min=1, max=20),
    Setting("trust.retention_days", "int", 30, "trust", min=1, max=365),
    # Billing (Phase 6). Operational rules only: prices, plans and offers are rows administrators create.
    # Days a business keeps its paid plan after a renewal payment fails (the provider retries meanwhile).
    Setting("billing.grace_days", "int", 7, "billing", min=0, max=60),
    # Days before a renewal (and before a trial ends) that the owner is told.
    Setting("billing.renewal_notice_days", "int", 7, "billing", min=1, max=60),
    # Minutes a promotion slot stays held while its checkout is open.
    Setting("billing.slot_hold_minutes", "int", 30, "billing", min=5, max=240),
    # Failed payments of one account (within trust.window_hours) that raise a suspicious-activity signal.
    Setting("billing.failure_threshold", "int", 3, "billing", min=1, max=100),
    # The seller on invoices.
    Setting("billing.seller_name", "text", "", "billing", max_length=150),
    Setting("billing.seller_address", "text", "", "billing", max_length=500),
    Setting("billing.seller_tax_id", "text", "", "billing", max_length=60),
    Setting("billing.seller_email", "email", "", "billing"),
    # Invoice numbers are <prefix>-<year>-<sequence>; letters, digits and dashes.
    Setting("billing.invoice_prefix", "text", "INV", "billing", max_length=12),
    # Native ticketing (Phase 7). Operational rules only: commissions are rows administrators create, ticket prices
    # are the organizers' own.
    # Minutes tickets stay held while a checkout is open (the provider's page needs at least 30).
    Setting("ticketing.hold_minutes", "int", 30, "ticketing", public=True, min=30, max=120),
    # Days after an event ends before the organizer's share is paid out (time for refunds and disputes).
    Setting("ticketing.payout_delay_days", "int", 7, "ticketing", min=0, max=90),
    # Whether a refund the organizer approves on request also returns the platform's fee the buyer paid. A cancelled
    # event always refunds everything.
    Setting("ticketing.refund_fee_on_request", "bool", True, "ticketing", public=True),
    # The most tickets in one order.
    Setting("ticketing.max_per_order", "int", 20, "ticketing", public=True, min=1, max=100),
    # Receipt numbers for ticket orders are <prefix>-<year>-<sequence> (the organizer is the seller).
    Setting("ticketing.receipt_prefix", "text", "TKT", "ticketing", max_length=12),
    # Engagement (Phase 8). Hours before an event that reminders go out (saved events; ticket holders get the first).
    Setting("engagement.reminder_day_hours", "int", 24, "engagement", min=1, max=72),
    Setting("engagement.reminder_week_hours", "int", 168, "engagement", min=72, max=336),
    # Local hour (in each member's city) at which daily digests and "new events in your city" notices go out, and the
    # weekday (1 Monday … 7 Sunday) of weekly digests.
    Setting("engagement.digest_hour", "int", 8, "engagement", min=0, max=23),
    Setting("engagement.digest_weekday", "int", 1, "engagement", min=1, max=7),
    # Days the opt-in viewing history is kept.
    Setting("engagement.history_days", "int", 90, "engagement", public=True, min=1, max=365),
    # The weekly newsletter. Off until administrators switch it on; marketing mail also needs the sender's name and
    # postal address (CASL, CAN-SPAM). Sent on this weekday and local hour in each city.
    Setting("newsletter.enabled", "bool", False, "newsletter"),
    Setting("newsletter.weekday", "int", 4, "newsletter", min=1, max=7),
    Setting("newsletter.hour", "int", 10, "newsletter", min=0, max=23),
    Setting("newsletter.events_days", "int", 14, "newsletter", min=3, max=60),
    Setting("newsletter.sender_name", "text", "", "newsletter", max_length=150),
    Setting("newsletter.sender_address", "text", "", "newsletter", max_length=500),
    # Community groups (Phase 8). Proposed groups wait for a moderator while this is on. Posts are published at once and
    # reviewed when reported, unless the second switch is on (then every post and comment waits).
    Setting("community.group_pre_approval", "bool", True, "community"),
    Setting("community.post_pre_approval", "bool", False, "community"),
    Setting("community.max_groups_per_member", "int", 10, "community", min=1, max=100),
    # Referrals (Phase 8). Links and counts work while this is on; a reward exists only when both reward settings are
    # set: promotion days, in this placement, for a published business the referrer owns. Nothing is configured.
    Setting("referrals.enabled", "bool", True, "referrals", public=True),
    Setting("referrals.reward_days", "int", 0, "referrals", public=True, min=0, max=90),
    Setting("referrals.reward_placement", "text", "", "referrals", max_length=32),
    # Analytics (Phase 9). The zone whose midnight ends a day for platform totals (cities always use their own zone);
    # the smallest count shown for anything that could point at a person (smaller ones show as "fewer than N" and are
    # merged into "Other"); how long daily rows are kept before they are folded into monthly totals; how long search
    # terms are kept.
    Setting("analytics.timezone", "text", "UTC", "analytics", max_length=64),
    Setting("analytics.min_count", "int", 5, "analytics", public=True, min=2, max=100),
    Setting("analytics.daily_retention_days", "int", 800, "analytics", min=400, max=3650),
    Setting("analytics.search_terms_days", "int", 90, "analytics", min=1, max=400),
)
SETTINGS_BY_KEY = {s.key: s for s in SETTINGS}


@dataclass(frozen=True)
class Feature:
    key: str
    paid: bool = False


FEATURES: tuple[Feature, ...] = (
    Feature("directory"),
    Feature("events"),
    Feature("reviews"),
    Feature("community"),
    Feature("memberships", paid=True),
    Feature("advertising", paid=True),
    Feature("event_promotion", paid=True),
    Feature("ticketing", paid=True),
)
FEATURES_BY_KEY = {f.key: f for f in FEATURES}


async def commercial_ready(db: AsyncSession, key: str) -> bool:
    """Whether a paid feature has its commercial configuration: a configured payment provider and at least one enabled
    offer with an enabled price (a paid plan for memberships; a package, in an enabled placement, for advertising and
    event promotion; an enabled commission rule and organizer payouts for ticketing)."""
    from app.services import billing  # noqa: PLC0415 - billing imports this module

    return await billing.ready(db, key)


def clean_value(setting: Setting, value: object) -> object:
    """Validates a value for `setting`, raising invalid_setting (422) with the key as the field."""

    def bad() -> ApiError:
        return ApiError(422, "invalid_setting", "This value isn't valid for the setting.", field=setting.key)

    if setting.type == "bool":
        if not isinstance(value, bool):
            raise bad()
        return value
    if setting.type == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise bad()
        if (setting.min is not None and value < setting.min) or (setting.max is not None and value > setting.max):
            raise bad()
        return value
    if not isinstance(value, str):
        raise bad()
    v = value.strip()
    if len(v) > setting.max_length:
        raise bad()
    if setting.type == "email" and v and not EMAIL.match(v):
        raise bad()
    if setting.type == "url" and v and not URL.match(v):
        raise bad()
    if setting.key in ("billing.invoice_prefix", "ticketing.receipt_prefix") and not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{0,11}", v):
        raise bad()
    if setting.key == "analytics.timezone":
        from zoneinfo import available_timezones  # noqa: PLC0415

        if v not in available_timezones() and v != "UTC":
            raise bad()
    if setting.key == "referrals.reward_placement" and v:
        from app.services.promotions import PLACEMENTS_BY_KEY  # noqa: PLC0415

        if v not in PLACEMENTS_BY_KEY or not PLACEMENTS_BY_KEY[v].available:
            raise bad()
    return v


async def all_settings(db: AsyncSession) -> dict[str, object]:
    stored = {r.key: r.value for r in (await db.execute(select(PlatformSetting))).scalars()}
    return {s.key: stored.get(s.key, s.default) for s in SETTINGS}


async def get_setting(db: AsyncSession, key: str):
    s = SETTINGS_BY_KEY[key]
    row = await db.get(PlatformSetting, key)
    return s.default if row is None else row.value


async def set_setting(db: AsyncSession, key: str, value: object, actor_id) -> None:
    """Stores an already validated value (callers audit the change)."""
    from app.models.base import utcnow  # noqa: PLC0415

    row = await db.get(PlatformSetting, key)
    if row is None:
        db.add(PlatformSetting(key=key, value=value, updated_by=actor_id, updated_at=utcnow()))
    else:
        row.value, row.updated_by = value, actor_id


async def is_enabled(db: AsyncSession, key: str, country: str | None = None) -> bool:
    """Whether feature `key` is on (for `country`, when the switch is limited to some countries)."""
    feature = FEATURES_BY_KEY.get(key)
    if feature is None:
        return False
    row = await db.get(FeatureFlag, key)
    if row is None or not row.enabled:
        return False
    if feature.paid and not await commercial_ready(db, key):
        return False
    if country and row.country_codes:
        return country.upper() in row.country_codes
    return True


def require_feature(key: str):
    """Route dependency: the feature must be on, or the route answers 404 feature_disabled."""
    if key not in FEATURES_BY_KEY:
        raise ValueError(f"unknown feature {key}")

    async def check(db: Annotated[AsyncSession, Depends(get_db)]) -> None:
        if not await is_enabled(db, key):
            raise ApiError(404, "feature_disabled", "This feature isn't available.")

    return Depends(check)
