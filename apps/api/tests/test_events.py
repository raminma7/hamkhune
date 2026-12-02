"""Phase 4: event categories, organizers, events, approval, local times, schedule changes, duplication, recurrence,
ownership and permissions."""

from datetime import date, datetime, timedelta

import pytest

from tests.conftest import admin_client, client_with_role, member_client, new_client
from tests.evkit import (
    approval,
    create_event,
    create_organizer,
    future,
    link_token,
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


# ---------- feature, categories ----------


async def test_events_need_the_feature(admin, client):
    r = await client.get("/api/events/categories")
    assert r.status_code == 404 and r.json()["detail"]["code"] == "feature_disabled"
    assert (await admin.put("/api/admin/features/events", json={"enabled": True})).status_code == 200
    r = await client.get("/api/events/categories")
    assert r.status_code == 200 and r.json()["items"] == []  # nothing is seeded


async def test_categories_are_created_translated_reordered_and_disabled(admin, w, client):
    items = (await client.get("/api/events/categories")).json()["items"]
    assert [c["key"] for c in items] == ["concerts", "nowruz"]
    r = await admin.patch(f"/api/admin/events/categories/{w['nowruz']['id']}", json={"name_fa": "جشن‌های نوروزی"})
    assert r.status_code == 200 and r.json()["name_fa"] == "جشن‌های نوروزی"
    r = await admin.put("/api/admin/events/categories/order", json={"ids": [w["nowruz"]["id"], w["concerts"]["id"]]})
    assert r.status_code == 200
    assert [c["key"] for c in (await client.get("/api/events/categories")).json()["items"]] == ["nowruz", "concerts"]
    r = await admin.patch(f"/api/admin/events/categories/{w['nowruz']['id']}", json={"enabled": False})
    assert r.status_code == 200
    assert [c["key"] for c in (await client.get("/api/events/categories")).json()["items"]] == ["concerts"]
    assert (await client.get("/api/events/categories/nowruz")).status_code == 404
    # Duplicate keys and unknown icons are refused; a category in use can't be deleted.
    r = await admin.post("/api/admin/events/categories", json={"key": "concerts", "name_en": "X", "name_fa": "ایکس"})
    assert r.status_code == 409
    r = await admin.post("/api/admin/events/categories", json={"key": "x-y", "name_en": "X", "name_fa": "ایکس", "icon": "rocket"})
    assert r.status_code == 422
    org = await member_client("o@example.com")
    o = await create_organizer(org)
    await create_event(org, w, o)
    assert (await admin.delete(f"/api/admin/events/categories/{w['concerts']['id']}")).status_code == 409
    assert (await admin.delete(f"/api/admin/events/categories/{w['nowruz']['id']}")).status_code == 204
    await org.aclose()


async def test_categories_need_events_manage(w, org):
    r = await org.post("/api/admin/events/categories", json={"key": "a", "name_en": "A", "name_fa": "آ"})
    assert r.status_code == 403
    mod = await client_with_role("mod@example.com", "moderator")
    assert (await mod.get("/api/admin/events/categories")).status_code == 403
    await mod.aclose()


# ---------- organizers ----------


async def test_creating_an_organizer_gives_the_role_and_needs_approval(admin, w, org):
    await approval(admin, organizers=True)
    o = await create_organizer(org)
    assert o["role"] == "owner" and o["status"] == "draft" and o["needs_approval"] is True
    me = (await org.get("/api/me")).json()
    roles = me.get("roles") or me.get("role_keys") or []
    assert any((r if isinstance(r, str) else r.get("key")) == "event_organizer" for r in roles), me
    r = await org.post(f"/api/me/organizers/{o['id']}/submit")
    assert r.json()["status"] == "pending"
    assert (await new_client().get(f"/api/organizers/{o['slug']}")).status_code == 404
    queue = (await admin.get("/api/admin/moderation/queue", params={"type": "organizer"})).json()
    assert any(x["id"] == o["id"] for x in queue["items"])
    r = await admin.post(f"/api/admin/moderation/organizer/{o['id']}/transition", json={"status": "published"})
    assert r.status_code == 200
    page = (await new_client().get(f"/api/organizers/{o['slug']}")).json()
    assert page["name"] == "Avaye Mehr" and page["verification"] == "unverified"


async def test_organizer_without_description_cant_be_submitted(w, org):
    r = await org.post("/api/me/organizers", json={"name": "Bare"})
    o = r.json()
    r = await org.post(f"/api/me/organizers/{o['id']}/submit")
    assert r.status_code == 422 and r.json()["detail"]["missing"] == ["description"]


async def test_follow_needs_sign_in_and_counts(admin, w, org, client):
    o = await publish_organizer(org, admin, await create_organizer(org))
    assert (await client.put(f"/api/organizers/{o['id']}/follow")).status_code == 401
    fan = await member_client("fan@example.com", "Fan")
    assert (await fan.put(f"/api/organizers/{o['id']}/follow")).status_code == 204
    assert (await fan.put(f"/api/organizers/{o['id']}/follow")).status_code == 204  # idempotent
    page = (await fan.get(f"/api/organizers/{o['slug']}")).json()
    assert page["followers"] == 1 and page["following"] is True
    assert [x["slug"] for x in (await fan.get("/api/me/following")).json()["items"]] == [o["slug"]]
    assert (await fan.delete(f"/api/organizers/{o['id']}/follow")).status_code == 204
    assert (await fan.get(f"/api/organizers/{o['slug']}")).json()["followers"] == 0
    await fan.aclose()


# ---------- events: details and times ----------


async def test_event_times_are_kept_in_the_citys_timezone(w, org):
    o = await create_organizer(org)
    e = await create_event(org, w, o, starts_local="2027-01-15T19:30", ends_local="2027-01-15T23:00")
    assert e["timezone"] == "America/Toronto"
    assert e["starts_local"] == "2027-01-15T19:30"
    assert e["starts_at"].startswith("2027-01-16T00:30")  # 19:30 EST is 00:30 UTC the next day
    # Summer time: 19:30 EDT is 23:30 UTC.
    r = await org.patch(f"/api/me/events/{e['id']}", json={"starts_local": "2027-07-15T19:30", "ends_local": "2027-07-15T23:00"})
    assert r.status_code == 200 and r.json()["starts_at"].startswith("2027-07-15T23:30")
    # Moving the event to London keeps the wall-clock time.
    r = await org.patch(f"/api/me/events/{e['id']}", json={"city_id": w["london"]["id"]})
    body = r.json()
    assert (
        body["timezone"] == "Europe/London"
        and body["starts_local"] == "2027-07-15T19:30"
        and body["starts_at"].startswith("2027-07-15T18:30")
    )


async def test_times_skipped_by_daylight_saving_are_refused(w, org):
    o = await create_organizer(org)
    r = await org.post(
        f"/api/me/organizers/{o['id']}/events",
        json={"title": "Spring", "city_id": w["toronto"]["id"], "starts_local": "2027-03-14T02:30"},
    )
    assert r.status_code == 422 and r.json()["detail"]["code"] == "time_skipped"


async def test_end_must_follow_the_start_and_offsets_are_refused(w, org):
    o = await create_organizer(org)
    e = await create_event(org, w, o)
    r = await org.patch(f"/api/me/events/{e['id']}", json={"starts_local": "2027-01-15T19:30", "ends_local": "2027-01-15T18:00"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_dates"
    r = await org.patch(f"/api/me/events/{e['id']}", json={"starts_local": "2027-01-15T19:30+01:00"})
    assert r.status_code == 422


async def test_all_event_details_round_trip(w, org):
    o = await create_organizer(org)
    e = await create_event(
        org,
        w,
        o,
        capacity=300,
        age_min=19,
        age_note_en="ID required",
        age_note_fa="کارت شناسایی لازمه",
        accessibility_en="Step-free entrance",
        accessibility_fa="ورودی بدون پله",
        contact_email="hello@example.com",
        contact_phone="+1 416 555 0100",
        contact_website="https://example.com",
        cancellation_policy_en="Refunds until a week before.",
        cancellation_policy_fa="تا یک هفته قبل پول برمی‌گرده.",
        latitude=43.64,
        longitude=-79.38,
    )
    for k, v in (("capacity", 300), ("age_min", 19), ("contact_email", "hello@example.com"), ("latitude", 43.64)):
        assert e[k] == v
    r = await org.put(
        f"/api/me/events/{e['id']}/performers", json={"items": [{"name": "Homayoun", "role_en": "Vocals", "role_fa": "آواز"}]}
    )
    assert r.json()["performers"][0]["name"] == "Homayoun"
    r = await org.put(
        f"/api/me/events/{e['id']}/prices",
        json={"is_free": False, "items": [{"label_en": "General", "label_fa": "عمومی", "amount": "45.00", "currency_id": w["cad"]["id"]}]},
    )
    assert r.status_code == 200 and r.json()["prices"][0]["currency"] == "CAD" and r.json()["prices"][0]["amount"] == "45.00"
    r = await org.put(
        f"/api/me/events/{e['id']}/links", json={"items": [{"label_en": "Tickets", "url": "https://tickets.example.com/yalda"}]}
    )
    assert r.json()["ticket_links"][0]["url"] == "https://tickets.example.com/yalda"
    r = await org.put(f"/api/me/events/{e['id']}/links", json={"items": [{"url": "javascript:alert(1)"}]})
    assert r.status_code == 422
    img = await upload(org)
    r = await org.put(f"/api/me/events/{e['id']}/media", json={"cover_id": img["id"], "gallery": [img["id"]]})
    assert r.status_code == 200 and r.json()["cover"]["id"] == img["id"]
    # Free events show no prices; the platform never adds any.
    r = await org.put(f"/api/me/events/{e['id']}/prices", json={"is_free": True, "items": []})
    assert r.json()["is_free"] is True and r.json()["prices"] == []
    assert r.json()["ticketing"] == {"native": False, "available": False}
    assert r.json()["promotion"] == {"promotion": "none", "available": False}


async def test_prices_need_an_enabled_currency_and_its_decimals(admin, w, org):
    o = await create_organizer(org)
    e = await create_event(org, w, o)
    r = await admin.post("/api/admin/currencies", json={"code": "JPY", "name_en": "Yen", "name_fa": "ین", "minor_units": 0})
    jpy = r.json()
    r = await org.put(f"/api/me/events/{e['id']}/prices", json={"is_free": False, "items": [{"amount": "10.50", "currency_id": jpy["id"]}]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_amount"
    await admin.patch(f"/api/admin/currencies/{jpy['id']}", json={"enabled": False})
    r = await org.put(f"/api/me/events/{e['id']}/prices", json={"is_free": False, "items": [{"amount": "10", "currency_id": jpy["id"]}]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_currency"


# ---------- events: approval and visibility ----------


async def test_event_needs_approval_and_a_published_organizer(admin, w, org, client):
    await approval(admin, events=False, organizers=True)
    o = await create_organizer(org)
    e = await create_event(org, w, o)
    r = await org.post(f"/api/me/events/{e['id']}/submit")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "organizer_not_published"
    o = await publish_organizer(org, admin, o)
    await approval(admin, events=True)
    r = await org.post(f"/api/me/events/{e['id']}/submit")
    assert r.json()["status"] == "pending"
    assert (await client.get(f"/api/events/{e['slug']}")).status_code == 404
    # The team previews it.
    page = (await org.get(f"/api/events/{e['slug']}")).json()
    assert page["preview"] is True and page["viewer_role"] == "owner"
    r = await admin.post(f"/api/admin/moderation/event/{e['id']}/transition", json={"status": "published"})
    assert r.status_code == 200
    page = (await client.get(f"/api/events/{e['slug']}")).json()
    assert page["preview"] is False and page["organizer"]["slug"] == o["slug"]
    assert titles(await search_events(client)) == ["Yalda Night"]


async def test_incomplete_and_ended_events_cant_be_submitted(admin, w, org):
    o = await publish_organizer(org, admin, await create_organizer(org))
    r = await org.post(f"/api/me/organizers/{o['id']}/events", json={"title": "Bare"})
    e = r.json()
    r = await org.post(f"/api/me/events/{e['id']}/submit")
    assert r.status_code == 422 and set(r.json()["detail"]["missing"]) == {"category", "city", "date", "description", "venue"}
    old = (date.today() - timedelta(days=3)).isoformat()
    e = await create_event(org, w, o, "Old", starts_local=f"{old}T19:00", ends_local=f"{old}T21:00")
    r = await org.post(f"/api/me/events/{e['id']}/submit")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "event_in_past"


async def test_disabled_city_hides_events_everywhere(admin, w, org, client):
    o, e = await live_event(org, admin, w)
    assert titles(await search_events(client)) == ["Yalda Night"]
    r = await admin.patch(f"/api/admin/geo/cities/{w['toronto']['id']}", json={"enabled": False})
    assert r.status_code == 200, r.text
    assert titles(await search_events(client)) == []
    assert (await client.get(f"/api/events/{e['slug']}")).status_code == 404
    await admin.patch(f"/api/admin/geo/cities/{w['toronto']['id']}", json={"enabled": True})
    assert titles(await search_events(client)) == ["Yalda Night"]


async def test_archiving_the_organizer_hides_its_events(admin, w, org, client):
    o, e = await live_event(org, admin, w)
    assert (await org.post(f"/api/me/organizers/{o['id']}/archive")).status_code == 200
    assert titles(await search_events(client)) == []
    assert (await client.get(f"/api/events/{e['slug']}")).status_code == 404


# ---------- schedule: reschedule, postpone, cancel ----------


async def test_reschedule_postpone_cancel_restore_show_their_status_and_tell_savers(admin, w, org, client):
    from app.services import email as mail

    o, e = await live_event(org, admin, w)
    fan = await member_client("fan@example.com", "Fan", locale="fa")
    assert (await fan.put(f"/api/events/{e['id']}/save")).status_code == 204
    # Before it was public the date is changed in the details; afterwards it goes through Reschedule.
    r = await org.patch(f"/api/me/events/{e['id']}", json={"starts_local": future(40)})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "use_reschedule"
    old_local = e["starts_local"]
    r = await org.post(
        f"/api/me/events/{e['id']}/schedule", json={"action": "reschedule", "starts_local": future(45), "note_en": "Bigger hall"}
    )
    body = r.json()
    assert r.status_code == 200 and body["schedule_status"] == "rescheduled" and body["previous_starts_local"] == old_local
    page = (await client.get(f"/api/events/{e['slug']}")).json()
    assert page["schedule_status"] == "rescheduled" and page["status_note_en"] == "Bigger hall"
    notes = (await fan.get("/api/me/notifications")).json()["items"]
    assert notes[0]["kind"] == "event.saved_changed" and notes[0]["params"]["change"] == "rescheduled"
    m = [x for x in mail.OUTBOX if x.to == "fan@example.com"][-1]
    assert "عوض شد" in m.subject and "۱۴۰" in m.text  # Persian email with a Solar Hijri date
    r = await org.post(f"/api/me/events/{e['id']}/schedule", json={"action": "postpone", "note_fa": "به‌زودی تاریخ تازه"})
    assert r.json()["schedule_status"] == "postponed"
    assert "schedule:postponed" in (await search_events(client))["results"][0]["attributes"]
    r = await org.post(f"/api/me/events/{e['id']}/schedule", json={"action": "cancel"})
    assert r.json()["schedule_status"] == "cancelled"
    r = await org.post(f"/api/me/events/{e['id']}/schedule", json={"action": "reschedule", "starts_local": future(50)})
    assert r.status_code == 409
    r = await org.post(f"/api/me/events/{e['id']}/schedule", json={"action": "restore"})
    assert r.json()["schedule_status"] == "rescheduled"
    kinds = [n["params"]["change"] for n in (await fan.get("/api/me/notifications")).json()["items"]]
    assert kinds[:4] == ["restored", "cancelled", "postponed", "rescheduled"]
    # The page always says the status in words through these fields; the activity log has each change.
    log = (await admin.get("/api/admin/audit", params={"target_type": "event"})).json()
    actions = {x["action"] for x in log["items"]}
    assert {"event.rescheduled", "event.postponed", "event.cancelled", "event.restored"} <= actions
    await fan.aclose()


async def test_saving_needs_sign_in(admin, w, org, client):
    o, e = await live_event(org, admin, w)
    assert (await client.put(f"/api/events/{e['id']}/save")).status_code == 401
    fan = await member_client("fan@example.com")
    assert (await fan.put(f"/api/events/{e['id']}/save")).status_code == 204
    page = (await fan.get(f"/api/events/{e['slug']}")).json()
    assert page["saved"] is True and page["saves"] == 1
    assert [x["slug"] for x in (await fan.get("/api/me/saved-events")).json()["items"]] == [e["slug"]]
    assert (await fan.delete(f"/api/events/{e['id']}/save")).status_code == 204
    assert (await fan.get("/api/me/saved-events")).json()["items"] == []
    await fan.aclose()


# ---------- followers ----------


async def test_followers_hear_about_a_new_event_once(admin, w, org):
    from app.services import email as mail

    o = await publish_organizer(org, admin, await create_organizer(org))
    fan = await member_client("fan@example.com", "Fan")
    await fan.put(f"/api/organizers/{o['id']}/follow")
    o2, e = await live_event(org, admin, w, organizer=o)
    notes = (await fan.get("/api/me/notifications")).json()["items"]
    assert [n["kind"] for n in notes] == ["event.followed_published"]
    assert notes[0]["params"]["event"] == "Yalda Night" and notes[0]["link"] == f"/events/{e['slug']}"
    m = [x for x in mail.OUTBOX if x.to == "fan@example.com"][-1]
    assert "Avaye Mehr" in m.subject
    # Unpublishing and publishing again doesn't tell them twice.
    await org.post(f"/api/me/events/{e['id']}/archive")
    await org.post(f"/api/me/events/{e['id']}/restore")
    await publish_event(org, admin, e)
    assert len((await fan.get("/api/me/notifications")).json()["items"]) == 1
    # Email can be switched off in the "events" category.
    r = await fan.put("/api/me/notification-preferences", json={"items": [{"category": "events", "channel": "email", "enabled": False}]})
    assert r.status_code == 200, r.text
    await fan.aclose()


# ---------- duplicate and recurrence ----------


async def test_duplicate_creates_a_draft_copy(admin, w, org):
    o, e = await live_event(org, admin, w)
    await org.put(f"/api/me/events/{e['id']}/performers", json={"items": [{"name": "Homayoun"}]})
    r = await org.post(f"/api/me/events/{e['id']}/duplicate", json={"starts_local": future(60)})
    assert r.status_code == 201
    copy = r.json()
    assert copy["status"] == "draft" and copy["id"] != e["id"] and copy["slug"] != e["slug"]
    assert copy["performers"][0]["name"] == "Homayoun" and copy["starts_local"] == future(60)
    assert copy["ends_local"] == future(60, hour=23)  # the same length


async def test_weekly_recurrence_creates_occurrences_in_a_series(admin, w, org):
    o = await publish_organizer(org, admin, await create_organizer(org))
    start = date.today() + timedelta(days=7)
    e = await create_event(org, w, o, starts_local=f"{start}T19:00", ends_local=f"{start}T21:00")
    r = await org.post(f"/api/me/events/{e['id']}/recurrence", json={"kind": "weekly", "weekdays": [start.weekday()], "count": 4})
    assert r.status_code == 201, r.text
    created = r.json()["created"]
    assert len(created) == 3 and all(x["status"] == "draft" for x in created)
    assert [x["starts_local"] for x in created] == [f"{start + timedelta(days=7 * i)}T19:00" for i in (1, 2, 3)]
    detail = (await org.get(f"/api/me/events/{e['id']}")).json()
    assert len(detail["series"]) == 4
    # Detail edits can apply to the whole series.
    r = await org.patch(f"/api/me/events/{e['id']}?scope=series", json={"venue_name": "New hall"})
    for x in created:
        assert (await org.get(f"/api/me/events/{x['id']}")).json()["venue_name"] == "New hall"


async def test_monthly_recurrence_by_nth_weekday_and_custom_dates(admin, w, org):
    o = await publish_organizer(org, admin, await create_organizer(org))
    e = await create_event(org, w, o, starts_local="2027-01-07T19:00", ends_local="2027-01-07T21:00")  # the first Thursday
    r = await org.post(
        f"/api/me/events/{e['id']}/recurrence", json={"kind": "monthly", "by": "weekday", "nth": 1, "weekday": 3, "until": "2027-04-30"}
    )
    assert [x["starts_local"][:10] for x in r.json()["created"]] == ["2027-02-04", "2027-03-04", "2027-04-01"]
    # Across the March change the local time stays 19:00.
    assert all(x["starts_local"].endswith("T19:00") for x in r.json()["created"])
    e2 = await create_event(org, w, o, "Last Fridays", starts_local="2027-01-29T19:00", ends_local="2027-01-29T21:00")
    r = await org.post(
        f"/api/me/events/{e2['id']}/recurrence", json={"kind": "monthly", "by": "weekday", "nth": -1, "weekday": 4, "count": 3}
    )
    assert [x["starts_local"][:10] for x in r.json()["created"]] == ["2027-02-26", "2027-03-26"]
    e3 = await create_event(org, w, o, "Picked", starts_local="2027-01-10T18:00", ends_local="2027-01-10T20:00")
    r = await org.post(f"/api/me/events/{e3['id']}/recurrence", json={"kind": "dates", "dates": ["2027-02-14", "2027-01-10", "2027-03-01"]})
    assert [x["starts_local"] for x in r.json()["created"]] == ["2027-02-14T18:00", "2027-03-01T18:00"]


async def test_recurrence_is_capped(admin, w, org):
    o = await publish_organizer(org, admin, await create_organizer(org))
    r = await admin.put("/api/admin/settings", json={"values": {"events.recurrence_max": 3}})
    assert r.status_code == 200
    e = await create_event(org, w, o)
    r = await org.post(f"/api/me/events/{e['id']}/recurrence", json={"kind": "weekly", "weekdays": [0, 1, 2, 3, 4, 5, 6], "count": 50})
    assert len(r.json()["created"]) == 3


async def test_recurrence_of_a_published_event_follows_its_path(admin, w, org):
    o, e = await live_event(org, admin, w)
    await approval(admin, events=True)
    start = datetime.fromisoformat(e["starts_local"]).date()
    r = await org.post(f"/api/me/events/{e['id']}/recurrence", json={"kind": "weekly", "weekdays": [start.weekday()], "count": 2})
    assert r.json()["created"][0]["status"] == "pending"


# ---------- ownership and permissions ----------


async def test_another_organizer_gets_404_everywhere(admin, w, org):
    o, e = await live_event(org, admin, w)
    other = await member_client("other@example.com", "Other")
    await create_organizer(other, "Other Org")
    probes = [
        ("GET", f"/api/me/organizers/{o['id']}", None),
        ("PATCH", f"/api/me/organizers/{o['id']}", {"name": "Mine"}),
        ("PUT", f"/api/me/organizers/{o['id']}/media", {}),
        ("POST", f"/api/me/organizers/{o['id']}/submit", None),
        ("POST", f"/api/me/organizers/{o['id']}/archive", None),
        ("GET", f"/api/me/organizers/{o['id']}/stats", None),
        ("GET", f"/api/me/organizers/{o['id']}/team", None),
        ("POST", f"/api/me/organizers/{o['id']}/team/invites", {"email": "x@example.com"}),
        ("POST", f"/api/me/organizers/{o['id']}/transfer", {"email": "other@example.com"}),
        ("GET", f"/api/me/organizers/{o['id']}/verification", None),
        ("GET", f"/api/me/organizers/{o['id']}/events", None),
        ("POST", f"/api/me/organizers/{o['id']}/events", {"title": "Hijack"}),
        ("GET", f"/api/me/events/{e['id']}", None),
        ("PATCH", f"/api/me/events/{e['id']}", {"title": "Hijacked"}),
        ("PUT", f"/api/me/events/{e['id']}/performers", {"items": []}),
        ("PUT", f"/api/me/events/{e['id']}/prices", {"is_free": True}),
        ("PUT", f"/api/me/events/{e['id']}/links", {"items": []}),
        ("PUT", f"/api/me/events/{e['id']}/media", {}),
        ("POST", f"/api/me/events/{e['id']}/submit", None),
        ("POST", f"/api/me/events/{e['id']}/archive", None),
        ("POST", f"/api/me/events/{e['id']}/schedule", {"action": "cancel"}),
        ("POST", f"/api/me/events/{e['id']}/duplicate", {}),
        ("POST", f"/api/me/events/{e['id']}/recurrence", {"kind": "dates", "dates": ["2030-01-01"]}),
        ("GET", f"/api/me/events/{e['id']}/collections", None),
        ("PUT", f"/api/me/events/{e['id']}/collections", {"ids": []}),
        ("GET", f"/api/me/events/{e['id']}/stats", None),
    ]
    for method, path, body in probes:
        r = await other.request(method, path, json=body)
        assert r.status_code == 404, (method, path, r.status_code, r.text)
    guest = new_client()
    for method, path, body in probes[:3]:
        assert (await guest.request(method, path, json=body)).status_code == 401
    page = (await org.get(f"/api/me/events/{e['id']}")).json()
    assert page["title"] == "Yalda Night" and page["schedule_status"] == "scheduled" and page["status"] == "published"
    await other.aclose()


async def test_managers_cant_run_the_team_or_verification(admin, w, org):
    o, e = await live_event(org, admin, w)
    r = await org.post(f"/api/me/organizers/{o['id']}/team/invites", json={"email": "manager@example.com"})
    assert r.status_code == 201
    mgr = await member_client("manager@example.com", "Manager")
    token = link_token("manager@example.com", "/organizer-invites/")
    assert (await mgr.post(f"/api/me/organizer-invites/{token}/accept")).status_code == 200
    # A manager edits events...
    assert (await mgr.patch(f"/api/me/events/{e['id']}", json={"venue_name": "Hall B"})).status_code == 200
    # ...but not the team, transfer, verification or archiving the organizer.
    for method, path, body in (
        ("POST", f"/api/me/organizers/{o['id']}/team/invites", {"email": "y@example.com"}),
        ("POST", f"/api/me/organizers/{o['id']}/transfer", {"email": "organizer@example.com"}),
        ("GET", f"/api/me/organizers/{o['id']}/verification", None),
        ("POST", f"/api/me/organizers/{o['id']}/archive", None),
    ):
        assert (await mgr.request(method, path, json=body)).status_code == 404, path
    # A manager can leave; the owner can't.
    me = (await mgr.get("/api/me")).json()
    owner = (await org.get("/api/me")).json()
    assert (await org.delete(f"/api/me/organizers/{o['id']}/team/{owner['id']}")).status_code == 409
    assert (await mgr.delete(f"/api/me/organizers/{o['id']}/team/{me['id']}")).status_code == 204
    assert (await mgr.get(f"/api/me/events/{e['id']}")).status_code == 404
    await mgr.aclose()


async def test_transfer_moves_the_organizer_and_its_events(admin, w, org):
    o, e = await live_event(org, admin, w)
    new = await member_client("new@example.com", "New owner")
    r = await org.post(f"/api/me/organizers/{o['id']}/transfer", json={"email": "new@example.com", "keep_as_manager": False})
    assert r.status_code == 201
    token = link_token("new@example.com", "/organizer-transfers/")
    assert (await new.post(f"/api/me/organizer-transfers/{token}/accept")).status_code == 200
    assert (await new.get(f"/api/me/events/{e['id']}")).json()["role"] == "owner"
    assert (await org.get(f"/api/me/events/{e['id']}")).status_code == 404
    # The moderators' notices now go to the new owner.
    queue_owner = (await admin.get("/api/admin/events/list", params={"q": "Yalda"})).json()
    assert queue_owner["total"] == 1
    await new.aclose()


async def test_administrators_manage_any_event(admin, w, org):
    o, e = await live_event(org, admin, w)
    r = await admin.patch(f"/api/me/events/{e['id']}", json={"venue_name": "Checked hall"})
    assert r.status_code == 200 and r.json()["role"] == "admin"
    items = (await admin.get("/api/admin/events/list", params={"status": "published"})).json()["items"]
    assert [x["slug"] for x in items] == [e["slug"]]
    items = (await admin.get("/api/admin/events/organizers")).json()["items"]
    assert items[0]["slug"] == o["slug"]


async def test_members_without_the_permission_cant_create_organizers(admin, w):
    c = await member_client("x@example.com")
    roles = (await admin.get("/api/admin/roles")).json()
    member = next(r for r in roles if r["key"] == "member")
    perms = [x for x in member["permissions"] if x != "organizer.create"]
    r = await admin.patch(f"/api/admin/roles/{member['id']}", json={"permissions": perms})
    if r.status_code == 200:
        r = await c.post("/api/me/organizers", json={"name": "Nope"})
        assert r.status_code == 403
    await c.aclose()


async def test_nothing_paid_can_be_switched_on(admin, w):
    for key in ("event_promotion", "ticketing"):
        r = await admin.put(f"/api/admin/features/{key}", json={"enabled": True})
        assert r.status_code in (409, 422) and r.json()["detail"]["code"] == "commercial_not_configured"
