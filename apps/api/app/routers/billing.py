"""Buying memberships and promotions (Phase 6): the owner's side, the provider's webhook, promotion clicks and, in
development, the fake provider's checkout page.

Writes need the business's (or organizer's) owner; managers see plans, payments and campaigns. Anyone else gets 404.
Nothing becomes active from these routes: checkouts only start; the provider's signed webhook confirms payments.
"""

import html
import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import Db, Principal, client_ip, require
from app.core.errors import ApiError, not_found
from app.models import (
    Business,
    Campaign,
    Currency,
    Event,
    Invoice,
    Organizer,
    Payment,
    PlanPrice,
    PromotionPackage,
    Subscription,
    WebhookEvent,
)
from app.models.base import utcnow
from app.services import billing, promotions
from app.services import directory as d
from app.services import events as ev
from app.services.notifications import send_outgoing
from app.services.payments import connect_webhook_secret, provider, verify_signature, webhook_secret

router = APIRouter(tags=["billing"])
public = APIRouter(tags=["billing"])


# ---------- memberships ----------


class PriceIn(BaseModel):
    price_id: uuid.UUID
    discount_code: str | None = Field(default=None, max_length=40)


async def _membership(db, b: Business, role: str) -> dict:
    country, _ = await billing.business_place(db, b)
    return await billing.membership(db, b) | {
        "role": role,
        "country": {"id": country.id, "code": country.code} if country else None,
        "offers": await billing.plan_offers(db, country) if await billing.feature_on(db, "memberships") else [],
        "credits": await billing.credit_balance(db, b.id),
        "had_trial": await billing.had_trial(db, b.id),
    }


@router.get("/me/businesses/{business_id}/membership")
async def get_membership(business_id: uuid.UUID, db: Db, p: Principal = require()):
    b, role = await d.managed(db, business_id, p)
    return await _membership(db, b, role)


@router.post("/me/businesses/{business_id}/membership/quote")
async def quote_membership(business_id: uuid.UUID, body: PriceIn, db: Db, p: Principal = require()):
    """The amounts before the checkout (discount and tax shown first); the provider's page shows the same."""
    b, _ = await d.managed(db, business_id, p)
    country, region = await billing.business_place(db, b)
    pr, plan, cur = await billing.price_for(db, body.price_id, country)
    dc = await billing.check_discount(db, body.discount_code, user=p.user, target="plan", target_id=plan.id, currency=cur, country=country)
    rate = await billing.tax_rate_for(db, country, region)
    q = billing.quote(pr.amount_minor, dc, rate)
    trial = 0 if await billing.had_trial(db, b.id) else max(plan.trial_days or 0, dc.trial_days if dc else 0)
    return {
        **q,
        "currency": cur.code,
        "minor_units": cur.minor_units,
        "tax": billing.tax_out(rate),
        "trial_days": trial,
        "interval": pr.interval,
    }


@router.post("/me/businesses/{business_id}/membership/checkout")
async def checkout_membership(business_id: uuid.UUID, body: PriceIn, request: Request, db: Db, p: Principal = require()):
    b, _ = await d.managed(db, business_id, p, owner_only=True)
    await ratelimit.hit(f"checkout:{p.user.id}", "20/600")
    pay = await billing.plan_checkout(db, b, p.user, body.price_id, body.discount_code, p.user.locale)
    await db.commit()
    return {"payment_id": pay.id, "checkout_url": pay.checkout_url}


@router.post("/me/businesses/{business_id}/membership/change")
async def change_membership(business_id: uuid.UUID, body: PriceIn, db: Db, p: Principal = require()):
    b, role = await d.managed(db, business_id, p, owner_only=True)
    sub = await billing.live_subscription(db, b.id)
    if sub is None:
        raise ApiError(409, "no_subscription", "This business has no paid plan.")
    kind = await billing.change_plan(db, sub, body.price_id, b, p.user)
    await db.commit()
    if provider().name == "fake" and kind == "upgrade":
        from app.services import fakepay  # noqa: PLC0415

        old = await db.get(PlanPrice, sub.price_id)
        new = await db.get(PlanPrice, sub.pending_price_id)
        await fakepay.deliver(
            await fakepay.invoice_event(db, sub, "paid", reason="subscription_update", amount=max(new.amount_minor - old.amount_minor, 0))
        )
        db.expire_all()
        await db.refresh(b)
    return await _membership(db, b, role) | {"change": kind}


@router.post("/me/businesses/{business_id}/membership/cancel")
async def cancel_membership(business_id: uuid.UUID, db: Db, p: Principal = require()):
    return await _set_cancel(db, business_id, p, True)


@router.post("/me/businesses/{business_id}/membership/resume")
async def resume_membership(business_id: uuid.UUID, db: Db, p: Principal = require()):
    return await _set_cancel(db, business_id, p, False)


async def _set_cancel(db, business_id: uuid.UUID, p: Principal, flag: bool) -> dict:
    b, role = await d.managed(db, business_id, p, owner_only=True)
    sub = await billing.live_subscription(db, b.id)
    if sub is None or sub.status not in ("active", "trialing", "past_due"):
        raise ApiError(409, "no_subscription", "This business has no paid plan.")
    if sub.source != "payment":
        raise ApiError(409, "subscription_managed_by_admin", "An administrator manages this plan.")
    await billing.set_cancel(db, sub, flag, p.user)
    await db.commit()
    return await _membership(db, b, role)


@router.post("/me/businesses/{business_id}/membership/portal")
async def payment_portal(business_id: uuid.UUID, db: Db, p: Principal = require()):
    """The provider's page for updating the card (e.g. after a failed renewal)."""
    b, _ = await d.managed(db, business_id, p, owner_only=True)
    sub = await billing.live_subscription(db, b.id)
    if sub is None or sub.source != "payment":
        raise ApiError(409, "no_subscription", "This business has no paid plan.")
    customer = await billing.customer_for(db, p.user)
    await db.commit()
    back = f"{get_settings().app_url.rstrip('/')}/{p.user.locale}/account/businesses/{b.id}/membership"
    return {"url": await provider().portal(customer, back)}


@router.get("/me/businesses/{business_id}/payments")
async def business_payments(business_id: uuid.UUID, db: Db, p: Principal = require()):
    b, _ = await d.managed(db, business_id, p)
    rows = (
        (await db.execute(select(Payment).where(Payment.business_id == b.id).order_by(Payment.created_at.desc()).limit(100)))
        .scalars()
        .all()
    )
    return {"items": await _payments_out(db, rows)}


async def _payments_out(db, rows) -> list[dict]:
    out = []
    for pay in rows:
        cur = await db.get(Currency, pay.currency_id)
        inv = await db.scalar(select(Invoice).where(Invoice.payment_id == pay.id, Invoice.kind == "invoice"))
        notes = (await db.execute(select(Invoice).where(Invoice.payment_id == pay.id, Invoice.kind == "credit_note"))).scalars().all()
        out.append(
            billing.payment_out(pay, cur, invoice=inv)
            | {"item": await billing.describe(db, pay), "credit_notes": [{"id": n.id, "number": n.number} for n in notes]}
        )
    return out


# ---------- the payer's history and invoices ----------


@router.get("/me/billing/payments")
async def my_payments(db: Db, p: Principal = require()):
    rows = (
        (
            await db.execute(
                select(Payment)
                .where(Payment.payer_id == p.user.id, Payment.status != "canceled")
                .order_by(Payment.created_at.desc())
                .limit(200)
            )
        )
        .scalars()
        .all()
    )
    return {"items": await _payments_out(db, rows)}


@router.get("/me/billing/payments/{payment_id}")
async def my_payment(payment_id: uuid.UUID, db: Db, p: Principal = require()):
    """The return page polls this until the provider's confirmation has arrived."""
    pay = await db.get(Payment, payment_id)
    if pay is None or pay.payer_id != p.user.id:
        raise not_found("Payment")
    out = (await _payments_out(db, [pay]))[0]
    if pay.kind == "promotion" and pay.purpose.get("campaign_id"):
        c = await db.get(Campaign, uuid.UUID(pay.purpose["campaign_id"]))
        out["campaign"] = await promotions.campaign_out(db, c, stats=False) if c else None
    if pay.subscription_id:
        sub = await db.get(Subscription, pay.subscription_id)
        out["subscription_status"] = sub.status if sub else None
    return out


async def can_see_invoice(db, inv: Invoice, p: Principal) -> bool:
    if inv.user_id == p.user.id or p.can("billing.read"):
        return True
    pay = await db.get(Payment, inv.payment_id)
    if pay and pay.business_id:
        try:
            _, role = await d.managed(db, pay.business_id, p, owner_only=True)
            return role in ("owner", "admin")
        except ApiError:
            return False
    return False


@router.get("/me/billing/invoices/{invoice_id}")
async def my_invoice(invoice_id: uuid.UUID, db: Db, p: Principal = require()):
    inv = await db.get(Invoice, invoice_id)
    if inv is None or not await can_see_invoice(db, inv, p):
        raise not_found("Invoice")
    return billing.invoice_out(inv)


# ---------- promotions ----------


class TargetIn(BaseModel):
    country_id: uuid.UUID | None = None
    city_id: uuid.UUID | None = None
    category: str | None = Field(default=None, max_length=64)


class PromotionIn(BaseModel):
    package_id: uuid.UUID
    business_id: uuid.UUID | None = None
    event_id: uuid.UUID | None = None
    target: TargetIn = Field(default_factory=TargetIn)
    starts_on: date
    discount_code: str | None = Field(default=None, max_length=40)


class CreditIn(BaseModel):
    business_id: uuid.UUID
    placement: str = Field(max_length=32)
    days: int = Field(ge=1, le=366)
    target: TargetIn = Field(default_factory=TargetIn)
    starts_on: date


async def _subject(db, p: Principal, business_id, event_id, *, owner_only: bool):
    """(subject, business, event, organizer, country, region) the caller may promote; 404 otherwise."""
    if (business_id is None) == (event_id is None):
        raise ApiError(422, "invalid_input", "Choose a business or an event.", field="business_id")
    if business_id is not None:
        b, _ = await d.managed(db, business_id, p, owner_only=owner_only)
        country, region = await billing.business_place(db, b)
        return "business", b, None, None, country, region
    e, o, role = await ev.managed_event(db, event_id, p)
    if owner_only:
        await ev.managed_organizer(db, o.id, p, owner_only=True)
    country, region = await billing.event_place(db, e)
    return "event", None, e, o, country, region


@router.get("/me/promotions/offers")
async def promotion_offers(db: Db, p: Principal = require(), business_id: uuid.UUID | None = None, event_id: uuid.UUID | None = None):
    subject, b, e, o, country, _ = await _subject(db, p, business_id, event_id, owner_only=False)
    available = await billing.feature_on(db, promotions.SUBJECT_FEATURE[subject])
    return {
        "available": available,
        "items": await promotions.offers(db, subject, country) if available else [],
        "credits": await billing.credit_balance(db, b.id) if b else {},
        "country": {"id": country.id, "code": country.code} if country else None,
        "placements": [
            {"key": x.key, "target": x.target, "available": x.available, "enabled": (await promotions.setting(db, x.key)).enabled}
            for x in promotions.PLACEMENTS
        ],
        "targets": await _targets(db, b, e, country),
    }


async def _targets(db, b, e, country) -> dict:
    """Where this business or event can be promoted: its own country, cities and categories."""
    from app.models import BusinessCategory, BusinessCategoryLink, BusinessLocation, City, EventCategory  # noqa: PLC0415

    def named(x) -> dict:
        return {"id": x.id, "name_en": x.name_en, "name_fa": x.name_fa}

    if b is not None:
        cities = (
            await db.execute(
                select(City)
                .join(BusinessLocation, BusinessLocation.city_id == City.id)
                .where(BusinessLocation.business_id == b.id, City.enabled)
                .distinct()
            )
        ).scalars()
        cats = (
            await db.execute(
                select(BusinessCategory)
                .join(BusinessCategoryLink, BusinessCategoryLink.category_id == BusinessCategory.id)
                .where(BusinessCategoryLink.business_id == b.id, BusinessCategory.enabled)
            )
        ).scalars()
    else:
        city = await db.get(City, e.city_id) if e.city_id else None
        cities = [city] if city is not None and city.enabled else []
        cat = await db.get(EventCategory, e.category_id) if e.category_id else None
        cats = [cat] if cat is not None and cat.enabled else []
    return {
        "country": named(country) | {"code": country.code} if country else None,
        "cities": [named(c) for c in cities],
        "categories": [named(c) | {"key": c.key} for c in cats],
    }


@router.get("/me/promotions/availability")
async def promotion_availability(
    db: Db,
    p: Principal = require(),
    placement: Annotated[str, Query(max_length=32)] = "home",
    days: Annotated[int, Query(ge=1, le=366)] = 7,
    country_id: uuid.UUID | None = None,
    city_id: uuid.UUID | None = None,
    category: Annotated[str | None, Query(max_length=64)] = None,
):
    """Start days (within 90) with a free slot for the whole run."""
    pl = promotions.placement(placement)
    t = promotions.Target(country_id, city_id, category)
    if city_id:
        from app.models import City  # noqa: PLC0415

        city = await db.get(City, city_id)
        t.country_id = city.country_id if city else country_id
    return {"starts": await promotions.available_starts(db, pl.key, t, days)}


async def _package(db, package_id: uuid.UUID, subject: str) -> PromotionPackage:
    pkg = await db.get(PromotionPackage, package_id)
    if pkg is None or not pkg.enabled or pkg.subject != subject:
        raise not_found("Package")
    return pkg


@router.post("/me/promotions/quote")
async def promotion_quote(body: PromotionIn, db: Db, p: Principal = require()):
    subject, b, e, o, country, region = await _subject(db, p, body.business_id, body.event_id, owner_only=False)
    pkg = await _package(db, body.package_id, subject)
    pp = await promotions.package_price(db, pkg, country)
    if pp is None:
        raise ApiError(409, "price_not_available", "This package has no price here.")
    pr, cur = pp
    dc = await billing.check_discount(
        db, body.discount_code, user=p.user, target="package", target_id=pkg.id, currency=cur, country=country
    )
    rate = await billing.tax_rate_for(db, country, region)
    return billing.quote(pr.amount_minor, dc, rate) | {"currency": cur.code, "minor_units": cur.minor_units, "tax": billing.tax_out(rate)}


@router.post("/me/promotions/checkout")
async def promotion_checkout(body: PromotionIn, request: Request, db: Db, p: Principal = require()):
    subject, b, e, o, country, region = await _subject(db, p, body.business_id, body.event_id, owner_only=True)
    if not await billing.feature_on(db, promotions.SUBJECT_FEATURE[subject]):
        raise ApiError(409, "promotion_unavailable", "Promotions aren't available yet.")
    await ratelimit.hit(f"checkout:{p.user.id}", "20/600")
    pkg = await _package(db, body.package_id, subject)
    pp = await promotions.package_price(db, pkg, country)
    if pp is None:
        raise ApiError(409, "price_not_available", "This package has no price here.")
    pr, cur = pp
    if not billing.currency_supported(cur.code):
        raise ApiError(409, "currency_not_supported_by_provider", "This currency can't be charged yet.")
    pl = promotions.placement(pkg.placement)
    t = promotions.Target(body.target.country_id, body.target.city_id, body.target.category)
    # Validate the discount before holding a slot.
    await billing.check_discount(db, body.discount_code, user=p.user, target="package", target_id=pkg.id, currency=cur, country=country)
    c = await promotions.book(
        db,
        user=p.user,
        p=pl,
        subject=subject,
        business=b,
        event=e,
        organizer=o,
        t=t,
        start_day=body.starts_on,
        days=pkg.duration_days,
        source="purchase",
        package=pkg,
    )
    back = f"/account/businesses/{b.id}/promotion" if b else f"/account/events/{e.id}/promotion"
    pay = await billing.package_checkout(
        db,
        user=p.user,
        package=pkg,
        price=pr,
        cur=cur,
        campaign=c,
        country=country,
        region=region,
        code=body.discount_code,
        locale=p.user.locale,
        back=back,
    )
    await db.commit()
    return {"payment_id": pay.id, "checkout_url": pay.checkout_url, "campaign_id": c.id}


@router.post("/me/promotions/credit")
async def promotion_with_credit(body: CreditIn, request: Request, db: Db, p: Principal = require()):
    """Books a campaign with the promotion days the business's plan includes (it still needs a reviewer)."""
    b, _ = await d.managed(db, body.business_id, p, owner_only=True)
    pl = promotions.placement(body.placement)
    t = promotions.Target(body.target.country_id, body.target.city_id, body.target.category)
    c = await promotions.book(
        db,
        user=p.user,
        p=pl,
        subject="business",
        business=b,
        event=None,
        organizer=None,
        t=t,
        start_day=body.starts_on,
        days=body.days,
        source="credit",
    )
    await promotions.credit_book(db, c, body.days)
    from app.services import moderation as mod  # noqa: PLC0415
    from app.services.audit import audit  # noqa: PLC0415

    db.add(mod.ModerationEvent(target_type="campaign", target_id=str(c.id), from_status="draft", to_status="pending", actor_id=p.user.id))
    audit(
        db,
        "billing.campaign_credit_used",
        actor_id=p.user.id,
        target_type="campaign",
        target_id=c.id,
        days=body.days,
        ip=client_ip(request),
    )
    await db.commit()
    return await promotions.campaign_out(db, c)


@router.get("/me/promotions")
async def my_campaigns(
    db: Db,
    p: Principal = require(),
    business_id: uuid.UUID | None = None,
    organizer_id: uuid.UUID | None = None,
    event_id: uuid.UUID | None = None,
):
    q = select(Campaign).where(Campaign.status != "draft")
    if event_id is not None:
        e, _, _ = await ev.managed_event(db, event_id, p)
        q = q.where(Campaign.event_id == e.id)
    elif business_id is not None:
        b, _ = await d.managed(db, business_id, p)
        q = q.where(Campaign.business_id == b.id)
    elif organizer_id is not None:
        o, _ = await ev.managed_organizer(db, organizer_id, p)
        q = q.where(Campaign.organizer_id == o.id)
    else:
        q = q.where(Campaign.owner_id == p.user.id)
    rows = (await db.execute(q.order_by(Campaign.starts_at.desc()).limit(200))).scalars().all()
    return {"items": [await promotions.campaign_out(db, c) for c in rows]}


@public.post("/promo/{campaign_id}/click", status_code=204)
async def promo_click(campaign_id: uuid.UUID, request: Request, db: Db):
    """Counts a click on a featured or sponsored item (no personal data kept)."""
    await ratelimit.hit(f"promo:{client_ip(request)}", get_settings().rl_track)
    c = await db.get(Campaign, campaign_id)
    if c is not None and promotions.is_live(c):
        await promotions.count([str(c.id)], "clicks")


# ---------- the provider's webhook ----------


async def receive(db, raw: bytes, sig: str | None, secret: str | None = None) -> dict:
    """Verifies, de-duplicates and applies one provider event. A replayed event is acknowledged and ignored; an event
    that failed is applied again when the provider retries it."""
    event = verify_signature(raw, sig, secret if secret is not None else webhook_secret())
    eid, kind = str(event["id"])[:80], str(event["type"])[:64]
    inserted = await db.scalar(
        pg_insert(WebhookEvent)
        .values(id=uuid.uuid4(), provider_event_id=eid, type=kind, received_at=utcnow())
        .on_conflict_do_nothing()
        .returning(WebhookEvent.id)
    )
    if inserted is None:
        row = await db.scalar(select(WebhookEvent).where(WebhookEvent.provider_event_id == eid).with_for_update())
        if row is None or row.processed_at is not None:
            await db.commit()
            return {"received": True, "duplicate": True}
    else:
        row = await db.get(WebhookEvent, inserted)
    try:
        out = await billing.handle_event(db, event)
        row.processed_at, row.error = utcnow(), None
        await db.commit()
    except Exception as exc:
        await db.rollback()
        await db.execute(
            pg_insert(WebhookEvent)
            .values(id=uuid.uuid4(), provider_event_id=eid, type=kind, received_at=utcnow(), error=type(exc).__name__)
            .on_conflict_do_update(index_elements=["provider_event_id"], set_={"error": type(exc).__name__})
        )
        await db.commit()
        raise
    await send_outgoing(out)
    return {"received": True}


@public.post("/billing/webhooks/stripe")
async def stripe_webhook(request: Request, db: Db, stripe_signature: Annotated[str | None, Header(alias="Stripe-Signature")] = None):
    if provider().name == "none":
        raise ApiError(404, "not_found", "Not found.")
    return await receive(db, await request.body(), stripe_signature)


@public.post("/billing/webhooks/stripe-connect")
async def stripe_connect_webhook(
    request: Request, db: Db, stripe_signature: Annotated[str | None, Header(alias="Stripe-Signature")] = None
):
    """Events about the organizers' connected accounts and their payouts (Phase 7), signed with the Connect secret."""
    if provider().name == "none":
        raise ApiError(404, "not_found", "Not found.")
    return await receive(db, await request.body(), stripe_signature, connect_webhook_secret())


# ---------- development: the fake provider's checkout page ----------

dev = APIRouter(prefix="/dev", tags=["dev"])


async def _fake_payment(db, session_id: str) -> Payment:
    if provider().name != "fake":
        raise not_found("Checkout")
    pay = await db.scalar(select(Payment).where(Payment.checkout_session_id == session_id))
    if pay is None:
        raise not_found("Checkout")
    return pay


@dev.get("/checkout/{session_id}", response_class=HTMLResponse)
async def fake_checkout_page(session_id: str, db: Db):
    """A stand-in for the provider's hosted page (development and end-to-end tests only)."""
    pay = await _fake_payment(db, session_id)
    cur = await db.get(Currency, pay.currency_id)
    total = billing.fmt(pay.total_minor, cur)["en"]
    sid = html.escape(session_id)
    buttons = "".join(
        f'<form method="post" action="/api/dev/checkout/{sid}/{a}">'
        f'<button name="a" value="{a}" data-testid="fake-{a}">{label}</button></form>'
        for a, label in (("pay", "Pay (test)"), ("fail", "Fail (test)"), ("cancel", "Cancel (test)"))
    )
    return HTMLResponse(
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Test checkout</title></head><body>'
        f"<h1>Test checkout</h1><p>Nothing is charged. Total: <strong>{html.escape(total)}</strong>"
        f" · status {html.escape(pay.status)}</p>{buttons}</body></html>"
    )


@dev.post("/checkout/{session_id}/{action}")
async def fake_checkout_action(session_id: str, action: Literal["pay", "fail", "cancel"], db: Db):
    from app.services import fakepay  # noqa: PLC0415

    pay = await _fake_payment(db, session_id)
    if pay.status == "pending" and action != "cancel":
        for e in await fakepay.checkout_events(db, pay, "pay" if action == "pay" else "fail"):
            await fakepay.deliver(e)
    base = get_settings().app_url.rstrip("/")
    if pay.kind == "ticket":
        oid = (pay.purpose or {}).get("order_id")
        return RedirectResponse(
            f"{base}/{pay.locale}/account/tickets/orders/{oid}" + ("?paid=1" if action == "pay" else ""), status_code=303
        )
    if action == "pay":
        return RedirectResponse(f"{base}/{pay.locale}/account/billing/return?payment={pay.id}", status_code=303)
    back = f"/account/businesses/{pay.business_id}/membership" if pay.kind == "subscription" else "/account/billing"
    return RedirectResponse(f"{base}/{pay.locale}{back}", status_code=303)


@dev.post("/billing/subscriptions/{business_id}/{outcome}")
async def fake_renewal(business_id: uuid.UUID, outcome: Literal["renew", "fail"], db: Db):
    """Development: the provider renews (or fails to renew) a business's plan now."""
    from app.services import fakepay  # noqa: PLC0415

    if provider().name != "fake":
        raise not_found("Subscription")
    sub = await billing.live_subscription(db, business_id)
    if sub is None or not sub.provider_subscription_id:
        raise not_found("Subscription")
    return await fakepay.deliver(await fakepay.invoice_event(db, sub, "paid" if outcome == "renew" else "failed"))


@dev.get("/connect/{account_id}", response_class=HTMLResponse)
async def fake_connect_page(account_id: str, back: str = ""):
    """A stand-in for the provider's identity and bank-account pages for organizers (development only)."""
    if provider().name != "fake":
        raise not_found("Account")
    aid = html.escape(account_id)
    b = html.escape(back)
    return HTMLResponse(
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Test payouts</title></head><body>'
        f"<h1>Test payout account</h1><p>Nothing is real. Account {aid}.</p>"
        f'<form method="post" action="/api/dev/connect/{aid}/verify?back={b}">'
        '<button data-testid="fake-verify">Verify (test)</button></form>'
        "</body></html>"
    )


@dev.post("/connect/{account_id}/verify")
async def fake_connect_verify(account_id: str, back: str = ""):
    from app.services import fakepay  # noqa: PLC0415

    if provider().name != "fake":
        raise not_found("Account")
    await fakepay.deliver(fakepay.account_event(account_id), connect=True)
    base = get_settings().app_url.rstrip("/")
    target = back if back.startswith(base + "/") else base
    return RedirectResponse(target, status_code=303)


@dev.post("/ticketing/payouts/run")
async def fake_run_payouts(db: Db):
    """Development: run the payout job now, then mark what was sent as paid (as the provider would)."""
    from app.models import Payout  # noqa: PLC0415
    from app.services import fakepay, ticketing  # noqa: PLC0415

    if provider().name != "fake":
        raise not_found("Payouts")
    n = await ticketing.run_payouts(db)
    await db.commit()
    for po in (await db.execute(select(Payout).where(Payout.status == "in_transit"))).scalars().all():
        await fakepay.deliver(fakepay.payout_event(po.provider_payout_id), connect=True)
    return {"processed": n}


__all__ = ["router", "public", "dev", "Organizer", "Event"]
