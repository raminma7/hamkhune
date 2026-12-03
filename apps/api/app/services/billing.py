"""Memberships, checkouts, payments, refunds, disputes and invoices (Phase 6).

Rules:
- Nothing is sold until an administrator creates an enabled plan or package with an enabled price, a payment provider
  is configured, and the feature is switched on (`ready()`, used by `registry.commercial_ready`).
- Prices are rows per currency (and optionally per country); nothing is converted. A business sees the prices for the
  country of its primary location.
- A paid feature starts only from a verified provider event (the signed webhook) or an administrator's audited grant —
  never from the browser coming back from the checkout page.
- Duplicate charges are prevented by one live subscription per business (a database rule), by reusing an open
  checkout for the same thing, by idempotency keys on every provider call, and by unique provider ids on payments.
- An expired, canceled or failed membership returns the business to the free plan; its listing, photos and offers
  stay (anything over the free plan's limits is hidden, never deleted).
"""

import re
import uuid
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError, not_found
from app.models import (
    BillingCustomer,
    Business,
    BusinessLocation,
    Campaign,
    City,
    Country,
    Currency,
    DiscountCode,
    DiscountRedemption,
    Dispute,
    Event,
    FeatureFlag,
    Invoice,
    InvoiceCounter,
    Organizer,
    PackagePrice,
    Payment,
    PlacementSetting,
    Plan,
    PlanPrice,
    PromotionCredit,
    PromotionPackage,
    Refund,
    Subscription,
    TaxRate,
    User,
)
from app.models.base import utcnow
from app.services import trust
from app.services.audit import audit
from app.services.notifications import Outgoing, notify
from app.services.payments import CheckoutLine, ProviderError, currency_supported, provider
from app.services.registry import get_setting

LIVE = ("trialing", "active", "past_due", "paused")
BENEFITS_ON = ("trialing", "active", "past_due")  # paused (an open dispute): benefits stop
INTERVALS = ("month", "year")
REFUND_REASONS = ("requested_by_customer", "duplicate", "fraudulent", "service_problem", "campaign_rejected", "other")
BILLING_LINK = "/account/billing"


# ---------- money ----------


def fmt(amount_minor: int, currency: Currency | str, minor_units: int = 2) -> dict:
    """An amount for email text in both languages (the web app formats amounts itself)."""
    code = currency.code if isinstance(currency, Currency) else currency
    units = currency.minor_units if isinstance(currency, Currency) else minor_units
    q = Decimal(amount_minor) / (Decimal(10) ** units)
    en = f"{q:,.{units}f} {code}"
    fa = en.replace(",", "٬").replace(".", "٫").translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
    return {"en": en, "fa": fa}


def _round(x: Decimal) -> int:
    return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def money_out(amount_minor: int, cur: Currency) -> dict:
    return {"amount_minor": amount_minor, "currency": cur.code, "minor_units": cur.minor_units}


# ---------- readiness ----------


async def ready(db: AsyncSession, key: str) -> bool:
    if not provider().configured:
        return False
    if key == "ticketing":
        from app.models import CommissionRule  # noqa: PLC0415

        if not provider().connect_ready:
            return False
        return bool(await db.scalar(select(CommissionRule.id).where(CommissionRule.enabled).limit(1)))
    if key == "memberships":
        q = (
            select(PlanPrice.id)
            .join(Plan, Plan.id == PlanPrice.plan_id)
            .where(Plan.enabled, Plan.is_free.is_(False), PlanPrice.enabled, PlanPrice.amount_minor > 0)
        )
        return bool(await db.scalar(q.limit(1)))
    subject = {"advertising": "business", "event_promotion": "event"}.get(key)
    if subject is None:
        return False
    q = (
        select(PackagePrice.id)
        .join(PromotionPackage, PromotionPackage.id == PackagePrice.package_id)
        .join(PlacementSetting, PlacementSetting.key == PromotionPackage.placement)
        .where(PromotionPackage.enabled, PromotionPackage.subject == subject, PackagePrice.enabled, PlacementSetting.enabled)
    )
    return bool(await db.scalar(q.limit(1)))


async def feature_on(db: AsyncSession, key: str) -> bool:
    from app.services.registry import is_enabled  # noqa: PLC0415

    return await is_enabled(db, key)


# ---------- places ----------


async def business_place(db: AsyncSession, b: Business) -> tuple[Country | None, uuid.UUID | None]:
    """The country (and region) of the business's primary location: it decides prices and tax."""
    row = (
        await db.execute(
            select(Country, City.region_id)
            .join(City, City.country_id == Country.id)
            .join(BusinessLocation, BusinessLocation.city_id == City.id)
            .where(BusinessLocation.business_id == b.id)
            .order_by(BusinessLocation.is_primary.desc(), BusinessLocation.sort_order)
            .limit(1)
        )
    ).first()
    return (row[0], row[1]) if row else (None, None)


async def event_place(db: AsyncSession, e: Event) -> tuple[Country | None, uuid.UUID | None]:
    if e.city_id is None:
        return None, None
    row = (await db.execute(select(Country, City.region_id).join(City, City.country_id == Country.id).where(City.id == e.city_id))).first()
    return (row[0], row[1]) if row else (None, None)


# ---------- plans and entitlements ----------

# Limits a plan can set (administrators choose the numbers; nothing is predefined). A missing key: no limit.
LIMITS: tuple[str, ...] = ("gallery_max", "services_max", "offers_active_max", "locations_max", "stats_days_max")


async def free_plan(db: AsyncSession) -> Plan | None:
    return await db.scalar(select(Plan).where(Plan.is_free, Plan.enabled))


async def live_subscription(db: AsyncSession, business_id: uuid.UUID) -> Subscription | None:
    return await db.scalar(select(Subscription).where(Subscription.business_id == business_id, Subscription.status.in_(LIVE)))


async def effective_plan(db: AsyncSession, business_id: uuid.UUID) -> Plan | None:
    """The plan whose limits apply: the live paid plan (not while paused), else the free plan while memberships are on,
    else none (no limits beyond the platform settings)."""
    sub = await live_subscription(db, business_id)
    if sub is not None and sub.status in BENEFITS_ON:
        return await db.get(Plan, sub.plan_id)
    if await feature_on(db, "memberships"):
        return await free_plan(db)
    return None


async def limit(db: AsyncSession, business_id: uuid.UUID, key: str) -> int | None:
    plan = await effective_plan(db, business_id)
    if plan is None:
        return None
    v = (plan.limits or {}).get(key)
    return int(v) if isinstance(v, int) else None


async def check_limit(db: AsyncSession, business_id: uuid.UUID, key: str, count: int) -> None:
    """Refuses adding beyond the plan's limit (409 plan_limit_reached with the limit)."""
    n = await limit(db, business_id, key)
    if n is not None and count > n:
        raise ApiError(409, "plan_limit_reached", "Your plan doesn't allow more of these.", limit=n, key=key)


async def check_growth(db: AsyncSession, business_id: uuid.UUID, key: str, new_count: int, old_count: int) -> None:
    """Like `check_limit`, but only when the count grows: a business above its limit after a downgrade can still
    edit, reorder or remove what it has."""
    if new_count > old_count:
        await check_limit(db, business_id, key, new_count)


async def visible(db: AsyncSession, business_id: uuid.UUID, key: str, items: list) -> list:
    """What visitors see: items beyond the plan's limit (in the owner's order) are hidden, never deleted."""
    n = await limit(db, business_id, key)
    return items if n is None else items[:n]


def plan_out(p: Plan, prices: list[tuple[PlanPrice, Currency]] | None = None) -> dict:
    out = {
        "id": p.id,
        "key": p.key,
        "name_en": p.name_en,
        "name_fa": p.name_fa,
        "description_en": p.description_en,
        "description_fa": p.description_fa,
        "is_free": p.is_free,
        "tier": p.tier,
        "trial_days": p.trial_days,
        "limits": p.limits or {},
        "benefits": p.benefits or [],
        "promotion_credits": p.promotion_credits or {},
    }
    if prices is not None:
        out["prices"] = [
            {"id": pr.id, "interval": pr.interval, "country_id": pr.country_id, **money_out(pr.amount_minor, cur)} for pr, cur in prices
        ]
    return out


def _pick_prices(rows: list[tuple], country_id: uuid.UUID | None, key) -> list[tuple]:
    """Country-specific prices win over the general price for the same plan/package, interval and currency."""
    chosen: dict = {}
    for row in rows:
        pr = row[0]
        if pr.country_id is not None and pr.country_id != country_id:
            continue
        k = key(pr)
        if k not in chosen or (pr.country_id is not None and chosen[k][0].country_id is None):
            chosen[k] = row
    return list(chosen.values())


async def plan_offers(db: AsyncSession, country: Country | None) -> list[dict]:
    """Enabled paid plans with the prices that apply in `country` (plans without one are not offered)."""
    plans = list((await db.execute(select(Plan).where(Plan.enabled, Plan.is_free.is_(False)).order_by(Plan.tier, Plan.name_en))).scalars())
    if not plans:
        return []
    rows = (
        await db.execute(
            select(PlanPrice, Currency)
            .join(Currency, Currency.id == PlanPrice.currency_id)
            .where(PlanPrice.plan_id.in_([p.id for p in plans]), PlanPrice.enabled, Currency.enabled)
        )
    ).all()
    cid = country.id if country else None
    picked = _pick_prices(rows, cid, lambda pr: (pr.plan_id, pr.interval, pr.currency_id))
    out = []
    for p in plans:
        prices = sorted([(pr, cur) for pr, cur in picked if pr.plan_id == p.id], key=lambda x: (x[1].code, x[0].interval))
        if prices:
            out.append(plan_out(p, prices))
    return out


async def price_for(db: AsyncSession, price_id: uuid.UUID, country: Country | None) -> tuple[PlanPrice, Plan, Currency]:
    """A plan price the business may buy (enabled plan and price, applies in its country, best match)."""
    row = (
        await db.execute(
            select(PlanPrice, Plan, Currency)
            .join(Plan, Plan.id == PlanPrice.plan_id)
            .join(Currency, Currency.id == PlanPrice.currency_id)
            .where(PlanPrice.id == price_id)
        )
    ).first()
    if row is None:
        raise not_found("Price")
    pr, plan, cur = row
    offers = await plan_offers(db, country)
    if not any(str(x["id"]) == str(pr.id) for o in offers for x in o["prices"]) or plan.is_free:
        raise ApiError(409, "price_not_available", "This price isn't available for this business.")
    if not currency_supported(cur.code):
        raise ApiError(409, "currency_not_supported_by_provider", "This currency can't be charged yet.")
    return pr, plan, cur


async def membership(db: AsyncSession, b: Business) -> dict:
    """The business's membership: plan, status and what can be done (the dashboard's Plan tab)."""
    sub = await live_subscription(db, b.id)
    plan = await db.get(Plan, sub.plan_id) if sub else await free_plan(db)
    paid_available = await feature_on(db, "memberships")
    out = {
        "plan": b.plan,
        "paid_available": paid_available,
        "promotion_available": await feature_on(db, "advertising"),
        "plan_detail": plan_out(plan) if plan else None,
        "subscription": None,
    }
    if sub is not None:
        price = await db.get(PlanPrice, sub.price_id) if sub.price_id else None
        cur = await db.get(Currency, price.currency_id) if price else None
        pending = await db.get(Plan, sub.pending_plan_id) if sub.pending_plan_id else None
        out["subscription"] = {
            "id": sub.id,
            "status": sub.status,
            "interval": sub.interval,
            "source": sub.source,
            "current_period_start": sub.current_period_start,
            "current_period_end": sub.current_period_end,
            "trial_end": sub.trial_end,
            "cancel_at_period_end": sub.cancel_at_period_end,
            "grace_until": sub.grace_until,
            "price": money_out(price.amount_minor, cur) if price and cur else None,
            "price_id": sub.price_id,
            "pending": {"kind": sub.pending_kind, "plan": plan_out(pending)} if pending else None,
        }
    return out


# ---------- tax and discounts ----------


async def tax_rate_for(db: AsyncSession, country: Country | None, region_id: uuid.UUID | None) -> TaxRate | None:
    if country is None:
        return None
    rows = list((await db.execute(select(TaxRate).where(TaxRate.country_id == country.id, TaxRate.enabled))).scalars())
    for r in rows:
        if region_id is not None and r.region_id == region_id:
            return r
    return next((r for r in rows if r.region_id is None), None)


def norm_code(code: str) -> str:
    return re.sub(r"\s+", "", code or "").upper()


async def check_discount(
    db: AsyncSession,
    raw: str | None,
    *,
    user: User,
    target: str,  # plan | package
    target_id: uuid.UUID,
    currency: Currency,
    country: Country | None,
) -> DiscountCode | None:
    """A usable code, or 422 discount_invalid / discount_not_applicable / discount_used_up. Unknown, disabled and
    expired codes give the same answer."""
    code = norm_code(raw or "")
    if not code:
        return None
    dc = await db.scalar(select(DiscountCode).where(DiscountCode.code == code))
    now = utcnow()
    if dc is None or not dc.enabled or (dc.starts_at and dc.starts_at > now) or (dc.ends_at and dc.ends_at <= now):
        raise ApiError(422, "discount_invalid", "This code isn't valid.", field="discount_code")
    plans = target == "plan"
    if dc.applies_to not in ("all", "plans" if plans else "packages"):
        raise ApiError(422, "discount_not_applicable", "This code can't be used for this.", field="discount_code")
    ids = dc.plan_ids if plans else dc.package_ids
    if ids and str(target_id) not in ids:
        raise ApiError(422, "discount_not_applicable", "This code can't be used for this.", field="discount_code")
    if dc.country_codes and (country is None or country.code not in dc.country_codes):
        raise ApiError(422, "discount_not_applicable", "This code can't be used for this.", field="discount_code")
    if dc.kind == "fixed" and dc.currency_id != currency.id:
        raise ApiError(422, "discount_not_applicable", "This code can't be used for this.", field="discount_code")
    used = DiscountRedemption.status.in_(("reserved", "redeemed"))
    if dc.max_redemptions is not None:
        n = await db.scalar(select(func.count()).select_from(DiscountRedemption).where(DiscountRedemption.code_id == dc.id, used))
        if (n or 0) >= dc.max_redemptions:
            raise ApiError(422, "discount_used_up", "This code has been used up.", field="discount_code")
    if dc.per_customer_limit is not None:
        n = await db.scalar(
            select(func.count())
            .select_from(DiscountRedemption)
            .where(DiscountRedemption.code_id == dc.id, DiscountRedemption.user_id == user.id, used)
        )
        if (n or 0) >= dc.per_customer_limit:
            raise ApiError(422, "discount_used_up", "This code has been used up.", field="discount_code")
    if dc.first_purchase_only:
        n = await db.scalar(
            select(func.count())
            .select_from(Payment)
            .where(Payment.payer_id == user.id, Payment.status.in_(("succeeded", "refunded", "partially_refunded", "disputed")))
        )
        if n:
            raise ApiError(422, "discount_not_applicable", "This code can't be used for this.", field="discount_code")
    return dc


def quote(amount: int, dc: DiscountCode | None, rate: TaxRate | None) -> dict:
    """Subtotal, discount, tax and total in minor units, before the checkout (the provider's final amounts are recorded
    from its event)."""
    discount = 0
    if dc is not None:
        discount = _round(Decimal(amount) * Decimal(dc.percent) / 100) if dc.kind == "percent" else min(int(dc.amount_minor or 0), amount)
    net = amount - discount
    tax = 0
    total = net
    if rate is not None:
        pct = Decimal(rate.percent)
        if rate.inclusive:
            tax = _round(Decimal(net) * pct / (100 + pct))
        else:
            tax = _round(Decimal(net) * pct / 100)
            total = net + tax
    return {"subtotal_minor": amount, "discount_minor": discount, "tax_minor": tax, "total_minor": total}


def tax_out(rate: TaxRate | None) -> dict | None:
    if rate is None:
        return None
    return {"name_en": rate.name_en, "name_fa": rate.name_fa, "percent": str(rate.percent), "inclusive": rate.inclusive}


# ---------- provider objects ----------


async def customer_for(db: AsyncSession, user: User) -> str:
    row = await db.get(BillingCustomer, user.id)
    if row is not None:
        return row.provider_customer_id
    cid = await provider().ensure_customer(user.email, user.display_name, str(user.id))
    await db.execute(pg_insert(BillingCustomer).values(user_id=user.id, provider_customer_id=cid).on_conflict_do_nothing())
    return cid


async def product_for(obj: Plan | PromotionPackage) -> str:
    if not obj.provider_product_id:
        obj.provider_product_id = await provider().ensure_product(f"{obj.name_en} / {obj.name_fa}")
    return obj.provider_product_id


async def provider_tax_rate(db: AsyncSession, rate: TaxRate | None, country: Country | None) -> str | None:
    if rate is None:
        return None
    if not rate.provider_tax_rate_id:
        rate.provider_tax_rate_id = await provider().ensure_tax_rate(
            rate.name_en, str(rate.percent), rate.inclusive, country.code if country else ""
        )
    return rate.provider_tax_rate_id


async def provider_coupon(db: AsyncSession, dc: DiscountCode | None) -> str | None:
    if dc is None:
        return None
    if not dc.provider_coupon_id:
        if dc.kind == "fixed":
            cur = await db.get(Currency, dc.currency_id)
            dc.currency_code = cur.code  # type: ignore[attr-defined]
        dc.provider_coupon_id = await provider().ensure_coupon(dc)
    return dc.provider_coupon_id


def return_urls(locale: str, path: str) -> tuple[str, str]:
    base = get_settings().app_url.rstrip("/")
    return (
        f"{base}/{locale}{BILLING_LINK}/return?payment={{PAYMENT}}&next={path}",
        f"{base}/{locale}{path}",
    )


# ---------- checkout ----------


async def _open_checkout(db: AsyncSession, *, business_id=None, event_id=None, kind: str) -> Payment | None:
    q = select(Payment).where(Payment.status == "pending", Payment.kind == kind, Payment.checkout_session_id.is_not(None))
    if business_id is not None:
        q = q.where(Payment.business_id == business_id)
    if event_id is not None:
        q = q.where(Payment.purpose["event_id"].astext == str(event_id))
    return await db.scalar(q.order_by(Payment.created_at.desc()).limit(1))


async def _cancel_checkout(db: AsyncSession, pay: Payment) -> None:
    if pay.checkout_session_id:
        await provider().expire_checkout(pay.checkout_session_id)
    await _close_pending(db, pay, "canceled")


async def _close_pending(db: AsyncSession, pay: Payment, status: str) -> None:
    """A checkout that won't complete: release its discount and any promotion slot it held."""
    if pay.status != "pending":
        return
    pay.status = status
    for r in (
        await db.execute(select(DiscountRedemption).where(DiscountRedemption.payment_id == pay.id, DiscountRedemption.status == "reserved"))
    ).scalars():
        r.status = "released"
    for c in (await db.execute(select(Campaign).where(Campaign.payment_id == pay.id, Campaign.status == "draft"))).scalars():
        await db.delete(c)


def _reserve(db: AsyncSession, dc: DiscountCode | None, user: User, pay: Payment) -> None:
    if dc is not None:
        db.add(DiscountRedemption(code_id=dc.id, user_id=user.id, payment_id=pay.id, status="reserved"))


async def had_trial(db: AsyncSession, business_id: uuid.UUID) -> bool:
    return bool(
        await db.scalar(
            select(Subscription.id).where(Subscription.business_id == business_id, Subscription.trial_end.is_not(None)).limit(1)
        )
    )


async def plan_checkout(db: AsyncSession, b: Business, user: User, price_id: uuid.UUID, code: str | None, locale: str) -> Payment:
    """Starts (or reuses) a hosted checkout for a plan. The membership starts only when the provider confirms it."""
    if not await feature_on(db, "memberships"):
        raise ApiError(409, "memberships_unavailable", "Memberships aren't available yet.")
    if b.status != "published":
        raise ApiError(409, "business_not_published", "Publish the business first.")
    if await live_subscription(db, b.id) is not None:
        raise ApiError(409, "subscription_exists", "This business already has a plan; change it instead.")
    country, region = await business_place(db, b)
    pr, plan, cur = await price_for(db, price_id, country)
    dc = await check_discount(db, code, user=user, target="plan", target_id=plan.id, currency=cur, country=country)
    trial = 0
    if not await had_trial(db, b.id):
        trial = max(plan.trial_days or 0, dc.trial_days if dc else 0)
    rate = await tax_rate_for(db, country, region)
    q = quote(pr.amount_minor, dc, rate)
    purpose = {"plan_id": str(plan.id), "price_id": str(pr.id), "trial_days": trial, "code": dc.code if dc else None}
    existing = await _open_checkout(db, business_id=b.id, kind="subscription")
    if existing is not None:
        if existing.purpose == purpose and existing.checkout_expires_at and existing.checkout_expires_at > utcnow() + timedelta(minutes=2):
            return existing  # the same checkout, still open: no second session, no second charge
        await _cancel_checkout(db, existing)
    pay = Payment(
        id=uuid.uuid4(),
        payer_id=user.id,
        business_id=b.id,
        kind="subscription",
        purpose=purpose,
        currency_id=cur.id,
        country_id=country.id if country else None,
        subtotal_minor=q["subtotal_minor"],
        discount_minor=q["discount_minor"],
        tax_minor=q["tax_minor"],
        total_minor=q["total_minor"],
        tax_rate_id=rate.id if rate else None,
        discount_code_id=dc.id if dc else None,
        locale=locale,
    )
    pay.idempotency_key = f"checkout-{pay.id}"
    line = CheckoutLine(
        name=plan.name_en, product_id=await product_for(plan), amount_minor=pr.amount_minor, currency=cur.code, interval=pr.interval
    )
    await _start(db, pay, user, line, rate, country, dc, trial, "subscription", f"/account/businesses/{b.id}/membership", locale)
    audit(db, "billing.checkout_started", actor_id=user.id, target_type="business", target_id=b.id, payment=pay.id, plan=plan.key)
    return pay


async def _start(
    db, pay: Payment, user: User, line: CheckoutLine, rate, country, dc, trial: int, mode: str, back: str, locale: str
) -> None:
    db.add(pay)
    await db.flush()
    success, cancel = return_urls(locale, back)
    try:
        s = await provider().create_checkout(
            mode=mode,
            customer=await customer_for(db, user),
            line=line,
            tax_rate_id=await provider_tax_rate(db, rate, country),
            coupon_id=await provider_coupon(db, dc),
            trial_days=trial,
            success_url=success.replace("{PAYMENT}", str(pay.id)),
            cancel_url=cancel,
            metadata={"payment_id": str(pay.id), "kind": pay.kind},
            key=pay.idempotency_key,
            locale=locale,
        )
    except ProviderError:
        raise
    pay.checkout_session_id, pay.checkout_url, pay.checkout_expires_at = s["id"], s["url"], s["expires_at"]
    _reserve(db, dc, user, pay)


async def package_checkout(
    db: AsyncSession,
    *,
    user: User,
    package: PromotionPackage,
    price: PackagePrice,
    cur: Currency,
    campaign: Campaign,
    country: Country | None,
    region,
    code: str | None,
    locale: str,
    back: str,
) -> Payment:
    dc = await check_discount(db, code, user=user, target="package", target_id=package.id, currency=cur, country=country)
    rate = await tax_rate_for(db, country, region)
    q = quote(price.amount_minor, dc, rate)
    pay = Payment(
        id=uuid.uuid4(),
        payer_id=user.id,
        business_id=campaign.business_id,
        organizer_id=campaign.organizer_id,
        kind="promotion",
        purpose={
            "package_id": str(package.id),
            "price_id": str(price.id),
            "campaign_id": str(campaign.id),
            "event_id": str(campaign.event_id) if campaign.event_id else None,
        },
        currency_id=cur.id,
        country_id=country.id if country else None,
        subtotal_minor=q["subtotal_minor"],
        discount_minor=q["discount_minor"],
        tax_minor=q["tax_minor"],
        total_minor=q["total_minor"],
        tax_rate_id=rate.id if rate else None,
        discount_code_id=dc.id if dc else None,
        locale=locale,
    )
    pay.idempotency_key = f"checkout-{pay.id}"
    line = CheckoutLine(name=package.name_en, product_id=await product_for(package), amount_minor=price.amount_minor, currency=cur.code)
    await _start(db, pay, user, line, rate, country, dc, 0, "payment", back, locale)
    campaign.payment_id = pay.id  # after the payment row exists (no ORM relationship orders the inserts)
    audit(
        db, "billing.checkout_started", actor_id=user.id, target_type="campaign", target_id=campaign.id, payment=pay.id, package=package.id
    )
    return pay


def payment_out(pay: Payment, cur: Currency, *, invoice: Invoice | None = None) -> dict:
    return {
        "id": pay.id,
        "kind": pay.kind,
        "status": pay.status,
        "business_id": pay.business_id,
        "organizer_id": pay.organizer_id,
        "subscription_id": pay.subscription_id,
        "purpose": pay.purpose,
        "currency": cur.code,
        "minor_units": cur.minor_units,
        "subtotal_minor": pay.subtotal_minor,
        "discount_minor": pay.discount_minor,
        "tax_minor": pay.tax_minor,
        "total_minor": pay.total_minor,
        "refunded_minor": pay.refunded_minor,
        "checkout_url": pay.checkout_url if pay.status == "pending" else None,
        "failure_code": pay.failure_code,
        "paid_at": pay.paid_at,
        "created_at": pay.created_at,
        "invoice_id": invoice.id if invoice else None,
        "invoice_number": invoice.number if invoice else None,
    }


# ---------- invoices ----------


async def _next_number(db: AsyncSession, setting: str = "billing.invoice_prefix") -> str:
    prefix = str(await get_setting(db, setting) or "INV")
    series = f"{prefix}-{utcnow().year}"
    await db.execute(pg_insert(InvoiceCounter).values(series=series, last=0).on_conflict_do_nothing())
    n = await db.scalar(text("UPDATE invoice_counters SET last = last + 1 WHERE series = :s RETURNING last").bindparams(s=series))
    return f"{series}-{int(n):06d}"


async def _seller(db: AsyncSession) -> dict:
    return {k: await get_setting(db, f"billing.seller_{k}") for k in ("name", "address", "tax_id", "email")}


async def _buyer(db: AsyncSession, pay: Payment) -> dict:
    user = await db.get(User, pay.payer_id) if pay.payer_id else None
    out = {"name": user.display_name if user else "", "email": user.email if user else ""}
    if pay.business_id:
        b = await db.get(Business, pay.business_id)
        out["business"] = b.name if b else ""
    if pay.organizer_id:
        o = await db.get(Organizer, pay.organizer_id)
        out["organizer"] = o.name if o else ""
    if pay.country_id:
        c = await db.get(Country, pay.country_id)
        out["country"] = c.code if c else ""
    return out


async def describe(db: AsyncSession, pay: Payment) -> dict:
    """What was paid for, in both languages (invoice lines and notices)."""
    p = pay.purpose or {}
    if pay.kind == "promotion":
        pkg = await db.get(PromotionPackage, uuid.UUID(p["package_id"])) if p.get("package_id") else None
        camp = await db.get(Campaign, uuid.UUID(p["campaign_id"])) if p.get("campaign_id") else None
        return {
            "key": "promotion",
            "name_en": pkg.name_en if pkg else "",
            "name_fa": pkg.name_fa if pkg else "",
            "period_start": camp.starts_at.isoformat() if camp else None,
            "period_end": camp.ends_at.isoformat() if camp else None,
        }
    plan = await db.get(Plan, uuid.UUID(p["plan_id"])) if p.get("plan_id") else None
    sub = await db.get(Subscription, pay.subscription_id) if pay.subscription_id else None
    if plan is None and sub is not None:
        plan = await db.get(Plan, sub.plan_id)
    return {
        "key": pay.kind,
        "name_en": plan.name_en if plan else "",
        "name_fa": plan.name_fa if plan else "",
        "period_start": p.get("period_start") or (sub.current_period_start.isoformat() if sub and sub.current_period_start else None),
        "period_end": p.get("period_end") or (sub.current_period_end.isoformat() if sub and sub.current_period_end else None),
    }


async def issue_invoice(db: AsyncSession, pay: Payment, *, refund: Refund | None = None) -> Invoice | None:
    """Our numbered invoice for a paid amount, or a credit note for a refund. Nothing for free (trial) checkouts."""
    if refund is None and pay.total_minor <= 0:
        return None
    if refund is None:
        have = await db.scalar(select(Invoice).where(Invoice.payment_id == pay.id, Invoice.kind == "invoice"))
        if have is not None:
            return have
    cur = await db.get(Currency, pay.currency_id)
    rate = await db.get(TaxRate, pay.tax_rate_id) if pay.tax_rate_id else None
    line = await describe(db, pay)
    if refund is None:
        sub, disc, tax, total = pay.subtotal_minor, pay.discount_minor, pay.tax_minor, pay.total_minor
        line["amount_minor"] = pay.subtotal_minor
    else:
        # A credit note: the refunded share of the payment, tax in the same proportion.
        share = Decimal(refund.amount_minor) / Decimal(pay.total_minor or 1)
        tax = _round(Decimal(pay.tax_minor) * share)
        total = refund.amount_minor
        sub = total - (0 if (rate and rate.inclusive) else tax)
        disc = 0
        line = {**line, "key": "refund", "amount_minor": sub}
    inv = Invoice(
        number=await _next_number(db),
        kind="credit_note" if refund else "invoice",
        payment_id=pay.id,
        refund_id=refund.id if refund else None,
        user_id=pay.payer_id,
        seller=await _seller(db),
        buyer=await _buyer(db, pay),
        lines=[line],
        currency_code=cur.code,
        minor_units=cur.minor_units,
        subtotal_minor=sub,
        discount_minor=disc,
        tax_minor=tax,
        total_minor=total,
        tax=tax_out(rate),
        locale=pay.locale,
    )
    db.add(inv)
    await db.flush()
    return inv


def invoice_out(inv: Invoice) -> dict:
    return {
        "id": inv.id,
        "number": inv.number,
        "kind": inv.kind,
        "payment_id": inv.payment_id,
        "seller": inv.seller,
        "buyer": inv.buyer,
        "lines": inv.lines,
        "currency": inv.currency_code,
        "minor_units": inv.minor_units,
        "subtotal_minor": inv.subtotal_minor,
        "discount_minor": inv.discount_minor,
        "tax_minor": inv.tax_minor,
        "total_minor": inv.total_minor,
        "tax": inv.tax,
        "locale": inv.locale,
        "issued_at": inv.issued_at,
    }


# ---------- notices ----------


async def _payer(db: AsyncSession, user_id) -> User | None:
    return await db.get(User, user_id) if user_id else None


async def _item_name(db: AsyncSession, pay: Payment) -> str:
    d = await describe(db, pay)
    user = await _payer(db, pay.payer_id)
    return d["name_fa"] if user and user.locale == "fa" else d["name_en"]


async def _tell(db: AsyncSession, user_id, kind: str, link: str = BILLING_LINK, **params) -> list[Outgoing]:
    user = await _payer(db, user_id)
    if user is None:
        return []
    return await notify(db, user, kind, link=link, **params)


async def _owners(db: AsyncSession, b: Business) -> list[uuid.UUID]:
    return [b.owner_id] if b.owner_id else []


# ---------- subscriptions ----------


def _ts(v) -> datetime | None:
    if v in (None, ""):
        return None
    return datetime.fromtimestamp(int(v), UTC)


def _periods(sub_obj: dict) -> tuple[datetime | None, datetime | None]:
    start, end = sub_obj.get("current_period_start"), sub_obj.get("current_period_end")
    items = (sub_obj.get("items") or {}).get("data") or []
    if (start is None or end is None) and items:  # newer API versions keep periods on the items
        start, end = items[0].get("current_period_start"), items[0].get("current_period_end")
    return _ts(start), _ts(end)


async def _credit_period(db: AsyncSession, sub: Subscription, plan: Plan) -> None:
    """Adds the plan's promotion days for the current period (once per period)."""
    key = (sub.current_period_start or utcnow()).isoformat()
    for placement, days in (plan.promotion_credits or {}).items():
        if isinstance(days, int) and days > 0:
            await db.execute(
                pg_insert(PromotionCredit)
                .values(
                    id=uuid.uuid4(),
                    business_id=sub.business_id,
                    placement=placement,
                    days=days,
                    reason="period",
                    subscription_id=sub.id,
                    period_key=key,
                    created_at=utcnow(),
                )
                .on_conflict_do_nothing()
            )


async def credit_balance(db: AsyncSession, business_id: uuid.UUID) -> dict[str, int]:
    rows = (
        await db.execute(
            select(PromotionCredit.placement, func.sum(PromotionCredit.days))
            .where(PromotionCredit.business_id == business_id)
            .group_by(PromotionCredit.placement)
        )
    ).all()
    return {k: int(v) for k, v in rows if v}


async def _zero_credits(db: AsyncSession, sub: Subscription) -> None:
    for placement, days in (await credit_balance(db, sub.business_id)).items():
        if days > 0:
            db.add(PromotionCredit(business_id=sub.business_id, placement=placement, days=-days, reason="expired", subscription_id=sub.id))


async def _sync_plan_key(db: AsyncSession, business_id: uuid.UUID) -> None:
    b = await db.get(Business, business_id)
    sub = await live_subscription(db, business_id)
    if sub is not None and sub.status in BENEFITS_ON:
        plan = await db.get(Plan, sub.plan_id)
        b.plan = plan.key
    else:
        fp = await free_plan(db)
        b.plan = fp.key if fp else "free"
    await db.flush()
    from app.services import search  # noqa: PLC0415

    await search.index(db, "business", business_id)


async def activate_from_checkout(db: AsyncSession, pay: Payment, sub_obj: dict) -> list[Outgoing]:
    p = pay.purpose
    plan = await db.get(Plan, uuid.UUID(p["plan_id"]))
    price = await db.get(PlanPrice, uuid.UUID(p["price_id"]))
    existing = await live_subscription(db, pay.business_id)
    if existing is not None:
        # Should never happen (one open checkout per business): refund the second charge and stop its subscription.
        await provider().cancel_now(sub_obj["id"])
        audit(db, "billing.duplicate_refunded", target_type="payment", target_id=pay.id, subscription=sub_obj["id"])
        if pay.payment_intent_id and pay.total_minor > 0:
            await issue_invoice(db, pay)  # the invoice first, then its credit note
            return await refund(db, pay, pay.total_minor, reason="duplicate", note="", actor_id=None)
        return []
    start, end = _periods(sub_obj)
    sub = Subscription(
        business_id=pay.business_id,
        plan_id=plan.id,
        price_id=price.id if price else None,
        payer_id=pay.payer_id,
        status="trialing" if sub_obj.get("status") == "trialing" else "active",
        interval=price.interval if price else None,
        current_period_start=start,
        current_period_end=end,
        trial_end=_ts(sub_obj.get("trial_end")),
        provider_subscription_id=sub_obj["id"],
        source="payment",
    )
    db.add(sub)
    await db.flush()
    pay.subscription_id = sub.id
    pay.purpose = {**p, "period_start": start.isoformat() if start else None, "period_end": end.isoformat() if end else None}
    await _credit_period(db, sub, plan)
    await _sync_plan_key(db, sub.business_id)
    audit(
        db,
        "billing.subscription_activated",
        target_type="business",
        target_id=sub.business_id,
        subscription=sub.id,
        plan=plan.key,
        status=sub.status,
    )
    b = await db.get(Business, sub.business_id)
    return await _tell(
        db,
        pay.payer_id,
        "billing.subscription_started",
        f"/account/businesses/{b.id}/membership",
        business=b.name,
        plan_en=plan.name_en,
        plan_fa=plan.name_fa,
    )


async def expire(db: AsyncSession, sub: Subscription, reason: str) -> list[Outgoing]:
    """Ends a subscription and returns the business to the free plan. Nothing of the listing is deleted."""
    if sub.status not in LIVE:
        return []
    sub.status = "expired"
    sub.ended_at = utcnow()
    sub.ended_reason = reason
    sub.grace_until = None
    await _zero_credits(db, sub)
    await db.flush()
    await _sync_plan_key(db, sub.business_id)
    audit(db, "billing.subscription_expired", target_type="business", target_id=sub.business_id, subscription=sub.id, reason=reason)
    b = await db.get(Business, sub.business_id)
    plan = await db.get(Plan, sub.plan_id)
    user = await _payer(db, sub.payer_id) or (await _payer(db, b.owner_id) if b else None)
    if user is None:
        return []
    return await notify(
        db,
        user,
        "billing.subscription_expired",
        link=f"/account/businesses/{b.id}/membership",
        item=plan.name_fa if user.locale == "fa" else plan.name_en,
        business=b.name,
    )


async def change_plan(db: AsyncSession, sub: Subscription, price_id: uuid.UUID, b: Business, user: User) -> str:
    """Upgrade (immediately, prorated; the new plan applies once the provider confirms the payment) or downgrade /
    change of interval (at the end of the paid period). Returns "upgrade" or "downgrade"."""
    if sub.source != "payment" or not sub.provider_subscription_id:
        raise ApiError(409, "subscription_managed_by_admin", "An administrator manages this plan.")
    if sub.status not in ("active", "trialing"):
        raise ApiError(409, "subscription_not_changeable", "This plan can't be changed now.")
    country, _ = await business_place(db, b)
    pr, plan, cur = await price_for(db, price_id, country)
    current = await db.get(Plan, sub.plan_id)
    old = await db.get(PlanPrice, sub.price_id) if sub.price_id else None
    if old is not None and old.id == pr.id:
        raise ApiError(409, "same_plan", "That's the current plan.")
    if old is not None and old.currency_id != pr.currency_id:
        raise ApiError(409, "currency_change_not_allowed", "A plan can't change currency; cancel and subscribe again.")
    kind = "upgrade" if plan.tier > current.tier else "downgrade"
    line = CheckoutLine(
        name=plan.name_en, product_id=await product_for(plan), amount_minor=pr.amount_minor, currency=cur.code, interval=pr.interval
    )
    await provider().change_subscription(
        sub.provider_subscription_id, line, prorate=kind == "upgrade", key=f"change-{sub.id}-{pr.id}-{uuid.uuid4()}"
    )
    sub.pending_plan_id, sub.pending_price_id, sub.pending_kind = plan.id, pr.id, kind
    sub.cancel_at_period_end = False
    audit(
        db,
        "billing.subscription_changed",
        actor_id=user.id,
        target_type="business",
        target_id=b.id,
        subscription=sub.id,
        plan=plan.key,
        change=kind,
    )
    return kind


async def _apply_pending(db: AsyncSession, sub: Subscription) -> None:
    if not sub.pending_plan_id:
        return
    sub.plan_id, sub.price_id = sub.pending_plan_id, sub.pending_price_id
    price = await db.get(PlanPrice, sub.price_id) if sub.price_id else None
    if price:
        sub.interval = price.interval
    sub.pending_plan_id = sub.pending_price_id = sub.pending_kind = None


async def set_cancel(db: AsyncSession, sub: Subscription, flag: bool, user: User) -> None:
    if sub.source == "payment" and sub.provider_subscription_id:
        await provider().set_cancel_at_period_end(sub.provider_subscription_id, flag)
    sub.cancel_at_period_end = flag
    if flag:
        sub.pending_plan_id = sub.pending_price_id = sub.pending_kind = None
    audit(
        db,
        "billing.subscription_cancel_requested" if flag else "billing.subscription_resumed",
        actor_id=user.id,
        target_type="business",
        target_id=sub.business_id,
        subscription=sub.id,
    )


# ---------- refunds ----------


async def refund(db: AsyncSession, pay: Payment, amount: int, *, reason: str, note: str, actor_id: uuid.UUID | None) -> list[Outgoing]:
    """Refunds part or all of a payment through the provider; writes the refund, a credit note and the audit row."""
    if pay.kind == "ticket":
        raise ApiError(409, "use_ticket_refund", "Refund ticket orders from the order, so their tickets are cancelled too.")
    if pay.status not in ("succeeded", "partially_refunded", "disputed") or not pay.payment_intent_id:
        raise ApiError(409, "not_refundable", "This payment can't be refunded.")
    left = pay.total_minor - pay.refunded_minor
    if amount <= 0 or amount > left:
        raise ApiError(422, "invalid_amount", "The amount must be more than zero and at most what is left.", field="amount_minor", max=left)
    n = await db.scalar(select(func.count()).select_from(Refund).where(Refund.payment_id == pay.id))
    r = await provider().refund(pay.payment_intent_id, amount, key=f"refund-{pay.id}-{n or 0}-{amount}")
    row = Refund(
        payment_id=pay.id,
        amount_minor=amount,
        reason=reason,
        note=note,
        status="succeeded" if r["status"] in ("succeeded", "pending") else r["status"],
        provider_refund_id=r["id"],
        actor_id=actor_id,
    )
    db.add(row)
    pay.refunded_minor += amount
    if pay.status != "disputed":
        pay.status = "refunded" if pay.refunded_minor >= pay.total_minor else "partially_refunded"
    await db.flush()
    await issue_invoice(db, pay, refund=row)
    audit(db, "billing.refund_issued", actor_id=actor_id, target_type="payment", target_id=pay.id, amount_minor=amount, reason=reason)
    cur = await db.get(Currency, pay.currency_id)
    return await _tell(db, pay.payer_id, "billing.refund_issued", item=await _item_name(db, pay), amount=fmt(amount, cur))


# ---------- webhooks ----------


async def _currency_by_code(db: AsyncSession, code: str | None) -> Currency | None:
    if not code:
        return None
    return await db.scalar(select(Currency).where(Currency.code == code.upper()))


async def _payment_for(db: AsyncSession, obj: dict) -> Payment | None:
    pid = (obj.get("metadata") or {}).get("payment_id") or obj.get("client_reference_id")
    if pid:
        try:
            pay = await db.get(Payment, uuid.UUID(str(pid)))
        except ValueError:
            pay = None
        if pay is not None:
            return pay
    if obj.get("id", "").startswith("cs_"):
        return await db.scalar(select(Payment).where(Payment.checkout_session_id == obj["id"]))
    return None


async def _payment_by_charge(db: AsyncSession, obj: dict) -> Payment | None:
    pi, ch = obj.get("payment_intent"), obj.get("charge") or (obj.get("id") if str(obj.get("id", "")).startswith("ch_") else None)
    conds = []
    if pi:
        conds.append(Payment.payment_intent_id == pi)
    if ch:
        conds.append(Payment.charge_id == ch)
    if not conds:
        return None
    return await db.scalar(select(Payment).where(or_(*conds)).limit(1))


async def on_checkout_completed(db: AsyncSession, obj: dict) -> list[Outgoing]:
    pay = await _payment_for(db, obj)
    # "canceled": we closed this checkout (a newer one replaced it, or its slot was released) but the buyer paid at
    # the last moment. The money is taken, so it is recorded and then refunded below (never silently kept).
    if pay is None or pay.status not in ("pending", "canceled", "failed"):
        return []
    if obj.get("payment_status") not in ("paid", "no_payment_required"):
        return []  # a delayed payment method: wait for async_payment_succeeded
    td = obj.get("total_details") or {}
    pay.subtotal_minor = int(obj.get("amount_subtotal") or 0)
    pay.discount_minor = int(td.get("amount_discount") or 0)
    pay.tax_minor = int(td.get("amount_tax") or 0)
    pay.total_minor = int(obj.get("amount_total") or 0)
    pay.payment_intent_id = obj.get("payment_intent") or None
    pay.provider_invoice_id = obj.get("invoice") or None
    pay.status = "succeeded"
    pay.paid_at = utcnow()
    for r in (await db.execute(select(DiscountRedemption).where(DiscountRedemption.payment_id == pay.id))).scalars():
        r.status = "redeemed"
    audit(db, "billing.payment_succeeded", target_type="payment", target_id=pay.id, kind=pay.kind, total_minor=pay.total_minor)
    out: list[Outgoing] = []
    if pay.kind == "ticket":
        from app.services import ticketing  # noqa: PLC0415

        return await ticketing.paid(db, pay)
    if pay.kind == "subscription":
        sub_obj = await provider().get_subscription(obj["subscription"])
        out += await activate_from_checkout(db, pay, sub_obj)
    orphan = False
    if pay.kind == "promotion":
        from app.services import promotions  # noqa: PLC0415

        got = await promotions.paid(db, pay)
        orphan = got is None
        out += got or []
    inv = await issue_invoice(db, pay)
    if inv is not None:
        cur = await db.get(Currency, pay.currency_id)
        out += await _tell(
            db,
            pay.payer_id,
            "billing.payment_succeeded",
            f"{BILLING_LINK}/invoices/{inv.id}",
            item=await _item_name(db, pay),
            amount=fmt(pay.total_minor, cur),
        )
    if orphan and pay.total_minor > 0:
        # Its campaign no longer holds the slot: give the money back in full.
        audit(db, "billing.duplicate_refunded", target_type="payment", target_id=pay.id, kind=pay.kind)
        out += await refund(db, pay, pay.total_minor, reason="duplicate", note="", actor_id=None)
    return out


async def on_checkout_failed(db: AsyncSession, obj: dict, status: str) -> list[Outgoing]:
    pay = await _payment_for(db, obj)
    if pay is None:
        return []
    if pay.kind == "ticket" and pay.status == "pending":
        from app.services import ticketing  # noqa: PLC0415

        await ticketing.checkout_closed(db, pay, status)
    await _close_pending(db, pay, status)
    if status == "failed":
        audit(db, "billing.payment_failed", target_type="payment", target_id=pay.id, kind=pay.kind)
        await _failure_signal(db, pay.payer_id)
    return []


async def _failure_signal(db: AsyncSession, user_id) -> None:
    if not user_id:
        return
    since = utcnow() - timedelta(hours=int(await get_setting(db, "trust.window_hours")))
    n = await db.scalar(
        select(func.count()).select_from(Payment).where(Payment.payer_id == user_id, Payment.status == "failed", Payment.updated_at > since)
    )
    if (n or 0) >= int(await get_setting(db, "billing.failure_threshold")):
        await trust.signal(db, "payment_failed", "user", user_id, count=n)


async def _sub_by_provider(db: AsyncSession, sid: str | None) -> Subscription | None:
    if not sid:
        return None
    return await db.scalar(select(Subscription).where(Subscription.provider_subscription_id == sid))


def _invoice_amounts(obj: dict) -> dict:
    disc = sum(int(x.get("amount") or 0) for x in (obj.get("total_discount_amounts") or []))
    return {
        "subtotal": int(obj.get("subtotal") or 0),
        "discount": disc,
        "tax": int(obj.get("tax") or 0),
        "total": int(obj.get("amount_paid") if obj.get("amount_paid") is not None else obj.get("total") or 0),
    }


def _invoice_period(obj: dict) -> tuple[datetime | None, datetime | None]:
    lines = (obj.get("lines") or {}).get("data") or []
    starts = [ln["period"]["start"] for ln in lines if ln.get("period")]
    ends = [ln["period"]["end"] for ln in lines if ln.get("period")]
    return (_ts(min(starts)) if starts else None, _ts(max(ends)) if ends else None)


async def on_invoice_paid(db: AsyncSession, obj: dict) -> list[Outgoing]:
    sub = await _sub_by_provider(db, obj.get("subscription"))
    if sub is None or obj.get("billing_reason") == "subscription_create":
        return []  # the first invoice is recorded with its checkout
    pay = await db.scalar(select(Payment).where(Payment.provider_invoice_id == obj["id"]))
    if pay is not None and pay.status == "succeeded":
        return []
    cur = await _currency_by_code(db, obj.get("currency"))
    if cur is None:
        return []
    a = _invoice_amounts(obj)
    kind = "upgrade" if obj.get("billing_reason") == "subscription_update" else "renewal"
    if pay is None:
        pay = Payment(
            payer_id=sub.payer_id,
            business_id=sub.business_id,
            subscription_id=sub.id,
            kind=kind,
            currency_id=cur.id,
            provider_invoice_id=obj["id"],
            idempotency_key=f"invoice-{obj['id']}",
            locale=(await _payer(db, sub.payer_id)).locale if sub.payer_id else "en",
        )
        db.add(pay)
    pay.subtotal_minor, pay.discount_minor, pay.tax_minor, pay.total_minor = a["subtotal"], a["discount"], a["tax"], a["total"]
    pay.payment_intent_id = obj.get("payment_intent") or pay.payment_intent_id
    pay.charge_id = obj.get("charge") or pay.charge_id
    pay.status, pay.paid_at, pay.failure_code = "succeeded", utcnow(), None
    start, end = _invoice_period(obj)
    changed = bool(sub.pending_plan_id) and (kind == "renewal" or sub.pending_kind == "upgrade")
    if changed:
        await _apply_pending(db, sub)
    if kind == "renewal" and start:
        sub.current_period_start, sub.current_period_end = start, end
    pay.purpose = {
        "plan_id": str(sub.plan_id),
        "period_start": start.isoformat() if start else None,
        "period_end": end.isoformat() if end else None,
    }
    if sub.status in ("past_due", "trialing"):
        sub.status = "active"
    sub.grace_until = None
    await db.flush()
    plan = await db.get(Plan, sub.plan_id)
    if kind == "renewal":
        await _credit_period(db, sub, plan)
    await _sync_plan_key(db, sub.business_id)
    audit(db, "billing.payment_succeeded", target_type="payment", target_id=pay.id, kind=kind, total_minor=pay.total_minor)
    out: list[Outgoing] = []
    inv = await issue_invoice(db, pay)
    if inv is not None:
        out += await _tell(
            db,
            pay.payer_id,
            "billing.payment_succeeded",
            f"{BILLING_LINK}/invoices/{inv.id}",
            item=await _item_name(db, pay),
            amount=fmt(pay.total_minor, cur),
        )
    if changed and plan is not None:
        b = await db.get(Business, sub.business_id)
        out += await _tell(
            db,
            sub.payer_id,
            "billing.subscription_changed",
            f"/account/businesses/{sub.business_id}/membership",
            business=b.name if b else "",
            plan_en=plan.name_en,
            plan_fa=plan.name_fa,
        )
    return out


async def on_invoice_failed(db: AsyncSession, obj: dict) -> list[Outgoing]:
    sub = await _sub_by_provider(db, obj.get("subscription"))
    if sub is None or sub.status not in LIVE:
        return []
    cur = await _currency_by_code(db, obj.get("currency"))
    pay = await db.scalar(select(Payment).where(Payment.provider_invoice_id == obj["id"]))
    if pay is None and cur is not None:
        pay = Payment(
            payer_id=sub.payer_id,
            business_id=sub.business_id,
            subscription_id=sub.id,
            kind="renewal",
            currency_id=cur.id,
            provider_invoice_id=obj["id"],
            idempotency_key=f"invoice-{obj['id']}",
            total_minor=int(obj.get("amount_due") or 0),
            subtotal_minor=int(obj.get("subtotal") or 0),
            tax_minor=int(obj.get("tax") or 0),
            purpose={"plan_id": str(sub.plan_id)},
        )
        db.add(pay)
    if pay is not None:
        pay.status = "failed"
        pay.failure_code = ((obj.get("last_finalization_error") or {}).get("code")) or "payment_failed"
    out: list[Outgoing] = []
    if sub.status != "paused":
        sub.status = "past_due"
    first = sub.grace_until is None
    if first:
        days = int(await get_setting(db, "billing.grace_days"))
        sub.grace_until = utcnow() + timedelta(days=days)
    await db.flush()
    audit(
        db,
        "billing.payment_failed",
        target_type="business",
        target_id=sub.business_id,
        subscription=sub.id,
        attempt=obj.get("attempt_count"),
    )
    await _failure_signal(db, sub.payer_id)
    if sub.grace_until <= utcnow():
        if sub.provider_subscription_id:
            await provider().cancel_now(sub.provider_subscription_id)
        return out + await expire(db, sub, "payment_failed")
    if first and cur is not None:
        plan = await db.get(Plan, sub.plan_id)
        user = await _payer(db, sub.payer_id)
        if user is not None:
            out += await notify(
                db,
                user,
                "billing.payment_failed",
                link=f"/account/businesses/{sub.business_id}/membership",
                item=plan.name_fa if user.locale == "fa" else plan.name_en,
                amount=fmt(int(obj.get("amount_due") or 0), cur),
                grace_until=sub.grace_until.isoformat(),
            )
    return out


async def on_subscription_updated(db: AsyncSession, obj: dict) -> list[Outgoing]:
    sub = await _sub_by_provider(db, obj.get("id"))
    if sub is None or sub.status not in LIVE:
        return []
    sub.cancel_at_period_end = bool(obj.get("cancel_at_period_end"))
    start, end = _periods(obj)
    if start and end and (sub.current_period_end is None or end >= sub.current_period_end):
        sub.current_period_start, sub.current_period_end = start, end
    st = obj.get("status")
    if st == "canceled":
        return await expire(db, sub, "canceled")
    if st in ("past_due", "unpaid") and sub.status in ("active", "trialing"):
        sub.status = "past_due"
        if sub.grace_until is None:
            sub.grace_until = utcnow() + timedelta(days=int(await get_setting(db, "billing.grace_days")))
    elif st == "active" and sub.status == "trialing":
        sub.status = "active"
    return []


async def on_subscription_deleted(db: AsyncSession, obj: dict) -> list[Outgoing]:
    sub = await _sub_by_provider(db, obj.get("id"))
    if sub is None:
        return []
    return await expire(db, sub, "payment_failed" if sub.status == "past_due" else "canceled")


async def on_charge_refunded(db: AsyncSession, obj: dict) -> list[Outgoing]:
    """Refunds made in the provider's dashboard: record the ones we don't know yet."""
    pay = await _payment_by_charge(db, obj)
    if pay is None:
        return []
    if not pay.charge_id and str(obj.get("id", "")).startswith("ch_"):
        pay.charge_id = obj["id"]
    out: list[Outgoing] = []
    for r in (obj.get("refunds") or {}).get("data") or []:
        if await db.scalar(select(Refund.id).where(Refund.provider_refund_id == r["id"])):
            continue
        row = Refund(
            payment_id=pay.id, amount_minor=int(r.get("amount") or 0), reason="provider", status="succeeded", provider_refund_id=r["id"]
        )
        db.add(row)
        pay.refunded_minor += row.amount_minor
        await db.flush()
        if pay.kind != "ticket":
            await issue_invoice(db, pay, refund=row)
        audit(db, "billing.refund_issued", target_type="payment", target_id=pay.id, amount_minor=row.amount_minor, reason="provider")
    if pay.status != "disputed" and pay.refunded_minor:
        pay.status = "refunded" if pay.refunded_minor >= pay.total_minor else "partially_refunded"
    if pay.kind == "ticket":
        from app.services import ticketing  # noqa: PLC0415

        await ticketing.on_provider_refund(db, pay)
    return out


async def _pause(db: AsyncSession, pay: Payment, on: bool) -> None:
    sub = await db.get(Subscription, pay.subscription_id) if pay.subscription_id else None
    if sub is not None and sub.status in LIVE:
        if on and sub.status != "paused":
            sub.status = "paused"
        elif not on and sub.status == "paused":
            sub.status = "active"
        await db.flush()
        await _sync_plan_key(db, sub.business_id)
    for c in (await db.execute(select(Campaign).where(Campaign.payment_id == pay.id))).scalars():
        c.paused = on


async def on_dispute(db: AsyncSession, obj: dict, event_type: str) -> list[Outgoing]:
    pay = await _payment_by_charge(db, obj)
    d = await db.scalar(select(Dispute).where(Dispute.provider_dispute_id == obj["id"]))
    if d is None:
        d = Dispute(
            provider_dispute_id=obj["id"],
            payment_id=pay.id if pay else None,
            amount_minor=int(obj.get("amount") or 0),
            reason=obj.get("reason") or "",
            status=obj.get("status") or "",
        )
        db.add(d)
    d.status = obj.get("status") or d.status
    out: list[Outgoing] = []
    if pay is not None and pay.kind == "ticket" and event_type in ("charge.dispute.created", "charge.dispute.closed"):
        from app.services import ticketing  # noqa: PLC0415

        await ticketing.on_dispute(db, pay, event_type, d.status)
    if event_type == "charge.dispute.created":
        audit(db, "billing.dispute_opened", target_type="payment", target_id=pay.id if pay else None, dispute=obj["id"], reason=d.reason)
        if pay is not None:
            pay.status = "disputed"
            await _pause(db, pay, True)
            if pay.payer_id:
                await trust.signal(db, "payment_dispute", "user", pay.payer_id, target_type="payment", target_id=pay.id)
                out += await _tell(db, pay.payer_id, "billing.payment_disputed", item=await _item_name(db, pay))
    elif event_type == "charge.dispute.closed":
        d.closed_at = utcnow()
        audit(db, "billing.dispute_closed", target_type="payment", target_id=pay.id if pay else None, dispute=obj["id"], status=d.status)
        if pay is not None:
            if d.status == "won":
                pay.status = (
                    "refunded" if pay.refunded_minor >= pay.total_minor else ("partially_refunded" if pay.refunded_minor else "succeeded")
                )
                await _pause(db, pay, False)
            elif d.status == "lost":
                sub = await db.get(Subscription, pay.subscription_id) if pay.subscription_id else None
                if sub is not None and sub.status in LIVE:
                    if sub.provider_subscription_id:
                        await provider().cancel_now(sub.provider_subscription_id)
                    out += await expire(db, sub, "dispute_lost")
                for c in (await db.execute(select(Campaign).where(Campaign.payment_id == pay.id))).scalars():
                    c.ends_at = min(c.ends_at, utcnow())
    return out


HANDLERS = {
    "checkout.session.completed": lambda db, o, t: on_checkout_completed(db, o),
    "checkout.session.async_payment_succeeded": lambda db, o, t: on_checkout_completed(db, o),
    "checkout.session.async_payment_failed": lambda db, o, t: on_checkout_failed(db, o, "failed"),
    "checkout.session.expired": lambda db, o, t: on_checkout_failed(db, o, "canceled"),
    "invoice.paid": lambda db, o, t: on_invoice_paid(db, o),
    "invoice.payment_failed": lambda db, o, t: on_invoice_failed(db, o),
    "customer.subscription.updated": lambda db, o, t: on_subscription_updated(db, o),
    "customer.subscription.deleted": lambda db, o, t: on_subscription_deleted(db, o),
    "charge.refunded": lambda db, o, t: on_charge_refunded(db, o),
    "charge.dispute.created": on_dispute,
    "charge.dispute.updated": on_dispute,
    "charge.dispute.closed": on_dispute,
    # Connect events (the organizers' accounts and payouts), received on the Connect endpoint.
    "account.updated": lambda db, o, t: _ticketing("on_account_updated")(db, o),
    "payout.paid": lambda db, o, t: _ticketing("on_payout_event")(db, o, t),
    "payout.failed": lambda db, o, t: _ticketing("on_payout_event")(db, o, t),
    "payout.canceled": lambda db, o, t: _ticketing("on_payout_event")(db, o, t),
}


def _ticketing(name: str):
    from app.services import ticketing  # noqa: PLC0415

    return getattr(ticketing, name)


async def handle_event(db: AsyncSession, event: dict) -> list[Outgoing]:
    h = HANDLERS.get(event["type"])
    if h is None:
        return []
    obj = (event.get("data") or {}).get("object") or {}
    return await h(db, obj, event["type"])


# ---------- scheduled work ----------


async def run_expiry(db: AsyncSession) -> list[Outgoing]:
    """Hourly: ends grace periods, administrator grants and canceled plans whose time is up, and closes checkouts that
    were abandoned."""
    now = utcnow()
    out: list[Outgoing] = []
    for sub in (
        (await db.execute(select(Subscription).where(Subscription.status == "past_due", Subscription.grace_until <= now))).scalars().all()
    ):
        if sub.provider_subscription_id:
            await provider().cancel_now(sub.provider_subscription_id)
        out += await expire(db, sub, "payment_failed")
    for sub in (
        (
            await db.execute(
                select(Subscription).where(Subscription.status.in_(("active", "trialing")), Subscription.current_period_end <= now)
            )
        )
        .scalars()
        .all()
    ):
        if sub.source == "admin":
            out += await expire(db, sub, "ended")
        elif sub.cancel_at_period_end and sub.current_period_end <= now - timedelta(hours=24):
            out += await expire(db, sub, "canceled")  # the provider's deletion event never came
    stale = (await db.execute(select(Payment).where(Payment.status == "pending", Payment.checkout_expires_at <= now))).scalars().all()
    for pay in stale:
        await _close_pending(db, pay, "canceled")
    return out


async def renewal_notices(db: AsyncSession) -> list[Outgoing]:
    """Daily: tells owners about renewals (and trials ending) within `billing.renewal_notice_days`."""
    days = int(await get_setting(db, "billing.renewal_notice_days"))
    now = utcnow()
    out: list[Outgoing] = []
    rows = (
        (
            await db.execute(
                select(Subscription).where(
                    Subscription.status.in_(("active", "trialing")),
                    Subscription.source == "payment",
                    Subscription.cancel_at_period_end.is_(False),
                    Subscription.current_period_end > now,
                    Subscription.current_period_end <= now + timedelta(days=days),
                )
            )
        )
        .scalars()
        .all()
    )
    for sub in rows:
        if sub.renewal_notice_for == sub.current_period_end:
            continue
        sub.renewal_notice_for = sub.current_period_end
        user = await _payer(db, sub.payer_id)
        if user is None:
            continue
        plan = await db.get(Plan, sub.pending_plan_id or sub.plan_id)
        price = await db.get(PlanPrice, sub.pending_price_id or sub.price_id) if (sub.pending_price_id or sub.price_id) else None
        cur = await db.get(Currency, price.currency_id) if price else None
        item = plan.name_fa if user.locale == "fa" else plan.name_en
        link = f"/account/businesses/{sub.business_id}/membership"
        if sub.status == "trialing":
            out += await notify(db, user, "billing.trial_ending", link=link, item=item, date=sub.current_period_end.isoformat())
        else:
            out += await notify(
                db,
                user,
                "billing.renewal_upcoming",
                link=link,
                item=item,
                date=sub.current_period_end.isoformat(),
                amount=fmt(price.amount_minor, cur) if price and cur else "",
            )
    return out


async def reconcile(db: AsyncSession, days: int = 3) -> int:
    """Daily: compares the provider's recent charges with our payments and records differences for administrators.
    Returns the number of new issues."""
    from app.models import ReconciliationIssue  # noqa: PLC0415

    since = utcnow() - timedelta(days=days)
    found = 0
    for ch in await provider().recent_charges(since):
        if ch.get("status") != "succeeded":
            continue
        pay = await _payment_by_charge(db, {"payment_intent": ch.get("payment_intent"), "charge": ch.get("id")})
        if pay is None and ch.get("invoice"):
            pay = await db.scalar(select(Payment).where(Payment.provider_invoice_id == ch["invoice"]))
        issue = None
        if pay is None:
            issue = ("missing_payment", {"amount": ch.get("amount"), "currency": ch.get("currency")})
        else:
            if not pay.charge_id:
                pay.charge_id = ch["id"]
            if int(ch.get("amount") or 0) != pay.total_minor:
                issue = ("amount_mismatch", {"provider": ch.get("amount"), "ours": pay.total_minor})
            elif int(ch.get("amount_refunded") or 0) != pay.refunded_minor:
                issue = ("status_mismatch", {"provider_refunded": ch.get("amount_refunded"), "ours_refunded": pay.refunded_minor})
        if issue is None:
            continue
        res = await db.execute(
            pg_insert(ReconciliationIssue)
            .values(
                id=uuid.uuid4(),
                kind=issue[0],
                provider_ref=ch["id"],
                payment_id=pay.id if pay else None,
                details=issue[1],
                found_at=utcnow(),
                note="",
            )
            .on_conflict_do_nothing()
        )
        found += res.rowcount or 0
    return found


# ---------- administrator grants ----------


async def grant(db: AsyncSession, b: Business, plan: Plan, days: int, note: str, actor_id: uuid.UUID) -> Subscription:
    """An administrator's explicit, audited activation (no payment). Ends by itself after `days`."""
    if await live_subscription(db, b.id) is not None:
        raise ApiError(409, "subscription_exists", "This business already has a plan.")
    if plan.is_free:
        raise ApiError(422, "invalid_input", "Choose a paid plan.", field="plan_id")
    now = utcnow()
    sub = Subscription(
        business_id=b.id,
        plan_id=plan.id,
        payer_id=b.owner_id,
        status="active",
        current_period_start=now,
        current_period_end=now + timedelta(days=days),
        source="admin",
        granted_by=actor_id,
        note=note,
    )
    db.add(sub)
    await db.flush()
    await _credit_period(db, sub, plan)
    await _sync_plan_key(db, b.id)
    return sub


async def has_feature_flag(db: AsyncSession, key: str) -> bool:
    row = await db.get(FeatureFlag, key)
    return bool(row and row.enabled)
