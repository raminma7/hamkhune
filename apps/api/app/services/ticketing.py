"""Native ticketing (Phase 7): selling tickets for events, issuing signed tickets, checking people in, refunds,
the platform's commission and the organizers' payouts.

Rules:
- Nothing sells until the platform's `ticketing` feature is on, which needs a provider that can pay organizers (Stripe
  Connect) and at least one enabled commission rule (`billing.ready`). Paid tickets also need the organizer's payout
  account to be verified by the provider (`charges_enabled`) in a country Connect supports; free tickets don't.
- Every ticket needs a signed-in, confirmed account (owner's decision): ownership, history and per-buyer limits.
- Stock is changed only while holding row locks, always in the same order: the event's `event_ticketing` row, then its
  ticket types by id. `sold + reserved` never passes a type's quantity, nor the event's capacity. A checkout holds its
  tickets for `ticketing.hold_minutes`; an expired hold is released by the hourly job (or when its checkout expires).
- A repeated request with the same idempotency key returns the same order (a unique key per buyer).
- Tickets are issued only after the provider's signed webhook confirms the payment (or at once for free orders).
- The organizer is the seller (owner's decision): the receipt is in the organizer's name; payments are Stripe
  destination charges to the organizer's connected account with the platform's commission as the application fee.
- Payouts are manual: the organizer's share is paid out `ticketing.payout_delay_days` after the event ends.
- A cancelled event refunds every order in full (fees too). Other refunds follow the event's policy and the organizer's
  decision; `ticketing.refund_fee_on_request` decides whether the buyer's fee comes back too.
"""

import base64
import csv
import hashlib
import hmac
import io
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError, not_found
from app.models import (
    CheckIn,
    CommissionRule,
    Country,
    Currency,
    Event,
    EventTicketing,
    Invoice,
    Organizer,
    Payment,
    Payout,
    PayoutAccount,
    Refund,
    Ticket,
    TicketDiscount,
    TicketOrder,
    TicketOrderItem,
    TicketRequest,
    TicketType,
    User,
)
from app.models.base import utcnow
from app.services import billing
from app.services.audit import audit
from app.services.notifications import Outgoing, notify
from app.services.payments import CONNECT_COUNTRIES, CheckoutLine, ProviderError, account_flags, currency_supported, provider
from app.services.registry import get_setting, is_enabled

LIVE = ("paid", "partially_refunded", "disputed")  # orders whose tickets may be valid
BADGES = ("none", "early_bird", "vip")
FEE_PAYERS = ("buyer", "organizer")
POLICIES = ("none", "until")
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L
CODE_LEN = 10
QR_PREFIX = "HK1"
TICKETS_LINK = "/account/tickets"


def _round(x: Decimal) -> int:
    return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))


# ---------- codes and the signed QR ----------


def new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))


def _qr_key() -> bytes:
    # A key of its own, derived from the server secret (HK_SECRET_KEY), so a QR signature reveals nothing else.
    return hmac.new(get_settings().secret_key.encode(), b"hamkhuneh-ticket-qr-v1", hashlib.sha256).digest()


def qr_sig(code: str) -> str:
    mac = hmac.new(_qr_key(), code.encode(), hashlib.sha256).digest()
    return base64.b32encode(mac).decode().rstrip("=")[:12]


def qr_payload(code: str) -> str:
    """What the ticket's QR holds: no personal data, only the code and its signature."""
    return f"{QR_PREFIX}:{code}:{qr_sig(code)}"


def display_code(code: str) -> str:
    return f"{code[:5]}-{code[5:]}"


def parse_scan(raw: str) -> tuple[str | None, bool]:
    """(code, signed): a QR payload must carry a valid signature; a typed code is accepted as typed (dashes, spaces and
    lower case ignored) and checked against the event's tickets. Returns (None, False) for anything else."""
    text = (raw or "").strip()
    if text.upper().startswith(QR_PREFIX + ":"):
        parts = text.split(":")
        if len(parts) != 3:
            return None, False
        code, sig = parts[1].upper(), parts[2].upper()
        if not re.fullmatch(f"[{CODE_ALPHABET}]{{{CODE_LEN}}}", code) or not hmac.compare_digest(qr_sig(code), sig):
            return None, False
        return code, True
    code = re.sub(r"[\s\-]", "", text).upper()
    if not re.fullmatch(f"[{CODE_ALPHABET}]{{{CODE_LEN}}}", code):
        return None, False
    return code, False


def order_number() -> str:
    return "T" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(9))


# ---------- money out ----------


def money(amount: int, cur: Currency | None) -> dict:
    return {"amount_minor": amount, "currency": cur.code if cur else None, "minor_units": cur.minor_units if cur else 2}


# ---------- settings and availability ----------


async def settings_of(db: AsyncSession, event_id: uuid.UUID, *, lock: bool = False) -> EventTicketing | None:
    q = select(EventTicketing).where(EventTicketing.event_id == event_id)
    if lock:
        q = q.with_for_update()
    return await db.scalar(q)


async def ensure_settings(db: AsyncSession, e: Event) -> EventTicketing:
    t = await settings_of(db, e.id)
    if t is None:
        t = EventTicketing(
            event_id=e.id, sold=0, reserved=0, on_sale=False, fee_payer="buyer", refund_policy="none", refund_days=0, attendee_names=False
        )
        db.add(t)
        await db.flush()
    return t


async def event_country(db: AsyncSession, e: Event) -> tuple[Country | None, uuid.UUID | None]:
    return await billing.event_place(db, e)


async def feature_on(db: AsyncSession, e: Event) -> bool:
    country, _ = await event_country(db, e)
    return await is_enabled(db, "ticketing", country.code if country else None)


async def payout_account(db: AsyncSession, organizer_id: uuid.UUID) -> PayoutAccount | None:
    return await db.get(PayoutAccount, organizer_id)


async def paid_unavailable(db: AsyncSession, e: Event, t: EventTicketing | None) -> str | None:
    """Why paid tickets can't be sold for this event (a stable code), or None when they can."""
    if not provider().connect_ready:
        return "payments_not_configured"
    acct = await payout_account(db, e.organizer_id)
    if acct is None:
        return "payout_account_missing"
    if acct.country_code not in CONNECT_COUNTRIES:
        return "payouts_not_supported_country"
    if not acct.charges_enabled:
        return "payout_account_unverified"
    if t is None or t.currency_id is None:
        return "currency_missing"
    cur = await db.get(Currency, t.currency_id)
    if cur is None or not cur.enabled or not currency_supported(cur.code):
        return "currency_not_supported_by_provider"
    country, _ = await event_country(db, e)
    if await commission_rule(db, e.organizer_id, country.id if country else None, t.currency_id) is None:
        return "commission_not_configured"
    return None


def capacity_of(e: Event, t: EventTicketing) -> int | None:
    return t.capacity if t.capacity is not None else e.capacity


def type_state(tt: TicketType, now: datetime) -> str:
    if not tt.enabled:
        return "off"
    if tt.sales_start and tt.sales_start > now:
        return "not_started"
    if tt.sales_end and tt.sales_end <= now:
        return "ended"
    if tt.sold + tt.reserved >= tt.quantity:
        return "sold_out"
    return "on_sale"


async def types_of(db: AsyncSession, event_id: uuid.UUID, *, lock: bool = False) -> list[TicketType]:
    q = select(TicketType).where(TicketType.event_id == event_id).order_by(TicketType.sort_order, TicketType.created_at, TicketType.id)
    if lock:
        q = select(TicketType).where(TicketType.event_id == event_id).order_by(TicketType.id).with_for_update()
    return list((await db.execute(q)).scalars())


def type_out(tt: TicketType, cur: Currency | None, now: datetime, *, full: bool = False) -> dict:
    out = {
        "id": tt.id,
        "name_en": tt.name_en,
        "name_fa": tt.name_fa,
        "description_en": tt.description_en,
        "description_fa": tt.description_fa,
        "badge": tt.badge,
        "price": money(tt.price_minor, cur),
        "free": tt.price_minor == 0,
        "state": type_state(tt, now),
        "remaining": max(tt.quantity - tt.sold - tt.reserved, 0),
        "sales_start": tt.sales_start,
        "sales_end": tt.sales_end,
        "min_per_order": tt.min_per_order,
        "max_per_order": tt.max_per_order,
        "max_per_buyer": tt.max_per_buyer,
    }
    if full:
        out |= {"quantity": tt.quantity, "sold": tt.sold, "reserved": tt.reserved, "enabled": tt.enabled, "sort_order": tt.sort_order}
    return out


async def public_offer(db: AsyncSession, e: Event) -> dict:
    """What the event page shows: whether tickets can be bought here, and the ticket types."""
    t = await settings_of(db, e.id)
    on = await feature_on(db, e)
    if t is None or not t.on_sale or not on:
        return {"available": False, "reason": "not_on_sale" if on else "ticketing_unavailable", "types": []}
    cur = await db.get(Currency, t.currency_id) if t.currency_id else None
    now = utcnow()
    types = [tt for tt in await types_of(db, e.id) if tt.enabled]
    paid_block = await paid_unavailable(db, e, t)
    cap = capacity_of(e, t)
    cap_left = None if cap is None else max(cap - t.sold - t.reserved, 0)
    items = []
    for tt in types:
        x = type_out(tt, cur, now)
        if tt.price_minor > 0 and paid_block:
            x["state"] = "unavailable"
        if cap_left is not None:
            x["remaining"] = min(x["remaining"], cap_left)
            if cap_left == 0 and x["state"] == "on_sale":
                x["state"] = "sold_out"
        items.append(x)
    selling = [x for x in items if x["state"] in ("on_sale", "sold_out", "not_started")]
    closed = e.schedule_status in ("cancelled", "postponed") or e.phase == "past"
    sold_out = bool(selling) and all(x["state"] == "sold_out" for x in selling)
    country, region = await event_country(db, e)
    rate = await billing.tax_rate_for(db, country, region)
    return {
        "available": not closed and any(x["state"] == "on_sale" for x in items),
        "reason": "event_closed" if closed else ("sold_out" if sold_out else None),
        "sold_out": sold_out,
        "types": items,
        "currency": cur.code if cur else None,
        "fee_payer": t.fee_payer,
        "refund_policy": t.refund_policy,
        "refund_days": t.refund_days,
        "attendee_names": t.attendee_names,
        "max_per_order": int(await get_setting(db, "ticketing.max_per_order")),
        "hold_minutes": int(await get_setting(db, "ticketing.hold_minutes")),
        "tax": billing.tax_out(rate),
        "paid_unavailable": paid_block,
    }


# ---------- commission ----------


async def commission_rule(db: AsyncSession, organizer_id, country_id, currency_id) -> CommissionRule | None:
    """The most specific enabled rule: the organizer's, then the country's, then everywhere's; within a scope a rule
    for this currency wins over one without a currency. A rule with a currency applies only to that currency."""
    rows = list((await db.execute(select(CommissionRule).where(CommissionRule.enabled))).scalars())
    best, best_rank = None, None
    for r in rows:
        if r.currency_id is not None and r.currency_id != currency_id:
            continue
        if r.scope == "organizer" and r.organizer_id == organizer_id:
            rank = 3
        elif r.scope == "country" and country_id is not None and r.country_id == country_id:
            rank = 2
        elif r.scope == "global":
            rank = 1
        else:
            continue
        key = (rank, 1 if r.currency_id else 0, r.created_at)
        if best_rank is None or key > best_rank:
            best, best_rank = r, key
    return best


def rule_out(r: CommissionRule | None) -> dict:
    if r is None:
        return {}
    return {"id": str(r.id), "scope": r.scope, "percent": str(r.percent), "fixed_minor": r.fixed_minor}


@dataclass
class Line:
    tt: TicketType
    qty: int
    unit: int
    unit_discount: int
    names: list[str]


def price(lines: list[Line], rule: CommissionRule | None, rate, fee_payer: str) -> dict:
    """The order's amounts in minor units. Tax applies to the ticket prices (after the discount); the platform's fee is
    the commission: a percentage of the ticket prices without tax plus a fixed amount per paid ticket."""
    subtotal = sum(ln.unit * ln.qty for ln in lines)
    discount = sum(ln.unit_discount * ln.qty for ln in lines)
    net = subtotal - discount
    tax = 0
    with_tax = net
    if rate is not None and net > 0:
        pct = Decimal(rate.percent)
        if rate.inclusive:
            tax = _round(Decimal(net) * pct / (100 + pct))
        else:
            tax = _round(Decimal(net) * pct / 100)
            with_tax = net + tax
    commission = 0
    if net > 0 and rule is not None:
        base = net - (tax if rate is not None and rate.inclusive else 0)
        paid_tickets = sum(ln.qty for ln in lines if ln.unit - ln.unit_discount > 0)
        commission = _round(Decimal(base) * Decimal(rule.percent) / 100) + int(rule.fixed_minor or 0) * paid_tickets
    fee = commission if fee_payer == "buyer" else 0
    total = with_tax + fee
    commission = min(commission, total)
    return {
        "subtotal_minor": subtotal,
        "discount_minor": discount,
        "tax_minor": tax,
        "fee_minor": fee,
        "total_minor": total,
        "commission_minor": commission,
        "organizer_net_minor": total - commission,
    }


# ---------- discount codes ----------


def norm_code(code: str | None) -> str:
    return re.sub(r"\s+", "", code or "").upper()


async def discount_for(db: AsyncSession, e: Event, raw: str | None, *, lock: bool = False) -> TicketDiscount | None:
    code = norm_code(raw)
    if not code:
        return None
    q = select(TicketDiscount).where(TicketDiscount.event_id == e.id, TicketDiscount.code == code)
    if lock:
        q = q.with_for_update()
    dc = await db.scalar(q)
    now = utcnow()
    if dc is None or not dc.enabled or (dc.starts_at and dc.starts_at > now) or (dc.ends_at and dc.ends_at <= now):
        raise ApiError(422, "discount_invalid", "This code isn't valid.", field="discount_code")
    return dc


def unit_discount(dc: TicketDiscount | None, tt: TicketType) -> int:
    if dc is None or tt.price_minor <= 0:
        return 0
    if dc.ticket_type_ids and str(tt.id) not in dc.ticket_type_ids:
        return 0
    if dc.kind == "percent":
        return min(_round(Decimal(tt.price_minor) * Decimal(dc.percent) / 100), tt.price_minor)
    return min(int(dc.amount_minor or 0), tt.price_minor)


# ---------- orders ----------


@dataclass
class ItemIn:
    ticket_type_id: uuid.UUID
    quantity: int
    names: list[str]


async def _bought(db: AsyncSession, buyer_id: uuid.UUID, type_id: uuid.UUID) -> int:
    """Tickets of this type the buyer holds or has on hold."""
    valid = await db.scalar(
        select(func.count())
        .select_from(Ticket)
        .where(Ticket.owner_id == buyer_id, Ticket.ticket_type_id == type_id, Ticket.status == "valid")
    )
    held = await db.scalar(
        select(func.coalesce(func.sum(TicketOrderItem.quantity), 0))
        .join(TicketOrder, TicketOrder.id == TicketOrderItem.order_id)
        .where(TicketOrder.buyer_id == buyer_id, TicketOrder.status == "reserved", TicketOrderItem.ticket_type_id == type_id)
    )
    return int(valid or 0) + int(held or 0)


async def order_by_key(db: AsyncSession, buyer_id: uuid.UUID, key: str) -> TicketOrder | None:
    return await db.scalar(select(TicketOrder).where(TicketOrder.buyer_id == buyer_id, TicketOrder.idempotency_key == key))


async def _items(db: AsyncSession, order_id: uuid.UUID) -> list[TicketOrderItem]:
    return list((await db.execute(select(TicketOrderItem).where(TicketOrderItem.order_id == order_id))).scalars())


async def reserve(
    db: AsyncSession, e: Event, user: User, items: list[ItemIn], code: str | None, key: str, locale: str
) -> tuple[TicketOrder, bool]:
    """Holds the tickets (or issues them at once when the order is free). Returns (order, created). Call `commit()`
    afterwards; paid orders then need `start_checkout()`."""
    have = await order_by_key(db, user.id, key)
    if have is not None:
        return have, False
    if not await feature_on(db, e):
        raise ApiError(409, "ticketing_unavailable", "Tickets can't be bought here yet.")
    o = await db.get(Organizer, e.organizer_id)
    from app.services import events as ev  # noqa: PLC0415

    if not await ev.event_public(db, e, o):
        raise not_found("Event")
    t = await settings_of(db, e.id, lock=True)  # 1. the event's row: serializes every stock change of this event
    have = await order_by_key(db, user.id, key)  # the same request may have finished while we waited for the lock
    if have is not None:
        return have, False
    if t is None or not t.on_sale:
        raise ApiError(409, "tickets_not_on_sale", "Tickets for this event aren't on sale.")
    end = ev.ends(e, int(await get_setting(db, "events.default_duration_hours")))
    if e.schedule_status in ("cancelled", "postponed") or e.phase == "past" or (end is not None and end <= utcnow()):
        raise ApiError(409, "event_closed", "Tickets for this event can't be bought any more.")
    if not items or any(i.quantity < 1 for i in items) or len({i.ticket_type_id for i in items}) != len(items):
        raise ApiError(422, "invalid_input", "Choose at least one ticket.", field="items")
    total_qty = sum(i.quantity for i in items)
    if total_qty > int(await get_setting(db, "ticketing.max_per_order")):
        raise ApiError(422, "too_many_tickets", "That's more tickets than one order allows.", field="items")
    # A buyer's earlier holds for this event are released first (a new attempt replaces them).
    for old in (
        await db.execute(
            select(TicketOrder).where(TicketOrder.buyer_id == user.id, TicketOrder.event_id == e.id, TicketOrder.status == "reserved")
        )
    ).scalars():
        await _release(db, old, "canceled", t=t, locked=False)
    types = {tt.id: tt for tt in await types_of(db, e.id, lock=True)}  # 2. its ticket types, by id
    dc = await discount_for(db, e, code, lock=True)
    now = utcnow()
    lines: list[Line] = []
    for i in items:
        tt = types.get(i.ticket_type_id)
        if tt is None:
            raise not_found("Ticket type")
        st = type_state(tt, now)
        if st == "sold_out" or tt.sold + tt.reserved + i.quantity > tt.quantity:
            raise ApiError(
                409,
                "sold_out",
                "There aren't enough tickets left.",
                ticket_type_id=str(tt.id),
                remaining=max(tt.quantity - tt.sold - tt.reserved, 0),
            )
        if st != "on_sale":
            raise ApiError(409, "ticket_not_on_sale", "This ticket isn't on sale now.", ticket_type_id=str(tt.id))
        if i.quantity < tt.min_per_order or i.quantity > tt.max_per_order:
            raise ApiError(422, "quantity_not_allowed", "Choose a number of tickets within the limits.", ticket_type_id=str(tt.id))
        if tt.max_per_buyer is not None and await _bought(db, user.id, tt.id) + i.quantity > tt.max_per_buyer:
            raise ApiError(
                409, "buyer_limit_reached", "You've reached the limit for this ticket.", ticket_type_id=str(tt.id), limit=tt.max_per_buyer
            )
        names = [str(n).strip()[:120] for n in (i.names or [])][: i.quantity] if t.attendee_names else []
        lines.append(Line(tt, i.quantity, tt.price_minor, unit_discount(dc, tt), names))
    cap = capacity_of(e, t)
    if cap is not None and t.sold + t.reserved + total_qty > cap:
        raise ApiError(409, "sold_out", "There aren't enough tickets left.", remaining=max(cap - t.sold - t.reserved, 0))
    if dc is not None:
        uses = sum(ln.qty for ln in lines if ln.unit_discount > 0)
        if uses == 0:
            raise ApiError(422, "discount_not_applicable", "This code can't be used for these tickets.", field="discount_code")
        if dc.max_uses is not None and dc.used + uses > dc.max_uses:
            raise ApiError(422, "discount_used_up", "This code has been used up.", field="discount_code")
        dc.used += uses
    paid = any(ln.unit - ln.unit_discount > 0 for ln in lines)
    rule = rate = None
    cur = await db.get(Currency, t.currency_id) if t.currency_id else None
    if paid:
        block = await paid_unavailable(db, e, t)
        if block:
            raise ApiError(409, block, "Paid tickets can't be sold for this event yet.")
        country, region = await event_country(db, e)
        rule = await commission_rule(db, e.organizer_id, country.id if country else None, t.currency_id)
        rate = await billing.tax_rate_for(db, country, region)
    amounts = price(lines, rule, rate, t.fee_payer)
    order = TicketOrder(
        id=uuid.uuid4(),
        number=order_number(),
        event_id=e.id,
        organizer_id=e.organizer_id,
        buyer_id=user.id,
        idempotency_key=key,
        status="reserved",
        currency_id=cur.id if cur else None,
        fee_payer=t.fee_payer,
        commission_rule=rule_out(rule),
        tax=billing.tax_out(rate) if amounts["tax_minor"] else None,
        discount_id=dc.id if dc else None,
        locale=locale,
        **amounts,
    )
    db.add(order)
    try:
        await db.flush()
    except IntegrityError:  # the same key raced past the check (another server): the first order wins
        await db.rollback()
        have = await order_by_key(db, user.id, key)
        if have is None:
            raise
        return have, False
    for ln in lines:
        db.add(
            TicketOrderItem(
                order_id=order.id,
                ticket_type_id=ln.tt.id,
                quantity=ln.qty,
                unit_price_minor=ln.unit,
                unit_discount_minor=ln.unit_discount,
                names=ln.names,
            )
        )
    if amounts["total_minor"] == 0:
        for ln in lines:
            ln.tt.sold += ln.qty
        t.sold += total_qty
        await db.flush()
        await _issue(db, order)
        order.status, order.paid_at = "paid", utcnow()
        audit(
            db, "ticketing.order_paid", actor_id=user.id, target_type="ticket_order", target_id=order.id, total_minor=0, tickets=total_qty
        )
    else:
        for ln in lines:
            ln.tt.reserved += ln.qty
        t.reserved += total_qty
        hold = int(await get_setting(db, "ticketing.hold_minutes"))
        order.expires_at = utcnow() + timedelta(minutes=hold + 2)
        audit(
            db,
            "ticketing.order_reserved",
            actor_id=user.id,
            target_type="ticket_order",
            target_id=order.id,
            total_minor=order.total_minor,
            tickets=total_qty,
        )
    await db.flush()
    return order, True


async def start_checkout(db: AsyncSession, order: TicketOrder, user: User) -> Payment:
    """The provider's hosted page for a reserved order (reused while it is open). A provider error releases the hold.
    The order's row is locked first, so two requests for the same order open one checkout."""
    order = await lock_order(db, order.id)
    if order.payment_id:
        pay = await db.get(Payment, order.payment_id)
        if pay is not None and pay.status == "pending" and pay.checkout_url:
            return pay
    if order.status != "reserved":
        raise ApiError(409, "order_not_payable", "This order can't be paid now.")
    e = await db.get(Event, order.event_id)
    acct = await payout_account(db, order.organizer_id)
    cur = await db.get(Currency, order.currency_id)
    country, _ = await event_country(db, e)
    pay = Payment(
        id=uuid.uuid4(),
        payer_id=user.id,
        organizer_id=order.organizer_id,
        kind="ticket",
        purpose={"order_id": str(order.id), "event_id": str(e.id)},
        currency_id=cur.id,
        country_id=country.id if country else None,
        subtotal_minor=order.subtotal_minor + order.fee_minor,
        discount_minor=order.discount_minor,
        tax_minor=order.tax_minor,
        total_minor=order.total_minor,
        locale=order.locale,
    )
    pay.idempotency_key = f"ticket-{order.id}"
    db.add(pay)
    await db.flush()
    order.payment_id = pay.id
    lines: list[CheckoutLine] = []
    for it in await _items(db, order.id):
        tt = await db.get(TicketType, it.ticket_type_id)
        label = tt.name_fa if order.locale == "fa" and tt.name_fa else (tt.name_en or tt.name_fa)
        unit = it.unit_price_minor - it.unit_discount_minor
        if unit > 0:
            lines.append(
                CheckoutLine(name=f"{e.title} — {label} × {it.quantity}", product_id="", amount_minor=unit * it.quantity, currency=cur.code)
            )
    if order.tax_minor and order.tax and not order.tax.get("inclusive"):
        lines.append(
            CheckoutLine(
                name=f"{order.tax.get('name_en')} / {order.tax.get('name_fa')}",
                product_id="",
                amount_minor=order.tax_minor,
                currency=cur.code,
            )
        )
    if order.fee_minor:
        lines.append(CheckoutLine(name="Service fee / کارمزد خدمات", product_id="", amount_minor=order.fee_minor, currency=cur.code))
    base = get_settings().app_url.rstrip("/")
    try:
        s = await provider().create_ticket_checkout(
            customer=await billing.customer_for(db, user),
            lines=lines,
            application_fee=order.commission_minor,
            destination=acct.provider_account_id,
            success_url=f"{base}/{order.locale}{TICKETS_LINK}/orders/{order.id}?paid=1",
            cancel_url=f"{base}/{order.locale}/events/{e.slug}",
            metadata={"payment_id": str(pay.id), "kind": "ticket", "order_id": str(order.id)},
            key=pay.idempotency_key,
            locale=order.locale,
            expires_in_minutes=int(await get_setting(db, "ticketing.hold_minutes")),
        )
    except ProviderError:
        await db.rollback()
        fresh = await db.get(TicketOrder, order.id)
        if fresh is not None:
            await _release(db, fresh, "canceled")
            await db.commit()
        raise
    pay.checkout_session_id, pay.checkout_url, pay.checkout_expires_at = s["id"], s["url"], s["expires_at"]
    order.expires_at = max(order.expires_at or s["expires_at"], s["expires_at"] + timedelta(minutes=2))
    audit(db, "billing.checkout_started", actor_id=user.id, target_type="ticket_order", target_id=order.id, payment=pay.id)
    return pay


async def _lock_stock(db: AsyncSession, event_id: uuid.UUID) -> tuple[EventTicketing, dict[uuid.UUID, TicketType]]:
    t = await settings_of(db, event_id, lock=True)
    types = {tt.id: tt for tt in await types_of(db, event_id, lock=True)}
    return t, types


async def _release(db: AsyncSession, order: TicketOrder, status: str, *, t: EventTicketing | None = None, locked: bool = False) -> None:
    """Gives a held order's tickets back to the stock (and its discount uses)."""
    if order.status != "reserved":
        return
    if t is None:
        t, types = await _lock_stock(db, order.event_id)
    else:
        types = {tt.id: tt for tt in await types_of(db, order.event_id, lock=True)}
    n = 0
    uses = 0
    for it in await _items(db, order.id):
        tt = types.get(it.ticket_type_id)
        if tt is not None:
            tt.reserved = max(tt.reserved - it.quantity, 0)
        n += it.quantity
        if it.unit_discount_minor > 0:
            uses += it.quantity
    t.reserved = max(t.reserved - n, 0)
    if order.discount_id and uses:
        await db.execute(
            update(TicketDiscount).where(TicketDiscount.id == order.discount_id).values(used=func.greatest(TicketDiscount.used - uses, 0))
        )
    order.status = status
    order.canceled_at = utcnow()
    if order.payment_id:
        pay = await db.get(Payment, order.payment_id)
        if pay is not None and pay.status == "pending":
            if pay.checkout_session_id:
                await provider().expire_checkout(pay.checkout_session_id)
            pay.status = "canceled"
    await db.flush()


async def _issue(db: AsyncSession, order: TicketOrder) -> list[Ticket]:
    out = []
    for it in await _items(db, order.id):
        for i in range(it.quantity):
            for _ in range(5):
                code = new_code()
                if not await db.scalar(select(Ticket.id).where(Ticket.code == code)):
                    break
            tk = Ticket(
                code=code,
                order_id=order.id,
                event_id=order.event_id,
                ticket_type_id=it.ticket_type_id,
                owner_id=order.buyer_id,
                attendee_name=(it.names[i] if i < len(it.names) else ""),
                price_minor=it.unit_price_minor - it.unit_discount_minor,
            )
            db.add(tk)
            out.append(tk)
    await db.flush()
    return out


async def lock_order(db: AsyncSession, order_id) -> TicketOrder | None:
    q = select(TicketOrder).where(TicketOrder.id == order_id).with_for_update().execution_options(populate_existing=True)
    return await db.scalar(q)


async def paid(db: AsyncSession, pay: Payment) -> list[Outgoing]:
    """The provider confirmed the payment of a ticket order: its held tickets become sold and are issued. A payment
    that arrives after the hold was released takes the tickets again if they are still free; otherwise it is refunded
    in full (never kept without tickets)."""
    oid = (pay.purpose or {}).get("order_id")
    order = await lock_order(db, uuid.UUID(oid)) if oid else None
    if order is None or order.status in LIVE or order.status in ("refunded",):
        return []
    t, types = await _lock_stock(db, order.event_id)
    items = await _items(db, order.id)
    n = sum(it.quantity for it in items)
    if order.status == "reserved":
        for it in items:
            tt = types[it.ticket_type_id]
            tt.reserved = max(tt.reserved - it.quantity, 0)
            tt.sold += it.quantity
        t.reserved = max(t.reserved - n, 0)
        t.sold += n
    else:
        e = await db.get(Event, order.event_id)
        cap = capacity_of(e, t)
        room = all(
            types[it.ticket_type_id].sold + types[it.ticket_type_id].reserved + it.quantity <= types[it.ticket_type_id].quantity
            for it in items
        )
        if cap is not None and t.sold + t.reserved + n > cap:
            room = False
        if not room:
            order.payment_id = pay.id
            order.paid_at = utcnow()
            order.status = "paid"
            audit(db, "ticketing.order_late_refunded", target_type="ticket_order", target_id=order.id, payment=pay.id)
            await receipt(db, order, pay)
            return await refund_order(
                db, order, None, reason="sold_out", note="", actor_id=None, include_fee=True, cancel_free=False, issued=False
            )
        for it in items:
            types[it.ticket_type_id].sold += it.quantity
        t.sold += n
        if order.discount_id:
            uses = sum(it.quantity for it in items if it.unit_discount_minor > 0)
            await db.execute(update(TicketDiscount).where(TicketDiscount.id == order.discount_id).values(used=TicketDiscount.used + uses))
    await db.flush()
    await _issue(db, order)
    order.status, order.paid_at, order.payment_id = "paid", utcnow(), pay.id
    audit(
        db, "ticketing.order_paid", target_type="ticket_order", target_id=order.id, payment=pay.id, total_minor=order.total_minor, tickets=n
    )
    await receipt(db, order, pay)
    return await confirmation(db, order)


async def checkout_closed(db: AsyncSession, pay: Payment, status: str) -> None:
    """The checkout expired or its payment failed: release the held tickets."""
    oid = (pay.purpose or {}).get("order_id")
    order = await lock_order(db, uuid.UUID(oid)) if oid else None
    if order is not None and order.status == "reserved":
        await _release(db, order, "expired" if status == "canceled" else "canceled")


async def expire_holds(db: AsyncSession) -> int:
    """Hourly (and before each order): releases holds whose time is up."""
    rows = (
        (await db.execute(select(TicketOrder.id).where(TicketOrder.status == "reserved", TicketOrder.expires_at <= utcnow())))
        .scalars()
        .all()
    )
    n = 0
    for oid in rows:
        order = await lock_order(db, oid)
        if order is not None and order.status == "reserved":
            await _release(db, order, "expired")
            audit(db, "ticketing.hold_expired", target_type="ticket_order", target_id=order.id)
            n += 1
    return n


# ---------- receipts and notices ----------


async def _seller(db: AsyncSession, org: Organizer) -> dict:
    return {
        "name": org.name,
        "email": org.email,
        "organizer_id": str(org.id),
        "platform": await get_setting(db, "billing.seller_name"),
    }


async def receipt(db: AsyncSession, order: TicketOrder, pay: Payment, *, refund: Refund | None = None, amount: int = 0) -> Invoice | None:
    """The buyer's receipt in the organizer's name (or a credit note for a refund), numbered in the ticket series."""
    if refund is None:
        if order.total_minor <= 0:
            return None
        have = await db.scalar(select(Invoice).where(Invoice.payment_id == pay.id, Invoice.kind == "invoice"))
        if have is not None:
            return have
    cur = await db.get(Currency, order.currency_id)
    e = await db.get(Event, order.event_id)
    org = await db.get(Organizer, order.organizer_id)
    buyer = await db.get(User, order.buyer_id) if order.buyer_id else None
    if refund is None:
        lines = []
        for it in await _items(db, order.id):
            tt = await db.get(TicketType, it.ticket_type_id)
            lines.append(
                {
                    "key": "ticket",
                    "event": e.title,
                    "name_en": tt.name_en,
                    "name_fa": tt.name_fa,
                    "quantity": it.quantity,
                    "unit_minor": it.unit_price_minor,
                    "amount_minor": it.unit_price_minor * it.quantity,
                }
            )
        if order.fee_minor:
            lines.append({"key": "ticket_fee", "name_en": "", "name_fa": "", "amount_minor": order.fee_minor})
        sub, disc, tax, total = order.subtotal_minor + order.fee_minor, order.discount_minor, order.tax_minor, order.total_minor
    else:
        share = Decimal(amount) / Decimal(order.total_minor or 1)
        tax = _round(Decimal(order.tax_minor) * share)
        total = amount
        sub = total - (0 if (order.tax or {}).get("inclusive") or not order.tax else tax)
        disc = 0
        lines = [{"key": "ticket_refund", "event": e.title, "name_en": "", "name_fa": "", "amount_minor": sub}]
    inv = Invoice(
        number=await billing._next_number(db, "ticketing.receipt_prefix"),
        kind="credit_note" if refund else "invoice",
        payment_id=pay.id,
        refund_id=refund.id if refund else None,
        user_id=order.buyer_id,
        seller=await _seller(db, org),
        buyer={"name": buyer.display_name if buyer else "", "email": buyer.email if buyer else "", "order": order.number},
        lines=lines,
        currency_code=cur.code,
        minor_units=cur.minor_units,
        subtotal_minor=sub,
        discount_minor=disc,
        tax_minor=tax,
        total_minor=total,
        tax=order.tax,
        locale=order.locale,
    )
    db.add(inv)
    await db.flush()
    return inv


async def _when(db: AsyncSession, e: Event, lang: str) -> str:
    from app.services.events import when_text  # noqa: PLC0415

    return when_text(e, lang)


async def confirmation(db: AsyncSession, order: TicketOrder) -> list[Outgoing]:
    """The order confirmation with the tickets (in the app and by email)."""
    buyer = await db.get(User, order.buyer_id) if order.buyer_id else None
    if buyer is None:
        return []
    e = await db.get(Event, order.event_id)
    codes = [
        display_code(c)
        for c in (await db.execute(select(Ticket.code).where(Ticket.order_id == order.id).order_by(Ticket.created_at))).scalars()
    ]
    cur = await db.get(Currency, order.currency_id) if order.currency_id else None
    return await notify(
        db,
        buyer,
        "ticket.order_confirmed",
        link=f"{TICKETS_LINK}/orders/{order.id}",
        event=e.title,
        order=order.number,
        count=len(codes),
        email_params={
            "event": e.title,
            "order": order.number,
            "codes": codes,
            "when": await _when(db, e, buyer.locale),
            "venue": ", ".join(x for x in (e.venue_name, e.address) if x),
            "amount": billing.fmt(order.total_minor, cur) if cur and order.total_minor else None,
        },
    )


async def holders(db: AsyncSession, event_id: uuid.UUID) -> list[User]:
    ids = (
        (await db.execute(select(Ticket.owner_id).where(Ticket.event_id == event_id, Ticket.status == "valid").distinct())).scalars().all()
    )
    if not ids:
        return []
    return list((await db.execute(select(User).where(User.id.in_([i for i in ids if i])))).scalars())


async def tell_holders(db: AsyncSession, e: Event, change: str) -> list[Outgoing]:
    """Ticket holders hear about date changes and cancellation whatever their event preferences (it's about tickets
    they bought)."""
    out: list[Outgoing] = []
    kind = "ticket.event_cancelled" if change == "cancelled" else "ticket.event_changed"
    for u in await holders(db, e.id):
        out += await notify(
            db,
            u,
            kind,
            link=TICKETS_LINK,
            event=e.title,
            change=change,
            email_params={"event": e.title, "change": change, "when": await _when(db, e, u.locale)},
        )
    return out


# ---------- refunds and cancellations ----------


def refund_window_open(e: Event, t: EventTicketing | None, now: datetime | None = None) -> bool:
    """Whether the event's policy allows refunds on request now."""
    if t is None or t.refund_policy != "until" or e.starts_at is None:
        return False
    return (now or utcnow()) <= e.starts_at - timedelta(days=t.refund_days)


async def refund_amount(db: AsyncSession, order: TicketOrder, tickets: list[Ticket], include_fee: bool) -> int:
    """The part of the order's total that belongs to these tickets: their share of the ticket prices with tax, and of
    the fee when it is refunded. Refunding every remaining ticket (with the fee) returns exactly what is left."""
    remaining = list((await db.execute(select(Ticket).where(Ticket.order_id == order.id, Ticket.status == "valid"))).scalars())
    left = order.total_minor - order.refunded_minor
    if include_fee and {t.id for t in tickets} >= {t.id for t in remaining}:
        return left
    net = order.subtotal_minor - order.discount_minor
    taxed = net + (0 if (order.tax or {}).get("inclusive") or not order.tax else order.tax_minor)
    part = sum(t.price_minor for t in tickets)
    if net <= 0:
        return 0
    amount = _round(Decimal(taxed) * Decimal(part) / Decimal(net))
    if include_fee and order.fee_minor:
        n_paid = sum(it.quantity for it in await _items(db, order.id) if it.unit_price_minor - it.unit_discount_minor > 0) or 1
        amount += _round(Decimal(order.fee_minor) * Decimal(sum(1 for t in tickets if t.price_minor > 0)) / Decimal(n_paid))
    return min(amount, left)


async def refund_order(
    db: AsyncSession,
    order: TicketOrder,
    ticket_ids: list[uuid.UUID] | None,
    *,
    reason: str,
    note: str,
    actor_id: uuid.UUID | None,
    include_fee: bool,
    cancel_free: bool = True,
    issued: bool = True,
) -> list[Outgoing]:
    """Cancels tickets (all valid ones, or `ticket_ids`) and refunds their share through the provider: the organizer's
    share comes back from its account and the platform's fee in the same proportion. Free tickets are only cancelled.
    The stock they held becomes available again."""
    if order.status not in LIVE:
        raise ApiError(409, "not_refundable", "This order can't be refunded.")
    q = select(Ticket).where(Ticket.order_id == order.id, Ticket.status == "valid")
    if ticket_ids:
        q = q.where(Ticket.id.in_(ticket_ids))
    tickets = list((await db.execute(q.with_for_update())).scalars()) if issued else []
    if ticket_ids and len(tickets) != len(set(ticket_ids)):
        raise ApiError(409, "ticket_not_refundable", "One of these tickets can't be refunded.")
    if issued and not tickets:
        raise ApiError(409, "not_refundable", "This order has no tickets left to refund.")
    pay = await db.get(Payment, order.payment_id) if order.payment_id else None
    amount = order.total_minor - order.refunded_minor if not issued else await refund_amount(db, order, tickets, include_fee)
    out: list[Outgoing] = []
    if amount > 0 and pay is not None:
        if not pay.payment_intent_id:
            raise ApiError(409, "not_refundable", "This payment can't be refunded yet.")
        n = await db.scalar(select(func.count()).select_from(Refund).where(Refund.payment_id == pay.id))
        r = await provider().connected_refund(
            pay.payment_intent_id, amount, key=f"tref-{pay.id}-{n or 0}-{amount}", refund_application_fee=True
        )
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
        commission_back = _round(Decimal(order.commission_minor) * Decimal(amount) / Decimal(order.total_minor or 1))
        order.commission_refunded_minor = min(order.commission_refunded_minor + commission_back, order.commission_minor)
        order.refunded_minor += amount
        pay.refunded_minor += amount
        if pay.status != "disputed":
            pay.status = "refunded" if pay.refunded_minor >= pay.total_minor else "partially_refunded"
        await db.flush()
        await receipt(db, order, pay, refund=row, amount=amount)
    if tickets:
        t, types = await _lock_stock(db, order.event_id)
        for tk in tickets:
            tk.status = "refunded" if tk.price_minor > 0 else "canceled"
            types[tk.ticket_type_id].sold = max(types[tk.ticket_type_id].sold - 1, 0)
        t.sold = max(t.sold - len(tickets), 0)
    left_valid = await db.scalar(select(func.count()).select_from(Ticket).where(Ticket.order_id == order.id, Ticket.status == "valid"))
    if order.status != "disputed":
        if not left_valid:
            order.status = "refunded" if order.refunded_minor > 0 or order.total_minor > 0 else "canceled"
            order.canceled_at = utcnow()
        elif order.refunded_minor:
            order.status = "partially_refunded"
    await db.flush()
    audit(
        db,
        "ticketing.refund_issued" if amount else "ticketing.tickets_canceled",
        actor_id=actor_id,
        target_type="ticket_order",
        target_id=order.id,
        amount_minor=amount,
        tickets=len(tickets),
        reason=reason,
    )
    buyer = await db.get(User, order.buyer_id) if order.buyer_id else None
    if buyer is not None:
        e = await db.get(Event, order.event_id)
        cur = await db.get(Currency, order.currency_id) if order.currency_id else None
        if amount and cur:
            out += await notify(
                db,
                buyer,
                "ticket.refunded",
                link=f"{TICKETS_LINK}/orders/{order.id}",
                event=e.title,
                amount=billing.fmt(amount, cur),
                email_params={"item": e.title, "amount": billing.fmt(amount, cur)},
            )
        elif tickets:
            out += await notify(db, buyer, "ticket.canceled", link=f"{TICKETS_LINK}/orders/{order.id}", event=e.title, count=len(tickets))
    return out


async def cancel_event(db: AsyncSession, e: Event) -> list[Outgoing]:
    """The event was cancelled: every live order is refunded in full (fees included), open holds are released and
    the payouts that haven't started are cancelled."""
    out: list[Outgoing] = []
    for oid in (
        (await db.execute(select(TicketOrder.id).where(TicketOrder.event_id == e.id, TicketOrder.status.in_(LIVE + ("reserved",)))))
        .scalars()
        .all()
    ):
        order = await lock_order(db, oid)
        if order is None:
            continue
        if order.status == "reserved":
            await _release(db, order, "canceled")
            continue
        if order.status == "disputed":
            continue  # the provider decides; its tickets are cancelled if the dispute is lost
        try:
            out += await refund_order(db, order, None, reason="event_cancelled", note="", actor_id=None, include_fee=True)
        except ProviderError:
            audit(db, "ticketing.refund_failed", target_type="ticket_order", target_id=order.id, reason="event_cancelled")
    for po in (
        await db.execute(select(Payout).where(Payout.event_id == e.id, Payout.status.in_(("scheduled", "held", "failed"))))
    ).scalars():
        po.status = "canceled"
    t = await settings_of(db, e.id)
    if t is not None:
        t.on_sale = False
    await db.flush()
    return out


# ---------- requests ----------


async def open_request(
    db: AsyncSession, order: TicketOrder, user: User, ticket_ids: list[uuid.UUID], reason: str
) -> tuple[TicketRequest | None, list[Outgoing]]:
    """A buyer asks to cancel (free tickets: done at once) or for a refund (the organizer decides)."""
    if order.status not in ("paid", "partially_refunded"):
        raise ApiError(409, "not_refundable", "This order can't be cancelled or refunded.")
    e = await db.get(Event, order.event_id)
    if e.phase == "past" or (e.starts_at and e.starts_at <= utcnow()):
        raise ApiError(409, "event_started", "The event has already started.")
    q = select(Ticket).where(Ticket.order_id == order.id, Ticket.status == "valid")
    if ticket_ids:
        q = q.where(Ticket.id.in_(ticket_ids))
    tickets = list((await db.execute(q)).scalars())
    if not tickets or (ticket_ids and len(tickets) != len(set(ticket_ids))):
        raise ApiError(409, "ticket_not_refundable", "One of these tickets can't be cancelled.")
    if any(tk.checked_in_at for tk in tickets):
        raise ApiError(409, "ticket_used", "A ticket that was used can't be cancelled.")
    if all(tk.price_minor == 0 for tk in tickets):
        out = await refund_order(
            db, order, [tk.id for tk in tickets], reason="requested_by_customer", note=reason, actor_id=user.id, include_fee=False
        )
        return None, out
    if await db.scalar(select(TicketRequest.id).where(TicketRequest.order_id == order.id, TicketRequest.status == "open")):
        raise ApiError(409, "request_exists", "You've already asked; the organizer will answer.")
    t = await settings_of(db, e.id)
    if not refund_window_open(e, t):
        # Outside the organizer's policy the buyer can still write to the organizer, who may refund on its own.
        raise ApiError(409, "refund_window_closed", "Refunds for this event aren't available now.")
    include_fee = bool(await get_setting(db, "ticketing.refund_fee_on_request"))
    amount = await refund_amount(db, order, tickets, include_fee)
    req = TicketRequest(
        order_id=order.id,
        event_id=e.id,
        requester_id=user.id,
        kind="refund",
        ticket_ids=[str(tk.id) for tk in tickets] if ticket_ids else [],
        reason=reason,
        amount_minor=amount,
    )
    db.add(req)
    await db.flush()
    audit(
        db,
        "ticketing.refund_requested",
        actor_id=user.id,
        target_type="ticket_order",
        target_id=order.id,
        request=req.id,
        within_policy=refund_window_open(e, t),
    )
    from app.services import events as ev  # noqa: PLC0415

    out = await ev.tell_members(
        db, e.organizer_id, "ticket.request_opened", link=ev.event_link(e.id, "attendees"), event=e.title, order=order.number
    )
    return req, out


async def decide_request(db: AsyncSession, req: TicketRequest, approve: bool, note: str, actor_id: uuid.UUID) -> list[Outgoing]:
    if req.status != "open":
        raise ApiError(409, "request_closed", "This request has been answered.")
    order = await lock_order(db, req.order_id)
    out: list[Outgoing] = []
    if approve:
        include_fee = bool(await get_setting(db, "ticketing.refund_fee_on_request"))
        ids = [uuid.UUID(x) for x in req.ticket_ids] or None
        out += await refund_order(db, order, ids, reason="requested_by_customer", note=note, actor_id=actor_id, include_fee=include_fee)
    req.status = "approved" if approve else "declined"
    req.decided_by, req.decided_at, req.note = actor_id, utcnow(), note
    audit(
        db, "ticketing.request_decided", actor_id=actor_id, target_type="ticket_order", target_id=order.id, request=req.id, approved=approve
    )
    buyer = await db.get(User, req.requester_id) if req.requester_id else None
    if buyer is not None and not approve:
        e = await db.get(Event, req.event_id)
        out += await notify(db, buyer, "ticket.request_declined", link=f"{TICKETS_LINK}/orders/{order.id}", event=e.title, note=note)
    return out


# ---------- check-in ----------


async def check_in(db: AsyncSession, e: Event, raw: str, method: str, user: User) -> dict:
    """Validates a scanned QR or typed code for this event and admits the ticket once. Every attempt is recorded."""
    code, _signed = parse_scan(raw)
    tk = await db.scalar(select(Ticket).where(Ticket.code == code).with_for_update()) if code else None
    result = "ok"
    previous = None
    if tk is None:
        result = "invalid"
    elif tk.event_id != e.id:
        result = "wrong_event"
    elif tk.status != "valid":
        result = "canceled"
    elif tk.checked_in_at is not None:
        result = "duplicate"
        previous = {"at": tk.checked_in_at, "by": str(tk.checked_in_by) if tk.checked_in_by else None}
    else:
        tk.checked_in_at, tk.checked_in_by = utcnow(), user.id
    db.add(
        CheckIn(
            event_id=e.id,
            ticket_id=tk.id if tk and result != "invalid" and result != "wrong_event" else None,
            code=(code or "")[:16],
            result=result,
            method=method,
            scanned_by=user.id,
        )
    )
    await db.flush()
    out: dict = {"result": result, "code": display_code(code) if code else None}
    if tk is not None and result in ("ok", "duplicate", "canceled"):
        tt = await db.get(TicketType, tk.ticket_type_id)
        out["ticket"] = {
            "id": tk.id,
            "type": {"name_en": tt.name_en, "name_fa": tt.name_fa, "badge": tt.badge},
            "attendee_name": tk.attendee_name,
            "checked_in_at": tk.checked_in_at,
            "status": tk.status,
        }
    if previous:
        out["previous"] = previous
    return out


async def undo_check_in(db: AsyncSession, e: Event, ticket_id: uuid.UUID, user: User) -> None:
    tk = await db.scalar(select(Ticket).where(Ticket.id == ticket_id, Ticket.event_id == e.id).with_for_update())
    if tk is None:
        raise not_found("Ticket")
    if tk.checked_in_at is None:
        raise ApiError(409, "not_checked_in", "This ticket hasn't been checked in.")
    tk.checked_in_at, tk.checked_in_by = None, None
    db.add(CheckIn(event_id=e.id, ticket_id=tk.id, code=tk.code, result="undone", method="typed", scanned_by=user.id))


# ---------- organizer views ----------


async def sales(db: AsyncSession, e: Event) -> dict:
    """The event's sales dashboard: per type, totals per currency, check-ins and capacity."""
    t = await settings_of(db, e.id)
    cur = await db.get(Currency, t.currency_id) if t and t.currency_id else None
    now = utcnow()
    types = await types_of(db, e.id)
    checked = dict(
        (
            await db.execute(
                select(Ticket.ticket_type_id, func.count())
                .where(Ticket.event_id == e.id, Ticket.status == "valid", Ticket.checked_in_at.is_not(None))
                .group_by(Ticket.ticket_type_id)
            )
        ).all()
    )
    sums = (
        await db.execute(
            select(
                func.count(),
                func.coalesce(func.sum(TicketOrder.total_minor), 0),
                func.coalesce(func.sum(TicketOrder.refunded_minor), 0),
                func.coalesce(func.sum(TicketOrder.commission_minor - TicketOrder.commission_refunded_minor), 0),
                func.coalesce(func.sum(TicketOrder.fee_minor), 0),
                func.coalesce(func.sum(TicketOrder.tax_minor), 0),
            ).where(TicketOrder.event_id == e.id, TicketOrder.status.in_(LIVE + ("refunded",)))
        )
    ).one()
    days = (
        await db.execute(
            select(func.date(TicketOrder.paid_at), func.count(), func.coalesce(func.sum(TicketOrder.total_minor), 0))
            .where(TicketOrder.event_id == e.id, TicketOrder.paid_at.is_not(None))
            .group_by(func.date(TicketOrder.paid_at))
            .order_by(func.date(TicketOrder.paid_at))
        )
    ).all()
    open_requests = await db.scalar(
        select(func.count()).select_from(TicketRequest).where(TicketRequest.event_id == e.id, TicketRequest.status == "open")
    )
    cap = capacity_of(e, t) if t else e.capacity
    gross, refunded, commission = int(sums[1]), int(sums[2]), int(sums[3])
    return {
        "currency": cur.code if cur else None,
        "minor_units": cur.minor_units if cur else 2,
        "types": [type_out(tt, cur, now, full=True) | {"checked_in": int(checked.get(tt.id, 0))} for tt in types],
        "orders": int(sums[0]),
        "sold": t.sold if t else 0,
        "reserved": t.reserved if t else 0,
        "capacity": cap,
        "checked_in": int(sum(checked.values())),
        "gross_minor": gross,
        "refunded_minor": refunded,
        "commission_minor": commission,
        "fees_minor": int(sums[4]),
        "tax_minor": int(sums[5]),
        "net_minor": gross - refunded - commission,
        "by_day": [{"day": str(d), "orders": int(n), "total_minor": int(v)} for d, n, v in days],
        "open_requests": int(open_requests or 0),
    }


async def attendees(db: AsyncSession, e: Event, *, q: str = "", limit: int = 500, offset: int = 0) -> list[dict]:
    """The organizer's attendee list: the organizer is the seller, so it sees its buyers' names and email addresses."""
    stmt = (
        select(Ticket, TicketOrder, User, TicketType)
        .join(TicketOrder, TicketOrder.id == Ticket.order_id)
        .join(TicketType, TicketType.id == Ticket.ticket_type_id)
        .outerjoin(User, User.id == Ticket.owner_id)
        .where(Ticket.event_id == e.id)
        .order_by(TicketOrder.paid_at, Ticket.created_at)
    )
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            (User.display_name.ilike(like))
            | (User.email.ilike(like))
            | (Ticket.attendee_name.ilike(like))
            | (Ticket.code == norm_code(q).replace("-", ""))
            | (TicketOrder.number == q.strip().upper())
        )
    out = []
    for tk, order, u, tt in (await db.execute(stmt.limit(limit).offset(offset))).all():
        out.append(
            {
                "ticket_id": tk.id,
                "code": display_code(tk.code),
                "order": order.number,
                "order_id": order.id,
                "type": {"id": tt.id, "name_en": tt.name_en, "name_fa": tt.name_fa},
                "attendee_name": tk.attendee_name or (u.display_name if u else ""),
                "buyer_name": u.display_name if u else "",
                "buyer_email": u.email if u else "",
                "status": tk.status,
                "checked_in_at": tk.checked_in_at,
                "price_minor": tk.price_minor,
                "paid_at": order.paid_at,
            }
        )
    return out


def csv_text(rows: list[dict], columns: list[tuple[str, str]]) -> str:
    """CSV with a header row; cells that a spreadsheet would run as a formula are made inert."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([h for h, _ in columns])
    for r in rows:
        cells = []
        for _, k in columns:
            v = r.get(k)
            s = "" if v is None else (v.isoformat() if isinstance(v, datetime) else str(v))
            if s[:1] in ("=", "+", "-", "@", "\t", "\r"):
                s = "'" + s
            cells.append(s)
        w.writerow(cells)
    return buf.getvalue()


async def statement(db: AsyncSession, organizer_id: uuid.UUID, start: datetime | None, end: datetime | None) -> dict:
    """The organizer's financial statement: per event and currency, sales, fees, tax, commission, refunds, net and
    payouts in the period (by payment date)."""
    q = (
        select(
            TicketOrder.event_id,
            TicketOrder.currency_id,
            func.count(),
            func.coalesce(func.sum(TicketOrder.subtotal_minor - TicketOrder.discount_minor), 0),
            func.coalesce(func.sum(TicketOrder.fee_minor), 0),
            func.coalesce(func.sum(TicketOrder.tax_minor), 0),
            func.coalesce(func.sum(TicketOrder.total_minor), 0),
            func.coalesce(func.sum(TicketOrder.commission_minor - TicketOrder.commission_refunded_minor), 0),
            func.coalesce(func.sum(TicketOrder.refunded_minor), 0),
        )
        .where(TicketOrder.organizer_id == organizer_id, TicketOrder.paid_at.is_not(None), TicketOrder.total_minor > 0)
        .group_by(TicketOrder.event_id, TicketOrder.currency_id)
    )
    if start:
        q = q.where(TicketOrder.paid_at >= start)
    if end:
        q = q.where(TicketOrder.paid_at < end)
    rows = []
    totals: dict[str, dict] = {}
    for event_id, currency_id, n, tickets, fees, tax, gross, commission, refunded in (await db.execute(q)).all():
        e = await db.get(Event, event_id)
        cur = await db.get(Currency, currency_id)
        po = await db.scalar(select(Payout).where(Payout.event_id == event_id, Payout.currency_id == currency_id))
        net = int(gross) - int(refunded) - int(commission)
        row = {
            "event_id": event_id,
            "event": e.title if e else "",
            "currency": cur.code,
            "minor_units": cur.minor_units,
            "orders": int(n),
            "tickets_minor": int(tickets),
            "fees_minor": int(fees),
            "tax_minor": int(tax),
            "gross_minor": int(gross),
            "commission_minor": int(commission),
            "refunded_minor": int(refunded),
            "net_minor": net,
            "payout": {"status": po.status, "amount_minor": po.amount_minor, "available_on": po.available_on, "paid_at": po.paid_at}
            if po
            else None,
        }
        rows.append(row)
        tt = totals.setdefault(
            cur.code,
            {
                "currency": cur.code,
                "minor_units": cur.minor_units,
                "gross_minor": 0,
                "commission_minor": 0,
                "refunded_minor": 0,
                "net_minor": 0,
                "paid_out_minor": 0,
            },
        )
        tt["gross_minor"] += int(gross)
        tt["commission_minor"] += int(commission)
        tt["refunded_minor"] += int(refunded)
        tt["net_minor"] += net
        if po and po.status == "paid":
            tt["paid_out_minor"] += po.amount_minor
    return {"rows": rows, "totals": list(totals.values())}


# ---------- payout accounts ----------


def account_out(a: PayoutAccount | None) -> dict | None:
    if a is None:
        return None
    return {
        "country": a.country_code,
        "charges_enabled": a.charges_enabled,
        "payouts_enabled": a.payouts_enabled,
        "details_submitted": a.details_submitted,
        "requirements": a.requirements or [],
        "disabled_reason": a.disabled_reason,
        "status": "verified" if a.charges_enabled and a.payouts_enabled else ("pending" if a.details_submitted else "incomplete"),
    }


async def open_account(db: AsyncSession, o: Organizer, country: str, user: User) -> PayoutAccount:
    if not provider().connect_ready:
        raise ApiError(409, "payments_not_configured", "Payouts aren't set up on the platform yet.")
    country = country.upper()
    if country not in CONNECT_COUNTRIES:
        raise ApiError(422, "payouts_not_supported_country", "Payouts aren't available in this country yet.", field="country")
    have = await payout_account(db, o.id)
    if have is not None:
        return have
    acct = await provider().create_account(country=country, email=o.email or user.email, organizer_id=str(o.id), key=f"acct-{o.id}")
    a = PayoutAccount(organizer_id=o.id, provider_account_id=acct["id"], country_code=country, created_by=user.id, **account_flags(acct))
    db.add(a)
    await db.flush()
    audit(db, "ticketing.payout_account_created", actor_id=user.id, target_type="organizer", target_id=o.id, country=country)
    return a


async def on_account_updated(db: AsyncSession, obj: dict) -> list[Outgoing]:
    a = await db.scalar(select(PayoutAccount).where(PayoutAccount.provider_account_id == obj.get("id")))
    if a is None:
        return []
    before = a.charges_enabled and a.payouts_enabled
    for k, v in account_flags(obj).items():
        setattr(a, k, v)
    after = a.charges_enabled and a.payouts_enabled
    audit(
        db,
        "ticketing.payout_account_updated",
        target_type="organizer",
        target_id=a.organizer_id,
        charges=a.charges_enabled,
        payouts=a.payouts_enabled,
    )
    if before != after:
        from app.services import events as ev  # noqa: PLC0415

        o = await db.get(Organizer, a.organizer_id)
        kind = "ticket.payout_account_verified" if after else "ticket.payout_account_restricted"
        return await ev.tell_members(
            db, a.organizer_id, kind, link=ev.organizer_link(a.organizer_id, "payouts"), organizer=o.name if o else ""
        )
    return []


# ---------- payouts ----------


async def _event_net(db: AsyncSession, event_id: uuid.UUID, currency_id: uuid.UUID) -> int:
    v = await db.scalar(
        select(
            func.coalesce(
                func.sum(TicketOrder.organizer_net_minor - (TicketOrder.refunded_minor - TicketOrder.commission_refunded_minor)),
                0,
            )
        ).where(
            TicketOrder.event_id == event_id,
            TicketOrder.currency_id == currency_id,
            TicketOrder.status.in_(LIVE + ("refunded",)),
            TicketOrder.total_minor > 0,
        )
    )
    return int(v or 0)


async def _disputed(db: AsyncSession, event_id: uuid.UUID) -> bool:
    return bool(await db.scalar(select(TicketOrder.id).where(TicketOrder.event_id == event_id, TicketOrder.status == "disputed").limit(1)))


async def schedule_payouts(db: AsyncSession, now: datetime | None = None) -> int:
    """Creates the payout of each ended event with paid orders (once per event and currency)."""
    now = now or utcnow()
    hours = int(await get_setting(db, "events.default_duration_hours"))
    delay = timedelta(days=int(await get_setting(db, "ticketing.payout_delay_days")))
    pairs = (
        await db.execute(
            select(TicketOrder.event_id, TicketOrder.currency_id, TicketOrder.organizer_id)
            .where(TicketOrder.status.in_(LIVE + ("refunded",)), TicketOrder.total_minor > 0)
            .distinct()
        )
    ).all()
    n = 0
    from app.services import events as ev  # noqa: PLC0415

    for event_id, currency_id, organizer_id in pairs:
        if await db.scalar(select(Payout.id).where(Payout.event_id == event_id, Payout.currency_id == currency_id)):
            continue
        e = await db.get(Event, event_id)
        end = ev.ends(e, hours) if e else None
        if e is None or e.schedule_status == "cancelled" or end is None or end > now:
            continue
        amount = await _event_net(db, event_id, currency_id)
        held = await _disputed(db, event_id)
        db.add(
            Payout(
                organizer_id=organizer_id,
                event_id=event_id,
                currency_id=currency_id,
                amount_minor=max(amount, 0),
                status="canceled" if amount <= 0 else ("held" if held else "scheduled"),
                held_reason="dispute" if held else "",
                available_on=end + delay,
            )
        )
        n += 1
    await db.flush()
    return n


async def send_payout(db: AsyncSession, po: Payout) -> None:
    a = await payout_account(db, po.organizer_id)
    if a is None or not a.payouts_enabled:
        po.status, po.failure_code = "failed", "payout_account_unverified"
        return
    po.amount_minor = max(await _event_net(db, po.event_id, po.currency_id), 0)
    if po.amount_minor <= 0:
        po.status = "canceled"
        return
    cur = await db.get(Currency, po.currency_id)
    po.attempts += 1
    try:
        r = await provider().create_payout(
            a.provider_account_id,
            po.amount_minor,
            cur.code,
            key=f"payout-{po.id}-{po.attempts}",
            metadata={"payout_id": str(po.id), "event_id": str(po.event_id)},
        )
    except ProviderError as exc:
        po.status, po.failure_code = "failed", str((exc.detail or {}).get("provider_code") or "provider_error")[:64]
        audit(db, "ticketing.payout_failed", target_type="payout", target_id=po.id, code=po.failure_code)
        return
    po.provider_payout_id, po.status, po.failure_code = r["id"], "in_transit", None
    audit(db, "ticketing.payout_sent", target_type="payout", target_id=po.id, amount_minor=po.amount_minor, currency=cur.code)


async def run_payouts(db: AsyncSession, now: datetime | None = None) -> int:
    """Daily: schedules new payouts, then sends those whose day has come (retrying failed ones a few times)."""
    now = now or utcnow()
    await schedule_payouts(db, now)
    rows = (
        (
            await db.execute(
                select(Payout)
                .where(Payout.available_on <= now, ((Payout.status == "scheduled") | ((Payout.status == "failed") & (Payout.attempts < 5))))
                .with_for_update(skip_locked=True)
            )
        )
        .scalars()
        .all()
    )
    for po in rows:
        if await _disputed(db, po.event_id):
            po.status, po.held_reason = "held", "dispute"
            continue
        await send_payout(db, po)
    return len(rows)


async def on_payout_event(db: AsyncSession, obj: dict, kind: str) -> list[Outgoing]:
    po = await db.scalar(select(Payout).where(Payout.provider_payout_id == obj.get("id")))
    if po is None:
        return []
    from app.services import events as ev  # noqa: PLC0415

    e = await db.get(Event, po.event_id)
    cur = await db.get(Currency, po.currency_id)
    if kind == "payout.paid":
        po.status, po.paid_at = "paid", utcnow()
        audit(db, "ticketing.payout_paid", target_type="payout", target_id=po.id, amount_minor=po.amount_minor)
        return await ev.tell_members(
            db,
            po.organizer_id,
            "ticket.payout_paid",
            link=ev.organizer_link(po.organizer_id, "payouts"),
            event=e.title if e else "",
            amount=billing.fmt(po.amount_minor, cur),
        )
    if kind in ("payout.failed", "payout.canceled"):
        po.status, po.failure_code = "failed", (obj.get("failure_code") or kind)[:64]
        audit(db, "ticketing.payout_failed", target_type="payout", target_id=po.id, code=po.failure_code)
        return await ev.tell_members(
            db, po.organizer_id, "ticket.payout_failed", link=ev.organizer_link(po.organizer_id, "payouts"), event=e.title if e else ""
        )
    return []


def payout_out(po: Payout, cur: Currency, e: Event | None = None) -> dict:
    return {
        "id": po.id,
        "organizer_id": po.organizer_id,
        "event_id": po.event_id,
        "event": e.title if e else None,
        "currency": cur.code,
        "minor_units": cur.minor_units,
        "amount_minor": po.amount_minor,
        "status": po.status,
        "available_on": po.available_on,
        "failure_code": po.failure_code,
        "held_reason": po.held_reason,
        "attempts": po.attempts,
        "paid_at": po.paid_at,
        "created_at": po.created_at,
    }


# ---------- disputes ----------


async def on_dispute(db: AsyncSession, pay: Payment, kind: str, status: str) -> None:
    """A buyer disputed a ticket payment: the order is marked, the event's payout is held; a lost dispute cancels
    the order's tickets, a won one restores the order."""
    oid = (pay.purpose or {}).get("order_id")
    order = await lock_order(db, uuid.UUID(oid)) if oid else None
    if order is None:
        return
    if kind == "charge.dispute.created":
        order.status = "disputed"
        for po in (await db.execute(select(Payout).where(Payout.event_id == order.event_id, Payout.status == "scheduled"))).scalars():
            po.status, po.held_reason = "held", "dispute"
    elif kind == "charge.dispute.closed":
        if status == "lost":
            tickets = list(
                (await db.execute(select(Ticket).where(Ticket.order_id == order.id, Ticket.status == "valid").with_for_update())).scalars()
            )
            if tickets:
                t, types = await _lock_stock(db, order.event_id)
                for tk in tickets:
                    tk.status = "canceled"
                    types[tk.ticket_type_id].sold = max(types[tk.ticket_type_id].sold - 1, 0)
                t.sold = max(t.sold - len(tickets), 0)
            order.status = "refunded"
        else:
            left = await db.scalar(select(func.count()).select_from(Ticket).where(Ticket.order_id == order.id, Ticket.status == "valid"))
            order.status = ("partially_refunded" if order.refunded_minor else "paid") if left else "refunded"
        if not await _disputed(db, order.event_id):
            for po in (
                await db.execute(
                    select(Payout).where(Payout.event_id == order.event_id, Payout.status == "held", Payout.held_reason == "dispute")
                )
            ).scalars():
                po.status, po.held_reason = "scheduled", ""
    await db.flush()


async def on_provider_refund(db: AsyncSession, pay: Payment) -> None:
    """A refund made in the provider's dashboard that covers the whole ticket payment cancels the order's tickets."""
    if pay.refunded_minor < pay.total_minor:
        return
    oid = (pay.purpose or {}).get("order_id")
    order = await lock_order(db, uuid.UUID(oid)) if oid else None
    if order is None or order.status not in LIVE:
        return
    tickets = list(
        (await db.execute(select(Ticket).where(Ticket.order_id == order.id, Ticket.status == "valid").with_for_update())).scalars()
    )
    if tickets:
        t, types = await _lock_stock(db, order.event_id)
        for tk in tickets:
            tk.status = "refunded"
            types[tk.ticket_type_id].sold = max(types[tk.ticket_type_id].sold - 1, 0)
        t.sold = max(t.sold - len(tickets), 0)
    order.refunded_minor = order.total_minor
    order.commission_refunded_minor = order.commission_minor
    if order.status != "disputed":
        order.status = "refunded"


# ---------- output ----------


async def order_out(db: AsyncSession, order: TicketOrder, *, tickets: bool = True, qr: bool = False) -> dict:
    cur = await db.get(Currency, order.currency_id) if order.currency_id else None
    e = await db.get(Event, order.event_id)
    org = await db.get(Organizer, order.organizer_id)
    t = await settings_of(db, order.event_id)
    items = []
    for it in await _items(db, order.id):
        tt = await db.get(TicketType, it.ticket_type_id)
        items.append(
            {
                "ticket_type_id": it.ticket_type_id,
                "name_en": tt.name_en,
                "name_fa": tt.name_fa,
                "badge": tt.badge,
                "quantity": it.quantity,
                "unit_price_minor": it.unit_price_minor,
                "unit_discount_minor": it.unit_discount_minor,
            }
        )
    pay = await db.get(Payment, order.payment_id) if order.payment_id else None
    inv = await db.scalar(select(Invoice).where(Invoice.payment_id == pay.id, Invoice.kind == "invoice")) if pay else None
    notes = (
        list((await db.execute(select(Invoice).where(Invoice.payment_id == pay.id, Invoice.kind == "credit_note"))).scalars())
        if pay
        else []
    )
    req = await db.scalar(
        select(TicketRequest).where(TicketRequest.order_id == order.id).order_by(TicketRequest.created_at.desc()).limit(1)
    )
    out = {
        "id": order.id,
        "number": order.number,
        "status": order.status,
        "event": {
            "id": e.id,
            "slug": e.slug,
            "title": e.title,
            "title_alt": e.title_alt,
            "starts_at": e.starts_at,
            "ends_at": e.ends_at,
            "timezone": e.timezone,
            "venue_name": e.venue_name,
            "address": e.address,
            "schedule_status": e.schedule_status,
        },
        "organizer": {"id": org.id, "name": org.name, "slug": org.slug, "email": org.email},
        "currency": cur.code if cur else None,
        "minor_units": cur.minor_units if cur else 2,
        "items": items,
        "subtotal_minor": order.subtotal_minor,
        "discount_minor": order.discount_minor,
        "fee_minor": order.fee_minor,
        "tax_minor": order.tax_minor,
        "tax": order.tax,
        "total_minor": order.total_minor,
        "refunded_minor": order.refunded_minor,
        "fee_payer": order.fee_payer,
        "expires_at": order.expires_at if order.status == "reserved" else None,
        "checkout_url": pay.checkout_url if pay and pay.status == "pending" and order.status == "reserved" else None,
        "paid_at": order.paid_at,
        "created_at": order.created_at,
        "receipt_id": inv.id if inv else None,
        "credit_notes": [{"id": n.id, "number": n.number} for n in notes],
        "refund_policy": {"policy": t.refund_policy if t else "none", "days": t.refund_days if t else 0, "open": refund_window_open(e, t)},
        "request": {"status": req.status, "amount_minor": req.amount_minor, "note": req.note, "created_at": req.created_at}
        if req
        else None,
    }
    if tickets:
        rows = (
            (await db.execute(select(Ticket).where(Ticket.order_id == order.id).order_by(Ticket.created_at, Ticket.code))).scalars().all()
        )
        out["tickets"] = [await ticket_out(db, tk, qr=qr) for tk in rows]
    return out


async def ticket_out(db: AsyncSession, tk: Ticket, *, qr: bool = False) -> dict:
    tt = await db.get(TicketType, tk.ticket_type_id)
    out = {
        "id": tk.id,
        "code": display_code(tk.code),
        "status": tk.status,
        "attendee_name": tk.attendee_name,
        "price_minor": tk.price_minor,
        "type": {"id": tt.id, "name_en": tt.name_en, "name_fa": tt.name_fa, "badge": tt.badge},
        "checked_in_at": tk.checked_in_at,
    }
    if qr and tk.status == "valid":
        out["qr"] = qr_payload(tk.code)
    return out
