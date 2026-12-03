"""Native ticketing (Phase 7): the event page's tickets, buying them, the buyer's tickets and requests, and the
organizer's side (ticket settings and types, discount codes, sales, attendees, check-in, refunds, payouts and
statements).

Buyers see only their own orders and tickets; organizers only their own events (anyone else gets 404). Actions that
move money (refunds, the payout account) need the organizer's owner and a fresh emailed code.
"""

import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import Db, Principal, client_ip, require
from app.core.errors import ApiError, not_found
from app.models import (
    CheckIn,
    Currency,
    Event,
    Organizer,
    Payout,
    Ticket,
    TicketDiscount,
    TicketOrder,
    TicketRequest,
    TicketType,
    User,
)
from app.models.base import utcnow
from app.services import billing
from app.services import events as ev
from app.services import ticketing as tk
from app.services.audit import audit
from app.services.mfa import is_fresh
from app.services.notifications import send_outgoing
from app.services.payments import CONNECT_COUNTRIES, ProviderError, account_flags, currency_supported, provider

router = APIRouter(tags=["tickets"])
public = APIRouter(tags=["tickets"])

RL_ORDER = "30/600"
RL_SCAN = "600/600"


def fresh(p: Principal) -> None:
    if p.session is None or not is_fresh(p.session):
        raise ApiError(403, "step_up_required", "Confirm it's you with a new code.")


def _audit(db, request: Request, p: Principal, action: str, target_type: str, target_id, **data) -> None:
    audit(db, action, actor_id=p.user.id, target_type=target_type, target_id=target_id, ip=client_ip(request), **data)


async def _public_event(db, event_id: uuid.UUID) -> Event:
    e = await db.get(Event, event_id)
    if e is None or not await ev.event_public(db, e):
        raise not_found("Event")
    return e


# ---------- the event page ----------


@public.get("/events/{event_id}/tickets")
async def event_tickets(event_id: uuid.UUID, db: Db):
    e = await _public_event(db, event_id)
    return await tk.public_offer(db, e)


class ItemIn(BaseModel):
    ticket_type_id: uuid.UUID
    quantity: int = Field(ge=1, le=100)
    names: list[Annotated[str, Field(max_length=120)]] = Field(default_factory=list, max_length=100)


class QuoteIn(BaseModel):
    items: list[ItemIn] = Field(min_length=1, max_length=20)
    discount_code: str | None = Field(default=None, max_length=40)


class OrderIn(QuoteIn):
    # The browser makes one key per purchase attempt; sending it again (a double click, a retry after a lost
    # answer) returns the same order instead of a second one.
    idempotency_key: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_\-]+$")


@router.post("/events/{event_id}/tickets/quote")
async def quote(event_id: uuid.UUID, body: QuoteIn, db: Db, p: Principal = require()):
    """The price, fee and tax before buying (nothing is held)."""
    e = await _public_event(db, event_id)
    t = await tk.settings_of(db, e.id)
    if t is None or not t.on_sale or not await tk.feature_on(db, e):
        raise ApiError(409, "tickets_not_on_sale", "Tickets for this event aren't on sale.")
    types = {x.id: x for x in await tk.types_of(db, e.id)}
    dc = await tk.discount_for(db, e, body.discount_code)
    lines = []
    for i in body.items:
        tt = types.get(i.ticket_type_id)
        if tt is None or not tt.enabled:
            raise not_found("Ticket type")
        lines.append(tk.Line(tt, i.quantity, tt.price_minor, tk.unit_discount(dc, tt), []))
    if dc is not None and not any(ln.unit_discount for ln in lines):
        raise ApiError(422, "discount_not_applicable", "This code can't be used for these tickets.", field="discount_code")
    rule = rate = None
    if any(ln.unit - ln.unit_discount > 0 for ln in lines):
        block = await tk.paid_unavailable(db, e, t)
        if block:
            raise ApiError(409, block, "Paid tickets can't be sold for this event yet.")
        country, region = await tk.event_country(db, e)
        rule = await tk.commission_rule(db, e.organizer_id, country.id if country else None, t.currency_id)
        rate = await billing.tax_rate_for(db, country, region)
    cur = await db.get(Currency, t.currency_id) if t.currency_id else None
    return tk.price(lines, rule, rate, t.fee_payer) | {
        "currency": cur.code if cur else None,
        "minor_units": cur.minor_units if cur else 2,
        "tax": billing.tax_out(rate) if rate else None,
        "fee_payer": t.fee_payer,
    }


@router.post("/events/{event_id}/tickets/orders")
async def buy(event_id: uuid.UUID, body: OrderIn, request: Request, db: Db, p: Principal = require()):
    """Holds the tickets and opens the provider's checkout (or issues free tickets at once)."""
    e = await _public_event(db, event_id)
    await ratelimit.hit(f"tickets:{p.user.id}", RL_ORDER)
    await tk.expire_holds(db)
    items = [tk.ItemIn(i.ticket_type_id, i.quantity, i.names) for i in body.items]
    order, created = await tk.reserve(db, e, p.user, items, body.discount_code, body.idempotency_key, p.user.locale)
    out = []
    if created and order.status == "paid":
        out = await tk.confirmation(db, order)
    await db.commit()
    await send_outgoing(out)
    checkout_url = None
    if order.status == "reserved":
        pay = await tk.start_checkout(db, order, p.user)
        await db.commit()
        checkout_url = pay.checkout_url
    return {"order": await tk.order_out(db, order, qr=True), "checkout_url": checkout_url, "created": created}


# ---------- the buyer's tickets ----------


async def _own_order(db, order_id: uuid.UUID, p: Principal) -> TicketOrder:
    order = await db.get(TicketOrder, order_id)
    if order is None or order.buyer_id != p.user.id:
        raise not_found("Order")
    return order


@router.get("/me/tickets")
async def my_tickets(db: Db, p: Principal = require()):
    """Every order with its tickets (newest first): the personal ticket history."""
    rows = (
        (
            await db.execute(
                select(TicketOrder)
                .where(TicketOrder.buyer_id == p.user.id, TicketOrder.status.not_in(("expired", "canceled")))
                .order_by(TicketOrder.created_at.desc())
                .limit(200)
            )
        )
        .scalars()
        .all()
    )
    return {"items": [await tk.order_out(db, o) for o in rows]}


@router.get("/me/tickets/orders/{order_id}")
async def my_order(order_id: uuid.UUID, db: Db, p: Principal = require()):
    order = await _own_order(db, order_id, p)
    return await tk.order_out(db, order, qr=True)


@router.post("/me/tickets/orders/{order_id}/checkout")
async def resume_checkout(order_id: uuid.UUID, db: Db, p: Principal = require()):
    order = await _own_order(db, order_id, p)
    if order.status != "reserved" or (order.expires_at and order.expires_at <= utcnow()):
        raise ApiError(409, "order_not_payable", "This order can't be paid now.")
    pay = await tk.start_checkout(db, order, p.user)
    await db.commit()
    return {"checkout_url": pay.checkout_url}


@router.post("/me/tickets/orders/{order_id}/release")
async def release_hold(order_id: uuid.UUID, db: Db, p: Principal = require()):
    """The buyer gives up an unpaid order: its tickets go back on sale."""
    await _own_order(db, order_id, p)
    order = await tk.lock_order(db, order_id)
    if order.status == "reserved":
        await tk._release(db, order, "canceled")
        await db.commit()
    return await tk.order_out(db, order)


@router.get("/me/tickets/{ticket_id}")
async def my_ticket(ticket_id: uuid.UUID, db: Db, p: Principal = require()):
    """One ticket with its QR (the printable ticket page)."""
    t = await db.get(Ticket, ticket_id)
    if t is None or t.owner_id != p.user.id:
        raise not_found("Ticket")
    order = await db.get(TicketOrder, t.order_id)
    return await tk.ticket_out(db, t, qr=True) | {"order": await tk.order_out(db, order, tickets=False)}


class RequestIn(BaseModel):
    ticket_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    reason: str = Field(default="", max_length=1000)


@router.post("/me/tickets/orders/{order_id}/requests")
async def ask(order_id: uuid.UUID, body: RequestIn, request: Request, db: Db, p: Principal = require()):
    """Cancel free tickets (at once) or ask the organizer for a refund."""
    await _own_order(db, order_id, p)
    await ratelimit.hit(f"ticket-requests:{p.user.id}", "10/3600")
    order = await tk.lock_order(db, order_id)
    req, out = await tk.open_request(db, order, p.user, body.ticket_ids, body.reason.strip())
    await db.commit()
    await send_outgoing(out)
    return await tk.order_out(db, order, qr=True) | {"request_id": req.id if req else None}


# ---------- organizer: settings, types and codes ----------


class SettingsIn(BaseModel):
    on_sale: bool | None = None
    currency_id: uuid.UUID | None = None
    capacity: int | None = Field(default=None, ge=1, le=1_000_000)
    clear_capacity: bool = False
    fee_payer: Literal["buyer", "organizer"] | None = None
    refund_policy: Literal["none", "until"] | None = None
    refund_days: int | None = Field(default=None, ge=0, le=365)
    attendee_names: bool | None = None


async def _settings_out(db, e: Event, o: Organizer, role: str) -> dict:
    t = await tk.settings_of(db, e.id)
    cur = await db.get(Currency, t.currency_id) if t and t.currency_id else None
    now = utcnow()
    discounts = list(
        (await db.execute(select(TicketDiscount).where(TicketDiscount.event_id == e.id).order_by(TicketDiscount.created_at))).scalars()
    )
    acct = await tk.payout_account(db, o.id)
    on = await tk.feature_on(db, e)
    country, _ = await tk.event_country(db, e)
    rule = await tk.commission_rule(db, o.id, country.id if country else None, t.currency_id) if t and t.currency_id else None
    return {
        "role": role,
        "available": on,
        "settings": {
            "on_sale": bool(t and t.on_sale),
            "currency": {"id": cur.id, "code": cur.code, "minor_units": cur.minor_units} if cur else None,
            "capacity": t.capacity if t else None,
            "event_capacity": e.capacity,
            "fee_payer": t.fee_payer if t else "buyer",
            "refund_policy": t.refund_policy if t else "none",
            "refund_days": t.refund_days if t else 0,
            "attendee_names": bool(t and t.attendee_names),
            "sold": t.sold if t else 0,
            "reserved": t.reserved if t else 0,
        },
        "types": [tk.type_out(x, cur, now, full=True) for x in await tk.types_of(db, e.id)],
        "discounts": [_discount_out(d) for d in discounts],
        "payout_account": tk.account_out(acct),
        "paid_unavailable": await tk.paid_unavailable(db, e, t) if on else "ticketing_unavailable",
        "commission": tk.rule_out(rule) if rule else None,
    }


def _discount_out(d: TicketDiscount) -> dict:
    return {
        "id": d.id,
        "code": d.code,
        "kind": d.kind,
        "percent": str(d.percent) if d.percent is not None else None,
        "amount_minor": d.amount_minor,
        "ticket_type_ids": d.ticket_type_ids,
        "max_uses": d.max_uses,
        "used": d.used,
        "starts_at": d.starts_at,
        "ends_at": d.ends_at,
        "enabled": d.enabled,
    }


@router.get("/me/events/{event_id}/ticketing")
async def get_ticketing(event_id: uuid.UUID, db: Db, p: Principal = require()):
    e, o, role = await ev.managed_event(db, event_id, p)
    return await _settings_out(db, e, o, role)


@router.put("/me/events/{event_id}/ticketing")
async def put_ticketing(event_id: uuid.UUID, body: SettingsIn, request: Request, db: Db, p: Principal = require()):
    e, o, role = await ev.managed_event(db, event_id, p)
    t = await tk.settings_of(db, e.id, lock=True) or await tk.ensure_settings(db, e)
    changes = body.model_dump(exclude_unset=True)
    if body.currency_id is not None and body.currency_id != t.currency_id:
        if t.sold or t.reserved:
            raise ApiError(409, "currency_locked", "The currency can't change after tickets were sold.", field="currency_id")
        cur = await db.get(Currency, body.currency_id)
        if cur is None or not cur.enabled:
            raise ApiError(422, "invalid_input", "Choose an enabled currency.", field="currency_id")
        if not currency_supported(cur.code):
            raise ApiError(422, "currency_not_supported_by_provider", "This currency can't be charged yet.", field="currency_id")
        t.currency_id = cur.id
    if body.clear_capacity:
        t.capacity = None
    elif body.capacity is not None:
        if body.capacity < t.sold + t.reserved:
            raise ApiError(422, "capacity_below_sold", "The capacity can't be lower than the tickets already sold.", field="capacity")
        t.capacity = body.capacity
    for k in ("fee_payer", "refund_policy", "refund_days", "attendee_names"):
        v = getattr(body, k)
        if v is not None:
            setattr(t, k, v)
    if body.on_sale is not None:
        if body.on_sale:
            if not await tk.feature_on(db, e):
                raise ApiError(409, "ticketing_unavailable", "Selling tickets here isn't available yet.")
            if e.status != "published" or e.schedule_status in ("cancelled", "postponed") or e.phase == "past":
                raise ApiError(409, "event_not_sellable", "Publish the event (and keep it on its date) to sell tickets.")
            types = [x for x in await tk.types_of(db, e.id) if x.enabled]
            if not types:
                raise ApiError(409, "no_ticket_types", "Add a ticket type first.")
            if any(x.price_minor > 0 for x in types):
                block = await tk.paid_unavailable(db, e, t)
                if block:
                    raise ApiError(409, block, "Paid tickets can't be sold for this event yet.")
        t.on_sale = body.on_sale
        e.native_ticketing = body.on_sale
    _audit(db, request, p, "ticketing.settings_changed", "event", e.id, **{k: str(v) for k, v in changes.items()})
    await db.commit()
    return await _settings_out(db, e, o, role)


class TypeIn(BaseModel):
    name_en: str = Field(default="", max_length=120)
    name_fa: str = Field(default="", max_length=120)
    description_en: str = Field(default="", max_length=500)
    description_fa: str = Field(default="", max_length=500)
    badge: Literal["none", "early_bird", "vip"] = "none"
    price_minor: int = Field(ge=0, le=10**12)
    quantity: int = Field(ge=1, le=1_000_000)
    sales_start: datetime | None = None
    sales_end: datetime | None = None
    min_per_order: int = Field(default=1, ge=1, le=100)
    max_per_order: int = Field(default=10, ge=1, le=100)
    max_per_buyer: int | None = Field(default=None, ge=1, le=1000)
    enabled: bool = True
    sort_order: int = Field(default=0, ge=0, le=10_000)

    @field_validator("name_en", "name_fa", "description_en", "description_fa")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class TypePatch(BaseModel):
    name_en: str | None = Field(default=None, max_length=120)
    name_fa: str | None = Field(default=None, max_length=120)
    description_en: str | None = Field(default=None, max_length=500)
    description_fa: str | None = Field(default=None, max_length=500)
    badge: Literal["none", "early_bird", "vip"] | None = None
    price_minor: int | None = Field(default=None, ge=0, le=10**12)
    quantity: int | None = Field(default=None, ge=1, le=1_000_000)
    sales_start: datetime | None = None
    sales_end: datetime | None = None
    min_per_order: int | None = Field(default=None, ge=1, le=100)
    max_per_order: int | None = Field(default=None, ge=1, le=100)
    max_per_buyer: int | None = Field(default=None, ge=1, le=1000)
    enabled: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=10_000)


def _check_type(tt: TicketType) -> None:
    if not (tt.name_en or tt.name_fa):
        raise ApiError(422, "name_required", "Give the ticket a name in at least one language.", field="name_en")
    if tt.min_per_order > tt.max_per_order:
        raise ApiError(422, "invalid_input", "The minimum can't be more than the maximum.", field="min_per_order")
    if tt.sales_start and tt.sales_end and tt.sales_end <= tt.sales_start:
        raise ApiError(422, "invalid_input", "Sales must end after they start.", field="sales_end")
    if tt.quantity < (tt.sold or 0) + (tt.reserved or 0):
        raise ApiError(422, "quantity_below_sold", "The quantity can't be lower than the tickets already sold.", field="quantity")


async def _type(db, type_id: uuid.UUID, p: Principal) -> tuple[TicketType, Event, Organizer, str]:
    tt = await db.get(TicketType, type_id)
    if tt is None:
        raise not_found("Ticket type")
    e, o, role = await ev.managed_event(db, tt.event_id, p)
    return tt, e, o, role


@router.post("/me/events/{event_id}/ticket-types", status_code=201)
async def add_type(event_id: uuid.UUID, body: TypeIn, request: Request, db: Db, p: Principal = require()):
    e, o, role = await ev.managed_event(db, event_id, p)
    t = await tk.ensure_settings(db, e)
    if body.price_minor > 0 and t.currency_id is None:
        raise ApiError(422, "currency_missing", "Choose the currency for this event's tickets first.", field="price_minor")
    tt = TicketType(event_id=e.id, sold=0, reserved=0, **body.model_dump())
    _check_type(tt)
    db.add(tt)
    await db.flush()
    _audit(db, request, p, "ticketing.type_created", "event", e.id, ticket_type=tt.id, price_minor=tt.price_minor, quantity=tt.quantity)
    await db.commit()
    return await _settings_out(db, e, o, role)


@router.patch("/me/ticket-types/{type_id}")
async def edit_type(type_id: uuid.UUID, body: TypePatch, request: Request, db: Db, p: Principal = require()):
    tt0, e, o, role = await _type(db, type_id, p)
    await tk.settings_of(db, e.id, lock=True)
    tt = await db.scalar(select(TicketType).where(TicketType.id == tt0.id).with_for_update())
    changes = body.model_dump(exclude_unset=True)
    if "price_minor" in changes and changes["price_minor"] and changes["price_minor"] > 0:
        t = await tk.settings_of(db, e.id)
        if t is None or t.currency_id is None:
            raise ApiError(422, "currency_missing", "Choose the currency for this event's tickets first.", field="price_minor")
    for k, v in changes.items():
        if k in ("name_en", "name_fa", "description_en", "description_fa") and v is not None:
            v = v.strip()
        setattr(tt, k, v)
    _check_type(tt)
    _audit(db, request, p, "ticketing.type_changed", "event", e.id, ticket_type=tt.id, **{k: str(v) for k, v in changes.items()})
    await db.commit()
    return await _settings_out(db, e, o, role)


@router.delete("/me/ticket-types/{type_id}")
async def delete_type(type_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    tt, e, o, role = await _type(db, type_id, p)
    used = await db.scalar(select(func.count()).select_from(Ticket).where(Ticket.ticket_type_id == tt.id))
    if used or tt.sold or tt.reserved:
        raise ApiError(409, "ticket_type_in_use", "Tickets of this type exist; switch it off instead.")
    from app.models import TicketOrderItem  # noqa: PLC0415

    if await db.scalar(select(TicketOrderItem.id).where(TicketOrderItem.ticket_type_id == tt.id).limit(1)):
        raise ApiError(409, "ticket_type_in_use", "Orders include this type; switch it off instead.")
    await db.delete(tt)
    _audit(db, request, p, "ticketing.type_deleted", "event", e.id, ticket_type=type_id)
    await db.commit()
    return await _settings_out(db, e, o, role)


class DiscountIn(BaseModel):
    code: str = Field(min_length=3, max_length=40)
    kind: Literal["percent", "fixed"]
    percent: Decimal | None = Field(default=None, gt=0, le=100)
    amount_minor: int | None = Field(default=None, gt=0, le=10**12)
    ticket_type_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    max_uses: int | None = Field(default=None, ge=1, le=1_000_000)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    enabled: bool = False


class DiscountPatch(BaseModel):
    enabled: bool | None = None
    max_uses: int | None = Field(default=None, ge=1, le=1_000_000)
    starts_at: datetime | None = None
    ends_at: datetime | None = None


@router.post("/me/events/{event_id}/ticket-discounts", status_code=201)
async def add_discount(event_id: uuid.UUID, body: DiscountIn, request: Request, db: Db, p: Principal = require()):
    e, o, role = await ev.managed_event(db, event_id, p)
    code = tk.norm_code(body.code)
    if not code.replace("-", "").isalnum():
        raise ApiError(422, "invalid_input", "Use letters, digits and dashes.", field="code")
    if (body.kind == "percent") != (body.percent is not None) or (body.kind == "fixed") != (body.amount_minor is not None):
        raise ApiError(
            422, "invalid_input", "Give a percentage or an amount.", field="percent" if body.kind == "percent" else "amount_minor"
        )
    if body.starts_at and body.ends_at and body.ends_at <= body.starts_at:
        raise ApiError(422, "invalid_input", "The code must end after it starts.", field="ends_at")
    ids = {x.id for x in await tk.types_of(db, e.id)}
    if any(i not in ids for i in body.ticket_type_ids):
        raise ApiError(422, "invalid_input", "Choose this event's ticket types.", field="ticket_type_ids")
    if await db.scalar(select(TicketDiscount.id).where(TicketDiscount.event_id == e.id, TicketDiscount.code == code)):
        raise ApiError(409, "discount_exists", "This event already has that code.", field="code")
    d = TicketDiscount(
        event_id=e.id,
        code=code,
        kind=body.kind,
        percent=body.percent,
        amount_minor=body.amount_minor,
        ticket_type_ids=[str(i) for i in body.ticket_type_ids],
        max_uses=body.max_uses,
        starts_at=body.starts_at,
        ends_at=body.ends_at,
        enabled=body.enabled,
        created_by=p.user.id,
    )
    db.add(d)
    await db.flush()
    _audit(db, request, p, "ticketing.discount_created", "event", e.id, code=code, kind=body.kind)
    await db.commit()
    return await _settings_out(db, e, o, role)


async def _discount(db, discount_id: uuid.UUID, p: Principal):
    d = await db.get(TicketDiscount, discount_id)
    if d is None:
        raise not_found("Discount")
    e, o, role = await ev.managed_event(db, d.event_id, p)
    return d, e, o, role


@router.patch("/me/ticket-discounts/{discount_id}")
async def edit_discount(discount_id: uuid.UUID, body: DiscountPatch, request: Request, db: Db, p: Principal = require()):
    d, e, o, role = await _discount(db, discount_id, p)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(d, k, v)
    _audit(db, request, p, "ticketing.discount_changed", "event", e.id, code=d.code, enabled=d.enabled)
    await db.commit()
    return await _settings_out(db, e, o, role)


@router.delete("/me/ticket-discounts/{discount_id}")
async def delete_discount(discount_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    d, e, o, role = await _discount(db, discount_id, p)
    if d.used or await db.scalar(select(TicketOrder.id).where(TicketOrder.discount_id == d.id).limit(1)):
        raise ApiError(409, "discount_in_use", "This code was used; switch it off instead.")
    await db.delete(d)
    _audit(db, request, p, "ticketing.discount_deleted", "event", e.id, code=d.code)
    await db.commit()
    return await _settings_out(db, e, o, role)


# ---------- organizer: sales, attendees, orders, check-in ----------


@router.get("/me/events/{event_id}/ticketing/sales")
async def event_sales(event_id: uuid.UUID, db: Db, p: Principal = require()):
    e, _, _ = await ev.managed_event(db, event_id, p)
    return await tk.sales(db, e)


@router.get("/me/events/{event_id}/attendees")
async def event_attendees(
    event_id: uuid.UUID,
    db: Db,
    p: Principal = require(),
    q: Annotated[str, Query(max_length=100)] = "",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
):
    e, _, _ = await ev.managed_event(db, event_id, p)
    size = 100
    rows = await tk.attendees(db, e, q=q, limit=size, offset=(page - 1) * size)
    total = await db.scalar(select(func.count()).select_from(Ticket).where(Ticket.event_id == e.id))
    return {"items": rows, "total": total or 0, "page": page, "size": size}


ATTENDEE_COLUMNS = [
    ("code", "code"),
    ("order", "order"),
    ("ticket_type_en", "type_en"),
    ("ticket_type_fa", "type_fa"),
    ("attendee_name", "attendee_name"),
    ("buyer_name", "buyer_name"),
    ("buyer_email", "buyer_email"),
    ("status", "status"),
    ("checked_in_at", "checked_in_at"),
    ("paid_at", "paid_at"),
]


@router.get("/me/events/{event_id}/attendees.csv")
async def export_attendees(event_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    e, _, _ = await ev.managed_event(db, event_id, p)
    rows = await tk.attendees(db, e, limit=100_000)
    for r in rows:
        r["type_en"], r["type_fa"] = r["type"]["name_en"], r["type"]["name_fa"]
    _audit(db, request, p, "ticketing.attendees_exported", "event", e.id, rows=len(rows))
    await db.commit()
    body = "﻿" + tk.csv_text(rows, ATTENDEE_COLUMNS)  # a BOM, so spreadsheets read Persian names correctly
    return Response(
        body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="attendees-{e.slug}.csv"'},
    )


@router.get("/me/events/{event_id}/ticket-orders")
async def event_orders(event_id: uuid.UUID, db: Db, p: Principal = require(), status: str | None = None):
    e, _, _ = await ev.managed_event(db, event_id, p)
    q = select(TicketOrder).where(TicketOrder.event_id == e.id, TicketOrder.status.not_in(("expired", "canceled")))
    if status:
        q = q.where(TicketOrder.status == status)
    rows = (await db.execute(q.order_by(TicketOrder.created_at.desc()).limit(300))).scalars().all()
    out = []
    for o in rows:
        buyer = await db.get(User, o.buyer_id) if o.buyer_id else None
        out.append(
            await tk.order_out(db, o, tickets=True) | {"buyer": {"name": buyer.display_name, "email": buyer.email} if buyer else None}
        )
    requests = (
        (await db.execute(select(TicketRequest).where(TicketRequest.event_id == e.id).order_by(TicketRequest.created_at.desc()).limit(200)))
        .scalars()
        .all()
    )
    return {"items": out, "requests": [await _request_out(db, r) for r in requests]}


async def _request_out(db, r: TicketRequest) -> dict:
    order = await db.get(TicketOrder, r.order_id)
    buyer = await db.get(User, r.requester_id) if r.requester_id else None
    return {
        "id": r.id,
        "order_id": r.order_id,
        "order": order.number if order else None,
        "kind": r.kind,
        "ticket_ids": r.ticket_ids,
        "reason": r.reason,
        "status": r.status,
        "amount_minor": r.amount_minor,
        "note": r.note,
        "buyer": buyer.display_name if buyer else "",
        "created_at": r.created_at,
        "decided_at": r.decided_at,
    }


class DecideIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=1000)


@router.post("/me/ticket-requests/{request_id}/decide")
async def decide(request_id: uuid.UUID, body: DecideIn, request: Request, db: Db, p: Principal = require()):
    """The organizer's owner approves (refunds) or declines a refund request, with a fresh code."""
    r = await db.get(TicketRequest, request_id)
    if r is None:
        raise not_found("Request")
    e, o, _ = await ev.managed_event(db, r.event_id, p)
    await ev.managed_organizer(db, o.id, p, owner_only=True)
    if body.approve:
        fresh(p)
    out = await tk.decide_request(db, r, body.approve, body.note.strip(), p.user.id)
    await db.commit()
    await send_outgoing(out)
    return await _request_out(db, r)


class RefundIn(BaseModel):
    ticket_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    include_fee: bool = True
    note: str = Field(default="", max_length=500)


@router.post("/me/ticket-orders/{order_id}/refund")
async def organizer_refund(order_id: uuid.UUID, body: RefundIn, request: Request, db: Db, p: Principal = require()):
    """The organizer refunds (or cancels) tickets of an order on its own initiative."""
    order0 = await db.get(TicketOrder, order_id)
    if order0 is None:
        raise not_found("Order")
    e, o, _ = await ev.managed_event(db, order0.event_id, p)
    await ev.managed_organizer(db, o.id, p, owner_only=True)
    fresh(p)
    order = await tk.lock_order(db, order_id)
    out = await tk.refund_order(
        db, order, body.ticket_ids or None, reason="organizer", note=body.note, actor_id=p.user.id, include_fee=body.include_fee
    )
    await db.commit()
    await send_outgoing(out)
    return await tk.order_out(db, order)


class ScanIn(BaseModel):
    code: str = Field(min_length=1, max_length=120)
    method: Literal["camera", "typed"] = "camera"


@router.post("/me/events/{event_id}/checkin")
async def scan(event_id: uuid.UUID, body: ScanIn, db: Db, p: Principal = require()):
    e, _, _ = await ev.managed_event(db, event_id, p)
    await ratelimit.hit(f"scan:{p.user.id}", RL_SCAN)
    out = await tk.check_in(db, e, body.code, body.method, p.user)
    await db.commit()
    t = await tk.settings_of(db, e.id)
    checked = await db.scalar(select(func.count()).select_from(Ticket).where(Ticket.event_id == e.id, Ticket.checked_in_at.is_not(None)))
    return out | {"checked_in": checked or 0, "sold": t.sold if t else 0}


@router.post("/me/events/{event_id}/checkin/{ticket_id}/undo")
async def undo_scan(event_id: uuid.UUID, ticket_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    e, _, _ = await ev.managed_event(db, event_id, p)
    await tk.undo_check_in(db, e, ticket_id, p.user)
    _audit(db, request, p, "ticketing.checkin_undone", "event", e.id, ticket=ticket_id)
    await db.commit()
    return {"ok": True}


@router.get("/me/events/{event_id}/checkins")
async def scan_history(event_id: uuid.UUID, db: Db, p: Principal = require()):
    e, _, _ = await ev.managed_event(db, event_id, p)
    rows = (await db.execute(select(CheckIn).where(CheckIn.event_id == e.id).order_by(CheckIn.at.desc()).limit(300))).scalars().all()
    names: dict = {}
    out = []
    for c in rows:
        if c.scanned_by and c.scanned_by not in names:
            u = await db.get(User, c.scanned_by)
            names[c.scanned_by] = u.display_name if u else ""
        out.append(
            {
                "id": c.id,
                "code": tk.display_code(c.code) if len(c.code) == tk.CODE_LEN else c.code,
                "result": c.result,
                "method": c.method,
                "by": names.get(c.scanned_by, ""),
                "at": c.at,
                "ticket_id": c.ticket_id,
            }
        )
    return {"items": out}


# ---------- organizer: payouts and statements ----------


class AccountIn(BaseModel):
    country: str = Field(min_length=2, max_length=2)


async def _payouts_out(db, o: Organizer, role: str) -> dict:
    acct = await tk.payout_account(db, o.id)
    rows = (
        (await db.execute(select(Payout).where(Payout.organizer_id == o.id).order_by(Payout.available_on.desc()).limit(200)))
        .scalars()
        .all()
    )
    items = []
    for po in rows:
        cur = await db.get(Currency, po.currency_id)
        items.append(tk.payout_out(po, cur, await db.get(Event, po.event_id)))
    return {
        "role": role,
        "configured": provider().connect_ready,
        "countries": sorted(CONNECT_COUNTRIES),
        "account": tk.account_out(acct),
        "payouts": items,
    }


def _back(locale: str, organizer_id: uuid.UUID) -> str:
    return f"{get_settings().app_url.rstrip('/')}/{locale}/account/organizers/{organizer_id}/payouts"


@router.get("/me/organizers/{organizer_id}/payouts")
async def organizer_payouts(organizer_id: uuid.UUID, db: Db, p: Principal = require()):
    o, role = await ev.managed_organizer(db, organizer_id, p)
    return await _payouts_out(db, o, role)


@router.post("/me/organizers/{organizer_id}/payout-account")
async def open_payout_account(organizer_id: uuid.UUID, body: AccountIn, request: Request, db: Db, p: Principal = require()):
    """Opens the organizer's account at the provider (owner, fresh code) and returns its identity-check page."""
    o, role = await ev.managed_organizer(db, organizer_id, p, owner_only=True)
    fresh(p)
    a = await tk.open_account(db, o, body.country, p.user)
    await db.commit()
    back = _back(p.user.locale, o.id)
    url = await provider().account_link(a.provider_account_id, refresh_url=back, return_url=back)
    return await _payouts_out(db, o, role) | {"onboarding_url": url}


@router.post("/me/organizers/{organizer_id}/payout-account/link")
async def payout_account_link(organizer_id: uuid.UUID, db: Db, p: Principal = require()):
    """A fresh link to the provider's identity and bank pages (or its dashboard once verified)."""
    o, _ = await ev.managed_organizer(db, organizer_id, p, owner_only=True)
    a = await tk.payout_account(db, o.id)
    if a is None:
        raise not_found("Payout account")
    back = _back(p.user.locale, o.id)
    if a.details_submitted and a.charges_enabled:
        return {"url": await provider().login_link(a.provider_account_id)}
    return {"url": await provider().account_link(a.provider_account_id, refresh_url=back, return_url=back)}


@router.post("/me/organizers/{organizer_id}/payout-account/refresh")
async def payout_account_refresh(organizer_id: uuid.UUID, db: Db, p: Principal = require()):
    """Asks the provider for the account's state now (after coming back from its pages)."""
    o, role = await ev.managed_organizer(db, organizer_id, p)
    a = await tk.payout_account(db, o.id)
    if a is None:
        raise not_found("Payout account")
    try:
        for k, v in account_flags(await provider().get_account(a.provider_account_id)).items():
            setattr(a, k, v)
    except ProviderError:
        pass
    await db.commit()
    return await _payouts_out(db, o, role)


def _period(start: date | None, end: date | None) -> tuple[datetime | None, datetime | None]:
    from datetime import UTC  # noqa: PLC0415

    s = datetime.combine(start, time.min, UTC) if start else None
    e = datetime.combine(end, time.min, UTC) + timedelta(days=1) if end else None
    return s, e


@router.get("/me/organizers/{organizer_id}/statement")
async def organizer_statement(
    organizer_id: uuid.UUID, db: Db, p: Principal = require(), start: date | None = None, end: date | None = None
):
    o, _ = await ev.managed_organizer(db, organizer_id, p, owner_only=True)
    return await tk.statement(db, o.id, *_period(start, end))


STATEMENT_COLUMNS = [
    ("event", "event"),
    ("currency", "currency"),
    ("orders", "orders"),
    ("tickets_minor", "tickets_minor"),
    ("fees_minor", "fees_minor"),
    ("tax_minor", "tax_minor"),
    ("gross_minor", "gross_minor"),
    ("commission_minor", "commission_minor"),
    ("refunded_minor", "refunded_minor"),
    ("net_minor", "net_minor"),
    ("payout_status", "payout_status"),
    ("payout_amount_minor", "payout_amount_minor"),
]


@router.get("/me/organizers/{organizer_id}/statement.csv")
async def organizer_statement_csv(
    organizer_id: uuid.UUID, request: Request, db: Db, p: Principal = require(), start: date | None = None, end: date | None = None
):
    o, _ = await ev.managed_organizer(db, organizer_id, p, owner_only=True)
    st = await tk.statement(db, o.id, *_period(start, end))
    for r in st["rows"]:
        r["payout_status"] = (r["payout"] or {}).get("status", "")
        r["payout_amount_minor"] = (r["payout"] or {}).get("amount_minor", "")
    _audit(db, request, p, "ticketing.statement_exported", "organizer", o.id)
    await db.commit()
    return Response(
        "﻿" + tk.csv_text(st["rows"], STATEMENT_COLUMNS),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="statement-{o.slug}.csv"'},
    )


@router.get("/me/organizers/{organizer_id}/ticket-events")
async def organizer_ticket_events(organizer_id: uuid.UUID, db: Db, p: Principal = require()):
    """The organizer's events that sell tickets here, with their sales at a glance (the ticket sales dashboard)."""
    from app.models import EventTicketing  # noqa: PLC0415

    o, _ = await ev.managed_organizer(db, organizer_id, p)
    rows = (
        await db.execute(
            select(Event, EventTicketing)
            .join(EventTicketing, EventTicketing.event_id == Event.id)
            .where(Event.organizer_id == o.id)
            .order_by(Event.starts_at.desc().nulls_last())
            .limit(200)
        )
    ).all()
    out = []
    for e, t in rows:
        cur = await db.get(Currency, t.currency_id) if t.currency_id else None
        gross = await db.scalar(
            select(func.coalesce(func.sum(TicketOrder.total_minor - TicketOrder.refunded_minor), 0)).where(
                TicketOrder.event_id == e.id, TicketOrder.status.in_(tk.LIVE + ("refunded",))
            )
        )
        out.append(
            {
                "id": e.id,
                "title": e.title,
                "starts_at": e.starts_at,
                "timezone": e.timezone,
                "on_sale": t.on_sale,
                "sold": t.sold,
                "reserved": t.reserved,
                "capacity": tk.capacity_of(e, t),
                "currency": cur.code if cur else None,
                "minor_units": cur.minor_units if cur else 2,
                "gross_minor": int(gross or 0),
                "schedule_status": e.schedule_status,
            }
        )
    return {"items": out}
