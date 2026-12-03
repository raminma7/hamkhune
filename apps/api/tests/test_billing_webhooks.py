"""The provider's webhook (Phase 6): signed, de-duplicated and idempotent; disputes pause what was bought; discounts,
tax and invoice numbers; reconciliation."""

import asyncio
import time
import uuid
from datetime import timedelta

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import AuditLog, DiscountRedemption, Invoice, Payment, ReconciliationIssue, Subscription, WebhookEvent
from app.models.base import utcnow
from app.services import billing, fakepay
from app.services.payments import FakeProvider
from tests import billkit as bk
from tests.conftest import admin_client, member_client
from tests.dirkit import setup_world


def _ping() -> dict:
    return fakepay.event("customer.created", {"id": "cus_x", "object": "customer"})


async def test_signature_required_and_checked(client):
    ev = _ping()
    r = await bk.post_event(client, ev, header="")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_signature"
    r = await bk.post_event(client, ev, secret="whsec_wrong")
    assert r.status_code == 400
    r = await bk.post_event(client, ev, timestamp=int(time.time()) - 3600)  # too old: a replay
    assert r.status_code == 400
    r = await bk.post_event(client, ev, header="t=1,v1=deadbeef")
    assert r.status_code == 400
    r = await bk.post_event(client, ev)
    assert r.status_code == 200 and r.json() == {"received": True}
    # The same event again is acknowledged and ignored.
    r = await bk.post_event(client, ev)
    assert r.status_code == 200 and r.json()["duplicate"] is True
    async with SessionLocal() as db:
        assert len(list((await db.execute(select(WebhookEvent))).scalars())) == 1


async def test_replayed_payment_event_activates_and_invoices_once(client):
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    _, pr, _ = await bk.paid_plan(admin)
    r = await owner.post(f"/api/me/businesses/{b['id']}/membership/checkout", json={"price_id": pr["id"]})
    async with SessionLocal() as db:
        pay = await db.get(Payment, uuid.UUID(r.json()["payment_id"]))
        events = await fakepay.checkout_events(db, pay, "pay")
    ev = events[0]
    # Delivered twice, at the same time and again later.
    res = await asyncio.gather(bk.post_event(client, ev), bk.post_event(client, ev))
    assert sorted(x.status_code for x in res) == [200, 200]
    assert (await bk.post_event(client, ev)).json()["duplicate"] is True
    async with SessionLocal() as db:
        assert len(list((await db.execute(select(Invoice))).scalars())) == 1
        assert len(list((await db.execute(select(Subscription))).scalars())) == 1
    for c in (admin, owner):
        await c.aclose()


async def test_a_second_paid_checkout_is_refunded_not_doubled():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    _, pr, cur = await bk.paid_plan(admin)
    first = (await owner.post(f"/api/me/businesses/{b['id']}/membership/checkout", json={"price_id": pr["id"]})).json()
    # A second, different checkout replaces the first (the first page is closed).
    p2 = await bk.plan(admin, "plus", tier=2)
    pr2 = await bk.price(admin, p2["id"], cur, 2500)
    second = (await owner.post(f"/api/me/businesses/{b['id']}/membership/checkout", json={"price_id": pr2["id"]})).json()
    assert second["payment_id"] != first["payment_id"]
    assert (await bk.payment(first["payment_id"])).status == "canceled"
    # If the buyer still managed to pay both, the later one is refunded in full and its subscription canceled.
    await bk.complete(second["payment_id"])
    await bk.complete(first["payment_id"])
    async with SessionLocal() as db:
        live = list((await db.execute(select(Subscription).where(Subscription.status.in_(billing.LIVE)))).scalars())
        assert len(live) == 1
        dup = await db.scalar(select(AuditLog).where(AuditLog.action == "billing.duplicate_refunded"))
        assert dup is not None
    assert FakeProvider.refunds
    for c in (admin, owner):
        await c.aclose()


async def test_dispute_pauses_then_resumes_or_ends():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    p, pr, _ = await bk.paid_plan(admin)
    out = await bk.subscribe(owner, admin, b, pr)
    pay = await bk.payment(out["payment_id"])
    assert pay.payment_intent_id
    await fakepay.deliver(fakepay.dispute_event(pay, "charge.dispute.created", "needs_response"))
    assert (await bk.subscription(b["id"])).status == "paused"
    assert (await bk.payment(pay.id)).status == "disputed"
    m = (await owner.get(f"/api/me/businesses/{b['id']}/membership")).json()
    assert m["plan"] != p["key"]  # benefits paused while the dispute is open
    ds = (await admin.get("/api/admin/billing/disputes", params={"open_only": True})).json()["items"]
    assert len(ds) == 1 and ds[0]["status"] == "needs_response"
    await fakepay.deliver(fakepay.dispute_event(pay, "charge.dispute.closed", "won"))
    assert (await bk.subscription(b["id"])).status == "active"
    assert (await bk.payment(pay.id)).status == "succeeded"
    # A lost dispute ends the plan.
    ev = fakepay.dispute_event(pay, "charge.dispute.created", "needs_response")
    ev["data"]["object"]["id"] += "2"
    await fakepay.deliver(ev)
    ev = fakepay.dispute_event(pay, "charge.dispute.closed", "lost")
    ev["data"]["object"]["id"] += "2"
    await fakepay.deliver(ev)
    assert (await bk.subscription(b["id"])).status == "expired"
    for c in (admin, owner):
        await c.aclose()


async def test_discounts_tax_and_invoice_numbers():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    _, pr, cur = await bk.paid_plan(admin, amount=10000)
    await bk.step_up(admin)
    # Codes and rates start switched off.
    r = await admin.post(
        "/api/admin/billing/discounts", json={"code": "test-ten", "kind": "percent", "percent": "10", "max_redemptions": 1}
    )
    assert r.status_code == 201, r.text
    dc = r.json()
    assert dc["code"] == "TEST-TEN" and dc["enabled"] is False
    q = await owner.post(f"/api/me/businesses/{b['id']}/membership/quote", json={"price_id": pr["id"], "discount_code": "test-ten"})
    assert q.status_code == 422 and q.json()["detail"]["code"] == "discount_invalid"
    assert (await admin.patch(f"/api/admin/billing/discounts/{dc['id']}", json={"enabled": True})).status_code == 200
    r = await admin.post(
        "/api/admin/billing/tax-rates",
        json={"country_id": w["ca"]["id"], "name_en": "Test tax", "name_fa": "مالیات آزمایشی", "percent": "13", "enabled": True},
    )
    assert r.status_code == 201, r.text
    q = (
        await owner.post(f"/api/me/businesses/{b['id']}/membership/quote", json={"price_id": pr["id"], "discount_code": "test-ten"})
    ).json()
    assert (q["subtotal_minor"], q["discount_minor"], q["tax_minor"], q["total_minor"]) == (10000, 1000, 1170, 10170)
    out = await bk.subscribe(owner, admin, b, pr, discount_code="test-ten")
    pay = await bk.payment(out["payment_id"])
    assert (pay.discount_minor, pay.tax_minor, pay.total_minor) == (1000, 1170, 10170)
    async with SessionLocal() as db:
        red = await db.scalar(select(DiscountRedemption))
        assert red.status == "redeemed"
        inv = await db.scalar(select(Invoice).where(Invoice.payment_id == pay.id))
        assert inv.tax["percent"] == "13.000" and inv.total_minor == 10170
    # Used up (limit 1).
    other = await member_client("other@example.org")
    b2 = await bk.business(other, admin, w, "Second")
    q = await other.post(f"/api/me/businesses/{b2['id']}/membership/quote", json={"price_id": pr["id"], "discount_code": "TEST-TEN"})
    assert q.status_code == 422 and q.json()["detail"]["code"] == "discount_used_up"
    # Inclusive rate: the total stays the price.
    rate = (await admin.get("/api/admin/billing/tax-rates")).json()["items"][0]
    await admin.patch(f"/api/admin/billing/tax-rates/{rate['id']}", json={"inclusive": True})
    q = (await other.post(f"/api/me/businesses/{b2['id']}/membership/quote", json={"price_id": pr["id"]})).json()
    assert (q["tax_minor"], q["total_minor"]) == (1150, 10000)
    # Invoice numbers are sequential, never repeated, even at the same time.
    async with SessionLocal() as db:
        n0 = inv.number

    async def number():
        async with SessionLocal() as db:
            n = await billing._next_number(db)
            await db.commit()
            return n

    nums = await asyncio.gather(*(number() for _ in range(8)))
    assert len(set(nums)) == 8 and all(n > n0 for n in nums)
    for c in (admin, owner, other):
        await c.aclose()


async def test_fixed_discount_currency_and_expiry():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    _, pr, cur = await bk.paid_plan(admin, amount=3000)
    usd = await bk.currency(admin, "USD")
    await bk.step_up(admin)
    r = await admin.post(
        "/api/admin/billing/discounts",
        json={"code": "OFF5", "kind": "fixed", "amount_minor": 500, "currency_id": usd["id"], "enabled": True},
    )
    assert r.status_code == 201
    q = await owner.post(f"/api/me/businesses/{b['id']}/membership/quote", json={"price_id": pr["id"], "discount_code": "off5"})
    assert q.status_code == 422 and q.json()["detail"]["code"] == "discount_not_applicable"
    r = await admin.post(
        "/api/admin/billing/discounts",
        json={
            "code": "OLD",
            "kind": "fixed",
            "amount_minor": 500,
            "currency_id": cur["id"],
            "enabled": True,
            "ends_at": (utcnow() - timedelta(days=1)).isoformat(),
        },
    )
    assert r.status_code == 201
    q = await owner.post(f"/api/me/businesses/{b['id']}/membership/quote", json={"price_id": pr["id"], "discount_code": "OLD"})
    assert q.status_code == 422 and q.json()["detail"]["code"] == "discount_invalid"
    for c in (admin, owner):
        await c.aclose()


async def test_reconciliation_finds_unknown_charges():
    admin = await admin_client()
    FakeProvider.charges.append(
        {
            "id": "ch_fake_unknown",
            "payment_intent": "pi_fake_unknown",
            "amount": 999,
            "currency": "cad",
            "status": "succeeded",
            "created": int(time.time()),
        }
    )
    r = await admin.post("/api/admin/billing/reconciliation/run")
    assert r.status_code == 200 and r.json()["found"] == 1
    items = (await admin.get("/api/admin/billing/reconciliation")).json()["items"]
    assert items[0]["kind"] == "missing_payment"
    # Running again doesn't duplicate it.
    assert (await admin.post("/api/admin/billing/reconciliation/run")).json()["found"] == 0
    r = await admin.post(f"/api/admin/billing/reconciliation/{items[0]['id']}/resolve", json={"note": "Test charge"})
    assert r.status_code == 200
    async with SessionLocal() as db:
        x = await db.scalar(select(ReconciliationIssue))
        assert x.resolved_at is not None
    await admin.aclose()


async def test_discount_eligibility_rules_and_trial_codes():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    _, pr, _ = await bk.paid_plan(admin, amount=3000)
    await bk.step_up(admin)

    async def code(c: str, **extra) -> None:
        r = await admin.post("/api/admin/billing/discounts", json={"code": c, "kind": "percent", "percent": "20", "enabled": True, **extra})
        assert r.status_code == 201, r.text

    async def quote(c: str):
        return await owner.post(f"/api/me/businesses/{b['id']}/membership/quote", json={"price_id": pr["id"], "discount_code": c})

    await code("ADSONLY", applies_to="packages")
    await code("USONLY", country_codes=["US"])
    await code("CAONLY", country_codes=["CA"])
    await code("FIRST", first_purchase_only=True)
    await code("TRYME", trial_days=30)
    await code("PAUSED", enabled=False)
    for c in ("ADSONLY", "USONLY"):
        r = await quote(c)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "discount_not_applicable", c
    r = await quote("PAUSED")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "discount_invalid"
    assert (await quote("CAONLY")).status_code == 200
    assert (await quote("FIRST")).status_code == 200
    # A code may give a trial; the subscription then starts as a trial after the provider confirms.
    r = await owner.post(f"/api/me/businesses/{b['id']}/membership/checkout", json={"price_id": pr["id"], "discount_code": "TRYME"})
    assert r.status_code == 200, r.text
    await bk.complete(r.json()["payment_id"])
    sub = await bk.subscription(b["id"])
    assert sub.status == "trialing" and sub.trial_end is not None
    for c in (admin, owner):
        await c.aclose()
