"""Memberships (Phase 6): plans and prices are configured by administrators, nothing is offered or switched on until
then, a plan starts only after the provider confirms the payment, renewals, failures, grace and expiry."""

from datetime import timedelta

from sqlalchemy import select, update

from app.core.db import SessionLocal
from app.models import AuditLog, Business, Invoice, Subscription
from app.models.base import utcnow
from app.services import billing
from app.services.payments import FakeProvider
from tests import billkit as bk
from tests.conftest import admin_client, client_with_role, mail, member_client
from tests.dirkit import setup_world, upload


async def _actions(action: str) -> list[AuditLog]:
    async with SessionLocal() as db:
        return list((await db.execute(select(AuditLog).where(AuditLog.action == action))).scalars())


async def test_nothing_is_offered_or_on_until_configured():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    # Paid features can't be switched on without a priced, enabled plan.
    r = await admin.put("/api/admin/features/memberships", json={"enabled": True})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "commercial_not_configured"
    m = (await owner.get(f"/api/me/businesses/{b['id']}/membership")).json()
    assert m["paid_available"] is False and m["offers"] == [] and m["subscription"] is None
    # Nothing commercial exists by default.
    assert (await admin.get("/api/admin/billing/plans")).json()["items"] == []
    assert (await admin.get("/api/admin/billing/packages")).json()["items"] == []
    assert (await admin.get("/api/admin/billing/discounts")).json()["items"] == []
    # A disabled plan with a price still isn't enough.
    cur = await bk.currency(admin)
    p = await bk.plan(admin, enabled=False)
    await bk.price(admin, p["id"], cur, 1000)
    r = await admin.put("/api/admin/features/memberships", json={"enabled": True})
    assert r.status_code == 409
    for c in (admin, owner):
        await c.aclose()


async def test_catalogue_needs_permission_and_step_up_for_amounts():
    admin = await admin_client()
    member = await member_client("m@example.org")
    assert (await member.get("/api/admin/billing/plans")).status_code == 403
    assert (await member.post("/api/admin/billing/plans", json={"key": "x", "name_en": "X", "name_fa": "X"})).status_code == 403
    mod = await client_with_role("mod@example.org", "moderator")
    assert (await mod.get("/api/admin/billing/overview")).status_code == 403
    cur = await bk.currency(admin)
    p = await bk.plan(admin)
    assert p["enabled"] is True and p["prices"] == []
    # Amounts need a fresh code.
    await bk.stale()
    r = await admin.post(
        f"/api/admin/billing/plans/{p['id']}/prices", json={"interval": "month", "currency_id": cur["id"], "amount_minor": 999}
    )
    assert r.status_code == 403 and r.json()["detail"]["code"] == "step_up_required"
    pr = await bk.price(admin, p["id"], cur, 999)
    assert pr["amount_minor"] == 999 and pr["currency"] == "CAD"
    # Duplicate price and a second free plan are refused.
    r = await admin.post(
        f"/api/admin/billing/plans/{p['id']}/prices", json={"interval": "month", "currency_id": cur["id"], "amount_minor": 5}
    )
    assert r.status_code == 409
    await bk.plan(admin, "free", is_free=True, tier=0)
    r = await admin.post("/api/admin/billing/plans", json={"key": "free2", "name_en": "F", "name_fa": "F", "is_free": True})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "free_plan_exists"
    # Every change is in the activity log.
    assert await _actions("billing.plan_created") and await _actions("billing.price_created")
    for c in (admin, member, mod):
        await c.aclose()


async def test_subscription_starts_only_after_the_provider_confirms():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    p, pr, _ = await bk.paid_plan(admin, amount=1500)
    m = (await owner.get(f"/api/me/businesses/{b['id']}/membership")).json()
    assert m["paid_available"] is True and m["offers"][0]["id"] == p["id"]
    q = (await owner.post(f"/api/me/businesses/{b['id']}/membership/quote", json={"price_id": pr["id"]})).json()
    assert (q["subtotal_minor"], q["discount_minor"], q["tax_minor"], q["total_minor"]) == (1500, 0, 0, 1500)
    r = await owner.post(f"/api/me/businesses/{b['id']}/membership/checkout", json={"price_id": pr["id"]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert "/api/dev/checkout/" in out["checkout_url"]
    # The same checkout again reuses the open page (no second charge).
    again = (await owner.post(f"/api/me/businesses/{b['id']}/membership/checkout", json={"price_id": pr["id"]})).json()
    assert again["payment_id"] == out["payment_id"]
    # Coming back from the provider's page activates nothing.
    m = (await owner.get(f"/api/me/businesses/{b['id']}/membership")).json()
    assert m["subscription"] is None and m["plan"] != p["key"]
    await bk.complete(out["payment_id"])
    m = (await owner.get(f"/api/me/businesses/{b['id']}/membership")).json()
    assert m["subscription"]["status"] == "active" and m["plan"] == p["key"]
    pay = await bk.payment(out["payment_id"])
    assert pay.status == "succeeded" and pay.total_minor == 1500
    # An invoice with our own number, and a receipt by email.
    async with SessionLocal() as db:
        inv = await db.scalar(select(Invoice).where(Invoice.payment_id == pay.id))
    assert inv is not None and inv.number.startswith("INV-") and inv.total_minor == 1500
    r = await owner.get(f"/api/me/billing/invoices/{inv.id}")
    assert r.status_code == 200 and r.json()["number"] == inv.number
    assert any("Payment received" in x.subject for x in mail.OUTBOX)
    # A second subscription for the same business is refused.
    r = await owner.post(f"/api/me/businesses/{b['id']}/membership/checkout", json={"price_id": pr["id"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "subscription_exists"
    assert await _actions("billing.subscription_activated")
    for c in (admin, owner):
        await c.aclose()


async def test_only_owners_buy_and_others_get_404():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    _, pr, _ = await bk.paid_plan(admin)
    stranger = await member_client("x@example.org")
    for path in ("membership", "payments"):
        assert (await stranger.get(f"/api/me/businesses/{b['id']}/{path}")).status_code == 404
    r = await stranger.post(f"/api/me/businesses/{b['id']}/membership/checkout", json={"price_id": pr["id"]})
    assert r.status_code == 404
    # A manager may look, not buy.
    manager = await member_client("mgr@example.org")
    async with SessionLocal() as db:
        from app.models import BusinessMember, User

        uid = await db.scalar(select(User.id).where(User.email == "mgr@example.org"))
        db.add(BusinessMember(business_id=b["id"], user_id=uid, role="manager"))
        await db.commit()
    assert (await manager.get(f"/api/me/businesses/{b['id']}/membership")).status_code == 200
    r = await manager.post(f"/api/me/businesses/{b['id']}/membership/checkout", json={"price_id": pr["id"]})
    assert r.status_code == 404
    out = await bk.subscribe(owner, admin, b, pr)
    # Someone else's invoice and payment are not found.
    async with SessionLocal() as db:
        inv = await db.scalar(select(Invoice).where(Invoice.payment_id == out["payment_id"]))
    assert (await stranger.get(f"/api/me/billing/invoices/{inv.id}")).status_code == 404
    assert (await stranger.get(f"/api/me/billing/payments/{out['payment_id']}")).status_code == 404
    assert (await stranger.post(f"/api/me/businesses/{b['id']}/membership/cancel")).status_code == 404
    for c in (admin, owner, stranger, manager):
        await c.aclose()


async def test_failed_checkout_and_renewal_grace_then_free_plan_keeps_everything():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    free = await bk.plan(admin, "free", is_free=True, tier=0, limits={"gallery_max": 1})
    p, pr, _ = await bk.paid_plan(admin, limits={"gallery_max": 3})
    # A failed payment starts nothing.
    r = await owner.post(f"/api/me/businesses/{b['id']}/membership/checkout", json={"price_id": pr["id"]})
    await bk.complete(r.json()["payment_id"], "fail")
    assert (await bk.payment(r.json()["payment_id"])).status == "failed"
    assert await bk.subscription(b["id"]) is None
    await bk.subscribe(owner, admin, b, pr)
    # With the paid plan, three photos.
    ids = [(await upload(owner))["id"] for _ in range(3)]
    r = await owner.put(f"/api/me/businesses/{b['id']}/media", json={"gallery": ids})
    assert r.status_code == 200, r.text
    # A renewal fails: still active benefits during grace.
    await bk.renew(b["id"], "failed")
    sub = await bk.subscription(b["id"])
    assert sub.status == "past_due" and sub.grace_until is not None
    m = (await owner.get(f"/api/me/businesses/{b['id']}/membership")).json()
    assert m["plan"] == p["key"] and m["subscription"]["status"] == "past_due"
    assert any("payment didn" in x.subject.lower() or "payment failed" in x.subject.lower() for x in mail.OUTBOX)
    # Grace ends: back to the free plan; the photos are kept but only one is public.
    async with SessionLocal() as db:
        await db.execute(update(Subscription).where(Subscription.id == sub.id).values(grace_until=utcnow() - timedelta(minutes=1)))
        await db.commit()
    async with SessionLocal() as db:
        await billing.run_expiry(db)
        await db.commit()
    sub = await bk.subscription(b["id"])
    assert sub.status == "expired"
    mine = (await owner.get(f"/api/me/businesses/{b['id']}")).json()
    assert len(mine["gallery"]) == 3
    async with SessionLocal() as db:
        biz = await db.get(Business, sub.business_id)
        assert biz.plan == free["key"]
    # Adding beyond the free limit is refused; removing still works.
    r = await owner.put(f"/api/me/businesses/{b['id']}/media", json={"gallery": ids + [(await upload(owner))["id"]]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "plan_limit_reached"
    r = await owner.put(f"/api/me/businesses/{b['id']}/media", json={"gallery": ids[:2]})
    assert r.status_code == 200
    for c in (admin, owner):
        await c.aclose()


async def test_renewal_paid_extends_and_records_payment():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    _, pr, _ = await bk.paid_plan(admin)
    await bk.subscribe(owner, admin, b, pr)
    before = (await bk.subscription(b["id"])).current_period_end
    ev = await bk.renew(b["id"], "paid")
    sub = await bk.subscription(b["id"])
    assert sub.status == "active" and sub.current_period_end > before
    pays = (await owner.get(f"/api/me/businesses/{b['id']}/payments")).json()["items"]
    assert [x["kind"] for x in pays].count("renewal") == 1
    # The same event again changes nothing.
    async with SessionLocal() as db:
        n = len(list((await db.execute(select(Invoice))).scalars()))
    from app.services import fakepay

    await fakepay.deliver(ev)
    async with SessionLocal() as db:
        assert len(list((await db.execute(select(Invoice))).scalars())) == n
    for c in (admin, owner):
        await c.aclose()


async def test_cancel_resume_upgrade_and_downgrade():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    basic, pr_basic, cur = await bk.paid_plan(admin, amount=1000, tier=1)
    pro = await bk.plan(admin, "plus", tier=2)
    pr_pro = await bk.price(admin, pro["id"], cur, 3000)
    await bk.subscribe(owner, admin, b, pr_basic)
    r = await owner.post(f"/api/me/businesses/{b['id']}/membership/cancel")
    assert r.status_code == 200 and r.json()["subscription"]["cancel_at_period_end"] is True
    r = await owner.post(f"/api/me/businesses/{b['id']}/membership/resume")
    assert r.json()["subscription"]["cancel_at_period_end"] is False
    # Upgrade: immediate once the prorated invoice is paid.
    r = await owner.post(f"/api/me/businesses/{b['id']}/membership/change", json={"price_id": pr_pro["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["change"] == "upgrade" and r.json()["plan"] == pro["key"]
    # Downgrade: at the end of the period.
    r = await owner.post(f"/api/me/businesses/{b['id']}/membership/change", json={"price_id": pr_basic["id"]})
    assert r.json()["change"] == "downgrade" and r.json()["plan"] == pro["key"]
    assert r.json()["subscription"]["pending"]["plan"]["key"] == basic["key"]
    # The renewal at the period end applies it.
    await bk.renew(b["id"], "paid")
    m = (await owner.get(f"/api/me/businesses/{b['id']}/membership")).json()
    assert m["plan"] == basic["key"] and m["subscription"]["pending"] is None
    r = await owner.post(f"/api/me/businesses/{b['id']}/membership/change", json={"price_id": pr_basic["id"]})
    assert r.status_code == 409
    for c in (admin, owner):
        await c.aclose()


async def test_trial_once_per_business():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    _, pr, _ = await bk.paid_plan(admin, trial_days=14)
    q = (await owner.post(f"/api/me/businesses/{b['id']}/membership/quote", json={"price_id": pr["id"]})).json()
    assert q["trial_days"] == 14
    await bk.subscribe(owner, admin, b, pr)
    sub = await bk.subscription(b["id"])
    assert sub.status == "trialing" and sub.trial_end is not None
    async with SessionLocal() as db:
        s = await db.get(Subscription, sub.id)
        s.status, s.ended_at = "canceled", utcnow()
        await db.commit()
    q = (await owner.post(f"/api/me/businesses/{b['id']}/membership/quote", json={"price_id": pr["id"]})).json()
    assert q["trial_days"] == 0
    for c in (admin, owner):
        await c.aclose()


async def test_admin_grant_is_audited_and_needs_step_up():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    p, _, _ = await bk.paid_plan(admin)
    body = {"business_id": b["id"], "plan_id": p["id"], "days": 30, "note": "Partner agreement"}
    await bk.stale()
    r = await admin.post("/api/admin/billing/subscriptions", json=body)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "step_up_required"
    await bk.step_up(admin)
    r = await admin.post("/api/admin/billing/subscriptions", json=body)
    assert r.status_code == 201, r.text
    assert r.json()["source"] == "admin" and r.json()["status"] == "active"
    m = (await owner.get(f"/api/me/businesses/{b['id']}/membership")).json()
    assert m["plan"] == p["key"]
    assert await _actions("billing.subscription_granted")
    # The owner can't change an administrator's grant.
    r = await owner.post(f"/api/me/businesses/{b['id']}/membership/cancel")
    assert r.status_code == 409
    r = await admin.post(f"/api/admin/billing/subscriptions/{m['subscription']['id']}/end", json={"note": "Agreement ended"})
    assert r.status_code == 200 and r.json()["status"] == "expired"
    for c in (admin, owner):
        await c.aclose()


async def test_refund_full_with_credit_note_needs_permission_and_step_up():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    _, pr, _ = await bk.paid_plan(admin, amount=2000)
    out = await bk.subscribe(owner, admin, b, pr)
    pid = out["payment_id"]
    mod = await client_with_role("mod@example.org", "moderator")
    r = await mod.post(f"/api/admin/billing/payments/{pid}/refund", json={"amount_minor": 500, "reason": "requested_by_customer"})
    assert r.status_code == 403
    # Administrators may refund (with a fresh code).
    staff = await client_with_role("staff@example.org", "administrator")
    await bk.stale()
    r = await staff.post(f"/api/admin/billing/payments/{pid}/refund", json={"amount_minor": 500, "reason": "requested_by_customer"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "step_up_required"
    await bk.step_up(admin)
    r = await admin.post(f"/api/admin/billing/payments/{pid}/refund", json={"amount_minor": 5000, "reason": "requested_by_customer"})
    assert r.status_code == 422
    r = await admin.post(f"/api/admin/billing/payments/{pid}/refund", json={"amount_minor": 500, "reason": "requested_by_customer"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "partially_refunded" and r.json()["refunded_minor"] == 500
    assert [i["kind"] for i in r.json()["invoices"]] == ["invoice", "credit_note"]
    r = await admin.post(
        f"/api/admin/billing/payments/{pid}/refund", json={"amount_minor": 1500, "reason": "other", "note": "Closed", "end_benefit": True}
    )
    assert r.status_code == 200 and r.json()["status"] == "refunded"
    assert (await bk.subscription(b["id"])).status == "expired"
    assert len(FakeProvider.refunds) == 2
    assert len(await _actions("billing.refund_issued")) == 2
    # The admin list masks the buyer's email.
    row = (await admin.get("/api/admin/billing/payments")).json()["items"][0]
    assert row["payer"]["email"] != "owner@example.org" and "*" in row["payer"]["email"]
    for c in (admin, owner, mod, staff):
        await c.aclose()


async def test_renewal_notice_expired_checkout_and_overview():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    _, pr, _ = await bk.paid_plan(admin)
    # An abandoned checkout page expires: nothing starts.
    r = await owner.post(f"/api/me/businesses/{b['id']}/membership/checkout", json={"price_id": pr["id"]})
    await bk.complete(r.json()["payment_id"], "expire")
    assert (await bk.payment(r.json()["payment_id"])).status == "canceled"
    await bk.subscribe(owner, admin, b, pr)
    sub = await bk.subscription(b["id"])
    async with SessionLocal() as db:
        await db.execute(update(Subscription).where(Subscription.id == sub.id).values(current_period_end=utcnow() + timedelta(days=3)))
        await db.commit()
    mail.OUTBOX.clear()
    for _ in range(2):  # told once per period
        async with SessionLocal() as db:
            out = await billing.renewal_notices(db)
            await db.commit()
        from app.services.notifications import send_outgoing

        await send_outgoing(out)
    assert len([m for m in mail.OUTBOX if m.to == "owner@example.org"]) == 1
    ov = (await admin.get("/api/admin/billing/overview")).json()
    assert ov["provider"] == "fake" and ov["ready"]["memberships"] is True and ov["ready"]["ticketing"] is False
    assert ov["subscriptions"]["active"] == 1
    for c in (admin, owner):
        await c.aclose()
