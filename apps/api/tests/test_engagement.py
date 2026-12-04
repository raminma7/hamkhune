"""Phase 8 engagement: favorites and follows, settings, double opt-in consent, unsubscribe links (page and RFC 8058
one-click), mandatory ticket notices, reminders (idempotent, timezone), digests, the newsletter, browser push and
referrals. Every business, event, price and reward here is test data created in the test."""

import re
import uuid
from datetime import timedelta
from urllib.parse import unquote

from sqlalchemy import select, update

from app.core.db import SessionLocal
from app.models import (
    ConsentRecord,
    DeliveryMarker,
    Event,
    MemberSettings,
    NewsletterEdition,
    Notification,
    PromotionCredit,
    PushSubscription,
    User,
)
from app.models.base import utcnow
from app.services import consent, engagement, newsletter, push
from app.services import email as mail
from tests import dirkit, evkit
from tests.conftest import PASSWORD, admin_client, last_mail, last_token, member_client, new_client


def token_in(m: mail.Sent, path: str) -> str:
    for link in m.links:
        if path in link:
            return unquote(re.search(r"token=([^&\s]+)", link).group(1))
    raise AssertionError(f"no {path} link in {m.subject}")


async def marketing_ready(admin, *, newsletter_on: bool = True) -> None:
    values = {
        "newsletter.sender_name": "Hamkhuneh Test",
        "newsletter.sender_address": "1 Test St, Toronto",
        "newsletter.enabled": newsletter_on,
    }
    r = await admin.put("/api/admin/settings", json={"values": values})
    assert r.status_code == 200, r.text


async def uid(c) -> uuid.UUID:
    return uuid.UUID((await c.get("/api/me")).json()["id"])


async def biz_world():
    admin = await admin_client()
    w = await dirkit.setup_world(admin)
    owner = await member_client("owner@example.org", "Owner")
    b = await dirkit.publish(owner, admin, await dirkit.create_business(owner, w))
    return admin, w, owner, b


# ---------- favorites and follows ----------


async def test_favorite_and_follow_are_separate_and_private(client):
    admin, w, owner, b = await biz_world()
    m = await member_client("m@example.org")
    assert (await client.put(f"/api/businesses/{b['id']}/favorite")).status_code == 401
    assert (await m.put(f"/api/businesses/{b['id']}/favorite")).status_code == 204
    assert (await m.put(f"/api/businesses/{b['id']}/favorite")).status_code == 204  # idempotent
    assert (await m.get(f"/api/businesses/{b['id']}/engagement")).json() == {"favorite": True, "following": False}
    favs = (await m.get("/api/me/favorites")).json()
    assert [x["id"] for x in favs["businesses"]] == [b["id"]]
    assert (await m.get("/api/me/following/businesses")).json()["items"] == []
    assert (await m.put(f"/api/businesses/{b['id']}/follow")).status_code == 204
    assert [x["id"] for x in (await m.get("/api/me/following/businesses")).json()["items"]] == [b["id"]]
    # Another member's lists are their own.
    other = await member_client("o@example.org")
    assert (await other.get("/api/me/favorites")).json()["businesses"] == []
    # An unpublished or unknown business can't be favorited.
    draft = await dirkit.create_business(owner, w, "Draft Place")
    assert (await m.put(f"/api/businesses/{draft['id']}/favorite")).status_code == 404
    assert (await m.put(f"/api/businesses/{uuid.uuid4()}/follow")).status_code == 404
    assert (await m.delete(f"/api/businesses/{b['id']}/favorite")).status_code == 204
    assert (await m.get(f"/api/businesses/{b['id']}/engagement")).json()["favorite"] is False
    for c in (admin, owner, m, other):
        await c.aclose()


async def test_followers_hear_about_offers_only_with_consent_and_status_changes():
    admin, w, owner, b = await biz_world()
    await marketing_ready(admin)
    fan = await member_client("fan@example.org", "Fan")
    fan_ok = await member_client("fan2@example.org", "Fan2")
    for c in (fan, fan_ok):
        assert (await c.put(f"/api/businesses/{b['id']}/follow")).status_code == 204
    # fan2 gives marketing consent (double opt-in).
    r = await fan_ok.post("/api/me/consent", json={"purposes": ["marketing"]})
    assert r.status_code == 200 and r.json()["marketing"] == "pending", r.text
    r = await new_client().post("/api/consent/confirm", json={"token": token_in(last_mail("fan2@example.org"), "/consent/confirm")})
    assert r.json() == {"confirmed": ["marketing"]}
    mail.OUTBOX.clear()
    body = {
        "title_en": "10% off",
        "title_fa": "۱۰ درصد تخفیف",
        "description_en": "",
        "description_fa": "",
        "starts_at": utcnow().isoformat(),
        "ends_at": (utcnow() + timedelta(days=5)).isoformat(),
    }
    r = await owner.post(f"/api/me/businesses/{b['id']}/offers", json=body)
    assert r.status_code == 201, r.text
    # Only the consenting follower got the offer email; it is marketing mail with one-click unsubscribe.
    assert [m.to for m in mail.OUTBOX] == ["fan2@example.org"]
    m = mail.OUTBOX[0]
    assert m.stream == "marketing"
    assert m.headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert "/api/unsubscribe/one-click?token=" in m.headers["List-Unsubscribe"]
    assert "1 Test St, Toronto" in m.text  # the sender's postal address
    # Both see the offer in the app.
    for c in (fan, fan_ok):
        kinds = [n["kind"] for n in (await c.get("/api/me/notifications")).json()["items"]]
        assert "business.offer" in kinds
    # A status change reaches followers by email (following category; transactional).
    mail.OUTBOX.clear()
    r = await owner.put(f"/api/me/businesses/{b['id']}/operating", json={"status": "temporarily_closed"})
    assert r.status_code == 200, r.text
    assert sorted(m.to for m in mail.OUTBOX) == ["fan2@example.org", "fan@example.org"]
    assert all(m.stream == "transactional" for m in mail.OUTBOX)
    for c in (admin, owner, fan, fan_ok):
        await c.aclose()


# ---------- consent and unsubscribe ----------


async def test_consent_needs_sender_details_and_double_opt_in(client):
    admin = await admin_client()
    m = await member_client("c@example.org")
    r = await m.post("/api/me/consent", json={"purposes": ["marketing"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "marketing_unavailable"
    await marketing_ready(admin, newsletter_on=False)
    r = await m.post("/api/me/consent", json={"purposes": ["newsletter"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "newsletter_unavailable"
    await marketing_ready(admin)
    r = await m.post("/api/me/consent", json={"purposes": ["newsletter"], "versions": {"newsletter": "0"}})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "consent_text_changed"
    r = await m.post("/api/me/consent", json={"purposes": ["newsletter", "marketing"]})
    assert r.status_code == 200
    s = r.json()
    assert s["newsletter"] == "pending" and s["marketing"] == "pending"
    token = token_in(last_mail("c@example.org"), "/consent/confirm")
    # A forged or altered token does nothing.
    assert (await client.post("/api/consent/confirm", json={"token": token[:-3] + "AAA"})).status_code == 400
    r = await client.post("/api/consent/confirm", json={"token": token})
    assert sorted(r.json()["confirmed"]) == ["marketing", "newsletter"]
    s = (await m.get("/api/me/settings")).json()
    assert s["newsletter"] == "on" and s["marketing"] == "on"
    # The record says who, when, what words and which language.
    recs = (await m.get("/api/me/consent/records")).json()["items"]
    assert {(x["purpose"], x["action"]) for x in recs} >= {
        ("newsletter", "granted"),
        ("newsletter", "confirmed"),
        ("marketing", "confirmed"),
    }
    assert all(x["text"] and x["locale"] == "en" and x["version"] == "1" for x in recs)
    # Withdrawing is one call; the old confirmation link can't switch it back on.
    s = (await m.delete("/api/me/consent/newsletter")).json()
    assert s["newsletter"] == "none"
    async with SessionLocal() as db:  # make the withdrawal clearly later than the link
        await db.execute(
            update(ConsentRecord).where(ConsentRecord.action == "withdrawn").values(created_at=utcnow() + timedelta(seconds=5))
        )
        await db.commit()
    r = await client.post("/api/consent/confirm", json={"token": token})
    assert r.json()["confirmed"] == ["marketing"]
    assert (await m.get("/api/me/settings")).json()["newsletter"] == "none"
    await admin.aclose()
    await m.aclose()


async def test_unsubscribe_page_and_one_click(client):
    admin = await admin_client()
    await marketing_ready(admin)
    m = await member_client("u@example.org")
    me = await uid(m)
    await m.post("/api/me/consent", json={"purposes": ["newsletter", "marketing"]})
    await client.post("/api/consent/confirm", json={"token": token_in(last_mail("u@example.org"), "/consent/confirm")})
    tok = consent.unsubscribe_url(me, "newsletter")
    # The page first shows what will happen (GET changes nothing: link scanners only GET).
    r = await client.get("/api/unsubscribe", params={"token": tok})
    assert (
        r.status_code == 200 and r.json()["purpose"] == "newsletter" and "@" in r.json()["email"] and r.json()["email"] != "u@example.org"
    )
    assert (await m.get("/api/me/settings")).json()["newsletter"] == "on"
    r = await client.post("/api/unsubscribe", json={"token": tok})
    assert r.status_code == 200 and r.json()["done"] is True
    assert (await m.get("/api/me/settings")).json()["newsletter"] == "none"
    # RFC 8058 one-click POST, with no session.
    tok = consent.unsubscribe_url(me, "marketing")
    r = await client.post(f"/api/unsubscribe/one-click?token={tok}", data={"List-Unsubscribe": "One-Click"})
    assert r.status_code == 200, r.text
    assert (await m.get("/api/me/settings")).json()["marketing"] == "none"
    # A category link turns that category's email off; "all" turns off every optional email but never tickets.
    r = await client.post("/api/unsubscribe", json={"token": consent.unsubscribe_url(me, "all")})
    prefs = {p["category"]: p for p in (await m.get("/api/me/notification-preferences")).json()}
    assert prefs["community"]["channels"]["email"] is False
    assert prefs["tickets"]["channels"]["email"] is True and prefs["tickets"]["mandatory"] is True
    # Tampered and unknown tokens are refused.
    bad = consent.sign("unsubscribe", f"{me}|category:tickets_fake")
    assert (await client.post("/api/unsubscribe", json={"token": bad})).status_code == 400
    assert (await client.post("/api/unsubscribe", json={"token": tok[:-2] + "zz"})).status_code == 400
    assert (await client.post("/api/unsubscribe", json={"token": consent.sign("consent", f"{me}|newsletter")})).status_code == 400
    await admin.aclose()
    await m.aclose()


async def test_mandatory_ticket_notices_cannot_be_turned_off_but_push_is_opt_in():
    m = await member_client("t@example.org")
    r = await m.put("/api/me/notification-preferences", json={"items": [{"category": "tickets", "channel": "email", "enabled": False}]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "mandatory_notification"
    r = await m.put("/api/me/notification-preferences", json={"items": [{"category": "tickets", "channel": "push", "enabled": True}]})
    assert r.status_code == 200
    tickets = next(p for p in r.json() if p["category"] == "tickets")
    assert tickets["channels"] == {"in_app": True, "email": True, "push": True}
    assert tickets["locked"] == ["in_app", "email"]
    # Push can be switched off again for a mandatory category (never its only channel).
    r = await m.put("/api/me/notification-preferences", json={"items": [{"category": "tickets", "channel": "push", "enabled": False}]})
    assert r.status_code == 200
    await m.aclose()


# ---------- settings ----------


async def test_settings_validate_places_and_categories():
    admin, w, owner, b = await biz_world()
    m = await member_client("s@example.org")
    r = await m.put("/api/me/settings", json={"city_ids": [w["toronto"]["id"]], "frequency": "daily", "reminder_week": True})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["city_ids"] == [w["toronto"]["id"]] and s["frequency"] == "daily" and s["reminder_week"] is True
    assert s["push"]["available"] is False  # no VAPID keys in tests: honestly "not available"
    assert (await m.put("/api/me/settings", json={"city_ids": [str(uuid.uuid4())]})).status_code == 422
    assert (await m.put("/api/me/settings", json={"frequency": "hourly"})).status_code == 422
    for c in (admin, owner, m):
        await c.aclose()


# ---------- reminders ----------


async def _event_starting_in(e: dict, hours: float) -> None:
    async with SessionLocal() as db:
        await db.execute(update(Event).where(Event.id == uuid.UUID(e["id"])).values(starts_at=utcnow() + timedelta(hours=hours)))
        await db.commit()


async def test_reminders_once_for_savers_who_want_them():
    admin = await admin_client()
    w = await evkit.setup_world(admin)
    org = await member_client("org@example.org", "Org")
    _, e = await evkit.live_event(org, admin, w)
    saver = await member_client("saver@example.org", "Saver", "fa")
    quiet = await member_client("quiet@example.org", "Quiet")
    weekly = await member_client("weekly@example.org", "Weekly")
    for c in (saver, quiet, weekly):
        assert (await c.put(f"/api/events/{e['id']}/save")).status_code == 204
    assert (await quiet.put("/api/me/settings", json={"reminder_day": False})).status_code == 200
    assert (await weekly.put("/api/me/settings", json={"reminder_week": True})).status_code == 200
    # A week ahead: only the member who asked for the early reminder.
    await _event_starting_in(e, 24 * 7 - 2)
    mail.OUTBOX.clear()
    async with SessionLocal() as db:
        out = await engagement.send_reminders(db)
        await db.commit()
    from app.services.notifications import send_outgoing

    await send_outgoing(out)
    assert [m.to for m in mail.OUTBOX] == ["weekly@example.org"]
    assert "in a week" in mail.OUTBOX[0].subject
    # A day ahead: savers who kept it on, once each, even if the job runs twice.
    await _event_starting_in(e, 20)
    mail.OUTBOX.clear()
    for _ in range(2):
        async with SessionLocal() as db:
            out = await engagement.send_reminders(db)
            await db.commit()
        await send_outgoing(out)
    assert sorted(m.to for m in mail.OUTBOX) == ["saver@example.org", "weekly@example.org"]
    fa = next(m for m in mail.OUTBOX if m.to == "saver@example.org")
    assert "یادآوری" in fa.subject and fa.locale == "fa"
    # The reminders category is optional: every reminder email carries an unsubscribe link.
    assert all("List-Unsubscribe" in m.headers for m in mail.OUTBOX)
    # A rescheduled event gets a new reminder.
    await _event_starting_in(e, 10)
    mail.OUTBOX.clear()
    async with SessionLocal() as db:
        out = await engagement.send_reminders(db)
        await db.commit()
    await send_outgoing(out)
    assert sorted(m.to for m in mail.OUTBOX) == ["saver@example.org", "weekly@example.org"]
    for c in (admin, org, saver, quiet, weekly):
        await c.aclose()


async def test_ticket_holders_always_get_the_day_before_reminder():
    from tests import tkkit

    admin = await admin_client()
    t = await tkkit.world(admin)
    tt = await tkkit.add_type(t["org"], t["e"], price=0)
    await tkkit.on_sale(t["org"], t["e"])
    buyer = await member_client("buyer@example.org", "Buyer")
    await tkkit.bought(buyer, t["e"], tt)
    # Even with reminders and every optional email off, the ticket reminder comes (tickets category).
    assert (await buyer.put("/api/me/settings", json={"reminder_day": False})).status_code == 200
    await _event_starting_in(t["e"], 12)
    mail.OUTBOX.clear()
    async with SessionLocal() as db:
        out = await engagement.send_reminders(db)
        await db.commit()
    from app.services.notifications import send_outgoing

    await send_outgoing(out)
    m = last_mail("buyer@example.org")
    assert "Reminder" in m.subject and "My tickets" in m.text
    assert "List-Unsubscribe" not in m.headers  # a mandatory notice
    kinds = [n["kind"] for n in (await buyer.get("/api/me/notifications")).json()["items"]]
    assert "ticket.reminder" in kinds
    for c in (admin, t["org"], buyer):
        await c.aclose()


# ---------- digests ----------


async def test_daily_digest_collects_optional_email_at_the_local_hour():
    admin, w, owner, b = await biz_world()
    fan = await member_client("d@example.org", "Digest")
    await fan.put("/api/me/location", json={"country": "CA", "city_id": w["toronto"]["id"]})
    assert (await fan.put("/api/me/settings", json={"frequency": "daily"})).status_code == 200
    assert (await fan.put(f"/api/businesses/{b['id']}/follow")).status_code == 204
    mail.OUTBOX.clear()
    await owner.put(f"/api/me/businesses/{b['id']}/operating", json={"status": "temporarily_closed"})
    assert [m.to for m in mail.OUTBOX] == []  # waits for the digest
    hour = 8
    from zoneinfo import ZoneInfo

    now = utcnow().astimezone(ZoneInfo("America/Toronto")).replace(hour=hour, minute=5).astimezone(ZoneInfo("UTC"))
    async with SessionLocal() as db:
        await db.execute(update(MemberSettings).values(frequency="daily"))
        early = await engagement.send_digests(db, now - timedelta(hours=1))
        assert early == []
        out = await engagement.send_digests(db, now)
        again = await engagement.send_digests(db, now)
        await db.commit()
    assert len(out) == 1 and again == []
    assert out[0].template == "digest" and out[0].unsubscribe
    assert out[0].params["items"][0]["title"].startswith("News from")
    for c in (admin, owner, fan):
        await c.aclose()


# ---------- the newsletter ----------


async def test_newsletter_goes_to_confirmed_subscribers_once_and_skips_empty_weeks():
    admin = await admin_client()
    w = await evkit.setup_world(admin)
    await marketing_ready(admin)
    sub = await member_client("sub@example.org", "Sub")
    nosub = await member_client("nosub@example.org", "NoSub")
    for c in (sub, nosub):
        await c.put("/api/me/location", json={"country": "CA", "city_id": w["toronto"]["id"]})
    await sub.post("/api/me/consent", json={"purposes": ["newsletter"]})
    await new_client().post("/api/consent/confirm", json={"token": token_in(last_mail("sub@example.org"), "/consent/confirm")})
    from zoneinfo import ZoneInfo

    tz = ZoneInfo("America/Toronto")
    local = utcnow().astimezone(tz)
    r = await admin.put("/api/admin/settings", json={"values": {"newsletter.weekday": local.isoweekday(), "newsletter.hour": local.hour}})
    assert r.status_code == 200
    # Nothing published in Toronto yet: the edition is skipped, no email.
    mail.OUTBOX.clear()
    async with SessionLocal() as db:
        out = await newsletter.tick(db)
        await db.commit()
    assert out == []
    async with SessionLocal() as db:
        ed = (await db.execute(select(NewsletterEdition).where(NewsletterEdition.city_id == uuid.UUID(w["toronto"]["id"])))).scalar_one()
        assert ed.status == "skipped"
        await db.delete(ed)
        await db.commit()
    org = await member_client("org@example.org", "Org")
    await evkit.live_event(org, admin, w, starts_local=evkit.future(days=3))
    async with SessionLocal() as db:
        out = await newsletter.tick(db)
        again = await newsletter.tick(db)
        await db.commit()
    assert again == []
    assert [o.to for o in out] == ["sub@example.org"]
    o = out[0]
    assert o.stream == "marketing" and o.unsubscribe
    assert consent.parse_unsubscribe(o.unsubscribe)[1] == "newsletter"
    assert o.params["sections"]["events"][0][0] == "Yalda Night"
    assert o.params["sections"]["sponsored"] == []  # nothing sold: no invented sponsorship
    for c in (admin, sub, nosub, org):
        await c.aclose()


async def test_newsletter_admin_needs_permission():
    m = await member_client("x@example.org")
    assert (await m.get("/api/admin/newsletter/status")).status_code == 403
    assert (await m.get("/api/admin/referrals")).status_code == 403
    admin = await admin_client()
    s = (await admin.get("/api/admin/newsletter/status")).json()
    assert s["enabled"] is False and s["marketing_ready"] is False
    await m.aclose()
    await admin.aclose()


# ---------- push ----------


def test_push_encryption_round_trip():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    ua = ec.generate_private_key(ec.SECP256R1())
    pub = ua.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth = b"0123456789abcdef"
    body = push.encrypt(b'{"title":"hi"}', push.b64u(pub), push.b64u(auth))
    assert push.decrypt(body, ua, push.b64u(auth)) == b'{"title":"hi"}'


async def test_push_subscriptions_are_limited_to_known_services(monkeypatch):
    m = await member_client("p@example.org")
    keys = {"p256dh": "B" + "A" * 86, "auth": "c2VjcmV0c2VjcmV0"}
    r = await m.post("/api/me/push/subscriptions", json={"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": keys})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "push_unavailable"  # no keys configured
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    from app.core.config import get_settings

    k = ec.generate_private_key(ec.SECP256R1())
    priv = push.b64u(k.private_numbers().private_value.to_bytes(32, "big"))
    pub = push.b64u(k.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    s = get_settings()
    monkeypatch.setattr(s, "vapid_public_key", pub)
    monkeypatch.setattr(s, "vapid_private_key", priv)
    monkeypatch.setattr(s, "vapid_subject", "mailto:test@example.org")
    r = await m.post("/api/me/push/subscriptions", json={"endpoint": "https://evil.example.com/push", "keys": keys})
    assert r.status_code == 422
    r = await m.post("/api/me/push/subscriptions", json={"endpoint": "http://fcm.googleapis.com/fcm/send/abc", "keys": keys})
    assert r.status_code == 422
    ua = ec.generate_private_key(ec.SECP256R1())
    real = {
        "p256dh": push.b64u(ua.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)),
        "auth": push.b64u(b"0123456789abcdef"),
    }
    r = await m.post("/api/me/push/subscriptions", json={"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": real})
    assert r.status_code == 201, r.text
    sent: list = []

    async def transport(endpoint, headers, body):
        sent.append((endpoint, headers, push.decrypt(body, ua, push.b64u(b"0123456789abcdef"))))
        return 201

    monkeypatch.setattr(push, "TRANSPORT", transport)
    r = await m.post("/api/me/push/test")
    assert r.status_code == 202, r.text
    assert len(sent) == 1
    assert sent[0][1]["Authorization"].startswith("vapid t=")
    assert b"Browser notifications work" in sent[0][2]

    async def gone(endpoint, headers, body):
        return 410

    monkeypatch.setattr(push, "TRANSPORT", gone)
    await m.post("/api/me/push/test")
    async with SessionLocal() as db:
        assert (await db.execute(select(PushSubscription))).scalars().first() is None
    await m.aclose()


# ---------- viewing history ----------


async def test_history_is_off_until_turned_on_and_can_be_cleared():
    admin, w, owner, b = await biz_world()
    m = await member_client("h@example.org")
    assert (await m.post("/api/me/history/views", json={"kind": "business", "id": b["id"]})).status_code == 204
    assert (await m.get("/api/me/history")).json()["items"] == []
    r = await m.put("/api/me/history", json={"enabled": True})
    assert r.status_code == 200
    await m.post("/api/me/history/views", json={"kind": "business", "id": b["id"]})
    assert len((await m.get("/api/me/history")).json()["items"]) == 1
    other = await member_client("h2@example.org")
    assert (await other.get("/api/me/history")).json()["items"] == []
    assert (await m.delete("/api/me/history")).status_code == 204
    assert (await m.get("/api/me/history")).json()["items"] == []
    for c in (admin, owner, m, other):
        await c.aclose()


# ---------- referrals ----------


async def test_referral_link_counts_on_confirmation_and_reward_is_off_until_configured():
    admin, w, owner, b = await biz_world()
    info = (await owner.get("/api/me/referrals")).json()
    code = info["code"]
    assert info["rewards"]["available"] is False
    c = new_client()
    r = await c.post(
        "/api/auth/register", json={"display_name": "New", "email": "new@example.org", "password": PASSWORD, "locale": "en", "ref": code}
    )
    assert r.status_code == 202
    await c.post("/api/auth/verify-email", json={"token": last_token("new@example.org", "/verify-email")})
    info = (await owner.get("/api/me/referrals")).json()
    assert info["confirmed"] == 1
    async with SessionLocal() as db:
        assert (await db.execute(select(PromotionCredit))).scalars().first() is None  # no reward configured
    # Configured: a placement and days. The next confirmed referral gives the owner's business credit days.
    r = await admin.put("/api/admin/settings", json={"values": {"referrals.reward_days": 3, "referrals.reward_placement": "home"}})
    assert r.status_code == 200, r.text
    c2 = new_client()
    await c2.post(
        "/api/auth/register", json={"display_name": "New2", "email": "new2@example.org", "password": PASSWORD, "locale": "en", "ref": code}
    )
    await c2.post("/api/auth/verify-email", json={"token": last_token("new2@example.org", "/verify-email")})
    async with SessionLocal() as db:
        credit = (await db.execute(select(PromotionCredit))).scalar_one()
        assert credit.days == 3 and credit.placement == "home" and credit.reason == "referral"
    # The overview masks emails.
    rows = (await admin.get("/api/admin/referrals")).json()["items"]
    assert all("new" not in (x["referred"]["email"] or "").split("@")[0][1:] for x in rows)
    # Invitations: the same answer for any address, rate-limited, and no email to an existing member.
    mail.OUTBOX.clear()
    r = await owner.post("/api/me/referrals/invite", json={"email": "friend@example.org"})
    assert r.status_code == 202
    assert last_mail("friend@example.org").subject
    r = await owner.post("/api/me/referrals/invite", json={"email": "new@example.org"})
    assert r.status_code == 202
    assert all(m.to != "new@example.org" for m in mail.OUTBOX)
    for x in (admin, owner, c, c2):
        await x.aclose()


async def test_markers_make_sends_idempotent(db):
    u = (await db.execute(select(User).limit(1))).scalar_one()
    assert await engagement.mark(db, u.id, "test:1") is True
    assert await engagement.mark(db, u.id, "test:1") is False
    await db.commit()
    assert (await db.execute(select(DeliveryMarker).where(DeliveryMarker.key == "test:1"))).scalar_one()
    assert (await db.execute(select(Notification))).scalars().first() is None
