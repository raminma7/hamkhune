from datetime import timedelta

from sqlalchemy import update

from app.models import EmailToken
from app.models.base import utcnow
from tests.conftest import PASSWORD, last_mail, last_token, login, new_client, signup


async def test_register_verify_and_me(client):
    me = await signup(client, "shirin@example.com", "Shirin", "fa")
    assert me["is_verified"] and me["locale"] == "fa"
    assert [r["key"] for r in me["roles"]] == ["member"]
    r = await client.get("/api/me")
    assert r.status_code == 200 and r.json()["email"] == "shirin@example.com"


async def test_register_answer_is_the_same_for_existing_accounts(client):
    await signup(client, "a@example.com")
    async with new_client() as other:
        r1 = await other.post("/api/auth/register", json={"display_name": "X", "email": "a@example.com", "password": PASSWORD})
        r2 = await other.post("/api/auth/register", json={"display_name": "X", "email": "new@example.com", "password": PASSWORD})
    assert r1.status_code == r2.status_code == 202
    assert r1.json() == r2.json()
    # The verified account got no second email.
    assert sum(1 for m in __import__("app.services.email", fromlist=["OUTBOX"]).OUTBOX if m.to == "a@example.com") == 1


async def test_weak_password_is_refused(client):
    r = await client.post("/api/auth/register", json={"display_name": "X", "email": "w@example.com", "password": "short"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "weak_password" and r.json()["detail"]["reason"] == "too_short"
    r = await client.post("/api/auth/register", json={"display_name": "X", "email": "w@example.com", "password": "onlyletterslong"})
    assert r.json()["detail"]["reason"] == "needs_letter_and_digit"


async def test_invalid_email_is_refused(client):
    r = await client.post("/api/auth/register", json={"display_name": "X", "email": "not-an-email", "password": PASSWORD})
    assert r.status_code == 422 and r.json()["detail"]["field"] == "email"


async def test_verification_link_is_single_use(client):
    await client.post("/api/auth/register", json={"display_name": "X", "email": "s@example.com", "password": PASSWORD})
    token = last_token("s@example.com", "/verify-email")
    assert (await client.post("/api/auth/verify-email", json={"token": token})).status_code == 200
    r = await client.post("/api/auth/verify-email", json={"token": token})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "invalid_token"


async def test_expired_verification_link(client, db):
    await client.post("/api/auth/register", json={"display_name": "X", "email": "e@example.com", "password": PASSWORD})
    token = last_token("e@example.com", "/verify-email")
    await db.execute(update(EmailToken).values(expires_at=utcnow() - timedelta(minutes=1)))
    await db.commit()
    r = await client.post("/api/auth/verify-email", json={"token": token})
    assert r.json()["detail"]["code"] == "expired_token"


async def test_resend_replaces_the_old_link(client):
    await client.post("/api/auth/register", json={"display_name": "X", "email": "r@example.com", "password": PASSWORD})
    old = last_token("r@example.com", "/verify-email")
    assert (await client.post("/api/auth/resend-verification", json={"email": "r@example.com"})).status_code == 202
    new = last_token("r@example.com", "/verify-email")
    assert old != new
    assert (await client.post("/api/auth/verify-email", json={"token": old})).status_code == 400
    assert (await client.post("/api/auth/verify-email", json={"token": new})).status_code == 200


async def test_unverified_user_can_sign_in_but_not_reach_admin(client):
    await client.post("/api/auth/register", json={"display_name": "X", "email": "u@example.com", "password": PASSWORD})
    r = await login(client, "u@example.com")
    assert r.status_code == 200 and r.json()["is_verified"] is False
    r = await client.get("/api/admin/users")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "email_not_verified"


async def test_wrong_password_and_lockout(client):
    await signup(client, "l@example.com")
    async with new_client() as c:
        for _ in range(5):
            r = await login(c, "l@example.com", "Wrong-pass-123")
            assert r.status_code == 401 and r.json()["detail"]["code"] == "invalid_credentials"
        r = await login(c, "l@example.com")
        assert r.status_code == 429 and r.json()["detail"]["code"] == "account_locked"


async def test_unknown_email_gives_the_same_error(client):
    r = await login(client, "nobody@example.com")
    assert r.status_code == 401 and r.json()["detail"]["code"] == "invalid_credentials"


async def test_logout_ends_the_session(client):
    await signup(client, "o@example.com")
    assert (await client.post("/api/auth/logout")).status_code == 204
    assert (await client.get("/api/me")).status_code == 401


async def test_password_reset_signs_out_everywhere(client):
    await signup(client, "p@example.com")
    async with new_client() as other:
        r = await other.post("/api/auth/forgot-password", json={"email": "p@example.com"})
        r2 = await other.post("/api/auth/forgot-password", json={"email": "missing@example.com"})
        assert r.status_code == r2.status_code == 202 and r.json() == r2.json()
        token = last_token("p@example.com", "/reset-password")
        r = await other.post("/api/auth/reset-password", json={"token": token, "password": "New-password-99"})
        assert r.status_code == 204
        r = await other.post("/api/auth/reset-password", json={"token": token, "password": "New-password-98"})
        assert r.json()["detail"]["code"] == "invalid_token"
    assert (await client.get("/api/me")).status_code == 401
    assert (await login(client, "p@example.com")).status_code == 401
    assert (await login(client, "p@example.com", "New-password-99")).status_code == 200
    assert last_mail("p@example.com").subject == "Your password changed"


async def test_email_change_needs_the_new_inbox(client):
    await signup(client, "old@example.com")
    r = await client.post("/api/me/email", json={"new_email": "new@example.com", "password": "Wrong-pass-123"})
    assert r.json()["detail"]["code"] == "wrong_password"
    r = await client.post("/api/me/email", json={"new_email": "new@example.com", "password": PASSWORD})
    assert r.status_code == 202
    assert (await client.get("/api/me")).json()["email"] == "old@example.com"
    r = await client.post("/api/auth/confirm-email-change", json={"token": last_token("new@example.com", "/confirm-email")})
    assert r.status_code == 200 and r.json()["email"] == "new@example.com"
    assert last_mail("old@example.com").subject == "Your account email changed"


async def test_email_change_to_a_taken_address(client):
    await signup(client, "taken@example.com")
    async with new_client() as c:
        await signup(c, "mover@example.com")
        await c.post("/api/me/email", json={"new_email": "taken@example.com", "password": PASSWORD})
        r = await c.post("/api/auth/confirm-email-change", json={"token": last_token("taken@example.com", "/confirm-email")})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "email_taken"


async def test_foreign_origin_writes_are_refused(client):
    r = await client.post(
        "/api/auth/login", json={"email": "x@example.com", "password": PASSWORD}, headers={"Origin": "https://evil.example"}
    )
    assert r.status_code == 403 and r.json()["detail"]["code"] == "bad_origin"


async def test_suspended_accounts_cannot_sign_in(client, db):
    from sqlalchemy import update as upd

    from app.models import User

    await signup(client, "sus@example.com")
    await db.execute(upd(User).where(User.email == "sus@example.com").values(status="suspended"))
    await db.commit()
    assert (await client.get("/api/me")).json()["detail"]["code"] == "account_suspended"
    async with new_client() as c:
        assert (await login(c, "sus@example.com")).json()["detail"]["code"] == "account_suspended"


async def test_register_rate_limit(client):
    for i in range(5):
        await client.post("/api/auth/register", json={"display_name": "X", "email": f"rl{i}@example.com", "password": PASSWORD})
    r = await client.post("/api/auth/register", json={"display_name": "X", "email": "rl9@example.com", "password": PASSWORD})
    assert r.status_code == 429 and r.json()["detail"]["code"] == "rate_limited"
