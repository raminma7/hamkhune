"""Helpers for the ticketing tests (Phase 7). Every commission rule, price, ticket type and code here is test data created
through the API with the fake payment provider; nothing like it is seeded."""

import uuid
from datetime import timedelta

from sqlalchemy import select, update

from app.core.db import SessionLocal
from app.models import Event, PayoutAccount, TicketOrder
from app.models.base import utcnow
from app.services import fakepay
from tests import billkit as bk
from tests import evkit
from tests.conftest import confirm_code, member_client


async def rule(admin, *, percent: str = "10", fixed_minor: int = 0, scope: str = "global", enabled: bool = True, **extra) -> dict:
    body = {"scope": scope, "percent": percent, "fixed_minor": fixed_minor, "enabled": enabled, **extra}
    r = await admin.post("/api/admin/ticketing/rules", json=body)
    if r.status_code == 403 and r.json()["detail"]["code"] == "step_up_required":
        await bk.step_up(admin)
        r = await admin.post("/api/admin/ticketing/rules", json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def feature_on(admin) -> None:
    r = await admin.put("/api/admin/features/ticketing", json={"enabled": True})
    assert r.status_code == 200, r.text


async def account_id(organizer_id) -> str:
    async with SessionLocal() as db:
        a = await db.get(PayoutAccount, uuid.UUID(str(organizer_id)))
        return a.provider_account_id


async def payout_account(org, email: str, o: dict, *, country: str = "CA", verified: bool = True) -> dict:
    await confirm_code(org, email, "step_up")
    r = await org.post(f"/api/me/organizers/{o['id']}/payout-account", json={"country": country})
    assert r.status_code == 200, r.text
    if verified:
        await fakepay.deliver(fakepay.account_event(await account_id(o["id"])), connect=True)
    return r.json()


async def world(admin, *, organizer_email: str = "org@example.com", paid: bool = True, percent: str = "10") -> dict:
    """Ticketing ready: a commission rule, the feature on, an organizer with a verified payout account, a live event
    in Toronto priced in CAD."""
    w = await evkit.setup_world(admin)
    await rule(admin, percent=percent)
    await feature_on(admin)
    org = await member_client(organizer_email, "Organizer")
    o, e = await evkit.live_event(org, admin, w)
    if paid:
        await payout_account(org, organizer_email, o)
    r = await org.put(f"/api/me/events/{e['id']}/ticketing", json={"currency_id": w["cad"]["id"]})
    assert r.status_code == 200, r.text
    return {"w": w, "org": org, "org_email": organizer_email, "o": o, "e": e}


async def add_type(org, e: dict, *, price: int = 5000, quantity: int = 100, name: str = "General", **extra) -> dict:
    body = {"name_en": name, "name_fa": "عمومی", "price_minor": price, "quantity": quantity, **extra}
    r = await org.post(f"/api/me/events/{e['id']}/ticket-types", json=body)
    assert r.status_code == 201, r.text
    return next(t for t in r.json()["types"] if t["name_en"] == name)


async def on_sale(org, e: dict, **extra) -> dict:
    r = await org.put(f"/api/me/events/{e['id']}/ticketing", json={"on_sale": True, **extra})
    assert r.status_code == 200, r.text
    return r.json()


async def order(c, e: dict, tt: dict, qty: int = 1, *, key: str | None = None, code: str | None = None, names=None):
    body = {"items": [{"ticket_type_id": tt["id"], "quantity": qty, "names": names or []}], "idempotency_key": key or uuid.uuid4().hex}
    if code:
        body["discount_code"] = code
    return await c.post(f"/api/events/{e['id']}/tickets/orders", json=body)


async def pay(order_out: dict, outcome: str = "pay") -> list[dict]:
    async with SessionLocal() as db:
        o = await db.get(TicketOrder, uuid.UUID(str(order_out["id"])))
        pid = o.payment_id
    return await bk.complete(pid, outcome)


async def bought(c, e: dict, tt: dict, qty: int = 1, **kw) -> dict:
    r = await order(c, e, tt, qty, **kw)
    assert r.status_code == 200, r.text
    out = r.json()["order"]
    if out["status"] == "reserved":
        await pay(out)
    r = await c.get(f"/api/me/tickets/orders/{out['id']}")
    assert r.status_code == 200, r.text
    return r.json()


async def end_event(event_id, *, days_ago: int = 10) -> None:
    async with SessionLocal() as db:
        when = utcnow() - timedelta(days=days_ago)
        await db.execute(
            update(Event).where(Event.id == uuid.UUID(str(event_id))).values(starts_at=when, ends_at=when + timedelta(hours=3))
        )
        await db.commit()


async def order_row(order_id) -> TicketOrder:
    async with SessionLocal() as db:
        return await db.scalar(select(TicketOrder).where(TicketOrder.id == uuid.UUID(str(order_id))))
