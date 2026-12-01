import os

os.environ.setdefault("HK_DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/hamkhuneh_test")
os.environ["HK_ENV"] = "test"
os.environ["HK_EMAIL_BACKEND"] = "memory"
os.environ["HK_QUEUE"] = "inline"
os.environ["HK_ADMIN_EMAIL"] = "root@example.org"
os.environ["HK_ADMIN_PASSWORD"] = "Admin-pass-123"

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

PASSWORD = "Correct-horse-42"
ADMIN = ("root@example.org", "Admin-pass-123")


@pytest.fixture(scope="session", autouse=True)
async def database():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    await seed()
    yield
    await engine.dispose()


@pytest.fixture(autouse=True)
async def clean(database):
    ratelimit.set_redis(fakeredis.FakeAsyncRedis(decode_responses=True))
    mail.OUTBOX.clear()
    yield
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE audit_log, email_tokens, sessions, user_roles, users CASCADE"))
        await conn.execute(text("DELETE FROM roles WHERE NOT is_system"))
    await seed()


@pytest.fixture
async def db():
    async with SessionLocal() as session:
        yield session


def new_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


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


async def admin_client() -> httpx.AsyncClient:
    c = new_client()
    r = await login(c, *ADMIN)
    assert r.status_code == 200, r.text
    return c


async def role_id(c: httpx.AsyncClient, key: str) -> str:
    roles = (await c.get("/api/admin/roles")).json()
    return next(r["id"] for r in roles if r["key"] == key)
