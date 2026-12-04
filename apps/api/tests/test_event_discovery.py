"""Phase 4: finding events (search filters in the city's local days, free or paid, categories, Persian text), the
calendar, related events, the home page and place pages, statistics, automatic archiving of past events, seasonal
collections, and organizer verification."""

import re
from datetime import UTC, date, datetime, timedelta

import pytest

from app.core.config import get_settings
from app.services import sms
from tests.conftest import admin_client, member_client, new_client
from tests.evkit import (
    create_event,
    create_organizer,
    future,
    live_event,
    publish_event,
    publish_organizer,
    search_events,
    setup_world,
    titles,
    upload,
)


@pytest.fixture
async def admin():
    c = await admin_client()
    yield c
    await c.aclose()


@pytest.fixture
async def w(admin):
    return await setup_world(admin)


@pytest.fixture
async def org(w):
    c = await member_client("organizer@example.com", "Organizer")
    yield c
    await c.aclose()


@pytest.fixture
async def o(admin, org):
    return await publish_organizer(org, admin, await create_organizer(org))


# ---------- search ----------


async def test_search_filters_by_category_price_and_persian_text(admin, w, org, o, client):
    await live_event(org, admin, w, "Shab-e Yalda", organizer=o, title_alt="شب یلدا", cat="concerts")
    e2 = await create_event(org, w, o, "Nowruz Bazaar", cat="nowruz")
    await org.put(f"/api/me/events/{e2['id']}/prices", json={"is_free": True})
    await publish_event(org, admin, e2)
    assert sorted(titles(await search_events(client))) == ["Nowruz Bazaar", "Shab-e Yalda"]
    assert titles(await search_events(client, category="nowruz")) == ["Nowruz Bazaar"]
    assert titles(await search_events(client, price="free")) == ["Nowruz Bazaar"]
    assert titles(await search_events(client, price="paid")) == ["Shab-e Yalda"]
    # Persian text, with an Arabic yeh and no ZWNJ, finds the event by its Persian title.
    assert titles(await search_events(client, q="شب يلدا")) == ["Shab-e Yalda"]
    first = (await search_events(client, q="yalda"))["results"][0]
    assert first["data"]["organizer"] == "Avaye Mehr" and first["data"]["tz"] == "America/Toronto"
    assert "price:paid" in first["attributes"] and first["data"]["free"] is False
    # Organizers are searchable too.
    r = await client.get("/api/search", params={"kind": "organizer", "q": "avaye"})
    assert [x["title_en"] for x in r.json()["results"]] == ["Avaye Mehr"]


async def test_date_filter_uses_the_citys_local_day(admin, w, org, o, client):
    d = date.today() + timedelta(days=20)
    # 23:30 in Toronto is already the next day in UTC.
    await live_event(org, admin, w, "Late show", organizer=o, starts_local=f"{d}T23:30", ends_local=f"{d}T23:59")
    assert titles(await search_events(client, date_from=d.isoformat(), date_to=d.isoformat())) == ["Late show"]
    nxt = (d + timedelta(days=1)).isoformat()
    assert titles(await search_events(client, date_from=nxt, date_to=nxt)) == []


async def test_calendar_groups_by_local_day_and_spans_multi_day_events(admin, w, org, o, client):
    d = date.today() + timedelta(days=10)
    await live_event(org, admin, w, "Festival", organizer=o, starts_local=f"{d}T12:00", ends_local=f"{d + timedelta(days=2)}T18:00")
    await live_event(org, admin, w, "Late show", organizer=o, starts_local=f"{d}T23:30", ends_local=f"{d}T23:50")
    r = await client.get("/api/events/calendar", params={"from": d.isoformat(), "to": (d + timedelta(days=5)).isoformat()})
    days = r.json()["days"]
    assert [x["title_en"] for x in days[d.isoformat()]] == ["Festival", "Late show"]
    assert [x["title_en"] for x in days[(d + timedelta(days=2)).isoformat()]] == ["Festival"]
    assert days[(d + timedelta(days=1)).isoformat()][0]["continues"] is True
    r = await client.get("/api/events/calendar", params={"from": d.isoformat(), "to": (d + timedelta(days=90)).isoformat()})
    assert r.status_code == 422
    r = await client.get("/api/events/calendar", params={"from": d.isoformat(), "to": d.isoformat(), "country": "GB"})
    assert r.json()["days"] == {}


async def test_related_events(admin, w, org, o, client):
    _, a = await live_event(org, admin, w, "Concert A", organizer=o)
    await live_event(org, admin, w, "Concert B", organizer=o)
    other = await member_client("other@example.com")
    o2 = await publish_organizer(other, admin, await create_organizer(other, "Other Org"))
    await live_event(other, admin, w, "Concert C", organizer=o2)
    await live_event(other, admin, w, "Bazaar", organizer=o2, cat="nowruz")
    r = await client.get(f"/api/events/{a['slug']}/related")
    assert sorted(x["title_en"] for x in r.json()["items"]) == ["Concert B", "Concert C"]
    await other.aclose()


async def test_home_place_pages_map_and_sitemap_show_events(admin, w, org, o, client):
    await live_event(org, admin, w, "Yalda Night", organizer=o)
    home = (await client.get("/api/discover/home")).json()["sections"]
    by_key = {s["key"]: s for s in home}
    assert [x["title_en"] for x in by_key["upcoming_events"]["items"]] == ["Yalda Night"]
    assert by_key["featured_events"]["available"] is False  # paid placement (Phase 6)
    assert by_key["publish_event"]["available"] is True
    pins = (await client.get("/api/discover/map")).json()
    assert any(x["kind"] == "event" for x in pins.get("items", pins.get("pins", [])))
    pages = (await client.get("/api/discover/sitemap")).json()["pages"]
    assert any(p["path"].startswith("/events/") for p in pages) and any(p["path"].startswith("/organizers/") for p in pages)


async def test_track_counts_views_shares_and_ticket_clicks(admin, w, org, o, client):
    _, e = await live_event(org, admin, w, organizer=o)
    for kind in ("view", "view", "share", "ticket"):
        assert (await client.post(f"/api/events/{e['id']}/track", json={"event": kind})).status_code == 204
    s = (await org.get(f"/api/me/events/{e['id']}/stats")).json()["totals"]
    assert (s["views"], s["shares"], s["ticket_clicks"]) == (1, 1, 1)  # a repeat within half an hour counts once
    assert (await client.post(f"/api/organizers/{o['id']}/track", json={})).status_code == 204
    s = (await org.get(f"/api/me/organizers/{o['id']}/stats")).json()["totals"]
    assert s["profile_views"] == 1 and s["event_views"] == 1 and s["upcoming"] == 1


# ---------- archive ----------


async def test_past_events_are_archived_not_deleted(admin, w, org, o, client, db):
    from app.services.events import archive_past

    _, e = await live_event(org, admin, w, "Yalda Night", organizer=o)
    _, p = await live_event(org, admin, w, "Postponed", organizer=o)
    await org.post(f"/api/me/events/{p['id']}/schedule", json={"action": "postpone"})
    later = datetime.now(UTC) + timedelta(days=60)
    n = await archive_past(db, now=later)
    await db.commit()
    assert n == 1  # the postponed one waits for its new date
    assert titles(await search_events(client)) == ["Postponed"]
    page = (await client.get(f"/api/events/{e['slug']}")).json()
    assert page["phase"] == "past"  # its page stays, saying it has ended
    prof = (await client.get(f"/api/organizers/{o['slug']}")).json()
    assert [x["slug"] for x in prof["past_events"]["items"]] == [e["slug"]]
    assert [x["slug"] for x in prof["upcoming_events"]["items"]] == [p["slug"]]
    assert (await org.get(f"/api/me/events/{e['id']}")).json()["phase"] == "past"


async def test_default_duration_counts_for_events_without_an_end(admin, w, org, o, db):
    from app.models import Event
    from app.services.events import archive_past

    e = await create_event(org, w, o, "No end", ends_local=None)
    e = await publish_event(org, admin, e)
    start = datetime.fromisoformat(e["starts_at"])
    assert await archive_past(db, now=start + timedelta(hours=2)) == 0
    assert await archive_past(db, now=start + timedelta(hours=4)) == 1
    await db.commit()
    assert (await db.get(Event, __import__("uuid").UUID(e["id"]))).phase == "past"


async def test_archive_job_runs(admin, w):
    from app.jobs.tasks import archive_past_events

    assert (await archive_past_events({})) == {"archived": 0}


# ---------- collections ----------


async def test_collections_combine_rules_admin_picks_and_organizer_tags(admin, w, org, o, client):
    today = date.today()
    _, a = await live_event(org, admin, w, "Nowruz Gala", organizer=o, cat="nowruz")
    _, b = await live_event(org, admin, w, "Haft-sin Workshop", organizer=o, cat="concerts")
    _, c = await live_event(org, admin, w, "Spring Concert", organizer=o, cat="concerts")
    body = {
        "slug": "nowruz",
        "name_en": "Nowruz",
        "name_fa": "نوروز",
        "display_from": today.isoformat(),
        "display_to": (today + timedelta(days=90)).isoformat(),
        "events_from": today.isoformat(),
        "events_to": (today + timedelta(days=90)).isoformat(),
        "category_ids": [w["nowruz"]["id"]],
    }
    r = await admin.post("/api/admin/events/collections", json=body)
    assert r.status_code == 201, r.text
    col = r.json()
    page = (await client.get("/api/events/collections/nowruz")).json()
    assert [x["title_en"] for x in page["items"]] == ["Nowruz Gala"]  # the automatic rule
    # The organizer tags another event; it waits for an administrator.
    tags = (await org.get(f"/api/me/events/{b['id']}/collections")).json()["items"]
    assert [x["slug"] for x in tags] == ["nowruz"]
    r = await org.put(f"/api/me/events/{b['id']}/collections", json={"ids": [col["id"]]})
    assert r.json()["items"][0]["state"] == "pending"
    assert "Haft-sin Workshop" not in [x["title_en"] for x in (await client.get("/api/events/collections/nowruz")).json()["items"]]
    members = (await admin.get(f"/api/admin/events/collections/{col['id']}/events")).json()["items"]
    assert members[0]["title"] == "Haft-sin Workshop" and members[0]["state"] == "pending"
    r = await admin.post(f"/api/admin/events/collections/{col['id']}/events", json={"event_id": b["id"], "state": "approved"})
    assert r.status_code == 200
    notes = (await org.get("/api/me/notifications")).json()["items"]
    assert notes[0]["kind"] == "collection.tag_decided" and notes[0]["params"]["decision"] == "approved"
    # Administrators add and pin, or exclude a rule match.
    await admin.post(f"/api/admin/events/collections/{col['id']}/events", json={"event_id": c["id"], "state": "pinned"})
    await admin.post(f"/api/admin/events/collections/{col['id']}/events", json={"event_id": a["id"], "state": "excluded"})
    page = (await client.get("/api/events/collections/nowruz")).json()
    assert [x["title_en"] for x in page["items"]] == ["Spring Concert", "Haft-sin Workshop"] and page["pinned"] == [c["id"]]
    # Search filters by collection, and the event page names it.
    assert sorted(titles(await search_events(client, collection="nowruz"))) == ["Haft-sin Workshop", "Spring Concert"]
    ev_page = (await client.get(f"/api/events/{b['slug']}")).json()
    assert [x["slug"] for x in ev_page["collections"]] == ["nowruz"]


async def test_collections_show_only_inside_their_display_window(admin, w, client):
    today = date.today()
    r = await admin.post(
        "/api/admin/events/collections",
        json={"slug": "yalda", "name_en": "Yalda", "name_fa": "یلدا", "display_from": (today + timedelta(days=5)).isoformat()},
    )
    col = r.json()
    assert col["visible"] is False
    assert (await client.get("/api/events/collections/yalda")).status_code == 404
    assert (await client.get("/api/events/collections")).json()["items"] == []
    body = {"slug": "yalda", "name_en": "Yalda", "name_fa": "یلدا", "display_from": today.isoformat()}
    r = await admin.put(f"/api/admin/events/collections/{col['id']}", json=body)
    assert r.json()["visible"] is True
    assert [x["slug"] for x in (await client.get("/api/events/collections")).json()["items"]] == ["yalda"]
    r = await admin.post(
        "/api/admin/events/collections",
        json={"slug": "bad", "name_en": "B", "name_fa": "ب", "display_from": "2027-02-01", "display_to": "2027-01-01"},
    )
    assert r.status_code == 422


async def test_tags_only_for_open_collections_inside_their_dates(admin, w, org, o):
    today = date.today()
    _, e = await live_event(org, admin, w, organizer=o)
    closed = (
        await admin.post("/api/admin/events/collections", json={"slug": "closed", "name_en": "C", "name_fa": "س", "accept_tags": False})
    ).json()
    early = (
        await admin.post(
            "/api/admin/events/collections",
            json={
                "slug": "early",
                "name_en": "E",
                "name_fa": "ا",
                "events_to": (today + timedelta(days=2)).isoformat(),
                "tags_need_approval": False,
            },
        )
    ).json()
    r = await org.put(f"/api/me/events/{e['id']}/collections", json={"ids": [closed["id"]]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_collection"
    r = await org.put(f"/api/me/events/{e['id']}/collections", json={"ids": [early["id"]]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "collection_dates"


async def test_collections_need_events_manage(w, org):
    r = await org.post("/api/admin/events/collections", json={"slug": "x", "name_en": "X", "name_fa": "ایکس"})
    assert r.status_code == 403


# ---------- verification ----------


@pytest.fixture
def sms_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "sms_backend", "memory")
    sms.OUTBOX.clear()
    yield
    sms.OUTBOX.clear()


def last_code() -> str:
    return re.search(r"\b(\d{6})\b", sms.OUTBOX[-1].text).group(1)


async def test_verification_needs_documents_and_the_phone_code(admin, w, org, o, client, sms_on):
    doc = await upload(org, pdf=True)
    base = f"/api/me/organizers/{o['id']}/verification"
    assert (await org.get(base)).json()["sms_available"] is True
    r = await org.put(base, json={"document_ids": [doc["id"]], "message": "Our registration", "phone": "+1 416 555 0123"})
    assert r.status_code == 200 and r.json()["status"] == "draft"
    r = await org.post(f"{base}/submit")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "phone_unchecked"
    r = await org.post(f"{base}/code")
    assert r.status_code == 200 and sms.OUTBOX[-1].to == "+14165550123"
    r = await org.post(f"{base}/check", json={"code": "000000" if last_code() != "000000" else "111111"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "wrong_code"
    r = await org.post(f"{base}/check", json={"code": last_code()})
    assert r.status_code == 200 and r.json()["phone_checked"] is True
    r = await org.post(f"{base}/submit")
    assert r.status_code == 200 and r.json()["status"] == "pending"
    # A reviewer decides; documents stay private.
    queue = (await admin.get("/api/admin/events/verifications")).json()["items"]
    assert queue[0]["phone_checked"] is True and queue[0]["document_ids"] == [doc["id"]]
    assert (await client.get(f"/api/media/{doc['id']}/file")).status_code in (403, 404)
    r = await admin.post(f"/api/admin/events/verifications/{queue[0]['id']}/approve", json={})
    assert r.status_code == 200
    page = (await client.get(f"/api/organizers/{o['slug']}")).json()
    assert page["verification"] == "verified"
    notes = (await org.get("/api/me/notifications")).json()["items"]
    assert notes[0]["kind"] == "organizer.verified"


async def test_verification_without_text_messages_uses_documents_only(admin, w, org, o):
    doc = await upload(org, pdf=True)
    base = f"/api/me/organizers/{o['id']}/verification"
    assert (await org.get(base)).json()["sms_available"] is False
    await org.put(base, json={"document_ids": [doc["id"]], "phone": "+1 416 555 0123"})
    assert (await org.post(f"{base}/code")).json()["detail"]["code"] == "sms_unavailable"
    r = await org.post(f"{base}/submit")
    assert r.status_code == 200 and r.json()["phone_checked"] is False
    v = (await admin.get("/api/admin/events/verifications")).json()["items"][0]
    r = await admin.post(f"/api/admin/events/verifications/{v['id']}/reject", json={"reason": "other"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "note_required"
    r = await admin.post(f"/api/admin/events/verifications/{v['id']}/reject", json={"reason": "wrong_info", "note": "Unreadable"})
    assert r.status_code == 200
    notes = (await org.get("/api/me/notifications")).json()["items"]
    assert notes[0]["kind"] == "organizer.verification_rejected"
    # A new request can be prepared after a rejection.
    assert (await org.put(base, json={"document_ids": [doc["id"]]})).json()["status"] == "draft"


async def test_verification_needs_documents_and_the_permission(admin, w, org, o):
    base = f"/api/me/organizers/{o['id']}/verification"
    await org.put(base, json={"document_ids": []})
    r = await org.post(f"{base}/submit")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "documents_required"
    assert (await org.get("/api/admin/events/verifications")).status_code == 403
    other = await member_client("o2@example.com")
    doc = await upload(other, pdf=True)
    r = await org.put(base, json={"document_ids": [doc["id"]]})  # someone else's file
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_media"
    await other.aclose()


async def test_administrators_can_verify_directly(admin, w, o, client):
    r = await admin.post(f"/api/admin/events/organizers/{o['id']}/verification", json={"verified": True})
    assert r.status_code == 200 and r.json()["verification"] == "verified"
    assert (await client.get(f"/api/organizers/{o['slug']}")).json()["verification"] == "verified"


async def test_guest_saved_and_following_lists_need_sign_in(w):
    guest = new_client()
    assert (await guest.get("/api/me/saved-events")).status_code == 401
    assert (await guest.get("/api/me/following")).status_code == 401
    await guest.aclose()


async def test_future_helper_is_local_time():
    assert len(future()) == 16 and "T" in future()
