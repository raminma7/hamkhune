"""Phase 3: categories, business profiles, publishing, search and filters, owner access and duplicates."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.conftest import admin_client, client_with_role, member_client, new_client
from tests.dirkit import approval, category, create_business, names, publish, search, setup_world, upload


@pytest.fixture
async def admin():
    c = await admin_client()
    yield c
    await c.aclose()


@pytest.fixture
async def w(admin):
    return await setup_world(admin)


@pytest.fixture
async def owner():
    c = await member_client("owner@example.com", "Owner")
    yield c
    await c.aclose()


# ---------- categories ----------


async def test_categories_are_created_translated_ordered_and_disabled(admin, w, client):
    tree = (await client.get("/api/directory/categories")).json()["items"]
    assert [c["key"] for c in tree] == ["food", "health"]
    assert [x["key"] for x in tree[1]["children"]] == ["dentist"]
    # Translate and reorder.
    r = await admin.patch(f"/api/admin/directory/categories/{w['food']['id']}", json={"name_fa": "رستوران‌ها"})
    assert r.status_code == 200 and r.json()["name_fa"] == "رستوران‌ها"
    r = await admin.put("/api/admin/directory/categories/order", json={"ids": [w["health"]["id"], w["food"]["id"]]})
    assert r.status_code == 200
    assert [c["key"] for c in (await client.get("/api/directory/categories")).json()["items"]] == ["health", "food"]
    # Every category of the level, once.
    r = await admin.put("/api/admin/directory/categories/order", json={"ids": [w["health"]["id"]]})
    assert r.status_code == 422
    # Searchable, and the home section lists them in order.
    body = (await client.get("/api/search", params={"q": "dentist", "kind": "category"})).json()
    assert [x["title_en"] for x in body["results"]] == ["Dentists"]
    home = {s["key"]: s for s in (await client.get("/api/discover/home")).json()["sections"]}
    assert [x["title_en"] for x in home["categories"]["items"]][:2] == ["Healthcare", "Restaurants and cafes"]
    # Disabling a parent hides it and its subcategories everywhere.
    r = await admin.patch(f"/api/admin/directory/categories/{w['health']['id']}", json={"enabled": False})
    assert r.status_code == 200
    assert [c["key"] for c in (await client.get("/api/directory/categories")).json()["items"]] == ["food"]
    assert (await client.get("/api/directory/categories/dentist")).status_code == 404
    assert (await client.get("/api/search", params={"q": "dentist", "kind": "category"})).json()["total"] == 0
    for action in (
        "directory.category_created",
        "directory.category_updated",
        "directory.category_disabled",
        "directory.categories_reordered",
    ):
        assert (await admin.get("/api/admin/audit", params={"action": action})).json()["total"] >= 1, action


async def test_category_rules(admin, w, owner):
    assert (await admin.post("/api/admin/directory/categories", json={"key": "food", "name_en": "A", "name_fa": "ب"})).status_code == 409
    r = await admin.post(
        "/api/admin/directory/categories", json={"key": "x-y", "name_en": "A", "name_fa": "ب", "parent_id": w["dentist"]["id"]}
    )
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_parent"  # two levels only
    r = await admin.post("/api/admin/directory/categories", json={"key": "Bad Key", "name_en": "A", "name_fa": "ب"})
    assert r.status_code == 422
    r = await admin.post("/api/admin/directory/categories", json={"key": "zz", "name_en": "A", "name_fa": "ب", "icon": "rocket"})
    assert r.status_code == 422
    # A category in use (or with subcategories) can't be deleted; disable it instead.
    await create_business(owner, w)
    assert (await admin.delete(f"/api/admin/directory/categories/{w['food']['id']}")).json()["detail"]["code"] == "in_use"
    assert (await admin.delete(f"/api/admin/directory/categories/{w['health']['id']}")).status_code == 409
    empty = await category(admin, "travel", "Travel", "سفر")
    assert (await admin.delete(f"/api/admin/directory/categories/{empty['id']}")).status_code == 204


async def test_category_administration_needs_permission(w, client, owner):
    assert (await client.get("/api/admin/directory/categories")).status_code == 401
    assert (await owner.get("/api/admin/directory/categories")).status_code == 403
    assert (await owner.post("/api/admin/directory/categories", json={"key": "a1", "name_en": "A", "name_fa": "ب"})).status_code == 403
    mod = await client_with_role("mod@example.com", "moderator")
    try:
        assert (await mod.get("/api/admin/directory/categories")).status_code == 403
        assert (await mod.get("/api/admin/directory/claims")).status_code == 200  # moderators check claims
    finally:
        await mod.aclose()


async def test_directory_needs_its_feature(admin, w, owner):
    await admin.put("/api/admin/features/directory", json={"enabled": False})
    assert (await new_client().get("/api/directory/categories")).json()["detail"]["code"] == "feature_disabled"
    assert (await owner.get("/api/me/businesses")).status_code == 404
    assert "business" not in (await search(new_client()))["kinds"]


# ---------- businesses ----------


async def test_a_member_lists_a_business_and_it_waits_for_approval(admin, w, owner, client):
    b = await create_business(owner, w)
    assert b["status"] == "draft" and b["role"] == "owner" and b["claimed"] and b["membership"]["plan"] == "free"
    assert b["membership"]["paid_available"] is False and b["verification"] == "unverified"
    # Listing a business gives the dashboard role.
    me = (await owner.get("/api/me")).json()
    assert "business_owner" in {r["key"] for r in me["roles"]} and "business.manage" in me["permissions"]
    # A draft is private.
    assert (await client.get(f"/api/businesses/{b['slug']}")).status_code == 404
    assert (await owner.get(f"/api/businesses/{b['slug']}")).json()["preview"] is True
    assert (await search(client, q="shandiz"))["total"] == 0
    r = await owner.post(f"/api/me/businesses/{b['id']}/submit")
    assert r.json()["status"] == "pending"
    assert (await client.get(f"/api/businesses/{b['slug']}")).status_code == 404
    queue = (await admin.get("/api/admin/moderation/queue", params={"type": "business"})).json()
    assert [x["label"] for x in queue["items"]] == ["Shandiz Kitchen"] and queue["pending"]["business"] == 1
    r = await admin.post(f"/api/admin/moderation/business/{b['id']}/transition", json={"status": "published"})
    assert r.status_code == 200
    page = (await client.get(f"/api/businesses/{b['slug']}")).json()
    assert page["name"] == "Shandiz Kitchen" and page["preview"] is False and page["locations"][0]["city"]["name_fa"] == "تورنتو"
    assert names(await search(client, q="shandiz")) == ["Shandiz Kitchen"]
    # The owner is told.
    notes = (await owner.get("/api/me/notifications")).json()["items"]
    assert any(n["kind"] == "content.approved" for n in notes)


async def test_without_approval_a_complete_business_publishes_at_once(admin, w, owner, client):
    await approval(admin, businesses=False)
    b = await create_business(owner, w, description_en="", description_fa="")
    r = await owner.post(f"/api/me/businesses/{b['id']}/submit")
    assert r.status_code == 422 and r.json()["detail"]["missing"] == ["description"]
    await owner.patch(f"/api/me/businesses/{b['id']}", json={"description_en": "Kebab."})
    assert (await owner.post(f"/api/me/businesses/{b['id']}/submit")).json()["status"] == "published"
    assert (await client.get(f"/api/businesses/{b['slug']}")).status_code == 200


async def test_profile_fields_in_both_languages(admin, w, owner, client):
    b = await create_business(owner, w, name="Golestan Bakery", name_alt="نان گلستان")
    r = await owner.patch(
        f"/api/me/businesses/{b['id']}",
        json={
            "mode": "hybrid",
            "phone": "+1 416 555 0101",
            "email": "hi@golestan.example.com",
            "website": "https://golestan.test",
            "social": {"instagram": "https://instagram.com/golestan", "telegram": ""},
            "languages": ["FA", "en", "fa"],
        },
    )
    assert r.status_code == 200, r.text
    x = r.json()
    assert x["languages"] == ["fa", "en"] and x["social"] == {"instagram": "https://instagram.com/golestan"}
    for bad in (
        {"website": "http://insecure.test"},
        {"social": {"myspace": "https://x.test"}},
        {"languages": ["farsi!"]},
        {"phone": "call me"},
    ):
        assert (await owner.patch(f"/api/me/businesses/{b['id']}", json=bad)).status_code == 422, bad
    # Products and services, service areas, a second location with hours and a holiday.
    r = await owner.put(
        f"/api/me/businesses/{b['id']}/services",
        json={"items": [{"name_en": "Barbari bread", "name_fa": "نان بربری"}, {"name_fa": "شیرینی خشک"}]},
    )
    assert [s["name_fa"] for s in r.json()["services"]] == ["نان بربری", "شیرینی خشک"]
    r = await owner.put(f"/api/me/businesses/{b['id']}/service-areas", json={"ids": [w["vancouver"]["id"]]})
    assert [a["name_en"] for a in r.json()["service_areas"]] == ["Vancouver"]
    r = await owner.post(
        f"/api/me/businesses/{b['id']}/locations", json={"city_id": w["vancouver"]["id"], "address": "2 Main St", "label_en": "West"}
    )
    locs = r.json()["locations"]
    assert [loc["is_primary"] for loc in locs] == [True, False]
    r = await owner.put(
        f"/api/me/businesses/{b['id']}/locations/{locs[1]['id']}/hours",
        json={
            "weekly": [{"weekday": 0, "opens": "09:00", "closes": "17:00"}, {"weekday": 4, "opens": "18:00", "closes": "02:00"}],
            "special": [{"day": "2027-03-20", "closed": True, "note_en": "Nowruz", "note_fa": "نوروز"}],
        },
    )
    loc = next(x for x in r.json()["locations"] if x["id"] == locs[1]["id"])
    assert loc["hours"][1] == {"weekday": 4, "opens": "18:00", "closes": "02:00"} and loc["special_hours"][0]["note_fa"] == "نوروز"
    # The new location can become primary.
    r = await owner.put(
        f"/api/me/businesses/{b['id']}/locations/{locs[1]['id']}", json={"city_id": w["vancouver"]["id"], "is_primary": True}
    )
    assert [x["is_primary"] for x in r.json()["locations"]] == [True, False]
    await publish(owner, admin, b)
    page = (await client.get(f"/api/businesses/{b['slug']}")).json()
    assert page["mode"] == "hybrid" and page["services"][0]["name_en"] == "Barbari bread" and len(page["locations"]) == 2
    # Searchable by its name in the other script, its services and categories, in both languages.
    for q in ("نان گلستان", "بربری", "barbari", "رستوران"):
        assert names(await search(client, q=q)) == ["Golestan Bakery"], q


async def test_places_must_be_public(admin, w, owner):
    r = await owner.post("/api/me/businesses", json={"name": "X", "location": {"city_id": "00000000-0000-0000-0000-000000000000"}})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "place_not_found"
    b = await create_business(owner, w)
    await publish(owner, admin, b)
    assert (await search(new_client(), q="shandiz"))["total"] == 1
    # Disabling the city hides the business from search and its page.
    await admin.patch(f"/api/admin/geo/cities/{w['toronto']['id']}", json={"enabled": False})
    assert (await search(new_client(), q="shandiz"))["total"] == 0
    assert (await new_client().get(f"/api/businesses/{b['slug']}")).status_code == 404
    await admin.patch(f"/api/admin/geo/cities/{w['toronto']['id']}", json={"enabled": True})
    assert (await search(new_client(), q="shandiz"))["total"] == 1


async def test_closure_statuses(admin, w, owner, client):
    b = await create_business(owner, w)
    await publish(owner, admin, b)
    r = await owner.put(f"/api/me/businesses/{b['id']}/operating", json={"status": "temporarily_closed", "reopens_on": "2027-01-10"})
    assert r.json()["operating_status"] == "temporarily_closed"
    hit = (await search(client, q="shandiz"))["results"][0]
    assert hit["data"]["status"] == "temporarily_closed" and hit["data"]["reopens_on"] == "2027-01-10"
    await owner.put(f"/api/me/businesses/{b['id']}/operating", json={"status": "permanently_closed"})
    # Gone from search, but the page stays with its status.
    assert (await search(client, q="shandiz"))["total"] == 0
    assert (await client.get(f"/api/businesses/{b['slug']}")).json()["operating_status"] == "permanently_closed"


# ---------- search filters ----------


async def _shop(owner, admin, w, name, *, city="toronto", cats=("food",), langs=("fa",), mode="physical", hours=None, special=None):
    b = await create_business(owner, w, name, city=city, cats=cats, languages=list(langs), mode=mode)
    if hours is not None:
        loc = b["locations"][0]["id"]
        r = await owner.put(f"/api/me/businesses/{b['id']}/locations/{loc}/hours", json={"weekly": hours, "special": special or []})
        assert r.status_code == 200, r.text
    return await publish(owner, admin, b)


def _all_week(opens: str, closes: str) -> list[dict]:
    return [{"weekday": d, "opens": opens, "closes": closes} for d in range(7)]


async def test_search_filters(admin, w, owner, client):
    await _shop(owner, admin, w, "Alborz Dental", cats=("dentist",), langs=("fa", "en"))
    await _shop(owner, admin, w, "Caspian Cafe", langs=("en",), mode="online")
    await _shop(owner, admin, w, "Tabriz Grill", city="vancouver", mode="hybrid")
    assert sorted(names(await search(client))) == ["Alborz Dental", "Caspian Cafe", "Tabriz Grill"]
    # Subcategories count for their parent.
    assert names(await search(client, category="health")) == ["Alborz Dental"]
    assert names(await search(client, category="dentist")) == ["Alborz Dental"]
    assert sorted(names(await search(client, lang="fa"))) == ["Alborz Dental", "Tabriz Grill"]
    # Online includes hybrid; in person includes hybrid.
    assert sorted(names(await search(client, mode="online"))) == ["Caspian Cafe", "Tabriz Grill"]
    assert sorted(names(await search(client, mode="physical"))) == ["Alborz Dental", "Tabriz Grill"]
    assert names(await search(client, city=w["vancouver"]["id"])) == ["Tabriz Grill"]
    # Distance: online-only businesses have no point on the map.
    near = await search(client, lat=43.65, lng=-79.38, radius_km=10, sort="distance")
    assert names(near) == ["Alborz Dental"]
    # Verified.
    assert (await search(client, verified="true"))["total"] == 0
    d = (await admin.get("/api/admin/directory/businesses", params={"q": "alborz"})).json()["items"][0]
    await admin.post(f"/api/admin/directory/businesses/{d['id']}/verification", json={"verified": True})
    assert names(await search(client, verified="true")) == ["Alborz Dental"]
    # Map pins and the city page's listing come from the same index.
    pins = (await client.get("/api/discover/map", params={"kind": "business"})).json()["pins"]
    assert sorted(p["title_en"] for p in pins) == ["Alborz Dental", "Tabriz Grill"]


async def test_open_now_follows_each_citys_timezone_and_holidays(admin, w, owner, client):
    now_toronto = datetime.now(ZoneInfo("America/Toronto"))
    now_tokyo = datetime.now(ZoneInfo("Asia/Tokyo"))

    def around(now: datetime, before: int, after: int) -> tuple[str, str]:
        return ((now - timedelta(hours=before)).strftime("%H:%M"), (now + timedelta(hours=after)).strftime("%H:%M"))

    o, c = around(now_toronto, 1, 1)
    await _shop(owner, admin, w, "Open Toronto", hours=_all_week(o, c))
    o, c = around(now_toronto, 3, -2)  # closed an hour... ago in Toronto
    await _shop(owner, admin, w, "Closed Toronto", hours=_all_week(o, c))
    o, c = around(now_tokyo, 1, 1)  # open now in Tokyo time (the Vancouver test city uses it)
    await _shop(owner, admin, w, "Open Far Away", city="vancouver", hours=_all_week(o, c))
    o, c = around(now_toronto, 1, 1)
    today = now_toronto.date().isoformat()
    await _shop(owner, admin, w, "Holiday Toronto", hours=_all_week(o, c), special=[{"day": today, "closed": True}])
    await _shop(owner, admin, w, "No Hours")
    assert sorted(names(await search(client, open_now="true"))) == ["Open Far Away", "Open Toronto"]
    # The page says so too, and result cards carry the hours to show it in the browser.
    hit = next(x for x in (await search(client, q="holiday toronto"))["results"])
    assert hit["data"]["hours"]["tz"] == "America/Toronto" and hit["data"]["hours"]["special"][0][1] is True
    page = (await client.get("/api/businesses/open-toronto")).json()
    assert page["locations"][0]["open_now"] is True


async def test_overnight_hours():
    from datetime import time

    from app.models import BusinessHours
    from app.services.directory import open_at

    late = [BusinessHours(weekday=4, opens=time(18), closes=time(2))]  # Friday 18:00 to Saturday 02:00
    fri = date(2026, 12, 4)
    assert open_at(late, [], datetime.combine(fri, time(23))) is True
    assert open_at(late, [], datetime.combine(fri + timedelta(days=1), time(1, 30))) is True
    assert open_at(late, [], datetime.combine(fri + timedelta(days=1), time(2, 30))) is False
    assert open_at(late, [], datetime.combine(fri, time(17))) is False


# ---------- owner access ----------


async def test_another_owner_gets_404_everywhere(admin, w, owner):
    b = await create_business(owner, w)
    other = await member_client("other@example.com")
    bid, loc = b["id"], b["locations"][0]["id"]
    try:
        calls = [
            ("get", f"/api/me/businesses/{bid}", None),
            ("patch", f"/api/me/businesses/{bid}", {"name": "Mine now"}),
            ("post", f"/api/me/businesses/{bid}/submit", None),
            ("post", f"/api/me/businesses/{bid}/archive", None),
            ("put", f"/api/me/businesses/{bid}/operating", {"status": "permanently_closed"}),
            ("put", f"/api/me/businesses/{bid}/categories", {"ids": []}),
            ("put", f"/api/me/businesses/{bid}/services", {"items": []}),
            ("put", f"/api/me/businesses/{bid}/service-areas", {"ids": []}),
            ("post", f"/api/me/businesses/{bid}/locations", {"city_id": w["toronto"]["id"]}),
            ("put", f"/api/me/businesses/{bid}/locations/{loc}/hours", {"weekly": []}),
            ("delete", f"/api/me/businesses/{bid}/locations/{loc}", None),
            ("put", f"/api/me/businesses/{bid}/media", {"gallery": []}),
            ("get", f"/api/me/businesses/{bid}/team", None),
            ("post", f"/api/me/businesses/{bid}/team/invites", {"email": "x@example.com"}),
            ("post", f"/api/me/businesses/{bid}/transfer", {"email": "other@example.com"}),
            ("get", f"/api/me/businesses/{bid}/offers", None),
            ("get", f"/api/me/businesses/{bid}/reviews", None),
            ("get", f"/api/me/businesses/{bid}/stats", None),
            ("post", f"/api/me/businesses/{bid}/verification", {"document_ids": []}),
        ]
        for method, path, body in calls:
            kw = {"json": body} if body is not None else {}
            r = await other.request(method.upper(), path, **kw)
            assert r.status_code == 404, (method, path, r.status_code)
        assert (await new_client().get(f"/api/me/businesses/{bid}")).status_code == 401
        # Nothing changed.
        assert (await owner.get(f"/api/me/businesses/{bid}")).json()["name"] == "Shandiz Kitchen"
    finally:
        await other.aclose()


async def test_administrators_create_unclaimed_listings_and_edit_any(admin, w, owner, client):
    r = await admin.post(
        "/api/admin/directory/businesses",
        json={
            "name": "Ferdowsi Books",
            "phone": "+1 416 555 0199",
            "description_en": "Books.",
            "location": {"city_id": w["toronto"]["id"]},
            "category_ids": [w["food"]["id"]],
        },
    )
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["claimed"] is False and b["role"] == "admin"
    # An administrator's own listing is published without a second review.
    assert (await admin.post(f"/api/me/businesses/{b['id']}/submit")).json()["status"] == "published"
    page = (await client.get(f"/api/businesses/{b['slug']}")).json()
    assert page["claimable"] is True
    # Members can't use the administrators' route.
    assert (await owner.post("/api/admin/directory/businesses", json={"name": "Nope"})).status_code == 403
    listing = (await admin.get("/api/admin/directory/businesses", params={"claimed": "false"})).json()
    assert [x["name"] for x in listing["items"]] == ["Ferdowsi Books"]
    # Administrators can edit any business through the same routes.
    mine = await create_business(owner, w, "Owner's Place")
    assert (await admin.patch(f"/api/me/businesses/{mine['id']}", json={"name_alt": "جای صاحب"})).status_code == 200


async def test_media_must_be_your_own_public_images(admin, w, owner):
    b = await create_business(owner, w)
    mine = await upload(owner)
    doc = await upload(owner, pdf=True)
    other = await member_client("other@example.com")
    try:
        theirs = await upload(other)
    finally:
        await other.aclose()
    r = await owner.put(f"/api/me/businesses/{b['id']}/media", json={"logo_id": mine["id"], "gallery": [mine["id"]]})
    assert r.status_code == 200 and r.json()["logo"]["id"] == mine["id"] and len(r.json()["gallery"]) == 1
    for body in ({"logo_id": theirs["id"]}, {"gallery": [doc["id"]]}, {"cover_id": "00000000-0000-0000-0000-000000000000"}):
        r = await owner.put(f"/api/me/businesses/{b['id']}/media", json=body)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_media", body
    await admin.put("/api/admin/settings", json={"values": {"directory.gallery_max": 1}})
    r = await owner.put(f"/api/me/businesses/{b['id']}/media", json={"gallery": [mine["id"], (await upload(owner))["id"]]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "too_many"


async def test_duplicates_are_detected_and_reviewed(admin, w, owner):
    a = await create_business(owner, w, "Shandiz Kitchen", phone="+1 416 555 0101")
    other = await member_client("other@example.com")
    try:
        similar = (await other.get("/api/businesses/similar", params={"name": "Shandiz Kitchen", "city": w["toronto"]["id"]})).json()
        assert similar["items"] == []  # only published listings are suggested
        await publish(owner, admin, a)
        similar = (await other.get("/api/businesses/similar", params={"name": "shandiz kichen", "city": w["toronto"]["id"]})).json()
        assert [x["name"] for x in similar["items"]] == ["Shandiz Kitchen"]
        await create_business(other, w, "Shandiz Kitchen Toronto")
        await create_business(other, w, "Totally Different", city="vancouver", phone="(416) 555-0101")
        await create_business(other, w, "Web Twin", city="vancouver", website="https://www.shandiz.test/menu")
        await owner.patch(f"/api/me/businesses/{a['id']}", json={"website": "https://shandiz.test"})
    finally:
        await other.aclose()
    dups = (await admin.get("/api/admin/directory/duplicates")).json()["items"]
    reasons = sorted(tuple(x["reasons"]) for x in dups)
    assert reasons == [("name",), ("phone",), ("website",)]
    first = dups[0]
    r = await admin.post(f"/api/admin/directory/duplicates/{first['id']}/confirm", json={"archive_id": first["b"]["id"]})
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    r = await admin.post(f"/api/admin/directory/duplicates/{dups[1]['id']}/dismiss", json={})
    assert r.json()["status"] == "dismissed"
    assert (await admin.post(f"/api/admin/directory/duplicates/{dups[1]['id']}/dismiss", json={})).status_code == 409
    assert (await owner.get("/api/admin/directory/duplicates")).status_code == 403


async def test_statistics_count_views_and_contacts_without_personal_data(admin, w, owner, client):
    b = await create_business(owner, w)
    await publish(owner, admin, b)
    for ev in ("view", "view", "call", "website", "directions"):
        assert (await client.post(f"/api/businesses/{b['id']}/track", json={"event": ev})).status_code == 204
    s = (await owner.get(f"/api/me/businesses/{b['id']}/stats", params={"days": 7})).json()
    # The same visitor viewing twice within half an hour counts once (Phase 9).
    assert s["totals"]["views"] == 1 and s["totals"]["calls"] == 1 and len(s["series"]) == 7
    assert (await client.post(f"/api/businesses/{b['id']}/track", json={"event": "steal"})).status_code == 422


async def test_completeness_and_membership_state(admin, w, owner):
    b = await create_business(owner, w)
    x = (await owner.get(f"/api/me/businesses/{b['id']}")).json()
    assert 0 < x["completeness"]["percent"] < 100 and "logo" in x["completeness"]["missing"]
    assert x["membership"] == {"plan": "free", "paid_available": False, "promotion_available": False}
    assert (await admin.put("/api/admin/features/memberships", json={"enabled": True})).status_code == 409
