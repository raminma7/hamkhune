"""Phase 5: configurable reasons and requirements, appeals, abuse signals, translations, event lifecycle and the
administration's lists (overview, reviews, suspensions)."""

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import update

from app.main import app
from app.models import Event, User
from app.models.base import utcnow
from app.services import events as evs
from tests import dirkit, evkit
from tests.conftest import admin_client, client_with_role, confirm_code, last_mail, member_client, new_client
from tests.test_media import image_bytes, upload


def net_client() -> httpx.AsyncClient:
    """A client calling from a public test address (TEST-NET-3), like a real visitor."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("203.0.113.7", 40000)), base_url="http://test")


@pytest.fixture
async def admin():
    c = await admin_client()
    yield c
    await c.aclose()


async def _reason(admin, key, actions, types=(), **extra):
    body = {"key": key, "label_en": key.title(), "label_fa": "دلیل " + key, "actions": list(actions), "content_types": list(types)}
    r = await admin.post("/api/admin/moderation/reasons", json=body | extra)
    assert r.status_code == 201, r.text
    return r.json()


# ---------- reasons and requirements ----------


async def test_custom_reasons_replace_the_built_in_list_per_type_and_action(admin):
    owner = await member_client("owner@example.com", "Sara", "fa")
    m = (await upload(owner, image_bytes())).json()
    # Built-in list while there is none.
    r = await new_client().get("/api/moderation/reasons", params={"action": "suspend", "type": "media"})
    assert [x["key"] for x in r.json()][:2] == ["spam", "offensive"] and r.json()[0]["custom"] is False
    blurry = await _reason(admin, "blurry", ["reject", "suspend"], ["media"], help_en="Upload a sharper photo.", note_required=True)
    await _reason(admin, "fake_venue", ["reject"], ["event"])
    choices = (await new_client().get("/api/moderation/reasons", params={"action": "suspend", "type": "media"})).json()
    assert [x["key"] for x in choices] == ["c_blurry"] and choices[0]["label_fa"] == "دلیل blurry"
    # Events keep their own; reports still use the built-in list.
    ev = (await new_client().get("/api/moderation/reasons", params={"action": "reject", "type": "event"})).json()
    assert [x["key"] for x in ev] == ["c_fake_venue"]
    rep = (await new_client().get("/api/moderation/reasons", params={"action": "report", "type": "media"})).json()
    assert rep[0]["custom"] is False
    # A built-in reason no longer applies to media; the custom one needs its note.
    r = await admin.post(f"/api/admin/moderation/media/{m['id']}/transition", json={"status": "suspended", "reason": "spam"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "reason_required"
    r = await admin.post(f"/api/admin/moderation/media/{m['id']}/transition", json={"status": "suspended", "reason": "c_blurry"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "note_required"
    r = await admin.post(
        f"/api/admin/moderation/media/{m['id']}/transition", json={"status": "suspended", "reason": "c_blurry", "note": "Too small"}
    )
    assert r.status_code == 200
    # The owner hears the administrators' own wording in their language.
    mail = last_mail("owner@example.com")
    assert "دلیل blurry" in mail.text
    hist = (await admin.get(f"/api/admin/moderation/media/{m['id']}/history")).json()
    assert hist[0]["reason"] == "c_blurry" and hist[0]["reason_labels"] == {"en": "Blurry", "fa": "دلیل blurry"}
    # Used reasons can't be deleted, only switched off; switching off brings back the built-in list.
    assert (await admin.delete(f"/api/admin/moderation/reasons/{blurry['id']}")).status_code == 409
    body = {k: blurry[k] for k in ("label_en", "label_fa", "help_en", "help_fa", "content_types", "actions", "note_required")}
    r = await admin.patch(f"/api/admin/moderation/reasons/{blurry['id']}", json=body | {"enabled": False})
    assert r.status_code == 200 and r.json()["used"] == 1
    choices = (await new_client().get("/api/moderation/reasons", params={"action": "suspend", "type": "media"})).json()
    assert choices[0]["key"] == "spam"
    log = (await admin.get("/api/admin/audit", params={"action": "moderation.reason"})).json()["items"]
    assert {e["action"] for e in log} == {"moderation.reason_created", "moderation.reason_updated"}
    await owner.aclose()


async def test_reason_validation_and_permissions(admin):
    r = await admin.post("/api/admin/moderation/reasons", json={"key": "x", "label_en": "X", "label_fa": "ا", "actions": []})
    assert r.status_code == 422
    r = await admin.post(
        "/api/admin/moderation/reasons",
        json={"key": "x", "label_en": "X", "label_fa": "ا", "actions": ["reject"], "content_types": ["nope"]},
    )
    assert r.status_code == 422
    await _reason(admin, "dup", ["reject"])
    r = await admin.post("/api/admin/moderation/reasons", json={"key": "dup", "label_en": "X", "label_fa": "ا", "actions": ["reject"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "key_taken"
    mod = await client_with_role("mod@example.com", "moderator")
    assert (await mod.get("/api/admin/moderation/reasons")).status_code == 403
    assert (await mod.get("/api/admin/moderation/rules")).status_code == 403
    m = await member_client("m@example.com")
    assert (
        await m.post("/api/admin/moderation/reasons", json={"key": "y", "label_en": "Y", "label_fa": "ی", "actions": ["reject"]})
    ).status_code == 403
    assert (await new_client().get("/api/admin/moderation/reasons")).status_code == 401
    await mod.aclose()
    await m.aclose()


async def test_rules_note_and_auto_hold_after_reports(admin):
    rules = (await admin.get("/api/admin/moderation/rules")).json()
    media = next(r for r in rules if r["content_type"] == "media")
    assert media["pre_approval"] is False and media["auto_hold_reports"] == 0
    r = await admin.put(
        "/api/admin/moderation/rules/media",
        json={"pre_approval": False, "min_account_hours": 0, "auto_hold_reports": 2, "hold_flagged": True, "note_required": True},
    )
    assert r.status_code == 200 and r.json()["auto_hold_reports"] == 2
    owner = await member_client("owner@example.com")
    m = (await upload(owner, image_bytes())).json()
    assert m["status"] == "published"
    # The rule makes every suspension carry a note.
    r = await admin.post(f"/api/admin/moderation/media/{m['id']}/transition", json={"status": "suspended", "reason": "spam"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "note_required"
    # Two people report it: it goes back to review, and the owner is told.
    for i in range(2):
        c = await member_client(f"r{i}@example.com")
        r = await c.post("/api/reports", json={"target_type": "media", "target_id": m["id"], "reason": "spam"})
        assert r.status_code == 201, r.text
        await c.aclose()
    assert (await owner.get(f"/api/media/{m['id']}")).json()["status"] == "pending"
    kinds = [n["kind"] for n in (await owner.get("/api/me/notifications")).json()["items"]]
    assert "content.held" in kinds
    hist = (await admin.get(f"/api/admin/moderation/media/{m['id']}/history")).json()
    assert hist[0]["to_status"] == "pending" and hist[0]["actor_email"] is None
    signals = (await admin.get("/api/admin/signals")).json()
    assert signals["open"].get("many_reports") == 1
    await owner.aclose()


async def test_min_account_age_holds_new_accounts(admin):
    w = await dirkit.setup_world(admin)
    await dirkit.approval(admin, businesses=False)
    r = await admin.put(
        "/api/admin/moderation/rules/business",
        json={"pre_approval": False, "min_account_hours": 48, "auto_hold_reports": 0, "hold_flagged": True, "note_required": False},
    )
    assert r.status_code == 200
    c = await member_client("new@example.com")
    b = await dirkit.create_business(c, w)
    r = await c.post(f"/api/me/businesses/{b['id']}/submit")
    assert r.json()["status"] == "pending"
    await c.aclose()


# ---------- appeals ----------


async def test_appeal_a_rejection_and_uphold_it(admin):
    owner = await member_client("owner@example.com", "Sara", "fa")
    await admin.put("/api/admin/settings", json={"values": {"moderation.media_pre_approval": True}})
    m = (await upload(owner, image_bytes())).json()
    r = await admin.post(f"/api/admin/moderation/media/{m['id']}/transition", json={"status": "rejected", "reason": "spam"})
    assert r.status_code == 200
    chk = (await owner.get("/api/appeals/check", params={"subject_type": "media", "subject_id": m["id"]})).json()
    assert chk["can_appeal"] is True and chk["decision"] == "rejected" and chk["reason"] == "spam"
    # Someone else can't see or appeal it.
    other = await member_client("other@example.com")
    assert (await other.get("/api/appeals/check", params={"subject_type": "media", "subject_id": m["id"]})).status_code == 404
    r = await other.post("/api/appeals", json={"subject_type": "media", "subject_id": m["id"], "message": "Please look again at this."})
    assert r.status_code == 404
    r = await owner.post("/api/appeals", json={"subject_type": "media", "subject_id": m["id"], "message": "It's my own photo, not spam."})
    assert r.status_code == 201, r.text
    appeal = r.json()
    r = await owner.post("/api/appeals", json={"subject_type": "media", "subject_id": m["id"], "message": "Again, please look at it."})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "already_appealed"
    # Reviewers: members can't decide.
    assert (await other.get("/api/admin/appeals")).status_code == 403
    mod = await client_with_role("mod@example.com", "moderator")
    lst = (await mod.get("/api/admin/appeals")).json()
    assert lst["total"] == 1 and lst["items"][0]["appellant_email"] == "o***@e***.com" and lst["open"] == {"media": 1}
    r = await mod.post(f"/api/admin/appeals/{appeal['id']}/decide", json={"outcome": "upheld", "note": "Agreed."})
    assert r.status_code == 200 and r.json()["status"] == "upheld"
    assert (await owner.get(f"/api/media/{m['id']}")).json()["status"] == "published"
    mine = (await owner.get("/api/me/appeals")).json()
    assert mine[0]["status"] == "upheld"
    assert "appeal.decided" in [n["kind"] for n in (await owner.get("/api/me/notifications")).json()["items"]]
    assert "پذیرفته" in last_mail("owner@example.com").subject
    r = await mod.post(f"/api/admin/appeals/{appeal['id']}/decide", json={"outcome": "denied", "reason": "spam"})
    assert r.status_code == 409
    log = (await admin.get("/api/admin/audit", params={"action": "appeal."})).json()["items"]
    assert {e["action"] for e in log} == {"appeal.filed", "appeal.decided"}
    for c in (owner, other, mod):
        await c.aclose()


async def test_appeal_denied_with_a_reason_and_window(admin, db):
    owner = await member_client("owner@example.com")
    m = (await upload(owner, image_bytes())).json()
    await admin.post(f"/api/admin/moderation/media/{m['id']}/transition", json={"status": "suspended", "reason": "offensive"})
    a = (await owner.post("/api/appeals", json={"subject_type": "media", "subject_id": m["id"], "message": "Please check again."})).json()
    r = await admin.post(f"/api/admin/appeals/{a['id']}/decide", json={"outcome": "denied"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "reason_required"
    await _reason(admin, "still_breaks_rules", ["appeal"])
    r = await admin.post(f"/api/admin/appeals/{a['id']}/decide", json={"outcome": "denied", "reason": "c_still_breaks_rules"})
    assert r.status_code == 200 and r.json()["reason_labels"]["en"] == "Still_Breaks_Rules"
    assert (await owner.get(f"/api/media/{m['id']}")).json()["status"] == "suspended"
    # Withdrawing a decided appeal is refused.
    assert (await owner.post(f"/api/appeals/{a['id']}/withdraw")).status_code == 409
    # Past the window, a new decision can't be appealed.
    m2 = (await upload(owner, image_bytes())).json()
    await admin.post(f"/api/admin/moderation/media/{m2['id']}/transition", json={"status": "suspended", "reason": "spam"})
    await admin.put("/api/admin/settings", json={"values": {"moderation.appeal_days": 1}})
    from app.models import ModerationEvent

    await db.execute(update(ModerationEvent).where(ModerationEvent.target_id == m2["id"]).values(created_at=utcnow() - timedelta(days=2)))
    await db.commit()
    r = await owner.post("/api/appeals", json={"subject_type": "media", "subject_id": m2["id"], "message": "Please check again."})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "appeal_window_closed"
    await owner.aclose()


async def test_suspended_account_appeals_without_a_session(admin):
    m = await member_client("banned@example.com")
    uid = (await m.get("/api/me")).json()["id"]
    await admin.post(f"/api/admin/users/{uid}/suspend", json={"reason": "Spam"})
    c = new_client()
    r = await c.post("/api/auth/appeal", json={"email": "banned@example.com", "password": "wrong-pass-1", "message": "I'm not a spammer."})
    assert r.status_code == 401
    r = await c.post(
        "/api/auth/appeal", json={"email": "banned@example.com", "password": "Correct-horse-42", "message": "I'm not a spammer."}
    )
    assert r.status_code == 201, r.text
    lst = (await admin.get("/api/admin/appeals", params={"subject_type": "account"})).json()
    assert lst["items"][0]["subject"]["status"] == "suspended"
    # A reviewer without users.suspend can't decide account appeals.
    await admin.post(
        "/api/admin/roles",
        json={"key": "appeals_only", "name_en": "Appeals", "name_fa": "تجدیدنظر", "permissions": ["admin.access", "appeals.review"]},
    )
    rev = await client_with_role("rev@example.com", "member")
    me = (await rev.get("/api/me")).json()
    roles = (await admin.get("/api/admin/roles")).json()
    ids = [x["id"] for x in roles if x["key"] in ("member", "appeals_only")]
    await admin.put(f"/api/admin/users/{me['id']}/roles", json={"role_ids": ids})
    await confirm_code(rev, "rev@example.com")
    aid = lst["items"][0]["id"]
    r = await rev.post(f"/api/admin/appeals/{aid}/decide", json={"outcome": "upheld"})
    assert r.status_code == 403
    r = await admin.post(f"/api/admin/appeals/{aid}/decide", json={"outcome": "upheld"})
    assert r.status_code == 200
    assert (await c.post("/api/auth/login", json={"email": "banned@example.com", "password": "Correct-horse-42"})).status_code == 200
    # Not suspended any more: nothing to appeal.
    r = await new_client().post(
        "/api/auth/appeal", json={"email": "banned@example.com", "password": "Correct-horse-42", "message": "Another message here."}
    )
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_suspended"
    await rev.aclose()


async def test_rejected_claim_appeal_goes_back_to_the_queue(admin):
    w = await dirkit.setup_world(admin)
    r = await admin.post(
        "/api/admin/directory/businesses",
        json={
            "name": "Unclaimed Cafe",
            "description_en": "Tea.",
            "location": {"city_id": w["toronto"]["id"]},
            "category_ids": [w["food"]["id"]],
        },
    )
    assert r.status_code == 201, r.text
    b = r.json()
    assert (await admin.post(f"/api/me/businesses/{b['id']}/submit")).json()["status"] == "published"
    c = await member_client("claimer@example.com")
    doc = await dirkit.upload(c, pdf=True)
    r = await c.post(f"/api/businesses/{b['id']}/claims", json={"method": "documents", "document_ids": [doc["id"]], "message": "Mine"})
    assert r.status_code == 201, r.text
    claim = r.json()
    r = await admin.post(f"/api/admin/directory/claims/{claim['id']}/reject", json={"reason": "fraud"})
    assert r.status_code == 200, r.text
    r = await c.post("/api/appeals", json={"subject_type": "claim", "subject_id": claim["id"], "message": "Here is my licence."})
    assert r.status_code == 201, r.text
    r = await admin.post(f"/api/admin/appeals/{r.json()['id']}/decide", json={"outcome": "upheld"})
    assert r.status_code == 200
    claims = (await admin.get("/api/admin/directory/claims")).json()["items"]
    assert claims[0]["id"] == claim["id"] and claims[0]["status"] == "pending"
    await c.aclose()


# ---------- abuse signals ----------


async def test_signup_burst_flags_the_network_and_tightens_limits(admin):
    await admin.put("/api/admin/settings", json={"values": {"trust.signup_burst": 3}})
    # The machine itself (local tools, these tests' default client) is never counted.
    for i in range(3):
        c = new_client()
        await c.post(
            "/api/auth/register",
            json={"display_name": "Me", "email": f"local{i}@example.com", "password": "Correct-horse-42", "locale": "en"},
        )
    assert (await admin.get("/api/admin/signals")).json()["total"] == 0
    for i in range(3):
        c = net_client()
        r = await c.post(
            "/api/auth/register",
            json={"display_name": "Bot", "email": f"bot{i}@example.com", "password": "Correct-horse-42", "locale": "en"},
        )
        assert r.status_code == 202
        await c.aclose()
    sig = (await admin.get("/api/admin/signals")).json()
    assert sig["open"] == {"signup_burst": 1} and sig["items"][0]["subject_type"] == "network"
    assert sig["flagged_accounts"] == 1
    # The network's sign-up limit is now divided by trust.rate_factor (5/600 → 1/600): already used up.
    c = net_client()
    r = await c.post(
        "/api/auth/register", json={"display_name": "Bot", "email": "bot9@example.com", "password": "Correct-horse-42", "locale": "en"}
    )
    assert r.status_code == 429
    sid = sig["items"][0]["id"]
    r = await admin.post(f"/api/admin/signals/{sid}/resolve", json={"outcome": "cleared", "note": "Office network"})
    assert r.status_code == 200 and r.json()["status"] == "cleared"
    assert (await admin.post(f"/api/admin/signals/{sid}/resolve", json={"outcome": "cleared"})).status_code == 409
    m = await member_client("m@example.com")
    assert (await m.get("/api/admin/signals")).status_code == 403
    await m.aclose()


async def test_repeated_text_flags_and_holds_content(admin, db):
    w = await dirkit.setup_world(admin)
    await dirkit.approval(admin, businesses=False, reviews=False)
    text = "Best deals in town, visit our website now for cheap prices and more offers every day!"
    authors = []
    for i in range(3):
        c = await member_client(f"spam{i}@example.com")
        b = await dirkit.create_business(c, w, f"Shop {i}", description_en=text)
        r = await c.post(f"/api/me/businesses/{b['id']}/submit")
        authors.append((c, r.json()["status"]))
    assert [s for _, s in authors] == ["published", "published", "pending"]
    sig = (await admin.get("/api/admin/signals", params={"kind": "repeated_text"})).json()
    assert sig["total"] == 1 and sig["items"][0]["subject"]["flagged"] is True
    flagged_id = sig["items"][0]["subject_id"]
    # A flagged account's next item waits for review even with pre-approval off.
    c = authors[2][0]
    b = await dirkit.create_business(c, w, "Another shop")
    assert (await c.post(f"/api/me/businesses/{b['id']}/submit")).json()["status"] == "pending"
    r = await admin.post(f"/api/admin/users/{flagged_id}/unflag")
    assert r.status_code == 200 and r.json()["cleared"] == 1
    assert (await db.get(User, __import__("uuid").UUID(flagged_id))).risk_flagged_at is None
    log = (await admin.get("/api/admin/audit", params={"action": "user.unflagged"})).json()["items"]
    assert len(log) == 1
    for c, _ in authors:
        await c.aclose()


async def test_many_failed_codes_raise_a_signal(admin):
    await admin.put("/api/admin/settings", json={"values": {"trust.failure_threshold": 3}})
    a = new_client()
    await a.post("/api/auth/login", json={"email": "root@example.org", "password": "Admin-pass-123"})
    for _ in range(3):
        await a.post("/api/auth/mfa/verify", json={"code": "999999"})
    sig = (await admin.get("/api/admin/signals", params={"kind": "mfa_failed"})).json()
    assert sig["total"] == 1
    await a.aclose()


# ---------- translations ----------


async def test_interface_overrides(admin):
    r = await admin.put("/api/admin/translations/overrides", json={"key": "nope.key", "locale": "fa", "value": "x"})
    assert r.status_code == 404 and r.json()["detail"]["code"] == "message_not_found"
    # Placeholders must stay the same.
    r = await admin.put("/api/admin/translations/overrides", json={"key": "account.roles.since", "locale": "en", "value": "Joined"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "placeholders_differ"
    r = await admin.put(
        "/api/admin/translations/overrides", json={"key": "account.roles.since", "locale": "en", "value": "Joined on {date}"}
    )
    assert r.status_code == 200
    oid = r.json()["id"]
    # Plural messages take their forms.
    r = await admin.put("/api/admin/translations/overrides", json={"key": "admin.users.count", "locale": "en", "value": "{count} people"})
    assert r.status_code == 422
    r = await admin.put(
        "/api/admin/translations/overrides",
        json={"key": "admin.users.count", "locale": "en", "value": {"one": "{count} person", "other": "{count} people"}},
    )
    assert r.status_code == 200
    pub = await new_client().get("/api/i18n/en/overrides")
    assert pub.json()["account.roles.since"] == "Joined on {date}" and "ETag" in pub.headers
    again = await new_client().get("/api/i18n/en/overrides", headers={"If-None-Match": pub.headers["ETag"]})
    assert again.status_code == 304
    assert (await new_client().get("/api/i18n/fa/overrides")).json() == {}
    assert (await admin.delete(f"/api/admin/translations/overrides/{oid}")).status_code == 204
    assert "account.roles.since" not in (await new_client().get("/api/i18n/en/overrides")).json()
    log = (await admin.get("/api/admin/audit", params={"action": "translation."})).json()["items"]
    assert {e["action"] for e in log} == {"translation.override_set", "translation.override_reset"}
    mod = await client_with_role("mod@example.com", "moderator")
    assert (await mod.get("/api/admin/translations/overrides")).status_code == 403
    await mod.aclose()


async def test_content_translation_hub(admin):
    w = await dirkit.setup_world(admin)
    r = await admin.post("/api/admin/directory/categories", json={"key": "law", "name_en": "Lawyers", "name_fa": "وکیل"})
    assert r.status_code == 201
    hub = (await admin.get("/api/admin/translations/content", params={"type": "business_category"})).json()
    # Descriptions are missing in both languages.
    assert hub["total"] >= 1 and all(i["missing"] for i in hub["items"])
    food = w["food"]
    r = await admin.patch(
        f"/api/admin/translations/content/business_category/{food['id']}",
        json={"fields": {"description": {"en": "Places to eat", "fa": "جاهایی برای غذا خوردن"}}},
    )
    assert r.status_code == 200 and r.json()["missing"] == []
    r = await admin.patch(f"/api/admin/translations/content/business_category/{food['id']}", json={"fields": {"name": {"fa": " "}}})
    assert r.status_code == 422
    r = await admin.patch(f"/api/admin/translations/content/city/{w['toronto']['id']}", json={"fields": {"name": {"fa": "تورنتوی بزرگ"}}})
    assert r.status_code == 200
    # Places are re-indexed at once: search finds the new Persian name.
    res = (await new_client().get("/api/search", params={"q": "تورنتوی بزرگ"})).json()
    assert any(i.get("title_fa") == "تورنتوی بزرگ" for i in res["results"])
    # System roles aren't content to translate here.
    roles = (await admin.get("/api/admin/roles")).json()
    sys_id = next(x["id"] for x in roles if x["key"] == "moderator")
    r = await admin.patch(f"/api/admin/translations/content/role/{sys_id}", json={"fields": {"name": {"en": "Mod"}}})
    assert r.status_code == 404
    assert (await admin.get("/api/admin/translations/content", params={"type": "nope"})).status_code == 404
    log = (await admin.get("/api/admin/audit", params={"action": "translation.content_updated"})).json()["items"]
    assert len(log) == 2


# ---------- event lifecycle and lists ----------


async def test_event_lifecycle_is_computed_and_separate(admin, db):
    w = await evkit.setup_world(admin)
    c = await member_client("org@example.com")
    _, e = await evkit.live_event(c, admin, w)
    assert e["lifecycle"] == "upcoming" and e["schedule_status"] == "scheduled" and e["status"] == "published"
    now = utcnow()
    await db.execute(update(Event).values(starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=1)))
    await db.commit()
    lst = (await admin.get("/api/admin/events/list", params={"lifecycle": "ongoing"})).json()
    assert lst["total"] == 1 and lst["items"][0]["lifecycle"] == "ongoing"
    assert (await admin.get("/api/admin/events/list", params={"lifecycle": "upcoming"})).json()["total"] == 0
    await db.execute(update(Event).values(starts_at=now - timedelta(hours=5), ends_at=None))
    await db.commit()
    lst = (await admin.get("/api/admin/events/list", params={"lifecycle": "completed"})).json()
    assert lst["total"] == 1 and lst["items"][0]["lifecycle"] == "completed"
    # The rule itself, at the boundaries.
    ev = Event(starts_at=now, ends_at=None)
    assert evs.lifecycle(ev, 3, now - timedelta(seconds=1)) == "upcoming"
    assert evs.lifecycle(ev, 3, now) == "ongoing"
    assert evs.lifecycle(ev, 3, now + timedelta(hours=3)) == "completed"
    assert evs.lifecycle(Event(starts_at=None), 3, now) is None
    await c.aclose()


async def test_overview_reviews_and_suspensions(admin):
    w = await dirkit.setup_world(admin)
    await dirkit.approval(admin, businesses=False, reviews=True)
    owner = await member_client("owner@example.com")
    b = await dirkit.publish(owner, admin, await dirkit.create_business(owner, w))
    writer = await member_client("writer@example.com")
    r = await writer.post(f"/api/businesses/{b['id']}/reviews", json={"rating": 4, "body": "Lovely tahdig and kind staff.", "lang": "en"})
    assert r.status_code == 201, r.text
    ov = (await admin.get("/api/admin/overview")).json()
    assert ov["pending_by_type"]["review"] == 1 and ov["pending_moderation"] >= 1
    for k in ("open_appeals", "open_signals", "pending_claims", "pending_verifications", "open_duplicates", "flagged_accounts"):
        assert k in ov
    rv = (await admin.get("/api/admin/directory/reviews", params={"status": "pending"})).json()
    assert rv["total"] == 1 and rv["items"][0]["author_email"] == "w***@e***.com" and rv["items"][0]["business"]["name"] == b["name"]
    assert (await admin.get("/api/admin/directory/reviews", params={"rating": 1})).json()["total"] == 0
    assert (await owner.get("/api/admin/directory/reviews")).status_code == 403
    # Suspensions: accounts and content.
    await admin.post(f"/api/admin/moderation/business/{b['id']}/transition", json={"status": "suspended", "reason": "fraud"})
    wid = (await writer.get("/api/me")).json()["id"]
    await admin.post(f"/api/admin/users/{wid}/suspend", json={"reason": "Fake reviews"})
    acc = (await admin.get("/api/admin/suspensions")).json()
    assert acc["total"] == 1 and acc["items"][0]["reason"] == "Fake reviews" and acc["items"][0]["email"] == "w***@e***.com"
    con = (await admin.get("/api/admin/suspensions", params={"kind": "content"})).json()
    assert con["type"] == "business" and con["items"][0]["reason"] == "fraud" and con["counts"]["business"] == 1
    mod = await client_with_role("mod@example.com", "moderator")
    assert (await mod.get("/api/admin/suspensions", params={"kind": "content"})).status_code == 200
    await owner.aclose()
    await mod.aclose()
