"""Payment providers (Phase 6).

`HK_PAYMENT_BACKEND` chooses one: `none` (default: nothing can be bought), `stripe` (hosted Checkout pages, Stripe
Billing for renewals and retries, the Customer Portal for cards) or `fake` (development and tests only: Stripe-shaped,
signed events delivered through the same webhook code; refused in production).

Our database is the source of truth for prices: checkouts send the amount with inline `price_data`, so nothing has to be
kept in step with the provider's catalogue. Card details never reach us: people pay on the provider's page. Every
write carries an idempotency key, so a retried request can't charge twice.
"""

import contextlib
import hashlib
import hmac
import json
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx

from app.core.config import get_settings
from app.core.errors import ApiError

STRIPE_API = "https://api.stripe.com/v1"
# Event and object shapes are read for this API version; set the same version on the webhook endpoint.
STRIPE_VERSION = "2024-06-20"
SIGNATURE_TOLERANCE = 300  # seconds
FAKE_WEBHOOK_SECRET = "whsec_dev_fake"

# Currencies whose smallest unit at Stripe differs from ISO 4217's minor units (or that Stripe handles specially).
# Selling in them is refused rather than risking a wrong amount.
PROVIDER_UNSUPPORTED = frozenset({"HUF", "ISK", "TWD", "UGX"})


class ProviderError(ApiError):
    def __init__(self, message: str = "The payment provider didn't accept the request.", **extra):
        super().__init__(502, "payment_provider_error", message, **extra)


@dataclass
class CheckoutLine:
    name: str
    product_id: str
    amount_minor: int
    currency: str  # ISO code, upper case
    interval: str | None = None  # month | year for subscriptions


def webhook_secret() -> str:
    s = get_settings()
    if s.payment_backend == "fake" and not s.stripe_webhook_secret:
        return FAKE_WEBHOOK_SECRET
    return s.stripe_webhook_secret


def connect_webhook_secret() -> str:
    s = get_settings()
    if s.payment_backend == "fake" and not s.stripe_connect_webhook_secret:
        return FAKE_WEBHOOK_SECRET
    return s.stripe_connect_webhook_secret


# Countries where Stripe Connect Express accounts can be opened for organizers (Stripe's list of supported countries
# for connected accounts; check https://stripe.com/global before relying on a new one). Elsewhere organizers are told
# honestly that payouts aren't available, and only free tickets can be offered.
CONNECT_COUNTRIES = frozenset(
    {
        "AT",
        "AU",
        "BE",
        "BG",
        "CA",
        "CH",
        "CY",
        "CZ",
        "DE",
        "DK",
        "EE",
        "ES",
        "FI",
        "FR",
        "GB",
        "GI",
        "GR",
        "HK",
        "HR",
        "HU",
        "IE",
        "IT",
        "JP",
        "LI",
        "LT",
        "LU",
        "LV",
        "MT",
        "MX",
        "NL",
        "NO",
        "NZ",
        "PL",
        "PT",
        "RO",
        "SE",
        "SG",
        "SI",
        "SK",
        "TH",
        "US",
        "AE",
    }
)


def sign(payload: bytes, secret: str, timestamp: int | None = None) -> str:
    """A Stripe-Signature header for `payload` (used by the fake provider and the tests)."""
    t = int(time.time()) if timestamp is None else timestamp
    mac = hmac.new(secret.encode(), f"{t}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={t},v1={mac}"


def verify_signature(payload: bytes, header: str | None, secret: str, now: float | None = None) -> dict:
    """Checks a Stripe-Signature header (any v1 signature may match; the timestamp must be recent) and returns the
    event. Raises 400 bad_signature otherwise."""
    bad = ApiError(400, "bad_signature", "The webhook signature isn't valid.")
    if not header or not secret:
        raise bad
    parts: dict[str, list[str]] = {}
    for item in header.split(","):
        k, _, v = item.strip().partition("=")
        parts.setdefault(k, []).append(v)
    try:
        t = int(parts.get("t", [""])[0])
    except ValueError:
        raise bad from None
    if abs((now or time.time()) - t) > SIGNATURE_TOLERANCE:
        raise bad
    expected = hmac.new(secret.encode(), f"{t}.".encode() + payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, v) for v in parts.get("v1", [])):
        raise bad
    try:
        event = json.loads(payload)
    except ValueError:
        raise bad from None
    if not isinstance(event, dict) or not event.get("id") or not event.get("type"):
        raise bad
    return event


def _flatten(data: dict, prefix: str = "") -> list[tuple[str, str]]:
    """Stripe's form encoding of nested values: a[b][0][c]=…"""
    out: list[tuple[str, str]] = []
    for k, v in data.items():
        key = f"{prefix}[{k}]" if prefix else str(k)
        if v is None:
            continue
        if isinstance(v, dict):
            out += _flatten(v, key)
        elif isinstance(v, list | tuple):
            for i, x in enumerate(v):
                if isinstance(x, dict):
                    out += _flatten(x, f"{key}[{i}]")
                else:
                    out.append((f"{key}[{i}]", _scalar(x)))
        else:
            out.append((key, _scalar(v)))
    return out


def _scalar(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


class Provider:
    name = "none"

    @property
    def configured(self) -> bool:
        return False

    def _off(self):
        raise ApiError(409, "payments_not_configured", "Payments aren't set up yet.")

    async def ensure_customer(self, email: str, name: str, user_id: str) -> str:
        self._off()

    async def ensure_product(self, name: str) -> str:
        self._off()

    async def ensure_tax_rate(self, display_name: str, percent: str, inclusive: bool, country: str) -> str:
        self._off()

    async def ensure_coupon(self, code) -> str:
        self._off()

    async def create_checkout(self, **kw) -> dict:
        self._off()

    async def expire_checkout(self, session_id: str) -> None:
        return None

    async def portal(self, customer_id: str, return_url: str) -> str:
        self._off()

    async def get_subscription(self, sub_id: str) -> dict:
        self._off()

    async def change_subscription(self, sub_id: str, line: CheckoutLine, *, prorate: bool, key: str) -> dict:
        self._off()

    async def set_cancel_at_period_end(self, sub_id: str, flag: bool) -> dict:
        self._off()

    async def cancel_now(self, sub_id: str) -> None:
        self._off()

    async def refund(self, payment_intent: str, amount_minor: int, *, key: str) -> dict:
        self._off()

    async def recent_charges(self, since: datetime) -> list[dict]:
        return []

    # ----- ticketing (Stripe Connect) -----

    @property
    def connect_ready(self) -> bool:
        return False

    async def create_account(self, *, country: str, email: str, organizer_id: str, key: str) -> dict:
        self._off()

    async def get_account(self, account_id: str) -> dict:
        self._off()

    async def account_link(self, account_id: str, *, refresh_url: str, return_url: str) -> str:
        self._off()

    async def login_link(self, account_id: str) -> str:
        self._off()

    async def create_ticket_checkout(
        self,
        *,
        customer: str,
        lines: list[CheckoutLine],
        application_fee: int,
        destination: str,
        success_url: str,
        cancel_url: str,
        metadata: dict,
        key: str,
        locale: str,
        expires_in_minutes: int,
    ) -> dict:
        self._off()

    async def connected_refund(self, payment_intent: str, amount_minor: int, *, key: str, refund_application_fee: bool) -> dict:
        self._off()

    async def create_payout(self, account_id: str, amount_minor: int, currency: str, *, key: str, metadata: dict) -> dict:
        self._off()


def account_flags(obj: dict) -> dict:
    """Our copy of a connected account's state (from the provider's account object)."""
    req = obj.get("requirements") or {}
    due = list(req.get("currently_due") or []) + [x for x in (req.get("past_due") or []) if x not in (req.get("currently_due") or [])]
    return {
        "charges_enabled": bool(obj.get("charges_enabled")),
        "payouts_enabled": bool(obj.get("payouts_enabled")),
        "details_submitted": bool(obj.get("details_submitted")),
        "requirements": [str(x)[:120] for x in due][:50],
        "disabled_reason": (req.get("disabled_reason") or None),
    }


class StripeProvider(Provider):
    name = "stripe"

    def __init__(self, secret_key: str):
        self.key = secret_key

    @property
    def configured(self) -> bool:
        return bool(self.key and webhook_secret())

    async def _call(
        self, method: str, path: str, data: dict | None = None, *, key: str | None = None, params=None, account: str | None = None
    ) -> dict:
        headers = {"Authorization": f"Bearer {self.key}", "Stripe-Version": STRIPE_VERSION}
        if key:
            headers["Idempotency-Key"] = key
        if account:
            headers["Stripe-Account"] = account
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                r = await c.request(method, STRIPE_API + path, data=_flatten(data or {}), params=params, headers=headers)
        except httpx.HTTPError:
            raise ProviderError() from None
        body = r.json() if r.content else {}
        if r.status_code >= 400:
            err = body.get("error", {}) if isinstance(body, dict) else {}
            raise ProviderError(provider_code=err.get("code") or err.get("type") or str(r.status_code))
        return body

    async def ensure_customer(self, email: str, name: str, user_id: str) -> str:
        c = await self._call("POST", "/customers", {"email": email, "name": name, "metadata": {"user_id": user_id}}, key=f"cus-{user_id}")
        return c["id"]

    async def ensure_product(self, name: str) -> str:
        p = await self._call("POST", "/products", {"name": name[:250]}, key=f"prod-{uuid.uuid4()}")
        return p["id"]

    async def ensure_tax_rate(self, display_name: str, percent: str, inclusive: bool, country: str) -> str:
        data = {"display_name": display_name[:50], "percentage": percent, "inclusive": inclusive, "country": country}
        r = await self._call("POST", "/tax_rates", data, key=f"txr-{uuid.uuid4()}")
        return r["id"]

    async def ensure_coupon(self, code) -> str:
        data: dict = {"name": code.code, "duration": code.duration}
        if code.duration == "repeating":
            data["duration_in_months"] = code.duration_months
        if code.kind == "percent":
            data["percent_off"] = str(code.percent)
        else:
            data["amount_off"] = code.amount_minor
            data["currency"] = code.currency_code.lower()
        r = await self._call("POST", "/coupons", data, key=f"coupon-{code.id}-{code.updated_at.timestamp()}")
        return r["id"]

    async def create_checkout(
        self,
        *,
        mode: str,
        customer: str,
        line: CheckoutLine,
        tax_rate_id: str | None,
        coupon_id: str | None,
        trial_days: int,
        success_url: str,
        cancel_url: str,
        metadata: dict,
        key: str,
        locale: str,
    ) -> dict:
        price_data: dict = {"currency": line.currency.lower(), "product": line.product_id, "unit_amount": line.amount_minor}
        if line.interval:
            price_data["recurring"] = {"interval": line.interval}
        item: dict = {"price_data": price_data, "quantity": 1}
        if tax_rate_id:
            item["tax_rates"] = [tax_rate_id]
        data: dict = {
            "mode": mode,
            "customer": customer,
            "line_items": [item],
            "success_url": success_url,
            "cancel_url": cancel_url,
            "client_reference_id": metadata.get("payment_id"),
            "metadata": metadata,
            "locale": "auto" if locale == "fa" else locale,
            "expires_at": int(time.time()) + 31 * 60,
        }
        if coupon_id:
            data["discounts"] = [{"coupon": coupon_id}]
        if mode == "subscription":
            sub: dict = {"metadata": metadata}
            if trial_days:
                sub["trial_period_days"] = trial_days
            data["subscription_data"] = sub
        else:
            data["payment_intent_data"] = {"metadata": metadata}
            data["invoice_creation"] = {"enabled": False}
        s = await self._call("POST", "/checkout/sessions", data, key=key)
        return {"id": s["id"], "url": s["url"], "expires_at": datetime.fromtimestamp(s["expires_at"], UTC)}

    async def expire_checkout(self, session_id: str) -> None:
        with contextlib.suppress(ProviderError):  # already completed or expired
            await self._call("POST", f"/checkout/sessions/{session_id}/expire")

    async def portal(self, customer_id: str, return_url: str) -> str:
        r = await self._call("POST", "/billing_portal/sessions", {"customer": customer_id, "return_url": return_url})
        return r["url"]

    async def get_subscription(self, sub_id: str) -> dict:
        return await self._call("GET", f"/subscriptions/{sub_id}")

    async def change_subscription(self, sub_id: str, line: CheckoutLine, *, prorate: bool, key: str) -> dict:
        sub = await self.get_subscription(sub_id)
        item_id = sub["items"]["data"][0]["id"]
        data = {
            "items": [
                {
                    "id": item_id,
                    "price_data": {
                        "currency": line.currency.lower(),
                        "product": line.product_id,
                        "unit_amount": line.amount_minor,
                        "recurring": {"interval": line.interval},
                    },
                }
            ],
            "proration_behavior": "always_invoice" if prorate else "none",
            "payment_behavior": "pending_if_incomplete" if prorate else None,
        }
        return await self._call("POST", f"/subscriptions/{sub_id}", data, key=key)

    async def set_cancel_at_period_end(self, sub_id: str, flag: bool) -> dict:
        return await self._call("POST", f"/subscriptions/{sub_id}", {"cancel_at_period_end": flag})

    async def cancel_now(self, sub_id: str) -> None:
        with contextlib.suppress(ProviderError):  # already canceled
            await self._call("DELETE", f"/subscriptions/{sub_id}")

    async def refund(self, payment_intent: str, amount_minor: int, *, key: str) -> dict:
        r = await self._call("POST", "/refunds", {"payment_intent": payment_intent, "amount": amount_minor}, key=key)
        return {"id": r["id"], "status": r.get("status", "pending")}

    async def recent_charges(self, since: datetime) -> list[dict]:
        out: list[dict] = []
        params: dict = {"limit": 100, "created[gte]": int(since.timestamp())}
        for _ in range(20):  # at most 2000 charges a day
            page = await self._call("GET", "/charges", params=params)
            out += page.get("data", [])
            if not page.get("has_more") or not page.get("data"):
                break
            params["starting_after"] = page["data"][-1]["id"]
        return out

    # ----- ticketing (Stripe Connect Express, destination charges for the organizer) -----

    @property
    def connect_ready(self) -> bool:
        return self.configured and bool(connect_webhook_secret())

    async def create_account(self, *, country: str, email: str, organizer_id: str, key: str) -> dict:
        data = {
            "type": "express",
            "country": country,
            "email": email or None,
            "capabilities": {"card_payments": {"requested": True}, "transfers": {"requested": True}},
            # Payouts wait until the event is over (services/ticketing.run_payouts starts them).
            "settings": {"payouts": {"schedule": {"interval": "manual"}}},
            "metadata": {"organizer_id": organizer_id},
        }
        return await self._call("POST", "/accounts", data, key=key)

    async def get_account(self, account_id: str) -> dict:
        return await self._call("GET", f"/accounts/{account_id}")

    async def account_link(self, account_id: str, *, refresh_url: str, return_url: str) -> str:
        data = {"account": account_id, "refresh_url": refresh_url, "return_url": return_url, "type": "account_onboarding"}
        return (await self._call("POST", "/account_links", data))["url"]

    async def login_link(self, account_id: str) -> str:
        return (await self._call("POST", f"/accounts/{account_id}/login_links"))["url"]

    async def create_ticket_checkout(
        self,
        *,
        customer: str,
        lines: list[CheckoutLine],
        application_fee: int,
        destination: str,
        success_url: str,
        cancel_url: str,
        metadata: dict,
        key: str,
        locale: str,
        expires_in_minutes: int,
    ) -> dict:
        items = [
            {
                "price_data": {"currency": ln.currency.lower(), "product_data": {"name": ln.name[:250]}, "unit_amount": ln.amount_minor},
                "quantity": 1,
            }
            for ln in lines
        ]
        pid: dict = {"metadata": metadata, "transfer_data": {"destination": destination}, "on_behalf_of": destination}
        if application_fee > 0:
            pid["application_fee_amount"] = application_fee
        data = {
            "mode": "payment",
            "customer": customer,
            "line_items": items,
            "success_url": success_url,
            "cancel_url": cancel_url,
            "client_reference_id": metadata.get("payment_id"),
            "metadata": metadata,
            "locale": "auto" if locale == "fa" else locale,
            "expires_at": int(time.time()) + max(30, expires_in_minutes) * 60 + 60,
            "payment_intent_data": pid,
        }
        s = await self._call("POST", "/checkout/sessions", data, key=key)
        return {"id": s["id"], "url": s["url"], "expires_at": datetime.fromtimestamp(s["expires_at"], UTC)}

    async def connected_refund(self, payment_intent: str, amount_minor: int, *, key: str, refund_application_fee: bool) -> dict:
        data = {
            "payment_intent": payment_intent,
            "amount": amount_minor,
            "reverse_transfer": True,  # the organizer's share comes back from its account
            "refund_application_fee": refund_application_fee,  # and the platform's fee in the same proportion
        }
        r = await self._call("POST", "/refunds", data, key=key)
        return {"id": r["id"], "status": r.get("status", "pending")}

    async def create_payout(self, account_id: str, amount_minor: int, currency: str, *, key: str, metadata: dict) -> dict:
        r = await self._call(
            "POST", "/payouts", {"amount": amount_minor, "currency": currency.lower(), "metadata": metadata}, key=key, account=account_id
        )
        return {"id": r["id"], "status": r.get("status", "pending")}


class FakeProvider(Provider):
    """Development and tests: answers like Stripe and keeps subscriptions in memory. The dev checkout page
    (`/api/dev/checkout/...`) and the tests deliver signed events to the real webhook route."""

    name = "fake"
    subscriptions: dict[str, dict] = {}
    refunds: list[dict] = []
    charges: list[dict] = []
    calls: list[tuple] = []

    @property
    def configured(self) -> bool:
        return True

    @classmethod
    def reset(cls) -> None:
        cls.subscriptions.clear()
        cls.refunds.clear()
        cls.charges.clear()
        cls.calls.clear()
        cls.accounts.clear()
        cls.payouts.clear()
        cls.fail_payouts = False

    def _id(self, prefix: str) -> str:
        return f"{prefix}_fake_{secrets.token_hex(8)}"

    async def ensure_customer(self, email: str, name: str, user_id: str) -> str:
        return f"cus_fake_{user_id.replace('-', '')[:16]}"

    async def ensure_product(self, name: str) -> str:
        return self._id("prod")

    async def ensure_tax_rate(self, display_name: str, percent: str, inclusive: bool, country: str) -> str:
        return self._id("txr")

    async def ensure_coupon(self, code) -> str:
        return self._id("coupon")

    async def create_checkout(self, **kw) -> dict:
        self.calls.append(("checkout", kw["key"]))
        sid = "cs_fake_" + hashlib.sha256(kw["key"].encode()).hexdigest()[:24]
        s = get_settings()
        return {"id": sid, "url": f"{s.app_url}/api/dev/checkout/{sid}", "expires_at": datetime.now(UTC) + timedelta(minutes=31)}

    async def expire_checkout(self, session_id: str) -> None:
        self.calls.append(("expire", session_id))

    async def portal(self, customer_id: str, return_url: str) -> str:
        return return_url

    def start_subscription(self, *, trial_days: int, interval: str, amount: int, currency: str, metadata: dict) -> dict:
        now = int(time.time())
        sid = self._id("sub")
        end = now + (trial_days * 86400 if trial_days else (365 if interval == "year" else 30) * 86400)
        sub = {
            "id": sid,
            "object": "subscription",
            "status": "trialing" if trial_days else "active",
            "current_period_start": now,
            "current_period_end": end,
            "trial_end": end if trial_days else None,
            "cancel_at_period_end": False,
            "metadata": metadata,
            "items": {
                "data": [
                    {"id": self._id("si"), "price": {"unit_amount": amount, "currency": currency, "recurring": {"interval": interval}}}
                ]
            },
        }
        self.subscriptions[sid] = sub
        return sub

    async def get_subscription(self, sub_id: str) -> dict:
        sub = self.subscriptions.get(sub_id)
        if sub is None:
            raise ProviderError()
        return sub

    async def change_subscription(self, sub_id: str, line: CheckoutLine, *, prorate: bool, key: str) -> dict:
        sub = await self.get_subscription(sub_id)
        sub["items"]["data"][0]["price"] = {
            "unit_amount": line.amount_minor,
            "currency": line.currency.lower(),
            "recurring": {"interval": line.interval},
        }
        self.calls.append(("change", sub_id, line.amount_minor, prorate))
        return sub

    async def set_cancel_at_period_end(self, sub_id: str, flag: bool) -> dict:
        sub = await self.get_subscription(sub_id)
        sub["cancel_at_period_end"] = flag
        return sub

    async def cancel_now(self, sub_id: str) -> None:
        self.calls.append(("cancel_now", sub_id))
        if sub_id in self.subscriptions:
            self.subscriptions[sub_id]["status"] = "canceled"

    async def refund(self, payment_intent: str, amount_minor: int, *, key: str) -> dict:
        for r in self.refunds:
            if r["key"] == key:  # idempotent, like Stripe
                return {"id": r["id"], "status": "succeeded"}
        r = {"id": self._id("re"), "payment_intent": payment_intent, "amount": amount_minor, "key": key}
        self.refunds.append(r)
        return {"id": r["id"], "status": "succeeded"}

    async def recent_charges(self, since: datetime) -> list[dict]:
        return list(self.charges)

    # ----- ticketing -----
    accounts: dict[str, dict] = {}
    payouts: list[dict] = []
    fail_payouts: bool = False

    @property
    def connect_ready(self) -> bool:
        return True

    async def create_account(self, *, country: str, email: str, organizer_id: str, key: str) -> dict:
        for a in self.accounts.values():
            if a["key"] == key:
                return a
        a = {
            "id": self._id("acct"),
            "key": key,
            "country": country,
            "charges_enabled": False,
            "payouts_enabled": False,
            "details_submitted": False,
            "requirements": {"currently_due": ["individual.verification.document", "external_account"]},
        }
        self.accounts[a["id"]] = a
        return a

    async def get_account(self, account_id: str) -> dict:
        a = self.accounts.get(account_id)
        if a is None:
            raise ProviderError()
        return a

    async def account_link(self, account_id: str, *, refresh_url: str, return_url: str) -> str:
        return f"{get_settings().app_url}/api/dev/connect/{account_id}?back={return_url}"

    async def login_link(self, account_id: str) -> str:
        return f"{get_settings().app_url}/api/dev/connect/{account_id}"

    async def create_ticket_checkout(self, **kw) -> dict:
        self.calls.append(("ticket_checkout", kw["key"], kw["application_fee"], kw["destination"]))
        sid = "cs_fake_" + hashlib.sha256(kw["key"].encode()).hexdigest()[:24]
        s = get_settings()
        return {
            "id": sid,
            "url": f"{s.app_url}/api/dev/checkout/{sid}",
            "expires_at": datetime.now(UTC) + timedelta(minutes=max(30, kw["expires_in_minutes"]) + 1),
        }

    async def connected_refund(self, payment_intent: str, amount_minor: int, *, key: str, refund_application_fee: bool) -> dict:
        for r in self.refunds:
            if r["key"] == key:
                return {"id": r["id"], "status": "succeeded"}
        r = {
            "id": self._id("re"),
            "payment_intent": payment_intent,
            "amount": amount_minor,
            "key": key,
            "reverse_transfer": True,
            "refund_application_fee": refund_application_fee,
        }
        self.refunds.append(r)
        return {"id": r["id"], "status": "succeeded"}

    async def create_payout(self, account_id: str, amount_minor: int, currency: str, *, key: str, metadata: dict) -> dict:
        if self.fail_payouts:
            raise ProviderError(provider_code="balance_insufficient")
        for p in self.payouts:
            if p["key"] == key:
                return {"id": p["id"], "status": "pending"}
        p = {"id": self._id("po"), "account": account_id, "amount": amount_minor, "currency": currency, "key": key, "metadata": metadata}
        self.payouts.append(p)
        return {"id": p["id"], "status": "pending"}


_none = Provider()


def provider() -> Provider:
    s = get_settings()
    if s.payment_backend == "stripe":
        return StripeProvider(s.stripe_secret_key)
    if s.payment_backend == "fake" and s.env != "prod":
        return _fake
    return _none


_fake = FakeProvider()


def currency_supported(code: str) -> bool:
    return code.upper() not in PROVIDER_UNSUPPORTED
