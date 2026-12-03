"""Administration of native ticketing (Phase 7): the platform's commission rules, every ticket order (buyer emails and
attendee names masked; revealed one at a time with `pii.reveal`), refunds over the organizer's head, organizer payouts
and payout accounts.

Reading needs `ticketing.read`; commission rules `ticketing.configure` and a fresh code; refunds `billing.refund` and a
fresh code; holding, releasing and retrying payouts `payouts.manage` and a fresh code. Every change is audited. Nothing
here is created by default: without an enabled commission rule paid tickets stay off.
"""

import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.core.deps import Db, Principal, client_ip, require, require_fresh
from app.core.errors import ApiError, not_found
from app.models import (
    CommissionRule,
    Country,
    Currency,
    Event,
    Organizer,
    Payout,
    PayoutAccount,
    Ticket,
    TicketOrder,
    TicketRequest,
    User,
)
from app.models.base import utcnow
from app.routers.common import like, page_bounds, paged
from app.services import billing
from app.services import ticketing as tk
from app.services.audit import audit
from app.services.notifications import send_outgoing
from app.services.payments import CONNECT_COUNTRIES, currency_supported, provider
from app.services.privacy import mask_email

router = APIRouter(prefix="/admin/ticketing", tags=["admin-ticketing"])


def _audit(db, request: Request, p: Principal, action: str, target_type: str, target_id, **data) -> None:
    audit(db, action, actor_id=p.user.id, target_type=target_type, target_id=target_id, ip=client_ip(request), **data)


def _mask_name(name: str | None) -> str | None:
    if not name:
        return name
    return " ".join(w[:1] + "***" for w in name.split())


# ---------- overview ----------


@router.get("/overview")
async def overview(db: Db, p: Principal = require("ticketing.read")):
    async def n(q) -> int:
        return int(await db.scalar(q) or 0)

    since = utcnow() - timedelta(days=30)
    return {
        "provider": provider().name,
        "provider_configured": provider().configured,
        "connect_ready": provider().connect_ready,
        "ready": await billing.ready(db, "ticketing"),
        "feature_enabled": await billing.feature_on(db, "ticketing"),
        "rules_enabled": await n(select(func.count()).select_from(CommissionRule).where(CommissionRule.enabled.is_(True))),
        "orders_30d": await n(
            select(func.count()).select_from(TicketOrder).where(TicketOrder.created_at > since, TicketOrder.status.in_(tk.LIVE))
        ),
        "tickets_30d": await n(select(func.count()).select_from(Ticket).where(Ticket.created_at > since)),
        "requests_open": await n(select(func.count()).select_from(TicketRequest).where(TicketRequest.status == "open")),
        "disputed": await n(select(func.count()).select_from(TicketOrder).where(TicketOrder.status == "disputed")),
        "payouts": {k: int(v) for k, v in (await db.execute(select(Payout.status, func.count()).group_by(Payout.status))).all()},
        "accounts": await n(select(func.count()).select_from(PayoutAccount)),
        "countries": sorted(CONNECT_COUNTRIES),
    }


# ---------- commission rules ----------


class RuleIn(BaseModel):
    scope: Literal["global", "country", "organizer"]
    country_id: uuid.UUID | None = None
    organizer_id: uuid.UUID | None = None
    currency_id: uuid.UUID | None = None
    percent: Decimal = Field(default=Decimal("0"), ge=0, le=50, max_digits=5, decimal_places=2)
    fixed_minor: int = Field(default=0, ge=0, le=10**9)
    enabled: bool = False
    note: str = Field(default="", max_length=500)


class RulePatch(BaseModel):
    percent: Decimal | None = Field(default=None, ge=0, le=50, max_digits=5, decimal_places=2)
    fixed_minor: int | None = Field(default=None, ge=0, le=10**9)
    enabled: bool | None = None
    note: str | None = Field(default=None, max_length=500)


async def _rule_out(db, r: CommissionRule) -> dict:
    country = await db.get(Country, r.country_id) if r.country_id else None
    org = await db.get(Organizer, r.organizer_id) if r.organizer_id else None
    cur = await db.get(Currency, r.currency_id) if r.currency_id else None
    return {
        "id": r.id,
        "scope": r.scope,
        "country": {"id": country.id, "code": country.code, "name_en": country.name_en, "name_fa": country.name_fa} if country else None,
        "organizer": {"id": org.id, "name": org.name} if org else None,
        "currency": {"id": cur.id, "code": cur.code, "minor_units": cur.minor_units} if cur else None,
        "percent": str(r.percent),
        "fixed_minor": r.fixed_minor,
        "enabled": r.enabled,
        "note": r.note,
        "created_at": r.created_at,
        "updated_at": r.updated_at,
    }


@router.get("/rules")
async def list_rules(db: Db, p: Principal = require("ticketing.read")):
    rows = (await db.execute(select(CommissionRule).order_by(CommissionRule.scope, CommissionRule.created_at))).scalars().all()
    return {"items": [await _rule_out(db, r) for r in rows]}


@router.post("/rules", status_code=201)
async def create_rule(body: RuleIn, request: Request, db: Db, p: Principal = require_fresh("ticketing.configure")):
    if (body.scope == "country") != (body.country_id is not None):
        raise ApiError(422, "invalid_input", "A country rule needs a country (and only it).", field="country_id")
    if (body.scope == "organizer") != (body.organizer_id is not None):
        raise ApiError(422, "invalid_input", "An organizer rule needs an organizer (and only it).", field="organizer_id")
    if body.country_id and await db.get(Country, body.country_id) is None:
        raise ApiError(422, "unknown_country", "Add this country in Geography first.", field="country_id")
    if body.organizer_id and await db.get(Organizer, body.organizer_id) is None:
        raise not_found("Organizer")
    if body.currency_id:
        cur = await db.get(Currency, body.currency_id)
        if cur is None:
            raise ApiError(422, "unknown_currency", "Choose one of the currencies.", field="currency_id")
        if not currency_supported(cur.code):
            raise ApiError(422, "currency_not_supported_by_provider", "This currency can't be charged yet.", field="currency_id")
    if body.fixed_minor and body.currency_id is None:
        raise ApiError(422, "currency_required_for_fixed", "A fixed amount needs a currency.", field="currency_id")
    dup = await db.scalar(
        select(CommissionRule.id).where(
            CommissionRule.scope == body.scope,
            CommissionRule.country_id.is_(None) if body.country_id is None else CommissionRule.country_id == body.country_id,
            CommissionRule.organizer_id.is_(None) if body.organizer_id is None else CommissionRule.organizer_id == body.organizer_id,
            CommissionRule.currency_id.is_(None) if body.currency_id is None else CommissionRule.currency_id == body.currency_id,
        )
    )
    if dup:
        raise ApiError(409, "rule_exists", "A rule for this scope and currency already exists; edit it instead.")
    r = CommissionRule(**body.model_dump() | {"note": body.note.strip()}, created_by=p.user.id)
    db.add(r)
    await db.flush()
    _audit(
        db,
        request,
        p,
        "ticketing.rule_created",
        "commission_rule",
        r.id,
        scope=r.scope,
        percent=str(r.percent),
        fixed_minor=r.fixed_minor,
        enabled=r.enabled,
    )
    await db.commit()
    return await _rule_out(db, r)


@router.patch("/rules/{rule_id}")
async def update_rule(rule_id: uuid.UUID, body: RulePatch, request: Request, db: Db, p: Principal = require_fresh("ticketing.configure")):
    r = await db.get(CommissionRule, rule_id)
    if r is None:
        raise not_found("Rule")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("fixed_minor") and r.currency_id is None:
        raise ApiError(422, "currency_required_for_fixed", "A fixed amount needs a currency.", field="fixed_minor")
    for k, v in changes.items():
        if v is not None:
            setattr(r, k, v.strip() if isinstance(v, str) else v)
    _audit(db, request, p, "ticketing.rule_changed", "commission_rule", r.id, **{k: str(v) for k, v in changes.items()})
    await db.commit()
    return await _rule_out(db, r)


@router.delete("/rules/{rule_id}", status_code=204)
async def delete_rule(rule_id: uuid.UUID, request: Request, db: Db, p: Principal = require_fresh("ticketing.configure")):
    r = await db.get(CommissionRule, rule_id)
    if r is None:
        raise not_found("Rule")
    await db.delete(r)
    _audit(db, request, p, "ticketing.rule_deleted", "commission_rule", rule_id, scope=r.scope)
    await db.commit()


# ---------- orders ----------


async def _admin_order(db, order: TicketOrder) -> dict:
    out = await tk.order_out(db, order)
    buyer = await db.get(User, order.buyer_id) if order.buyer_id else None
    for t in out.get("tickets", []):
        t["attendee_name"] = _mask_name(t.get("attendee_name"))
    return out | {"buyer": {"id": buyer.id, "name": buyer.display_name, "email": mask_email(buyer.email)} if buyer else None}


@router.get("/orders")
async def list_orders(
    db: Db,
    p: Principal = require("ticketing.read"),
    q: Annotated[str, Query(max_length=100)] = "",
    status: str | None = None,
    event_id: uuid.UUID | None = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 50,
):
    cond = [TicketOrder.status.not_in(("expired", "canceled"))] if not status else [TicketOrder.status == status]
    if event_id:
        cond.append(TicketOrder.event_id == event_id)
    if q.strip():
        cond.append(
            TicketOrder.number.ilike(like(q.strip().upper()))
            | TicketOrder.event_id.in_(select(Event.id).where(Event.title.ilike(like(q.strip()))))
        )
    total = await db.scalar(select(func.count()).select_from(TicketOrder).where(*cond))
    off, lim = page_bounds(page, size)
    rows = (
        (await db.execute(select(TicketOrder).where(*cond).order_by(TicketOrder.created_at.desc()).offset(off).limit(lim))).scalars().all()
    )
    return paged([await _admin_order(db, o) for o in rows], total, page, size)


@router.get("/orders/{order_id}")
async def get_order(order_id: uuid.UUID, db: Db, p: Principal = require("ticketing.read")):
    order = await db.get(TicketOrder, order_id)
    if order is None:
        raise not_found("Order")
    reqs = (
        (await db.execute(select(TicketRequest).where(TicketRequest.order_id == order.id).order_by(TicketRequest.created_at)))
        .scalars()
        .all()
    )
    return await _admin_order(db, order) | {
        "requests": [
            {"id": r.id, "kind": r.kind, "status": r.status, "reason": r.reason, "amount_minor": r.amount_minor, "created_at": r.created_at}
            for r in reqs
        ]
    }


class AdminRefundIn(BaseModel):
    ticket_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    include_fee: bool = True
    note: str = Field(default="", max_length=500)


@router.post("/orders/{order_id}/refund")
async def refund_order(order_id: uuid.UUID, body: AdminRefundIn, request: Request, db: Db, p: Principal = require_fresh("billing.refund")):
    """An administrator refunds tickets over the organizer's head (e.g. a consumer-protection case)."""
    order = await tk.lock_order(db, order_id)
    if order is None:
        raise not_found("Order")
    out = await tk.refund_order(
        db, order, body.ticket_ids or None, reason="admin", note=body.note.strip(), actor_id=p.user.id, include_fee=body.include_fee
    )
    _audit(db, request, p, "ticketing.admin_refund", "ticket_order", order.id, include_fee=body.include_fee)
    await db.commit()
    await send_outgoing(out)
    return await _admin_order(db, order)


# ---------- payouts and accounts ----------


async def _payout_row(db, po: Payout) -> dict:
    cur = await db.get(Currency, po.currency_id)
    org = await db.get(Organizer, po.organizer_id)
    return tk.payout_out(po, cur, await db.get(Event, po.event_id)) | {"organizer": org.name if org else None}


@router.get("/payouts")
async def list_payouts(
    db: Db,
    p: Principal = require("ticketing.read"),
    status: str | None = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 50,
):
    cond = [Payout.status == status] if status else []
    total = await db.scalar(select(func.count()).select_from(Payout).where(*cond))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(select(Payout).where(*cond).order_by(Payout.available_on.desc()).offset(off).limit(lim))).scalars().all()
    return paged([await _payout_row(db, po) for po in rows], total, page, size)


class HoldIn(BaseModel):
    action: Literal["hold", "release", "retry"]
    reason: str = Field(default="", max_length=200)


@router.post("/payouts/{payout_id}")
async def act_on_payout(payout_id: uuid.UUID, body: HoldIn, request: Request, db: Db, p: Principal = require_fresh("payouts.manage")):
    po = await db.scalar(select(Payout).where(Payout.id == payout_id).with_for_update())
    if po is None:
        raise not_found("Payout")
    if body.action == "hold":
        if po.status not in ("scheduled", "failed"):
            raise ApiError(409, "payout_not_holdable", "Only a payout that hasn't been sent can be held.")
        po.status, po.held_reason = "held", (body.reason.strip() or "admin")[:64]
    elif body.action == "release":
        if po.status != "held":
            raise ApiError(409, "payout_not_held", "This payout isn't held.")
        po.status, po.held_reason = "scheduled", ""
    else:
        if po.status != "failed":
            raise ApiError(409, "payout_not_failed", "Only a failed payout can be retried.")
        if not provider().connect_ready:
            raise ApiError(409, "payouts_not_configured", "Payouts aren't configured.")
        await tk.send_payout(db, po)
    _audit(db, request, p, f"ticketing.payout_{body.action}", "payout", po.id, reason=body.reason.strip(), status=po.status)
    await db.commit()
    return await _payout_row(db, po)


@router.get("/accounts")
async def list_accounts(db: Db, p: Principal = require("ticketing.read")):
    rows = (await db.execute(select(PayoutAccount).order_by(PayoutAccount.created_at.desc()).limit(500))).scalars().all()
    out = []
    for a in rows:
        org = await db.get(Organizer, a.organizer_id)
        out.append(tk.account_out(a) | {"organizer": {"id": org.id, "name": org.name} if org else None})
    return {"items": out}
