import pytest
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import EmailLog
from app.services import email as mail
from tests.conftest import PASSWORD, admin_client, client_with_role, member_client, new_client


@pytest.fixture
async def member():
    c = await member_client("m@example.com", "Mina", "fa")
    yield c
    await c.aclose()


async def test_notifications_need_a_session(client):
    assert (await client.get("/api/me/notifications")).status_code == 401
    assert (await client.get("/api/me/notification-preferences")).status_code == 401


async def _announce(admin, **kw):
    body = {"title_en": "Welcome", "title_fa": "خوش اومدی", "body_en": "Hello all", "body_fa": "سلام به همه"} | kw
    return await admin.post("/api/admin/announcements", json=body)


async def test_announcement_reaches_members_in_their_language(member):
    other = await member_client("e@example.com", "Eli", "en")
    admin = await admin_client()
    r = await _announce(admin, email=True)
    assert r.status_code == 202 and r.json()["recipients"] == 3  # two members and the administrator
    page = (await member.get("/api/me/notifications")).json()
    assert page["unread"] == 1 and page["items"][0]["kind"] == "admin.announcement"
    assert page["items"][0]["params"]["title_fa"] == "خوش اومدی"
    fa = [m for m in mail.OUTBOX if m.to == "m@example.com"][-1]
    assert fa.subject == "خوش اومدی" and "سلام به همه" in fa.text
    en = [m for m in mail.OUTBOX if m.to == "e@example.com"][-1]
    assert en.subject == "Welcome"
    log = (await admin.get("/api/admin/email-log?q=m@example.com")).json()["items"]
    assert log[0]["status"] == "sent" and log[0]["template"] == "announcement" and log[0]["attempts"] == 1
    audit = (await admin.get("/api/admin/audit?action=notification.")).json()["items"]
    assert audit[0]["data"]["recipients"] == 3
    # Only to English speakers.
    r = await _announce(admin, locales=["en"])
    assert r.json()["recipients"] == 2
    assert (await member.get("/api/me/notifications/unread")).json()["unread"] == 1
    await other.aclose()
    await admin.aclose()


async def test_only_permitted_people_send_or_read_the_log(member):
    assert (await _announce(member)).status_code == 403
    assert (await member.get("/api/admin/email-log")).status_code == 403
    mod = await client_with_role("mod@example.com", "moderator")
    assert (await _announce(mod)).status_code == 403
    assert (await mod.get("/api/admin/email-log")).status_code == 403
    admin = await admin_client()
    assert (await _announce(admin, roles=["nope"])).json()["detail"]["code"] == "unknown_role"
    assert (await _announce(admin, title_en="  ")).status_code == 422
    await mod.aclose()
    await admin.aclose()


async def test_preferences_are_respected_and_mandatory_ones_stay_on(member):
    prefs = {p["category"]: p for p in (await member.get("/api/me/notification-preferences")).json()}
    assert prefs["account"]["mandatory"] and prefs["announcements"]["channels"] == {"in_app": True, "email": True, "push": False}
    r = await member.put(
        "/api/me/notification-preferences", json={"items": [{"category": "account", "channel": "email", "enabled": False}]}
    )
    assert r.status_code == 422 and r.json()["detail"]["code"] == "mandatory_notification"
    r = await member.put(
        "/api/me/notification-preferences",
        json={
            "items": [
                {"category": "announcements", "channel": "in_app", "enabled": False},
                {"category": "announcements", "channel": "email", "enabled": False},
            ]
        },
    )
    assert r.status_code == 200
    mail.OUTBOX.clear()
    admin = await admin_client()
    await _announce(admin, email=True)
    assert (await member.get("/api/me/notifications")).json()["total"] == 0
    assert not [m for m in mail.OUTBOX if m.to == "m@example.com"]
    # Mandatory account notices still arrive.
    r = await member.post("/api/me/password", json={"current_password": PASSWORD, "new_password": "Another-pass-77"})
    assert r.status_code == 204
    assert (await member.get("/api/me/notifications")).json()["items"][0]["kind"] == "account.password_changed"
    await admin.aclose()


async def test_platform_email_switch(member):
    admin = await admin_client()
    await admin.put("/api/admin/settings", json={"values": {"notifications.email_enabled": False}})
    mail.OUTBOX.clear()
    await _announce(admin, email=True)
    assert not mail.OUTBOX
    assert (await member.get("/api/me/notifications")).json()["total"] == 1
    await admin.aclose()


async def test_reading_only_your_own(member):
    admin = await admin_client()
    await _announce(admin)
    other = await member_client("x@example.com")
    nid = (await member.get("/api/me/notifications")).json()["items"][0]["id"]
    assert (await other.post(f"/api/me/notifications/{nid}/read")).status_code == 404
    assert (await member.get("/api/me/notifications/unread")).json()["unread"] == 1
    r = await member.post(f"/api/me/notifications/{nid}/read")
    assert r.status_code == 200 and r.json()["read_at"]
    await _announce(admin)
    assert (await member.post("/api/me/notifications/read-all")).json()["marked"] == 1
    assert (await member.get("/api/me/notifications?unread_only=true")).json()["total"] == 0
    # The other member's own notification is untouched.
    assert (await other.get("/api/me/notifications/unread")).json()["unread"] == 1  # joined after the first one
    await other.aclose()
    await admin.aclose()


async def test_failed_email_is_logged(monkeypatch):
    async def broken(*a, **kw):
        raise OSError("smtp down")

    monkeypatch.setattr(mail, "deliver", broken)
    c = new_client()
    await c.post("/api/auth/register", json={"display_name": "F", "email": "f@example.com", "password": PASSWORD})
    async with SessionLocal() as db:
        row = (await db.execute(select(EmailLog).where(EmailLog.to == "f@example.com"))).scalar_one()
    assert row.status == "failed" and row.attempts == 1 and "smtp down" in row.last_error and row.template == "verify"
