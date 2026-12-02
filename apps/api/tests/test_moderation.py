import pytest

from app.services.moderation import TRANSITIONS
from tests.conftest import admin_client, client_with_role, confirm_code, last_mail, member_client, role_id
from tests.test_media import image_bytes, upload


@pytest.fixture
async def owner():
    c = await member_client("owner@example.com", "Sara", "fa")
    yield c
    await c.aclose()


@pytest.fixture
async def mod():
    c = await client_with_role("mod@example.com", "moderator")
    yield c
    await c.aclose()


async def _pre_approval(on: bool):
    a = await admin_client()
    await a.put("/api/admin/settings", json={"values": {"moderation.media_pre_approval": on}})
    await a.aclose()


async def _status(c, mid, status):
    return await c.post(f"/api/media/{mid}/status", json={"status": status})


async def _review(c, mid, status, **kw):
    return await c.post(f"/api/admin/moderation/media/{mid}/transition", json={"status": status, **kw})


async def test_members_cannot_review(owner):
    m = (await upload(owner, image_bytes())).json()
    assert (await owner.get("/api/admin/moderation/queue")).status_code == 403
    assert (await _review(owner, m["id"], "suspended", reason="spam")).status_code == 403
    assert (await owner.get(f"/api/admin/moderation/media/{m['id']}/history")).status_code == 403
    assert (await owner.get("/api/admin/reports")).status_code == 403


async def test_pre_approval_flow_with_rejection_and_correction(owner, mod):
    await _pre_approval(True)
    m = (await upload(owner, image_bytes(), name="poster.png")).json()
    assert m["status"] == "pending"
    # Not visible to others while pending.
    other = await member_client("o@example.com")
    assert (await other.get(m["url"])).status_code == 404

    q = (await mod.get("/api/admin/moderation/queue")).json()
    assert q["total"] == 1 and q["items"][0]["owner_email"] == "o***@e***.com" and q["pending"]["media"] == 1

    r = await _review(mod, m["id"], "rejected")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "reason_required"
    r = await _review(mod, m["id"], "rejected", reason="other")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "note_required"
    r = await _review(mod, m["id"], "rejected", reason="low_quality", note="Too small")
    assert r.status_code == 200 and r.json()["status"] == "rejected"

    mine = (await owner.get("/api/me/media")).json()["items"][0]
    assert mine["status_reason"] == "low_quality" and mine["status_note"] == "Too small"
    note = (await owner.get("/api/me/notifications")).json()["items"][0]
    assert note["kind"] == "content.rejected" and note["params"]["reason"] == "low_quality"
    mail = last_mail("owner@example.com")
    assert mail.locale == "fa" and "poster.png" in mail.text and "با قواعد محتوا جور نیست" in mail.text

    # The owner can't publish it themselves; they correct it and send it again.
    r = await _status(owner, m["id"], "published")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "invalid_transition"
    assert (await _status(owner, m["id"], "pending")).status_code == 200
    r = await _review(mod, m["id"], "published")
    assert r.status_code == 200
    assert (await other.get(m["url"])).status_code == 200
    assert (await owner.get("/api/me/notifications")).json()["items"][0]["kind"] == "content.approved"

    hist = (await mod.get(f"/api/admin/moderation/media/{m['id']}/history")).json()
    assert [h["to_status"] for h in hist] == ["published", "pending", "rejected", "pending"]
    assert hist[2]["actor_email"] == "m***@e***.com" and hist[2]["reason"] == "low_quality"
    await other.aclose()


async def test_draft_needs_approval_when_pre_approval_is_on(owner):
    m = (await upload(owner, image_bytes())).json()
    assert (await _status(owner, m["id"], "archived")).status_code == 200
    assert (await _status(owner, m["id"], "draft")).status_code == 200
    await _pre_approval(True)
    r = await _status(owner, m["id"], "published")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "approval_required"
    await _pre_approval(False)
    assert (await _status(owner, m["id"], "published")).status_code == 200


async def test_owner_cannot_escape_a_suspension(owner, mod):
    m = (await upload(owner, image_bytes())).json()
    assert (await _review(mod, m["id"], "suspended", reason="spam")).status_code == 200
    for to in ("archived", "draft", "pending", "published"):
        assert (await _status(owner, m["id"], to)).status_code == 409, to
    # A reviewer can't make owner moves either.
    assert (await _review(mod, m["id"], "rejected", reason="spam")).status_code == 409
    assert (await _review(mod, m["id"], "published")).status_code == 200
    kinds = [n["kind"] for n in (await owner.get("/api/me/notifications")).json()["items"]]
    assert kinds[:2] == ["content.reinstated", "content.suspended"]
    audit = (await (await admin_client()).get("/api/admin/audit?action=moderation.")).json()["items"]
    assert audit[0]["data"]["status_to"] == "published" and audit[1]["data"]["reason"] == "spam"


def test_transition_table_is_consistent():
    assert set(TRANSITIONS.values()) == {"owner", "reviewer", "system"}
    assert not any(frm == "suspended" and who == "owner" for (frm, _), who in TRANSITIONS.items())


async def test_reports(owner, mod):
    m = (await upload(owner, image_bytes(), name="flyer.png")).json()
    reporter = await member_client("r1@example.com", "Reza")
    second = await member_client("r2@example.com")

    body = {"target_type": "media", "target_id": m["id"], "reason": "spam", "details": "Ad"}
    assert (await reporter.post("/api/reports", json=body | {"reason": "boring"})).status_code == 422
    assert (await owner.post("/api/reports", json=body)).json()["detail"]["code"] == "own_content"
    missing = body | {"target_id": "00000000-0000-0000-0000-000000000000"}
    assert (await reporter.post("/api/reports", json=missing)).status_code == 404
    assert (await reporter.post("/api/reports", json=body | {"target_type": "nope"})).status_code == 404
    r = await reporter.post("/api/reports", json=body)
    assert r.status_code == 201
    r = await reporter.post("/api/reports", json=body)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "already_reported"
    assert (await second.post("/api/reports", json=body | {"reason": "fraud"})).status_code == 201

    reports = (await mod.get("/api/admin/reports")).json()
    assert reports["total"] == 2 and reports["items"][0]["open_reports"] == 2
    assert reports["items"][0]["target"]["label"] == "flyer.png"
    first = reports["items"][0]["id"]

    # Resolving with a suspension closes every open report on the item and tells each reporter.
    r = await mod.post(f"/api/admin/reports/{first}/resolve", json={"suspend": True, "reason": "spam", "note": "Advertising"})
    assert r.status_code == 200 and r.json()["resolved"] == 2
    assert (await mod.get("/api/admin/reports")).json()["total"] == 0
    assert (await reporter.get("/api/me/notifications")).json()["items"][0]["kind"] == "report.resolved"
    assert (await owner.get("/api/me/media")).json()["items"][0]["status"] == "suspended"
    assert (await mod.post(f"/api/admin/reports/{first}/resolve", json={})).json()["detail"]["code"] == "report_closed"
    # Suspended items can't be reported.
    third = await member_client("r3@example.com")
    assert (await third.post("/api/reports", json=body)).status_code == 404
    await third.aclose()
    await reporter.aclose()
    await second.aclose()


async def test_dismiss_and_daily_limit(owner, mod):
    a = await admin_client()
    await a.put("/api/admin/settings", json={"values": {"reports.max_per_day": 1}})
    m1 = (await upload(owner, image_bytes())).json()
    m2 = (await upload(owner, image_bytes())).json()
    rep = await member_client("r@example.com")
    r = await rep.post("/api/reports", json={"target_type": "media", "target_id": m1["id"], "reason": "offensive"})
    assert r.status_code == 201
    r2 = await rep.post("/api/reports", json={"target_type": "media", "target_id": m2["id"], "reason": "offensive"})
    assert r2.status_code == 429 and r2.json()["detail"]["code"] == "report_limit"
    rid = r.json()["id"]
    assert (await mod.post(f"/api/admin/reports/{rid}/dismiss", json={"note": "Fine"})).status_code == 200
    dismissed = (await mod.get("/api/admin/reports?status=dismissed")).json()["items"]
    assert dismissed[0]["resolved_by_email"] == "m***@e***.com"  # masked
    # Suspending through a report needs moderation.review as well as reports.manage.
    resp = await a.post(
        "/api/admin/roles",
        json={"key": "triage", "name_en": "Triage", "name_fa": "تریاژ", "permissions": ["admin.access", "reports.manage"]},
    )
    assert resp.status_code == 201
    triage = await member_client("t@example.com")
    me = (await triage.get("/api/me")).json()
    member_role = await role_id(a, "member")
    await a.put(f"/api/admin/users/{me['id']}/roles", json={"role_ids": [member_role, resp.json()["id"]]})
    await confirm_code(triage, "t@example.com")
    r3 = await rep.post("/api/reports", json={"target_type": "media", "target_id": m2["id"], "reason": "offensive"})
    assert r3.status_code == 429  # still over today's limit
    await a.put("/api/admin/settings", json={"values": {"reports.max_per_day": 5}})
    r3 = await rep.post("/api/reports", json={"target_type": "media", "target_id": m2["id"], "reason": "offensive"})
    assert r3.status_code == 201
    r = await triage.post(f"/api/admin/reports/{r3.json()['id']}/resolve", json={"suspend": True, "reason": "offensive"})
    assert r.status_code == 403
    assert (await triage.post(f"/api/admin/reports/{r3.json()['id']}/resolve", json={"note": "ok"})).status_code == 200
    await triage.aclose()
    await rep.aclose()
    await a.aclose()
