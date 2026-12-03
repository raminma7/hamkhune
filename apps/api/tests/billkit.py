"""Helpers for the commerce tests (Phase 6). Every plan, price, package and code here is test data created through the
administration API with the fake payment provider; nothing like it is seeded."""

import json
import uuid

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Payment, Subscription
from app.services import fakepay
from app.services.payments import sign
from tests.conftest import ADMIN, confirm_code
from tests.dirkit import create_business, publish


async def stale() -> None:
    """Every session's code confirmation is older than the step-up window."""
    from datetime import timedelta

    from sqlalchemy import update

    from app.models import Session
    from app.models.base import utcnow

    async with SessionLocal() as db:
        await db.execute(update(Session).values(mfa_at=utcnow() - timedelta(minutes=20)))
        await db.commit()


async def step_up(admin) -> None:
    await confirm_code(admin, ADMIN[0], "step_up")


async def currency(admin, code: str = "CAD", minor_units: int = 2) -> dict:
    r = await admin.post("/api/admin/currencies", json={"code": code, "name_en": code, "name_fa": code, "minor_units": minor_units})
    if r.status_code == 409:
        return next(c for c in (await admin.get("/api/admin/currencies")).json() if c["code"] == code)
    assert r.status_code == 201, r.text
    return r.json()


async def plan(admin, key: str = "pro", *, tier: int = 1, enabled: bool = True, **extra) -> dict:
    body = {"key": key, "name_en": f"Test {key}", "name_fa": f"آزمایشی {key}", "tier": tier, "enabled": enabled, **extra}
    r = await admin.post("/api/admin/billing/plans", json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def price(admin, plan_id: str, cur: dict, amount: int, *, interval: str = "month", enabled: bool = True, **extra) -> dict:
    r = await admin.post(
        f"/api/admin/billing/plans/{plan_id}/prices",
        json={"interval": interval, "currency_id": cur["id"], "amount_minor": amount, "enabled": enabled, **extra},
    )
    if r.status_code == 403 and r.json()["detail"]["code"] == "step_up_required":
        await step_up(admin)
        return await price(admin, plan_id, cur, amount, interval=interval, enabled=enabled, **extra)
    assert r.status_code == 201, r.text
    return next(p for p in r.json()["prices"] if p["interval"] == interval and p["currency"] == cur["code"])


async def memberships_on(admin) -> None:
    r = await admin.put("/api/admin/features/memberships", json={"enabled": True})
    assert r.status_code == 200, r.text


async def paid_plan(admin, amount: int = 1500, **extra) -> tuple[dict, dict, dict]:
    """A paid test plan with one monthly test price, memberships switched on."""
    cur = await currency(admin)
    p = await plan(admin, **extra)
    pr = await price(admin, p["id"], cur, amount)
    await memberships_on(admin)
    return p, pr, cur


async def business(owner, admin, w: dict, name: str = "Shandiz Kitchen", **extra) -> dict:
    b = await create_business(owner, w, name, **extra)
    return await publish(owner, admin, b)


async def payment(payment_id) -> Payment:
    async with SessionLocal() as db:
        return await db.get(Payment, uuid.UUID(str(payment_id)))


async def subscription(business_id) -> Subscription | None:
    async with SessionLocal() as db:
        return await db.scalar(
            select(Subscription).where(Subscription.business_id == uuid.UUID(str(business_id))).order_by(Subscription.created_at.desc())
        )


async def complete(payment_id, outcome: str = "pay") -> list[dict]:
    """The provider's events for a checkout, delivered (signed) to the webhook code."""
    async with SessionLocal() as db:
        pay = await db.get(Payment, uuid.UUID(str(payment_id)))
        events = await fakepay.checkout_events(db, pay, outcome)
    for ev in events:
        await fakepay.deliver(ev)
    return events


async def renew(business_id, outcome: str = "paid", **kw) -> dict:
    sub = await subscription(business_id)
    async with SessionLocal() as db:
        sub = await db.get(Subscription, sub.id)
        ev = await fakepay.invoice_event(db, sub, outcome, **kw)
    await fakepay.deliver(ev)
    return ev


async def post_event(c, ev: dict, *, secret: str | None = None, timestamp: int | None = None, header: str | None = None):
    raw = json.dumps(ev).encode()
    sig = header if header is not None else sign(raw, secret or "whsec_dev_fake", timestamp)
    return await c.post("/api/billing/webhooks/stripe", content=raw, headers={"Stripe-Signature": sig, "Content-Type": "application/json"})


async def subscribe(owner, admin, b: dict, pr: dict, **body) -> dict:
    r = await owner.post(f"/api/me/businesses/{b['id']}/membership/checkout", json={"price_id": pr["id"], **body})
    assert r.status_code == 200, r.text
    out = r.json()
    await complete(out["payment_id"])
    return out
