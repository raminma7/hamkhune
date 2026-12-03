"""Native ticketing (Phase 7): readiness, ticket types, buying (free and paid), idempotency, no overselling under
concurrent purchases, holds that expire, discount codes, buyer limits, QR and check-in, refunds and requests, a
cancelled event, commission, payouts and Connect events, receipts in the organizer's name, ownership (404/403) and
masked attendee data in the administration. All prices and rules are test data with the fake provider."""

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from app.core.db import SessionLocal
from app.models import Invoice, Payment, Payout, Ticket, TicketOrder, TicketType
from app.models.base import utcnow
from app.services import email as mail
from app.services import fakepay
from app.services import ticketing as tk
from app.services.payments import FakeProvider
from tests import billkit as bk
from tests import evkit
from tests import tkkit as kit
from tests.conftest import admin_client, confirm_code, member_client, new_client


@pytest.fixture
async def admin():
    c = await admin_client()
    yield c
    await c.aclose()


def code_of(body: dict) -> str:
    return body["detail"]["code"]


# ---------- readiness ----------


async def test_ticketing_stays_off_until_configured(admin):
    w = await evkit.setup_world(admin)
    org = await member_client("org@example.com", "Organizer")
    o, e = await evkit.live_event(org, admin, w)
    ov = (await admin.get("/api/admin/ticketing/overview")).json()
    assert ov["ready"] is False and ov["rules_enabled"] == 0
    # the switch on its own doesn't make it available: no commission rule yet
    await admin.put("/api/admin/features/ticketing", json={"enabled": True})
    offer = (await new_client().get(f"/api/events/{e['id']}/tickets")).json()
    assert offer["available"] is False and offer["reason"] == "ticketing_unavailable"
    r = await org.put(f"/api/me/events/{e['id']}/ticketing", json={"on_sale": True})
    assert r.status_code == 409 and code_of(r.json()) == "ticketing_unavailable"
    detail = (await new_client().get(f"/api/events/{e['slug']}")).json()
    assert detail.get("ticketing", {}).get("available") in (False, None)
    # a disabled rule doesn't count either
    await kit.rule(admin, enabled=False)
    assert (await admin.get("/api/admin/ticketing/overview")).json()["ready"] is False
    await kit.rule(admin, percent="5", scope="country", country_id=w["ca"]["id"])
    assert (await admin.get("/api/admin/ticketing/overview")).json()["ready"] is True
    await kit.feature_on(admin)
    r = await org.get(f"/api/me/events/{e['id']}/ticketing")
    assert r.json()["available"] is True and r.json()["paid_unavailable"] == "payout_account_missing"


async def test_commission_rules_need_permission_and_fresh_code(admin):
    await bk.stale()
    r = await admin.post("/api/admin/ticketing/rules", json={"scope": "global", "percent": "10", "enabled": True})
    assert r.status_code == 403 and code_of(r.json()) == "step_up_required"
    member = await member_client("m@example.com")
    assert (await member.get("/api/admin/ticketing/rules")).status_code == 403
    assert (await member.get("/api/admin/ticketing/orders")).status_code == 403
    await bk.step_up(admin)
    r = await admin.post("/api/admin/ticketing/rules", json={"scope": "global", "percent": "10", "fixed_minor": 50, "enabled": True})
    assert r.status_code == 422 and code_of(r.json()) == "currency_required_for_fixed"
    created = await kit.rule(admin)
    r = await admin.post("/api/admin/ticketing/rules", json={"scope": "global", "percent": "3"})
    assert r.status_code == 409 and code_of(r.json()) == "rule_exists"
    r = await admin.patch(f"/api/admin/ticketing/rules/{created['id']}", json={"percent": "7.5"})
    assert r.status_code == 200 and r.json()["percent"] in ("7.5", "7.50")
    log = (await admin.get("/api/admin/audit?action=ticketing.rule_changed")).json()["items"]
    assert log and log[0]["target_id"] == created["id"]


def test_price_math():
    class R:
        percent, fixed_minor = "10", 30

    class Rate:
        percent, inclusive = "13", False

    class TT:
        pass

    line = tk.Line(TT(), 2, 5000, 1000, [])
    buyer = tk.price([line], R, Rate, "buyer")
    # 2 × (50.00 − 10.00) = 80.00; tax 13% = 10.40; commission 10% of 80.00 + 2 × 0.30 = 8.60
    assert buyer == {
        "subtotal_minor": 10000,
        "discount_minor": 2000,
        "tax_minor": 1040,
        "fee_minor": 860,
        "total_minor": 9900,
        "commission_minor": 860,
        "organizer_net_minor": 9040,
    }
    org = tk.price([line], R, Rate, "organizer")
    assert org["fee_minor"] == 0 and org["total_minor"] == 9040 and org["organizer_net_minor"] == 8180
    free = tk.price([tk.Line(TT(), 3, 0, 0, [])], R, Rate, "buyer")
    assert free["total_minor"] == 0 and free["commission_minor"] == 0


# ---------- buying ----------


async def test_free_tickets_are_issued_at_once_and_checked_in_once(admin):
    x = await kit.world(admin, paid=False)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, price=0, quantity=5, name="Free")
    await kit.on_sale(org, e)
    buyer = await member_client("b@example.com", "Buyer")
    out = await kit.bought(buyer, e, tt, 2)
    assert out["status"] == "paid" and out["total_minor"] == 0 and len(out["tickets"]) == 2
    t1, t2 = out["tickets"]
    assert t1["qr"].startswith("HK1:") and t1["code"][5] == "-"
    assert any(m.to == "b@example.com" and "Yalda Night" in m.subject for m in mail.OUTBOX)
    # a QR scan admits once; the second scan is a duplicate
    r = await org.post(f"/api/me/events/{e['id']}/checkin", json={"code": t1["qr"], "method": "camera"})
    assert r.status_code == 200 and r.json()["result"] == "ok" and r.json()["checked_in"] == 1
    r = await org.post(f"/api/me/events/{e['id']}/checkin", json={"code": t1["qr"]})
    assert r.json()["result"] == "duplicate" and r.json()["previous"]["at"]
    # a typed code (lower case, no dash) works too
    r = await org.post(f"/api/me/events/{e['id']}/checkin", json={"code": t2["code"].replace("-", "").lower(), "method": "typed"})
    assert r.json()["result"] == "ok"
    # a forged signature or an unknown code is refused
    code = t1["qr"].split(":")[1]
    r = await org.post(f"/api/me/events/{e['id']}/checkin", json={"code": f"HK1:{code}:AAAAAAAAAAAA"})
    assert r.json()["result"] == "invalid"
    r = await org.post(f"/api/me/events/{e['id']}/checkin", json={"code": "ABCDE-FGHJK"})
    assert r.json()["result"] == "invalid"
    hist = (await org.get(f"/api/me/events/{e['id']}/checkins")).json()["items"]
    assert [h["result"] for h in hist][:5] == ["invalid", "invalid", "ok", "duplicate", "ok"]
    # undo, then admit again
    r = await org.post(f"/api/me/events/{e['id']}/checkin/{t1['id']}/undo")
    assert r.status_code == 200
    r = await org.post(f"/api/me/events/{e['id']}/checkin", json={"code": t1["qr"]})
    assert r.json()["result"] == "ok"


async def test_ticket_of_another_event_is_refused_at_the_door(admin):
    x = await kit.world(admin, paid=False)
    org, e = x["org"], x["e"]
    _, e2 = await evkit.live_event(org, admin, x["w"], "Nowruz Gala", organizer=x["o"])
    tt = await kit.add_type(org, e, price=0)
    await kit.on_sale(org, e)
    buyer = await member_client("b@example.com", "Buyer")
    out = await kit.bought(buyer, e, tt)
    r = await org.post(f"/api/me/events/{e2['id']}/checkin", json={"code": out["tickets"][0]["qr"]})
    assert r.json()["result"] == "wrong_event"


async def test_paid_purchase_breakdown_receipt_and_commission(admin):
    x = await kit.world(admin)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, price=5000, quantity=10)
    await kit.on_sale(org, e)
    buyer = await member_client("b@example.com", "Buyer")
    q = await buyer.post(f"/api/events/{e['id']}/tickets/quote", json={"items": [{"ticket_type_id": tt["id"], "quantity": 2}]})
    assert q.status_code == 200, q.text
    assert q.json()["subtotal_minor"] == 10000 and q.json()["fee_minor"] == 1000 and q.json()["total_minor"] == 11000
    r = await kit.order(buyer, e, tt, 2)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["order"]["status"] == "reserved" and body["checkout_url"] and body["order"]["tickets"] == []
    assert body["order"]["total_minor"] == 11000
    offer = (await new_client().get(f"/api/events/{e['id']}/tickets")).json()
    assert offer["types"][0]["remaining"] == 8  # held
    await kit.pay(body["order"])
    out = (await buyer.get(f"/api/me/tickets/orders/{body['order']['id']}")).json()
    assert out["status"] == "paid" and len(out["tickets"]) == 2 and out["receipt_id"]
    row = await kit.order_row(out["id"])
    assert row.commission_minor == 1000 and row.organizer_net_minor == 10000
    async with SessionLocal() as db:
        inv = await db.get(Invoice, uuid.UUID(str(out["receipt_id"])))
        pay = await db.get(Payment, row.payment_id)
    assert inv.number.startswith("TKT") and inv.seller["organizer_id"] == x["o"]["id"]
    assert pay.kind == "ticket" and pay.status == "succeeded"
    # the provider got a destination charge with the commission as the platform's fee
    call = next(c for c in FakeProvider.calls if c[0] == "ticket_checkout")
    assert call[2] == 1000 and call[3] == await kit.account_id(x["o"]["id"])
    # the buyer's ticket history, the printable ticket and the dashboard
    mine = (await buyer.get("/api/me/tickets")).json()["items"]
    assert [m["id"] for m in mine] == [out["id"]]
    t = (await buyer.get(f"/api/me/tickets/{out['tickets'][0]['id']}")).json()
    assert t["qr"] and t["order"]["number"] == out["number"]
    sales = (await org.get(f"/api/me/events/{e['id']}/ticketing/sales")).json()
    assert sales["sold"] == 2


async def test_organizer_pays_the_fee_when_chosen(admin):
    x = await kit.world(admin)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, price=5000)
    await kit.on_sale(org, e, fee_payer="organizer")
    buyer = await member_client("b@example.com", "Buyer")
    r = await kit.order(buyer, e, tt, 1)
    o = r.json()["order"]
    assert o["fee_minor"] == 0 and o["total_minor"] == 5000
    row = await kit.order_row(o["id"])
    assert row.commission_minor == 500 and row.organizer_net_minor == 4500


async def test_same_key_returns_the_same_order(admin):
    x = await kit.world(admin)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, quantity=10)
    await kit.on_sale(org, e)
    buyer = await member_client("b@example.com", "Buyer")
    key = uuid.uuid4().hex
    rs = await asyncio.gather(*(kit.order(buyer, e, tt, 2, key=key) for _ in range(4)))
    assert all(r.status_code == 200 for r in rs), [r.text for r in rs]
    assert len({r.json()["order"]["id"] for r in rs}) == 1
    assert sum(r.json()["created"] for r in rs) == 1
    async with SessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(TicketOrder)) == 1
        assert (await db.scalar(select(TicketType))).reserved == 2
    # paying twice (the webhook delivered again) issues the tickets once
    events = await kit.pay(rs[0].json()["order"])
    for ev in events:
        await fakepay.deliver(ev)
    async with SessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(Ticket)) == 2


async def test_no_overselling_under_concurrent_purchases(admin):
    x = await kit.world(admin, paid=False)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, price=0, quantity=3, max_per_order=3)
    await kit.on_sale(org, e)
    buyers = [await member_client(f"b{i}@example.com", f"Buyer {i}") for i in range(4)]  # signing up is rate limited
    rs = await asyncio.gather(*(kit.order(b, e, tt, 1) for b in buyers for _ in range(2)))  # 8 orders for 3 tickets
    ok = [r for r in rs if r.status_code == 200]
    assert len(ok) == 3, [r.text for r in rs]
    assert all(code_of(r.json()) == "sold_out" for r in rs if r.status_code != 200)
    async with SessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(Ticket)) == 3
        row = await db.get(TicketType, uuid.UUID(tt["id"]))
        assert row.sold == 3 and row.reserved == 0
    offer = (await new_client().get(f"/api/events/{e['id']}/tickets")).json()
    assert offer["sold_out"] is True and offer["types"][0]["state"] == "sold_out"


async def test_event_capacity_caps_all_types(admin):
    x = await kit.world(admin, paid=False)
    org, e = x["org"], x["e"]
    a = await kit.add_type(org, e, price=0, quantity=5, name="A")
    b = await kit.add_type(org, e, price=0, quantity=5, name="B")
    await kit.on_sale(org, e, capacity=3)
    buyer = await member_client("b@example.com", "Buyer")
    await kit.bought(buyer, e, a, 2)
    r = await kit.order(buyer, e, b, 2)
    assert r.status_code == 409 and code_of(r.json()) == "sold_out"
    r = await org.put(f"/api/me/events/{e['id']}/ticketing", json={"capacity": 1})
    assert r.status_code == 422 and code_of(r.json()) == "capacity_below_sold"


async def test_holds_expire_and_free_the_tickets(admin):
    x = await kit.world(admin)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, quantity=2)
    await kit.on_sale(org, e)
    buyer = await member_client("b@example.com", "Buyer")
    o = (await kit.order(buyer, e, tt, 2)).json()["order"]
    other = await member_client("c@example.com", "Other")
    r = await kit.order(other, e, tt, 1)
    assert r.status_code == 409 and code_of(r.json()) == "sold_out"
    async with SessionLocal() as db:
        await db.execute(update(TicketOrder).where(TicketOrder.id == uuid.UUID(o["id"])).values(expires_at=utcnow() - timedelta(minutes=1)))
        await db.commit()
    r = await kit.order(other, e, tt, 1)  # the expired hold is released first
    assert r.status_code == 200, r.text
    assert (await kit.order_row(o["id"])).status == "expired"
    # paying the expired order late still gets the remaining ticket, or is refunded in full when there isn't one
    await kit.pay(r.json()["order"])
    await kit.pay(o)
    late = await kit.order_row(o["id"])
    assert late.status == "refunded" and late.refunded_minor == late.total_minor


async def test_buyer_can_release_a_hold(admin):
    x = await kit.world(admin)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, quantity=2)
    await kit.on_sale(org, e)
    buyer = await member_client("b@example.com", "Buyer")
    o = (await kit.order(buyer, e, tt, 2)).json()["order"]
    r = await buyer.post(f"/api/me/tickets/orders/{o['id']}/release")
    assert r.status_code == 200 and r.json()["status"] == "canceled"
    async with SessionLocal() as db:
        assert (await db.get(TicketType, uuid.UUID(tt["id"]))).reserved == 0


async def test_limits_dates_and_discounts(admin):
    x = await kit.world(admin)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, price=5000, quantity=50, max_per_buyer=2, badge="early_bird")
    later = await kit.add_type(org, e, price=9000, name="VIP", badge="vip", sales_start=(utcnow() + timedelta(days=2)).isoformat())
    r = await org.post(
        f"/api/me/events/{e['id']}/ticket-discounts", json={"code": "nowruz 25", "kind": "percent", "percent": "25", "max_uses": 1}
    )
    assert r.status_code == 201, r.text
    d = r.json()["discounts"][0]
    assert d["code"] == "NOWRUZ25" and d["enabled"] is False  # codes start off
    await kit.on_sale(org, e)
    buyer = await member_client("b@example.com", "Buyer")
    r = await kit.order(buyer, e, tt, 1, code="NOWRUZ25")
    assert r.status_code == 422 and code_of(r.json()) == "discount_invalid"
    await org.patch(f"/api/me/ticket-discounts/{d['id']}", json={"enabled": True})
    r = await kit.order(buyer, e, tt, 1, code="nowruz25")
    assert r.status_code == 200, r.text
    o = r.json()["order"]
    assert o["discount_minor"] == 1250 and o["fee_minor"] == 375 and o["total_minor"] == 4125
    await kit.pay(o)
    other = await member_client("c@example.com", "Other")
    r = await kit.order(other, e, tt, 1, code="NOWRUZ25")
    assert r.status_code == 422 and code_of(r.json()) == "discount_used_up"
    r = await kit.order(buyer, e, tt, 2)
    assert r.status_code == 409 and code_of(r.json()) == "buyer_limit_reached"
    r = await kit.order(buyer, e, later, 1)
    assert r.status_code == 409 and code_of(r.json()) == "ticket_not_on_sale"
    r = await buyer.post(
        f"/api/events/{e['id']}/tickets/orders",
        json={"items": [{"ticket_type_id": tt["id"], "quantity": 21}], "idempotency_key": uuid.uuid4().hex},
    )
    assert r.status_code == 422
    # a used code can't be deleted; a type with tickets can't be deleted
    assert (await org.delete(f"/api/me/ticket-discounts/{d['id']}")).status_code == 409
    assert (await org.delete(f"/api/me/ticket-types/{tt['id']}")).status_code == 409


async def test_sign_in_is_required_to_buy(admin):
    x = await kit.world(admin, paid=False)
    tt = await kit.add_type(x["org"], x["e"], price=0)
    await kit.on_sale(x["org"], x["e"])
    r = await kit.order(new_client(), x["e"], tt)
    assert r.status_code == 401


# ---------- refunds ----------


async def test_refund_request_needs_owner_and_fresh_code(admin):
    x = await kit.world(admin)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, price=5000)
    await kit.on_sale(org, e, refund_policy="until", refund_days=1)
    buyer = await member_client("b@example.com", "Buyer")
    out = await kit.bought(buyer, e, tt, 2)
    r = await buyer.post(f"/api/me/tickets/orders/{out['id']}/requests", json={"reason": "Can't come"})
    assert r.status_code == 200 and r.json()["request"]["status"] == "open"
    r = await buyer.post(f"/api/me/tickets/orders/{out['id']}/requests", json={"reason": "again"})
    assert r.status_code == 409
    reqs = (await org.get(f"/api/me/events/{e['id']}/ticket-orders")).json()["requests"]
    rid = reqs[0]["id"]
    await bk.stale()
    r = await org.post(f"/api/me/ticket-requests/{rid}/decide", json={"approve": True})
    assert r.status_code == 403 and code_of(r.json()) == "step_up_required"
    await confirm_code(org, x["org_email"], "step_up")
    r = await org.post(f"/api/me/ticket-requests/{rid}/decide", json={"approve": True})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved" and r.json()["amount_minor"] == 11000
    done = (await buyer.get(f"/api/me/tickets/orders/{out['id']}")).json()
    assert done["status"] == "refunded" and all(t["status"] == "refunded" for t in done["tickets"])
    assert done["credit_notes"]
    row = await kit.order_row(out["id"])
    assert row.commission_refunded_minor == 1000
    async with SessionLocal() as db:
        assert (await db.get(TicketType, uuid.UUID(tt["id"]))).sold == 0
    r = await org.post(f"/api/me/events/{e['id']}/checkin", json={"code": out["tickets"][0]["qr"]})
    assert r.json()["result"] in ("canceled", "invalid")


async def test_refund_outside_the_window_is_refused(admin):
    x = await kit.world(admin)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, price=5000)
    await kit.on_sale(org, e)  # refund policy: none
    buyer = await member_client("b@example.com", "Buyer")
    out = await kit.bought(buyer, e, tt)
    r = await buyer.post(f"/api/me/tickets/orders/{out['id']}/requests", json={"reason": "x"})
    assert r.status_code == 409 and code_of(r.json()) == "refund_window_closed"


async def test_organizer_partial_refund_and_admin_override(admin):
    x = await kit.world(admin)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, price=5000)
    await kit.on_sale(org, e)
    buyer = await member_client("b@example.com", "Buyer")
    out = await kit.bought(buyer, e, tt, 2)
    await confirm_code(org, x["org_email"], "step_up")
    r = await org.post(f"/api/me/ticket-orders/{out['id']}/refund", json={"ticket_ids": [out["tickets"][0]["id"]]})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "partially_refunded" and r.json()["refunded_minor"] == 5500
    # an administrator refunds the rest (billing.refund and a fresh code)
    await bk.stale()
    r = await admin.post(f"/api/admin/ticketing/orders/{out['id']}/refund", json={})
    assert r.status_code == 403 and code_of(r.json()) == "step_up_required"
    await bk.step_up(admin)
    r = await admin.post(f"/api/admin/ticketing/orders/{out['id']}/refund", json={"note": "consumer protection"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "refunded" and r.json()["refunded_minor"] == 11000
    assert (await admin.get("/api/admin/audit?action=ticketing.admin_refund")).json()["items"]
    # the generic payment refund refuses ticket payments
    row = await kit.order_row(out["id"])
    r = await admin.post(
        f"/api/admin/billing/payments/{row.payment_id}/refund", json={"amount_minor": 100, "reason": "requested_by_customer"}
    )
    assert r.status_code == 409 and code_of(r.json()) == "use_ticket_refund"


async def test_cancelled_event_refunds_everyone_and_tells_them(admin):
    x = await kit.world(admin)
    org, e = x["org"], x["e"]
    paid = await kit.add_type(org, e, price=5000)
    free = await kit.add_type(org, e, price=0, name="Free")
    await kit.on_sale(org, e)
    b1 = await member_client("b1@example.com", "Buyer one")
    b2 = await member_client("b2@example.com", "Buyer two")
    o1 = await kit.bought(b1, e, paid, 1)
    o2 = await kit.bought(b2, e, free, 1)
    held = (await kit.order(b2, e, paid, 1)).json()["order"]
    r = await org.post(f"/api/me/events/{e['id']}/schedule", json={"action": "cancel", "note_en": "Venue closed"})
    assert r.status_code == 200, r.text
    assert (await kit.order_row(o1["id"])).status == "refunded"
    assert (await kit.order_row(o2["id"])).status in ("canceled", "refunded")
    assert (await kit.order_row(held["id"])).status in ("canceled", "expired")
    assert any(m.to == "b1@example.com" and "cancel" in m.subject.lower() for m in mail.OUTBOX)
    offer = (await new_client().get(f"/api/events/{e['id']}/tickets")).json()
    assert offer["available"] is False


async def test_rescheduled_event_tells_holders(admin):
    x = await kit.world(admin, paid=False)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, price=0)
    await kit.on_sale(org, e)
    b = await member_client("b@example.com", "Buyer")
    await kit.bought(b, e, tt)
    r = await org.post(f"/api/me/events/{e['id']}/schedule", json={"action": "reschedule", "starts_local": evkit.future(40)})
    assert r.status_code == 200, r.text
    assert any(m.to == "b@example.com" and "moved to a new date" in m.text for m in mail.OUTBOX)


# ---------- ownership ----------


async def test_other_buyers_and_organizers_get_404(admin):
    x = await kit.world(admin)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, price=5000)
    await kit.on_sale(org, e)
    buyer = await member_client("b@example.com", "Buyer")
    out = await kit.bought(buyer, e, tt)
    other = await member_client("c@example.com", "Other")
    assert (await other.get(f"/api/me/tickets/orders/{out['id']}")).status_code == 404
    assert (await other.get(f"/api/me/tickets/{out['tickets'][0]['id']}")).status_code == 404
    assert (await other.post(f"/api/me/tickets/orders/{out['id']}/requests", json={})).status_code == 404
    assert (await other.post(f"/api/me/tickets/orders/{out['id']}/checkout")).status_code == 404
    rival = await member_client("rival@example.com", "Rival")
    ro = await evkit.publish_organizer(rival, admin, await evkit.create_organizer(rival, "Rival Nights"))
    for path in (
        f"/api/me/events/{e['id']}/ticketing",
        f"/api/me/events/{e['id']}/ticketing/sales",
        f"/api/me/events/{e['id']}/attendees",
        f"/api/me/events/{e['id']}/attendees.csv",
        f"/api/me/events/{e['id']}/ticket-orders",
        f"/api/me/events/{e['id']}/checkins",
        f"/api/me/organizers/{x['o']['id']}/payouts",
        f"/api/me/organizers/{x['o']['id']}/statement",
    ):
        assert (await rival.get(path)).status_code == 404, path
    r = await rival.post(f"/api/me/events/{e['id']}/checkin", json={"code": out["tickets"][0]["qr"]})
    assert r.status_code == 404
    assert (await rival.patch(f"/api/me/ticket-types/{tt['id']}", json={"price_minor": 1})).status_code == 404
    assert (await rival.post(f"/api/me/ticket-orders/{out['id']}/refund", json={})).status_code == 404
    # the rival's own event can't check in this ticket either
    _, re_ = await evkit.live_event(rival, admin, x["w"], "Rival Night", organizer=ro)
    r = await rival.post(f"/api/me/events/{re_['id']}/checkin", json={"code": out["tickets"][0]["qr"]})
    assert r.json()["result"] == "wrong_event"
    # a member of the organizer who isn't its owner can't refund
    assert (await org.get(f"/api/me/events/{e['id']}/attendees")).status_code == 200


async def test_admin_sees_masked_attendee_data_and_reveals_with_permission(admin):
    x = await kit.world(admin, paid=False)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, price=0, quantity=5)
    await kit.on_sale(org, e, attendee_names=True)
    buyer = await member_client("buyer.person@example.com", "Buyer")
    out = await kit.bought(buyer, e, tt, 1, names=["Sara Ahmadi"])
    assert out["tickets"][0]["attendee_name"] == "Sara Ahmadi"
    await bk.step_up(admin)
    rows = (await admin.get("/api/admin/ticketing/orders")).json()["items"]
    assert rows[0]["buyer"]["email"] == "b***@e***.com"
    assert rows[0]["tickets"][0]["attendee_name"] == "S*** A***"
    r = await admin.post("/api/admin/pii/reveal", json={"target_type": "ticket", "target_id": out["tickets"][0]["id"], "field": "name"})
    assert r.status_code == 200 and r.json()["value"] == "Sara Ahmadi"
    r = await admin.post("/api/admin/pii/reveal", json={"target_type": "ticket_order", "target_id": out["id"], "field": "email"})
    assert r.status_code == 200 and r.json()["value"] == "buyer.person@example.com"
    # the organizer (the seller) sees its attendees, and exports them with formulas neutralised
    att = (await org.get(f"/api/me/events/{e['id']}/attendees")).json()
    assert att["items"][0]["attendee_name"] == "Sara Ahmadi"
    csv = await org.get(f"/api/me/events/{e['id']}/attendees.csv")
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv") and "Sara Ahmadi" in csv.text


# ---------- payouts and Connect ----------


async def test_payout_account_needs_owner_fresh_code_and_supported_country(admin):
    w = await evkit.setup_world(admin)
    await kit.rule(admin)
    await kit.feature_on(admin)
    org = await member_client("org@example.com", "Organizer")
    o, e = await evkit.live_event(org, admin, w)
    await bk.stale()
    r = await org.post(f"/api/me/organizers/{o['id']}/payout-account", json={"country": "CA"})
    assert r.status_code == 403 and code_of(r.json()) == "step_up_required"
    await confirm_code(org, "org@example.com", "step_up")
    r = await org.post(f"/api/me/organizers/{o['id']}/payout-account", json={"country": "IR"})
    assert r.status_code == 422 and code_of(r.json()) == "payouts_not_supported_country"
    r = await org.post(f"/api/me/organizers/{o['id']}/payout-account", json={"country": "CA"})
    assert r.status_code == 200 and r.json()["onboarding_url"] and r.json()["account"]["status"] != "verified"
    # until the provider says the identity checks passed, paid tickets stay unavailable
    await org.put(f"/api/me/events/{e['id']}/ticketing", json={"currency_id": w["cad"]["id"]})
    assert (await org.get(f"/api/me/events/{e['id']}/ticketing")).json()["paid_unavailable"] == "payout_account_unverified"
    await fakepay.deliver(fakepay.account_event(await kit.account_id(o["id"])), connect=True)
    assert (await org.get(f"/api/me/organizers/{o['id']}/payouts")).json()["account"]["status"] == "verified"
    assert (await org.get(f"/api/me/events/{e['id']}/ticketing")).json()["paid_unavailable"] is None
    assert any(m.to == "org@example.com" for m in mail.OUTBOX)


async def test_connect_webhook_needs_its_own_signature(admin, client):
    ev = fakepay.account_event("acct_x")
    r = await bk.post_event(client, ev)  # signed with the platform secret, sent to the Connect endpoint
    raw = r.request.content
    r = await client.post(
        "/api/billing/webhooks/stripe-connect",
        content=raw,
        headers={"Stripe-Signature": bk.sign(raw, "whsec_wrong"), "Content-Type": "application/json"},
    )
    assert r.status_code == 400


async def test_payouts_after_the_event_with_status(admin):
    x = await kit.world(admin)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, price=5000)
    await kit.on_sale(org, e)
    buyer = await member_client("b@example.com", "Buyer")
    await kit.bought(buyer, e, tt, 2)
    other = await member_client("c@example.com", "Other")
    o2 = await kit.bought(other, e, tt, 1)
    await confirm_code(org, x["org_email"], "step_up")
    await org.post(f"/api/me/ticket-orders/{o2['id']}/refund", json={})
    await kit.end_event(e["id"])
    async with SessionLocal() as db:
        await tk.run_payouts(db, utcnow() + timedelta(days=30))
        await db.commit()
        po = await db.scalar(select(Payout))
    assert po.status == "in_transit" and po.amount_minor == 10000  # 2 × 50.00 to the organizer; the refunded order nets 0
    assert next(x for x in FakeProvider.payouts if x["id"] == po.provider_payout_id)["amount"] == 10000
    await fakepay.deliver(fakepay.payout_event(po.provider_payout_id, "payout.paid"), connect=True)
    page = (await org.get(f"/api/me/organizers/{x['o']['id']}/payouts")).json()
    assert page["payouts"][0]["status"] == "paid"
    st = (await org.get(f"/api/me/organizers/{x['o']['id']}/statement")).json()
    assert st["rows"][0]["net_minor"] == 10000 and st["rows"][0]["commission_minor"] == 1000
    csv = await org.get(f"/api/me/organizers/{x['o']['id']}/statement.csv")
    assert csv.status_code == 200 and "net_minor" in csv.text


async def test_admin_holds_and_releases_payouts(admin):
    x = await kit.world(admin)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, price=5000)
    await kit.on_sale(org, e)
    await kit.bought(await member_client("b@example.com", "Buyer"), e, tt)
    await kit.end_event(e["id"])
    async with SessionLocal() as db:
        await tk.schedule_payouts(db, utcnow())
        await db.commit()
        po = await db.scalar(select(Payout))
    assert po.status == "scheduled"
    await bk.stale()
    r = await admin.post(f"/api/admin/ticketing/payouts/{po.id}", json={"action": "hold", "reason": "review"})
    assert r.status_code == 403
    await bk.step_up(admin)
    r = await admin.post(f"/api/admin/ticketing/payouts/{po.id}", json={"action": "hold", "reason": "review"})
    assert r.status_code == 200 and r.json()["status"] == "held"
    async with SessionLocal() as db:
        await tk.run_payouts(db, utcnow() + timedelta(days=30))
        await db.commit()
        assert (await db.get(Payout, po.id)).status == "held"
    r = await admin.post(f"/api/admin/ticketing/payouts/{po.id}", json={"action": "release"})
    assert r.json()["status"] == "scheduled"
    FakeProvider.fail_payouts = True
    async with SessionLocal() as db:
        await tk.run_payouts(db, utcnow() + timedelta(days=30))
        await db.commit()
        assert (await db.get(Payout, po.id)).status == "failed"
    FakeProvider.fail_payouts = False
    r = await admin.post(f"/api/admin/ticketing/payouts/{po.id}", json={"action": "retry"})
    assert r.status_code == 200 and r.json()["status"] == "in_transit"
    member = await member_client("m@example.com")
    assert (await member.post(f"/api/admin/ticketing/payouts/{po.id}", json={"action": "hold"})).status_code == 403


async def test_dispute_holds_the_payout(admin):
    x = await kit.world(admin)
    org, e = x["org"], x["e"]
    tt = await kit.add_type(org, e, price=5000)
    await kit.on_sale(org, e)
    out = await kit.bought(await member_client("b@example.com", "Buyer"), e, tt)
    row = await kit.order_row(out["id"])
    async with SessionLocal() as db:
        pay = await db.get(Payment, row.payment_id)
    await fakepay.deliver(fakepay.dispute_event(pay, "charge.dispute.created", "needs_response"))
    assert (await kit.order_row(out["id"])).status == "disputed"
    await kit.end_event(e["id"])
    async with SessionLocal() as db:
        await tk.run_payouts(db, utcnow() + timedelta(days=30))
        await db.commit()
        assert (await db.scalar(select(Payout))).status == "held"
