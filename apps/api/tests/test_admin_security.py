"""Phase 5: administrators' emailed sign-in codes, step-up, masked personal data and revealing it."""

from datetime import timedelta

from sqlalchemy import update

from app.models import LoginCode, Session
from app.models.base import utcnow
from tests.conftest import (
    ADMIN,
    admin_client,
    client_with_role,
    confirm_code,
    last_code,
    last_mail,
    login,
    member_client,
    new_client,
)


async def test_admin_sign_in_needs_the_emailed_code(db):
    c = new_client()
    r = await login(c, *ADMIN)
    assert r.status_code == 200 and r.json()["mfa_pending"] is True
    # Administrative permissions are held back until the code is entered.
    assert "admin.access" not in r.json()["permissions"]
    r = await c.get("/api/admin/users")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "mfa_required"
    mail = last_mail(ADMIN[0])
    assert last_code(ADMIN[0]) in mail.subject
    # A wrong code is refused and counted.
    r = await c.post("/api/auth/mfa/verify", json={"code": "000000" if last_code(ADMIN[0]) != "000000" else "111111"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "invalid_code" and r.json()["detail"]["attempts_left"] == 4
    r = await c.post("/api/auth/mfa/verify", json={"code": last_code(ADMIN[0])})
    assert r.status_code == 200 and r.json()["mfa_pending"] is False and "admin.access" in r.json()["permissions"]
    assert (await c.get("/api/admin/users")).status_code == 200
    # The code works once.
    r = await c.post("/api/auth/mfa/verify", json={"code": last_code(ADMIN[0])})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "code_not_found"
    log = (await c.get("/api/admin/audit", params={"action": "auth.mfa_"})).json()["items"]
    assert {e["action"] for e in log} >= {"auth.mfa_sent", "auth.mfa_verified", "auth.mfa_failed"}
    await c.aclose()


async def test_codes_expire_and_die_after_five_tries(db):
    c = new_client()
    await login(c, *ADMIN)
    good = last_code(ADMIN[0])
    bad = "123456" if good != "123456" else "654321"
    for left in (4, 3, 2, 1, 0):
        r = await c.post("/api/auth/mfa/verify", json={"code": bad})
        assert r.json()["detail"]["attempts_left"] == left
    r = await c.post("/api/auth/mfa/verify", json={"code": good})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "code_not_found"
    # A new code, then let it expire.
    assert (await c.post("/api/auth/mfa/send", json={"purpose": "sign_in"})).status_code == 202
    await db.execute(update(LoginCode).values(expires_at=utcnow() - timedelta(minutes=1)))
    await db.commit()
    r = await c.post("/api/auth/mfa/verify", json={"code": last_code(ADMIN[0])})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "code_expired"
    await c.aclose()


async def test_members_need_no_code_and_member_routes_keep_working():
    m = await member_client("member@example.com")
    me = (await m.get("/api/me")).json()
    assert me["mfa_pending"] is False
    r = await m.post("/api/auth/mfa/send", json={"purpose": "sign_in"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "mfa_not_needed"
    # An administrator who hasn't entered the code can still use member features.
    a = new_client()
    await login(a, *ADMIN)
    assert (await a.get("/api/me/notifications")).status_code == 200
    assert (await a.get("/api/admin/overview")).status_code == 403
    await a.aclose()
    await m.aclose()


async def test_step_up_for_sensitive_actions(db):
    a = await admin_client()
    target = await member_client("target@example.com")
    tid = (await target.get("/api/me")).json()["id"]
    # Fresh code: allowed.
    assert (await a.post(f"/api/admin/users/{tid}/suspend", json={"reason": "Spam"})).status_code == 200
    # Twenty minutes later, the most sensitive actions ask again.
    await db.execute(update(Session).values(mfa_at=utcnow() - timedelta(minutes=20)))
    await db.commit()
    r = await a.post(f"/api/admin/users/{tid}/reactivate")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "step_up_required"
    assert (await a.put("/api/admin/settings", json={"values": {"reports.max_per_day": 5}})).status_code == 403
    assert (await a.get("/api/admin/users")).status_code == 200  # reading doesn't
    await confirm_code(a, ADMIN[0], "step_up")
    assert (await a.post(f"/api/admin/users/{tid}/reactivate")).status_code == 200
    await a.aclose()
    await target.aclose()


async def test_emails_are_masked_and_revealing_is_logged():
    a = await admin_client()
    m = await member_client("shirin.k@example.com")
    uid = (await m.get("/api/me")).json()["id"]
    users = (await a.get("/api/admin/users", params={"q": "shirin"})).json()["items"]
    assert users[0]["email"] == "s***@e***.com"
    assert (await a.get(f"/api/admin/users/{uid}")).json()["email"] == "s***@e***.com"
    audit = (await a.get("/api/admin/audit")).json()["items"]
    assert all(e["ip"] is None or e["ip"].endswith(".x") or e["ip"].endswith("…") for e in audit)
    r = await a.post("/api/admin/pii/reveal", json={"target_type": "user", "target_id": uid, "field": "email"})
    assert r.status_code == 200 and r.json()["value"] == "shirin.k@example.com"
    log = (await a.get("/api/admin/audit", params={"action": "pii.revealed"})).json()["items"]
    assert log[0]["target_id"] == uid and log[0]["data"]["field"] == "email"
    # Moderators see masked data but can't reveal it.
    mod = await client_with_role("mod@example.com", "moderator")
    r = await mod.post("/api/admin/pii/reveal", json={"target_type": "user", "target_id": uid, "field": "email"})
    assert r.status_code == 403
    r = await a.post("/api/admin/pii/reveal", json={"target_type": "user", "target_id": uid, "field": "phone"})
    assert r.status_code == 422
    for c in (a, m, mod):
        await c.aclose()


async def test_new_permissions_are_given_to_the_right_roles():
    mod = await client_with_role("mod2@example.com", "moderator")
    perms = set((await mod.get("/api/me")).json()["permissions"])
    assert {"appeals.review", "signals.review"} <= perms
    assert not {"pii.reveal", "moderation.configure", "translations.manage"} & perms
    adm = await client_with_role("adm@example.com", "administrator")
    perms = set((await adm.get("/api/me")).json()["permissions"])
    assert {"moderation.configure", "translations.manage", "appeals.review", "signals.review"} <= perms
    assert "pii.reveal" not in perms
    await mod.aclose()
    await adm.aclose()


async def test_session_with_code_does_not_carry_to_new_sign_in():
    a = await admin_client()
    b = new_client()
    r = await b.post("/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]})
    assert r.json()["mfa_pending"] is True
    assert (await b.get("/api/admin/overview")).status_code == 403
    assert (await a.get("/api/admin/overview")).status_code == 200
    await a.aclose()
    await b.aclose()
