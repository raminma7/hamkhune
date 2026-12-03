"""Native ticketing (Phase 7): an event's ticket settings and ticket types, organizers' discount codes, orders and
their lines, tickets with signed QR codes, the check-in history, cancellation and refund requests, platform commission
rules, organizers' payout accounts at the payment provider, and payouts.

Nothing is seeded: organizers create ticket types and codes for their own events; administrators create every
commission rule (none means ticketing can't be switched on). Money is an integer number of the currency's minor units
with the currency's id, as in Phase 6; nothing is converted between currencies.

Overselling is prevented by locking the event's ticketing row and its ticket types (always in that order) whenever
stock changes: `sold + reserved` never passes `quantity`, and the event's sold and held tickets never pass its capacity.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow, uuid_pk


def _fk(table: str, ondelete: str = "CASCADE", nullable: bool = False, index: bool = True):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable, index=index)


class EventTicketing(Base):
    """An event's ticket settings. Selling starts only when `on_sale` is set and the platform's ticketing is on."""

    __tablename__ = "event_ticketing"

    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"), primary_key=True)
    on_sale: Mapped[bool] = mapped_column(default=False)
    currency_id: Mapped[uuid.UUID | None] = _fk("currencies", "RESTRICT", nullable=True, index=False)
    # Tickets of every type together (None: only each type's own quantity limits).
    capacity: Mapped[int | None] = mapped_column(Integer)
    # Who pays the platform's fee: "buyer" (added to the price, shown before paying) or "organizer" (taken from
    # the organizer's share).
    fee_payer: Mapped[str] = mapped_column(String(10), default="buyer")
    # "none" (no refunds on request) or "until" (until `refund_days` days before the start). A cancelled event is
    # always refunded in full.
    refund_policy: Mapped[str] = mapped_column(String(8), default="none")
    refund_days: Mapped[int] = mapped_column(Integer, default=0)
    attendee_names: Mapped[bool] = mapped_column(default=False)  # ask for a name on each ticket (optional field)
    sold: Mapped[int] = mapped_column(Integer, default=0)  # tickets issued and still valid
    reserved: Mapped[int] = mapped_column(Integer, default=0)  # tickets held by open checkouts
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class TicketType(Base):
    """A kind of ticket for one event (general, early-bird, VIP…). Free when `price_minor` is 0."""

    __tablename__ = "ticket_types"

    id: Mapped[uuid.UUID] = uuid_pk()
    event_id: Mapped[uuid.UUID] = _fk("events")
    name_en: Mapped[str] = mapped_column(String(120), default="")
    name_fa: Mapped[str] = mapped_column(String(120), default="")
    description_en: Mapped[str] = mapped_column(String(500), default="")
    description_fa: Mapped[str] = mapped_column(String(500), default="")
    badge: Mapped[str] = mapped_column(String(12), default="none")  # none | early_bird | vip (a label only)
    price_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    quantity: Mapped[int] = mapped_column(Integer)
    sold: Mapped[int] = mapped_column(Integer, default=0)
    reserved: Mapped[int] = mapped_column(Integer, default=0)
    sales_start: Mapped[datetime | None]
    sales_end: Mapped[datetime | None]
    min_per_order: Mapped[int] = mapped_column(Integer, default=1)
    max_per_order: Mapped[int] = mapped_column(Integer, default=10)
    max_per_buyer: Mapped[int | None] = mapped_column(Integer)  # across all of a buyer's orders
    enabled: Mapped[bool] = mapped_column(default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class TicketDiscount(Base):
    """A discount code an organizer created for one of its events. Created switched off."""

    __tablename__ = "ticket_discounts"
    __table_args__ = (UniqueConstraint("event_id", "code", name="uq_ticket_discounts_event_code"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    event_id: Mapped[uuid.UUID] = _fk("events")
    code: Mapped[str] = mapped_column(String(40))  # upper case
    kind: Mapped[str] = mapped_column(String(8))  # percent | fixed (per ticket)
    percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    amount_minor: Mapped[int | None] = mapped_column(BigInteger)
    ticket_type_ids: Mapped[list[str]] = mapped_column(ARRAY(String(36)), default=list)  # empty: every type
    max_uses: Mapped[int | None] = mapped_column(Integer)  # tickets, not orders
    used: Mapped[int] = mapped_column(Integer, default=0)
    starts_at: Mapped[datetime | None]
    ends_at: Mapped[datetime | None]
    enabled: Mapped[bool] = mapped_column(default=False)
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class TicketOrder(Base):
    """One purchase. Statuses: reserved (checkout open, stock held until `expires_at`), paid, expired, canceled,
    refunded, partially_refunded, disputed. A free order is paid at once."""

    __tablename__ = "ticket_orders"
    __table_args__ = (
        UniqueConstraint("buyer_id", "idempotency_key", name="uq_ticket_orders_buyer_key"),
        Index("ix_ticket_orders_event_status", "event_id", "status"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    number: Mapped[str] = mapped_column(String(16), unique=True)  # a short reference people can read out
    event_id: Mapped[uuid.UUID] = _fk("events", "RESTRICT", index=False)
    organizer_id: Mapped[uuid.UUID] = _fk("organizers", "RESTRICT")
    buyer_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), index=True)
    currency_id: Mapped[uuid.UUID | None] = _fk("currencies", "RESTRICT", nullable=True, index=False)
    subtotal_minor: Mapped[int] = mapped_column(BigInteger, default=0)  # ticket prices before discount
    discount_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    fee_minor: Mapped[int] = mapped_column(BigInteger, default=0)  # the platform's fee added to the buyer's total
    tax_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    total_minor: Mapped[int] = mapped_column(BigInteger, default=0)  # what the buyer pays
    commission_minor: Mapped[int] = mapped_column(BigInteger, default=0)  # the platform's share (application fee)
    organizer_net_minor: Mapped[int] = mapped_column(BigInteger, default=0)  # total − commission
    refunded_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    commission_refunded_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    fee_payer: Mapped[str] = mapped_column(String(10), default="buyer")
    commission_rule: Mapped[dict] = mapped_column(JSONB, default=dict)  # the rule used, copied
    tax: Mapped[dict | None] = mapped_column(JSONB)  # name_en, name_fa, percent, inclusive
    discount_id: Mapped[uuid.UUID | None] = _fk("ticket_discounts", "SET NULL", nullable=True, index=False)
    payment_id: Mapped[uuid.UUID | None] = _fk("payments", "SET NULL", nullable=True)
    expires_at: Mapped[datetime | None]
    locale: Mapped[str] = mapped_column(String(2), default="en")
    paid_at: Mapped[datetime | None]
    canceled_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class TicketOrderItem(Base):
    __tablename__ = "ticket_order_items"

    id: Mapped[uuid.UUID] = uuid_pk()
    order_id: Mapped[uuid.UUID] = _fk("ticket_orders")
    ticket_type_id: Mapped[uuid.UUID] = _fk("ticket_types", "RESTRICT", index=False)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price_minor: Mapped[int] = mapped_column(BigInteger)
    unit_discount_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    names: Mapped[list] = mapped_column(JSONB, default=list)  # optional attendee names, one per ticket


class Ticket(Base):
    """One admission. `code` is random and unique; the QR holds it with a signature (services/ticketing.qr)."""

    __tablename__ = "tickets"

    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(16), unique=True)
    order_id: Mapped[uuid.UUID] = _fk("ticket_orders")
    event_id: Mapped[uuid.UUID] = _fk("events", "RESTRICT")
    ticket_type_id: Mapped[uuid.UUID] = _fk("ticket_types", "RESTRICT", index=False)
    owner_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)
    attendee_name: Mapped[str] = mapped_column(String(120), default="")
    price_minor: Mapped[int] = mapped_column(BigInteger, default=0)  # what was paid for it (after discount)
    status: Mapped[str] = mapped_column(String(12), default="valid")  # valid | canceled | refunded
    checked_in_at: Mapped[datetime | None]
    checked_in_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class CheckIn(Base):
    """Every scan or typed code at the door, with its result (the validation history)."""

    __tablename__ = "ticket_checkins"
    __table_args__ = (Index("ix_ticket_checkins_event_at", "event_id", "at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    event_id: Mapped[uuid.UUID] = _fk("events", index=False)
    ticket_id: Mapped[uuid.UUID | None] = _fk("tickets", "SET NULL", nullable=True)
    code: Mapped[str] = mapped_column(String(16), default="")  # what was presented (never the signature)
    # ok | duplicate | invalid | wrong_event | canceled | undone
    result: Mapped[str] = mapped_column(String(16))
    method: Mapped[str] = mapped_column(String(8), default="camera")  # camera | typed
    scanned_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    at: Mapped[datetime] = mapped_column(default=utcnow)


class TicketRequest(Base):
    """A buyer's cancellation or refund request for an order (or some of its tickets)."""

    __tablename__ = "ticket_requests"
    __table_args__ = (Index("uq_ticket_requests_open", "order_id", unique=True, postgresql_where=text("status = 'open'")),)

    id: Mapped[uuid.UUID] = uuid_pk()
    order_id: Mapped[uuid.UUID] = _fk("ticket_orders")
    event_id: Mapped[uuid.UUID] = _fk("events", index=False)
    requester_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    kind: Mapped[str] = mapped_column(String(8))  # cancel (free tickets) | refund
    ticket_ids: Mapped[list[str]] = mapped_column(ARRAY(String(36)), default=list)  # empty: the whole order
    reason: Mapped[str] = mapped_column(String(1000), default="")
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | approved | declined | withdrawn
    amount_minor: Mapped[int] = mapped_column(BigInteger, default=0)  # refunded when approved
    decided_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    decided_at: Mapped[datetime | None]
    note: Mapped[str] = mapped_column(String(1000), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class CommissionRule(Base):
    """The platform's fee on ticket sales: a percentage, a fixed amount per paid ticket, or both. The most specific
    enabled rule applies (organizer, then country, then everywhere), and for a fixed amount only in its currency.
    None is created by default; ticketing stays off until one exists (a 0 % rule is a valid choice)."""

    __tablename__ = "commission_rules"

    id: Mapped[uuid.UUID] = uuid_pk()
    scope: Mapped[str] = mapped_column(String(10))  # global | country | organizer
    country_id: Mapped[uuid.UUID | None] = _fk("countries", "RESTRICT", nullable=True, index=False)
    organizer_id: Mapped[uuid.UUID | None] = _fk("organizers", "CASCADE", nullable=True, index=False)
    currency_id: Mapped[uuid.UUID | None] = _fk("currencies", "RESTRICT", nullable=True, index=False)
    percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)
    fixed_minor: Mapped[int] = mapped_column(BigInteger, default=0)  # per paid ticket, in `currency_id`
    enabled: Mapped[bool] = mapped_column(default=False)
    note: Mapped[str] = mapped_column(String(300), default="")
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class PayoutAccount(Base):
    """An organizer's connected account at the payment provider (Stripe Connect Express), where its share of ticket
    sales goes. The provider verifies the organizer's identity; we keep only its flags and what it still asks for."""

    __tablename__ = "payout_accounts"

    organizer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizers.id", ondelete="CASCADE"), primary_key=True)
    provider_account_id: Mapped[str] = mapped_column(String(64), unique=True)
    country_code: Mapped[str] = mapped_column(String(2))
    charges_enabled: Mapped[bool] = mapped_column(default=False)
    payouts_enabled: Mapped[bool] = mapped_column(default=False)
    details_submitted: Mapped[bool] = mapped_column(default=False)
    requirements: Mapped[list[str]] = mapped_column(ARRAY(String(120)), default=list)  # still due, as the provider names them
    disabled_reason: Mapped[str | None] = mapped_column(String(120))
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Payout(Base):
    """The organizer's share of one event in one currency, paid out from its connected account after the event ended
    and `ticketing.payout_delay_days` passed. Statuses: scheduled, held (by an administrator or an open dispute),
    in_transit, paid, failed, canceled (nothing to pay)."""

    __tablename__ = "payouts"
    __table_args__ = (UniqueConstraint("event_id", "currency_id", name="uq_payouts_event_currency"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    organizer_id: Mapped[uuid.UUID] = _fk("organizers", "RESTRICT")
    event_id: Mapped[uuid.UUID] = _fk("events", "RESTRICT", index=False)
    currency_id: Mapped[uuid.UUID] = _fk("currencies", "RESTRICT", index=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[str] = mapped_column(String(12), default="scheduled", index=True)
    available_on: Mapped[datetime]
    provider_payout_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    failure_code: Mapped[str | None] = mapped_column(String(64))
    held_reason: Mapped[str] = mapped_column(String(300), default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    paid_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
