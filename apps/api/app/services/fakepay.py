"""The fake payment provider's events (development and tests only).

Builds Stripe-shaped events from our own records, signs them with the webhook secret and delivers them to the same
code that handles the real provider's webhooks, so the signature check, replay protection and every state change are
exercised end to end without a network.
"""

import json
import secrets
import time
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Currency, Payment, PlanPrice, Subscription
from app.services.payments import FakeProvider, provider, sign, webhook_secret


def fake() -> FakeProvider:
    p = provider()
    if not isinstance(p, FakeProvider):
        raise RuntimeError("the fake payment provider isn't selected")
    return p


def event(kind: str, obj: dict) -> dict:
    return {
        "id": f"evt_fake_{secrets.token_hex(10)}",
        "object": "event",
        "type": kind,
        "created": int(time.time()),
        "data": {"object": obj},
    }


def signed(ev: dict, *, secret: str | None = None, timestamp: int | None = None) -> tuple[bytes, str]:
    raw = json.dumps(ev).encode()
    return raw, sign(raw, secret or webhook_secret(), timestamp)


async def checkout_events(db: AsyncSession, pay: Payment, outcome: str) -> list[dict]:
    """What the provider would send when the buyer pays ("pay"), the payment fails ("fail") or the page expires
    ("expire")."""
    meta = {"payment_id": str(pay.id), "kind": pay.kind}
    base = {"id": pay.checkout_session_id, "object": "checkout.session", "metadata": meta, "client_reference_id": str(pay.id)}
    if outcome == "expire":
        return [event("checkout.session.expired", base | {"status": "expired", "payment_status": "unpaid"})]
    if outcome == "fail":
        return [event("checkout.session.async_payment_failed", base | {"status": "complete", "payment_status": "unpaid"})]
    cur = await db.get(Currency, pay.currency_id)
    trial = int((pay.purpose or {}).get("trial_days") or 0) if pay.kind == "subscription" else 0
    obj = base | {
        "status": "complete",
        "mode": "subscription" if pay.kind == "subscription" else "payment",
        "currency": cur.code.lower(),
        "payment_status": "no_payment_required" if trial else "paid",
        "amount_subtotal": pay.subtotal_minor,
        "amount_total": 0 if trial else pay.total_minor,
        "total_details": {"amount_discount": 0 if trial else pay.discount_minor, "amount_tax": 0 if trial else pay.tax_minor},
        "payment_intent": None if trial or pay.kind == "subscription" else f"pi_fake_{secrets.token_hex(8)}",
        "invoice": None,
    }
    if pay.kind == "subscription":
        price = await db.get(PlanPrice, uuid.UUID(pay.purpose["price_id"]))
        sub = fake().start_subscription(
            trial_days=trial, interval=price.interval, amount=pay.subtotal_minor, currency=cur.code.lower(), metadata=meta
        )
        obj["subscription"] = sub["id"]
        if not trial:
            obj["invoice"] = f"in_fake_{secrets.token_hex(8)}"
            obj["payment_intent"] = f"pi_fake_{secrets.token_hex(8)}"
    return [event("checkout.session.completed", obj)]


async def invoice_event(
    db: AsyncSession, sub: Subscription, outcome: str, *, reason: str = "subscription_cycle", amount: int | None = None
) -> dict:
    """A renewal (or upgrade) invoice paid or failed. A paid renewal moves the period on by one interval."""
    price = await db.get(PlanPrice, sub.pending_price_id or sub.price_id)
    cur = await db.get(Currency, price.currency_id)
    amt = price.amount_minor if amount is None else amount
    st = fake().subscriptions.get(sub.provider_subscription_id or "", {})
    start = int(sub.current_period_end.timestamp()) if sub.current_period_end else int(time.time())
    if reason == "subscription_update":
        start = int(time.time())
        end = int(sub.current_period_end.timestamp()) if sub.current_period_end else start + 30 * 86400
    else:
        end = start + (365 if (price.interval == "year") else 30) * 86400
    if outcome == "paid" and reason == "subscription_cycle" and st:
        st["current_period_start"], st["current_period_end"], st["status"] = start, end, "active"
    obj = {
        "id": f"in_fake_{secrets.token_hex(8)}",
        "object": "invoice",
        "subscription": sub.provider_subscription_id,
        "billing_reason": reason,
        "currency": cur.code.lower(),
        "subtotal": amt,
        "tax": 0,
        "total": amt,
        "amount_due": amt,
        "amount_paid": amt if outcome == "paid" else 0,
        "attempt_count": 1,
        "total_discount_amounts": [],
        "payment_intent": f"pi_fake_{secrets.token_hex(8)}" if outcome == "paid" else None,
        "charge": f"ch_fake_{secrets.token_hex(8)}" if outcome == "paid" else None,
        "lines": {"data": [{"period": {"start": start, "end": end}}]},
    }
    return event("invoice.paid" if outcome == "paid" else "invoice.payment_failed", obj)


def dispute_event(pay: Payment, kind: str, status: str) -> dict:
    return event(
        kind,
        {
            "id": f"dp_fake_{str(pay.id).replace('-', '')[:16]}",
            "object": "dispute",
            "amount": pay.total_minor,
            "payment_intent": pay.payment_intent_id,
            "charge": pay.charge_id,
            "reason": "fraudulent",
            "status": status,
        },
    )


def account_event(account_id: str, *, verified: bool = True) -> dict:
    """The provider's word that an organizer finished (or still owes) its identity checks (a Connect event)."""
    a = fake().accounts.get(account_id) or {"id": account_id}
    a.update(
        {
            "charges_enabled": verified,
            "payouts_enabled": verified,
            "details_submitted": True,
            "requirements": {"currently_due": [] if verified else ["individual.verification.document"]},
        }
    )
    return event("account.updated", {"object": "account", **{k: v for k, v in a.items() if k != "key"}}) | {"account": account_id}


def payout_event(provider_payout_id: str, kind: str = "payout.paid") -> dict:
    return event(
        kind,
        {
            "id": provider_payout_id,
            "object": "payout",
            "status": kind.split(".")[1],
            "failure_code": None if kind == "payout.paid" else "account_closed",
        },
    )


async def deliver(ev: dict, *, connect: bool = False) -> dict:
    """Delivers a signed event to the webhook code in its own transaction (like a request from the provider)."""
    from app.core.db import SessionLocal  # noqa: PLC0415
    from app.routers.billing import receive  # noqa: PLC0415
    from app.services.payments import connect_webhook_secret  # noqa: PLC0415

    secret = connect_webhook_secret() if connect else webhook_secret()
    raw, sig = signed(ev, secret=secret)
    async with SessionLocal() as db:
        return await receive(db, raw, sig, secret)
