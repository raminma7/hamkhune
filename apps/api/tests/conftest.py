import os
import shutil
import tempfile

os.environ.setdefault("HK_DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/hamkhuneh_test")
os.environ["HK_ENV"] = "test"
os.environ["HK_EMAIL_BACKEND"] = "memory"
os.environ["HK_QUEUE"] = "inline"
os.environ["HK_ADMIN_EMAIL"] = "root@example.org"
os.environ["HK_ADMIN_PASSWORD"] = "Admin-pass-123"
os.environ["HK_MEDIA_ROOT"] = tempfile.mkdtemp(prefix="hk-media-")
os.environ["HK_RL_UPLOAD"] = "1000/60"
os.environ["HK_PAYMENT_BACKEND"] = "fake"

import re  # noqa: E402

import fakeredis  # noqa: E402
import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core import ratelimit  # noqa: E402
from app.core.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402
from app.seed import seed  # noqa: E402
from app.services import email as mail  # noqa: E402
from app.services.payments import FakeProvider  # noqa: E402

PASSWORD = "Correct-horse-42"
ADMIN = ("root@example.org", "Admin-pass-123")


@pytest.fixture(scope="session", autouse=True)
async def database():
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    await seed()
    yield
    await engine.dispose()


@pytest.fixture(autouse=True)
async def clean(database):
    ratelimit.set_redis(fakeredis.FakeAsyncRedis(decode_responses=True))
    mail.OUTBOX.clear()
    FakeProvider.reset()
    yield
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE audit_log, email_tokens, sessions, user_roles, users, email_log, moderation_events, "
                "search_documents, homepage_cities, homepage_sections, business_categories, event_categories, event_collections, "
                "cities, regions, countries, currencies, timezones, platform_settings, feature_flags, "
                "moderation_reasons, moderation_rules, translation_overrides, risk_signals, network_events, content_fingerprints, "
                "plans, plan_prices, subscriptions, billing_customers, placement_settings, promotion_packages, package_prices, "
                "campaigns, campaign_stats_daily, promotion_credits, discount_codes, discount_redemptions, tax_rates, payments, "
                "refunds, disputes, invoices, invoice_counters, webhook_events, reconciliation_issues, "
                "event_ticketing, ticket_types, ticket_discounts, ticket_orders, ticket_order_items, tickets, ticket_checkins, "
                "ticket_requests, commission_rules, payout_accounts, payouts, "
                "member_settings, consent_records, push_subscriptions, view_history, delivery_markers, digest_items, "
                "newsletter_notes, newsletter_editions, referral_codes, referrals, referral_invites, announcements, "
                "community_groups, group_members, group_invites, group_posts, group_comments, business_favorites, "
                "business_follows, offer_stats_daily, analytics_counters, analytics_cohorts, analytics_daily, analytics_monthly, "
                "analytics_search_terms CASCADE"
            )
        )
        await conn.execute(text("DELETE FROM roles WHERE NOT is_system"))
    await seed()
    shutil.rmtree(os.environ["HK_MEDIA_ROOT"], ignore_errors=True)


@pytest.fixture
async def db():
    async with SessionLocal() as session:
        yield session


# A browser's user agent: the analytics don't count scripts (python-httpx), so tests act as a browser by default.
BROWSER = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def new_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"user-agent": BROWSER})


@pytest.fixture
async def client():
    async with new_client() as c:
        yield c


def last_mail(to: str) -> mail.Sent:
    for m in reversed(mail.OUTBOX):
        if m.to == to:
            return m
    raise AssertionError(f"no email for {to}")


def last_token(to: str, path: str) -> str:
    for m in reversed(mail.OUTBOX):
        if m.to == to:
            for link in m.links:
                if path in link:
                    return re.search(r"token=([A-Za-z0-9_\-]+)", link).group(1)
    raise AssertionError(f"no {path} email for {to}")


async def signup(c: httpx.AsyncClient, email: str, name: str = "Shirin", locale: str = "en") -> dict:
    r = await c.post("/api/auth/register", json={"display_name": name, "email": email, "password": PASSWORD, "locale": locale})
    assert r.status_code == 202, r.text
    r = await c.post("/api/auth/verify-email", json={"token": last_token(email, "/verify-email")})
    assert r.status_code == 200, r.text
    return r.json()


async def login(c: httpx.AsyncClient, email: str, password: str = PASSWORD) -> httpx.Response:
    return await c.post("/api/auth/login", json={"email": email, "password": password})


def last_code(to: str) -> str:
    """The newest administrator code emailed to `to`."""
    m = last_mail(to)
    found = re.search(r"\b(\d{6})\b", m.text)
    assert found, m.text
    return found.group(1)


async def confirm_code(c: httpx.AsyncClient, email: str, purpose: str = "sign_in") -> None:
    """Completes an administrator's two-step sign-in (or a step-up) with the emailed code."""
    me = (await c.get("/api/me")).json()
    if purpose == "sign_in" and not me.get("mfa_pending"):
        return
    mine = [m for m in mail.OUTBOX if m.to == email]
    if purpose == "step_up" or not mine or not re.search(r"\b\d{6}\b", mine[-1].subject):
        r = await c.post("/api/auth/mfa/send", json={"purpose": purpose})
        assert r.status_code == 202, r.text
    r = await c.post("/api/auth/mfa/verify", json={"code": last_code(email), "purpose": purpose})
    assert r.status_code == 200, r.text


async def admin_client() -> httpx.AsyncClient:
    c = new_client()
    r = await login(c, *ADMIN)
    assert r.status_code == 200, r.text
    await confirm_code(c, ADMIN[0])
    return c


async def role_id(c: httpx.AsyncClient, key: str) -> str:
    roles = (await c.get("/api/admin/roles")).json()
    return next(r["id"] for r in roles if r["key"] == key)


async def member_client(email: str, name: str = "Shirin", locale: str = "en") -> httpx.AsyncClient:
    """A signed-in, verified member (signing up signs in)."""
    c = new_client()
    await signup(c, email, name, locale)
    return c


async def client_with_role(email: str, role: str) -> httpx.AsyncClient:
    """A signed-in member who also holds system role `role`."""
    c = await member_client(email)
    me = (await c.get("/api/me")).json()
    a = await admin_client()
    try:
        member = await role_id(a, "member")
        rid = await role_id(a, role)
        r = await a.put(f"/api/admin/users/{me['id']}/roles", json={"role_ids": [member, rid]})
        assert r.status_code == 200, r.text
    finally:
        await a.aclose()
    await confirm_code(c, email)
    return c
