"""Phase 8: the member's feed (offers from followed businesses, place-targeted announcements), recommendations with
their reasons (only the member's own choices), and the once-a-day "new events in your city" notice in the city's own
time. Every business, event and announcement here is test data created in the test."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Notification
from app.models.base import utcnow
from app.services import engagement
from tests import dirkit, evkit
from tests.conftest import admin_client, member_client, new_client


async def test_recommendations_use_only_the_members_choices_and_say_why():
    admin = await admin_client()
    w = await evkit.setup_world(admin)
    org = await member_client("org@example.org", "Org")
    o, toronto = await evkit.live_event(org, admin, w, "Toronto Concert")
    _, london = await evkit.live_event(org, admin, w, "London Nowruz", organizer=o, city="london", cat="nowruz")
    m = await member_client("m@example.org", "M")
    # No choices yet: nothing is invented, and the answer says so.
    r = (await m.get("/api/me/recommendations")).json()
    assert r == {"items": [], "signals": False, "history": False}
    # A chosen city: its events, with the reason.
    assert (await m.put("/api/me/settings", json={"city_ids": [w["toronto"]["id"]]})).status_code == 200
    items = (await m.get("/api/me/recommendations")).json()["items"]
    assert [(i["title_en"], i["reasons"]) for i in items] == [("Toronto Concert", ["city"])]
    # Interests narrow it: with only Nowruz chosen, the Toronto concert no longer matches.
    assert (await m.put("/api/me/settings", json={"event_category_ids": [w["nowruz"]["id"]]})).status_code == 200
    assert (await m.get("/api/me/recommendations")).json()["items"] == []
    # Following the organizer brings their events from anywhere, saying why.
    assert (await m.put(f"/api/organizers/{o['id']}/follow")).status_code in (200, 204)
    items = (await m.get("/api/me/recommendations")).json()["items"]
    assert {i["title_en"]: i["reasons"] for i in items} == {
        "London Nowruz": ["followed_organizer", "category"],
        "Toronto Concert": ["followed_organizer", "city"],
    }
    # A saved event isn't recommended again.
    assert (await m.put(f"/api/events/{london['id']}/save")).status_code == 204
    assert [i["title_en"] for i in (await m.get("/api/me/recommendations")).json()["items"]] == ["Toronto Concert"]
    assert toronto["id"] != london["id"]
    assert (await admin.get("/api/me/recommendations")).json()["items"] == []  # someone else's choices don't leak
    for c in (admin, org, m):
        await c.aclose()


async def test_feed_shows_followed_offers_and_announcements_for_the_members_place():
    admin = await admin_client()
    w = await dirkit.setup_world(admin)
    owner = await member_client("owner@example.org", "Owner")
    b = await dirkit.publish(owner, admin, await dirkit.create_business(owner, w))
    here = await member_client("here@example.org", "Here")
    there = await member_client("there@example.org", "There")
    assert (await here.put("/api/me/settings", json={"city_ids": [w["toronto"]["id"]]})).status_code == 200
    assert (await there.put("/api/me/settings", json={"city_ids": [w["vancouver"]["id"]]})).status_code == 200
    assert (await here.put(f"/api/businesses/{b['id']}/follow")).status_code == 204
    now = utcnow()
    r = await owner.post(
        f"/api/me/businesses/{b['id']}/offers",
        json={
            "title_en": "Free tea",
            "title_fa": "چای مجانی",
            "starts_at": now.isoformat(),
            "ends_at": (now + timedelta(days=3)).isoformat(),
        },
    )
    assert r.status_code == 201, r.text
    r = await admin.post(
        "/api/admin/announcements",
        json={
            "title_en": "Toronto meetup",
            "title_fa": "دورهمی تورنتو",
            "body_en": "Saturday.",
            "body_fa": "شنبه.",
            "city_id": w["toronto"]["id"],
        },
    )
    assert r.status_code in (200, 201, 202), r.text
    feed = (await here.get("/api/me/feed")).json()["items"]
    kinds = {i["type"]: i for i in feed}
    assert kinds["offer"]["offer"]["title_en"] == "Free tea" and kinds["offer"]["following"] is True
    assert kinds["announcement"]["announcement"]["title_en"] == "Toronto meetup"
    # The other city's member sees neither the Toronto announcement nor the Toronto business's offer.
    assert [i["type"] for i in (await there.get("/api/me/feed")).json()["items"]] == []
    assert (await new_client().get("/api/me/feed")).status_code == 401
    for c in (admin, owner, here, there):
        await c.aclose()


async def test_city_notice_once_a_day_at_the_citys_hour():
    admin = await admin_client()
    w = await evkit.setup_world(admin)
    org = await member_client("org@example.org", "Org")
    await evkit.live_event(org, admin, w, "Toronto Concert")
    here = await member_client("here@example.org", "Here", "fa")
    away = await member_client("away@example.org", "Away")
    assert (await here.put("/api/me/settings", json={"city_ids": [w["toronto"]["id"]]})).status_code == 200
    assert (await away.put("/api/me/settings", json={"city_ids": [w["london"]["id"]]})).status_code == 200
    tz = ZoneInfo("America/Toronto")
    local = datetime.now(tz).replace(hour=8, minute=30, second=0, microsecond=0)
    if local < datetime.now(tz):
        local += timedelta(days=1)
    at_hour = local.astimezone(ZoneInfo("UTC"))
    # Not the digest hour in Toronto: nothing.
    async with SessionLocal() as db:
        assert await engagement.local_notices(db, at_hour - timedelta(hours=2)) == []
        await db.commit()
    # At 8 in Toronto: the Toronto member, once, however often the job runs.
    for _ in range(2):
        async with SessionLocal() as db:
            await engagement.local_notices(db, at_hour)
            await db.commit()
    async with SessionLocal() as db:
        rows = list((await db.execute(select(Notification).where(Notification.kind == "local.new_events"))).scalars())
    assert len(rows) == 1 and rows[0].params["count"] == 1 and rows[0].params["city_fa"] == "تورنتو"
    for c in (admin, org, here, away):
        await c.aclose()
