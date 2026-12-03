"""Monetization (Phase 6): membership plans and their prices, subscriptions, promotion packages and campaigns, discount
codes, tax rates, payments, refunds, disputes, invoices and the provider's webhook events.

Nothing here is seeded: administrators create every plan, price, package, code and rate, and each starts switched off.
Money is always an integer number of the currency's minor units (cents) with the currency's id; `currencies.minor_units`
says how many decimals it has. No amount is ever converted between currencies.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow, uuid_pk
from app.models.moderation import ModeratedMixin


def _fk(table: str, ondelete: str = "CASCADE", nullable: bool = False, index: bool = True):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable, index=index)


class Plan(Base):
    """A membership plan for businesses. `is_free` marks the free plan (at most one): its limits apply to every business
    without a paid subscription. With no free plan, businesses without a subscription have no limits beyond the
    platform settings, as before Phase 6."""

    __tablename__ = "plans"
    __table_args__ = (Index("uq_plans_free", "is_free", unique=True, postgresql_where=text("is_free")),)

    id: Mapped[uuid.UUID] = uuid_pk()
    key: Mapped[str] = mapped_column(String(48), unique=True)  # stored on businesses.plan
    name_en: Mapped[str] = mapped_column(String(80))
    name_fa: Mapped[str] = mapped_column(String(80))
    description_en: Mapped[str] = mapped_column(String(500), default="")
    description_fa: Mapped[str] = mapped_column(String(500), default="")
    is_free: Mapped[bool] = mapped_column(default=False)
    tier: Mapped[int] = mapped_column(Integer, default=0)  # higher is a better plan: decides upgrade or downgrade
    enabled: Mapped[bool] = mapped_column(default=False)
    trial_days: Mapped[int] = mapped_column(Integer, default=0)  # 0: no trial
    # {limit key: int} for the keys in app/services/entitlements.LIMITS; a missing key means "no limit".
    limits: Mapped[dict] = mapped_column(JSONB, default=dict)
    # Bilingual benefit lines shown on the plan: [{"en": "...", "fa": "..."}].
    benefits: Mapped[list] = mapped_column(JSONB, default=list)
    # Promotion days included each billing period: {placement key: days}.
    promotion_credits: Mapped[dict] = mapped_column(JSONB, default=dict)
    provider_product_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class PlanPrice(Base):
    """One price of a plan: billing interval and currency, for every country or for one country only."""

    __tablename__ = "plan_prices"
    __table_args__ = (
        Index(
            "uq_plan_prices_scope",
            "plan_id",
            "interval",
            "currency_id",
            text("coalesce(country_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    plan_id: Mapped[uuid.UUID] = _fk("plans")
    interval: Mapped[str] = mapped_column(String(8))  # month | year
    currency_id: Mapped[uuid.UUID] = _fk("currencies", "RESTRICT", index=False)
    country_id: Mapped[uuid.UUID | None] = _fk("countries", "RESTRICT", nullable=True, index=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    enabled: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Subscription(Base):
    """A business's paid membership. Live statuses: trialing, active, past_due (a renewal failed; benefits continue until
    `grace_until`) and paused (a payment dispute is open; benefits stop). canceled and expired are history."""

    __tablename__ = "subscriptions"
    __table_args__ = (
        Index(
            "uq_subscriptions_live",
            "business_id",
            unique=True,
            postgresql_where=text("status IN ('trialing','active','past_due','paused')"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    business_id: Mapped[uuid.UUID] = _fk("businesses")
    plan_id: Mapped[uuid.UUID] = _fk("plans", "RESTRICT", index=False)
    price_id: Mapped[uuid.UUID | None] = _fk("plan_prices", "SET NULL", nullable=True, index=False)
    payer_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    interval: Mapped[str | None] = mapped_column(String(8))
    current_period_start: Mapped[datetime | None]
    current_period_end: Mapped[datetime | None]
    trial_end: Mapped[datetime | None]
    cancel_at_period_end: Mapped[bool] = mapped_column(default=False)
    # A change that takes effect when the next invoice is paid (upgrade) or at the period end (downgrade).
    pending_plan_id: Mapped[uuid.UUID | None] = _fk("plans", "SET NULL", nullable=True, index=False)
    pending_price_id: Mapped[uuid.UUID | None] = _fk("plan_prices", "SET NULL", nullable=True, index=False)
    pending_kind: Mapped[str | None] = mapped_column(String(12))  # upgrade | downgrade
    grace_until: Mapped[datetime | None]
    source: Mapped[str] = mapped_column(String(12), default="payment")  # payment | admin
    granted_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    note: Mapped[str] = mapped_column(String(500), default="")
    provider_subscription_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    ended_at: Mapped[datetime | None]
    ended_reason: Mapped[str | None] = mapped_column(String(24))
    renewal_notice_for: Mapped[datetime | None]  # the period end a renewal notice was sent for
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class BillingCustomer(Base):
    """The payment provider's customer for one account (the payer)."""

    __tablename__ = "billing_customers"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    provider_customer_id: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class PlacementSetting(Base):
    """Administrators' configuration of a placement defined in app/services/promotions.PLACEMENTS."""

    __tablename__ = "placement_settings"

    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    enabled: Mapped[bool] = mapped_column(default=False)
    max_live: Mapped[int] = mapped_column(Integer, default=1)  # campaigns shown at once for the same target
    priority: Mapped[int] = mapped_column(Integer, default=0)  # higher placements are listed first
    updated_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class PromotionPackage(Base):
    """A promotion that can be bought: a placement for a number of days, for businesses or for events."""

    __tablename__ = "promotion_packages"

    id: Mapped[uuid.UUID] = uuid_pk()
    placement: Mapped[str] = mapped_column(String(32), index=True)
    subject: Mapped[str] = mapped_column(String(16))  # business | event
    name_en: Mapped[str] = mapped_column(String(80))
    name_fa: Mapped[str] = mapped_column(String(80))
    description_en: Mapped[str] = mapped_column(String(500), default="")
    description_fa: Mapped[str] = mapped_column(String(500), default="")
    duration_days: Mapped[int] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    provider_product_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class PackagePrice(Base):
    __tablename__ = "package_prices"
    __table_args__ = (
        Index(
            "uq_package_prices_scope",
            "package_id",
            "currency_id",
            text("coalesce(country_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    package_id: Mapped[uuid.UUID] = _fk("promotion_packages")
    currency_id: Mapped[uuid.UUID] = _fk("currencies", "RESTRICT", index=False)
    country_id: Mapped[uuid.UUID | None] = _fk("countries", "RESTRICT", nullable=True, index=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    enabled: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Campaign(ModeratedMixin, Base):
    """A paid (or administrator-granted, or plan-credit) placement of one business or event. Its publishing status
    is the moderation status: draft while the checkout is open (the slot is held until `hold_until`), pending once
    paid (waiting for a reviewer), published when approved. It is shown only while published, between its dates and
    not paused."""

    __tablename__ = "campaigns"
    __table_args__ = (Index("ix_campaigns_window", "placement", "starts_at", "ends_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    package_id: Mapped[uuid.UUID | None] = _fk("promotion_packages", "SET NULL", nullable=True)
    placement: Mapped[str] = mapped_column(String(32))
    subject: Mapped[str] = mapped_column(String(16))  # business | event
    business_id: Mapped[uuid.UUID | None] = _fk("businesses", nullable=True)
    event_id: Mapped[uuid.UUID | None] = _fk("events", nullable=True)
    organizer_id: Mapped[uuid.UUID | None] = _fk("organizers", nullable=True)
    owner_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)
    target_country_id: Mapped[uuid.UUID | None] = _fk("countries", "RESTRICT", nullable=True, index=False)
    target_city_id: Mapped[uuid.UUID | None] = _fk("cities", "RESTRICT", nullable=True, index=False)
    target_category: Mapped[str | None] = mapped_column(String(64))  # a business or event category key
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    source: Mapped[str] = mapped_column(String(12))  # purchase | admin | credit
    hold_until: Mapped[datetime | None]
    paused: Mapped[bool] = mapped_column(default=False)  # a dispute on its payment is open
    payment_id: Mapped[uuid.UUID | None] = _fk("payments", "SET NULL", nullable=True)
    credit_days: Mapped[int] = mapped_column(Integer, default=0)
    started_notified: Mapped[bool] = mapped_column(default=False)
    ended_notified: Mapped[bool] = mapped_column(default=False)
    note: Mapped[str] = mapped_column(String(500), default="")
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class CampaignStatDay(Base):
    """Daily counters of a campaign (no personal data)."""

    __tablename__ = "campaign_stats_daily"

    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)  # YYYY-MM-DD (UTC)
    impressions: Mapped[int] = mapped_column(Integer, default=0)
    clicks: Mapped[int] = mapped_column(Integer, default=0)


class PromotionCredit(Base):
    """The ledger of promotion days a plan includes: + at each paid period, − when used or when the plan ends."""

    __tablename__ = "promotion_credits"

    id: Mapped[uuid.UUID] = uuid_pk()
    business_id: Mapped[uuid.UUID] = _fk("businesses")
    placement: Mapped[str] = mapped_column(String(32))
    days: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(16))  # period | used | restored | expired | admin
    subscription_id: Mapped[uuid.UUID | None] = _fk("subscriptions", "SET NULL", nullable=True, index=False)
    campaign_id: Mapped[uuid.UUID | None] = _fk("campaigns", "SET NULL", nullable=True, index=False)
    period_key: Mapped[str | None] = mapped_column(String(64))  # one credit per subscription period
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    __table_args__ = (UniqueConstraint("subscription_id", "placement", "period_key", name="uq_promotion_credits_period"),)


class DiscountCode(Base):
    """A discount code. Created switched off; nothing is created by default."""

    __tablename__ = "discount_codes"

    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(40), unique=True)  # upper case
    description: Mapped[str] = mapped_column(String(300), default="")
    kind: Mapped[str] = mapped_column(String(8))  # percent | fixed
    percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    amount_minor: Mapped[int | None] = mapped_column(BigInteger)
    currency_id: Mapped[uuid.UUID | None] = _fk("currencies", "RESTRICT", nullable=True, index=False)
    duration: Mapped[str] = mapped_column(String(10), default="once")  # once | repeating | forever (subscriptions)
    duration_months: Mapped[int | None] = mapped_column(Integer)
    applies_to: Mapped[str] = mapped_column(String(12), default="all")  # all | plans | packages
    plan_ids: Mapped[list[str]] = mapped_column(ARRAY(String(36)), default=list)  # empty: every plan
    package_ids: Mapped[list[str]] = mapped_column(ARRAY(String(36)), default=list)  # empty: every package
    country_codes: Mapped[list[str]] = mapped_column(ARRAY(String(2)), default=list)  # empty: everywhere
    first_purchase_only: Mapped[bool] = mapped_column(default=False)
    max_redemptions: Mapped[int | None] = mapped_column(Integer)
    per_customer_limit: Mapped[int | None] = mapped_column(Integer)
    trial_days: Mapped[int] = mapped_column(Integer, default=0)  # a trial this code gives on a plan
    starts_at: Mapped[datetime | None]
    ends_at: Mapped[datetime | None]
    enabled: Mapped[bool] = mapped_column(default=False)
    provider_coupon_id: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class DiscountRedemption(Base):
    __tablename__ = "discount_redemptions"

    id: Mapped[uuid.UUID] = uuid_pk()
    code_id: Mapped[uuid.UUID] = _fk("discount_codes")
    user_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)
    payment_id: Mapped[uuid.UUID] = _fk("payments", index=False)
    status: Mapped[str] = mapped_column(String(10))  # reserved | redeemed | released
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class TaxRate(Base):
    """A tax rate for a country (or one of its regions). Created switched off."""

    __tablename__ = "tax_rates"

    id: Mapped[uuid.UUID] = uuid_pk()
    country_id: Mapped[uuid.UUID] = _fk("countries", "RESTRICT")
    region_id: Mapped[uuid.UUID | None] = _fk("regions", "RESTRICT", nullable=True, index=False)
    name_en: Mapped[str] = mapped_column(String(60))
    name_fa: Mapped[str] = mapped_column(String(60))
    percent: Mapped[Decimal] = mapped_column(Numeric(6, 3))
    inclusive: Mapped[bool] = mapped_column(default=False)
    enabled: Mapped[bool] = mapped_column(default=False)
    provider_tax_rate_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Payment(Base):
    """One transaction: a checkout (first payment of a plan, or a promotion) or a renewal or upgrade invoice."""

    __tablename__ = "payments"

    id: Mapped[uuid.UUID] = uuid_pk()
    payer_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)
    business_id: Mapped[uuid.UUID | None] = _fk("businesses", "SET NULL", nullable=True)
    organizer_id: Mapped[uuid.UUID | None] = _fk("organizers", "SET NULL", nullable=True)
    subscription_id: Mapped[uuid.UUID | None] = _fk("subscriptions", "SET NULL", nullable=True)
    kind: Mapped[str] = mapped_column(String(16))  # subscription | renewal | upgrade | promotion
    purpose: Mapped[dict] = mapped_column(JSONB, default=dict)  # what is being bought (ids), for activation
    currency_id: Mapped[uuid.UUID] = _fk("currencies", "RESTRICT", index=False)
    country_id: Mapped[uuid.UUID | None] = _fk("countries", "SET NULL", nullable=True, index=False)
    subtotal_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    discount_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    tax_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    total_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    refunded_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    tax_rate_id: Mapped[uuid.UUID | None] = _fk("tax_rates", "SET NULL", nullable=True, index=False)
    discount_code_id: Mapped[uuid.UUID | None] = _fk("discount_codes", "SET NULL", nullable=True, index=False)
    # pending | succeeded | failed | canceled | refunded | partially_refunded | disputed
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    failure_code: Mapped[str | None] = mapped_column(String(64))
    checkout_session_id: Mapped[str | None] = mapped_column(String(128), unique=True)
    checkout_url: Mapped[str | None] = mapped_column(String(1000))
    checkout_expires_at: Mapped[datetime | None]
    provider_invoice_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    payment_intent_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    charge_id: Mapped[str | None] = mapped_column(String(64), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(80), unique=True)
    locale: Mapped[str] = mapped_column(String(2), default="en")
    paid_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Refund(Base):
    __tablename__ = "refunds"

    id: Mapped[uuid.UUID] = uuid_pk()
    payment_id: Mapped[uuid.UUID] = _fk("payments")
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    reason: Mapped[str] = mapped_column(String(32))
    note: Mapped[str] = mapped_column(String(500), default="")
    status: Mapped[str] = mapped_column(String(16))  # pending | succeeded | failed
    provider_refund_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    actor_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Dispute(Base):
    __tablename__ = "disputes"

    id: Mapped[uuid.UUID] = uuid_pk()
    payment_id: Mapped[uuid.UUID | None] = _fk("payments", "SET NULL", nullable=True)
    provider_dispute_id: Mapped[str] = mapped_column(String(64), unique=True)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    reason: Mapped[str] = mapped_column(String(48), default="")
    status: Mapped[str] = mapped_column(String(32))  # the provider's status (needs_response, won, lost…)
    opened_at: Mapped[datetime] = mapped_column(default=utcnow)
    closed_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Invoice(Base):
    """An invoice (or a credit note for a refund), numbered in sequence. Seller and buyer details are copied when it is
    issued, so later changes don't alter it."""

    __tablename__ = "invoices"

    id: Mapped[uuid.UUID] = uuid_pk()
    number: Mapped[str] = mapped_column(String(40), unique=True)
    kind: Mapped[str] = mapped_column(String(12), default="invoice")  # invoice | credit_note
    payment_id: Mapped[uuid.UUID] = _fk("payments")
    refund_id: Mapped[uuid.UUID | None] = _fk("refunds", "SET NULL", nullable=True, index=False)
    user_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)
    seller: Mapped[dict] = mapped_column(JSONB, default=dict)
    buyer: Mapped[dict] = mapped_column(JSONB, default=dict)
    lines: Mapped[list] = mapped_column(JSONB, default=list)
    currency_code: Mapped[str] = mapped_column(String(3))
    minor_units: Mapped[int] = mapped_column(Integer, default=2)
    subtotal_minor: Mapped[int] = mapped_column(BigInteger)
    discount_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    tax_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    total_minor: Mapped[int] = mapped_column(BigInteger)
    tax: Mapped[dict | None] = mapped_column(JSONB)  # name_en, name_fa, percent, inclusive
    locale: Mapped[str] = mapped_column(String(2), default="en")
    issued_at: Mapped[datetime] = mapped_column(default=utcnow)


class InvoiceCounter(Base):
    __tablename__ = "invoice_counters"

    series: Mapped[str] = mapped_column(String(40), primary_key=True)  # prefix-year
    last: Mapped[int] = mapped_column(Integer, default=0)


class WebhookEvent(Base):
    """Every provider event received once; a replay of the same id is acknowledged and ignored."""

    __tablename__ = "webhook_events"

    id: Mapped[uuid.UUID] = uuid_pk()
    provider_event_id: Mapped[str] = mapped_column(String(80), unique=True)
    type: Mapped[str] = mapped_column(String(64))
    received_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    processed_at: Mapped[datetime | None]
    error: Mapped[str | None] = mapped_column(String(300))


class ReconciliationIssue(Base):
    """A difference between the provider's records and ours, found by the daily reconciliation."""

    __tablename__ = "reconciliation_issues"

    id: Mapped[uuid.UUID] = uuid_pk()
    kind: Mapped[str] = mapped_column(String(24))  # missing_payment | amount_mismatch | status_mismatch
    provider_ref: Mapped[str] = mapped_column(String(80))
    payment_id: Mapped[uuid.UUID | None] = _fk("payments", "SET NULL", nullable=True, index=False)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    found_at: Mapped[datetime] = mapped_column(default=utcnow)
    resolved_at: Mapped[datetime | None]
    resolved_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    note: Mapped[str] = mapped_column(String(500), default="")

    __table_args__ = (UniqueConstraint("kind", "provider_ref", name="uq_reconciliation_issues_ref"),)
