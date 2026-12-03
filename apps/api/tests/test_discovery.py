"""Phase 2: search (Persian and English), suggestions, the home page, place pages, saved places, location detection,
map pins and the sitemap. Places are the only searchable content until Phases 3 and 4."""

import pytest

from app.main import app
from app.services import search as search_service
from app.services.geoip import IpPlace, get_geoip
from app.services.textnorm import joined, normalize, variants
from tests.conftest import admin_client, client_with_role, member_client, new_client


@pytest.fixture
async def admin():
    c = await admin_client()
    yield c
    await c.aclose()


async def _country(admin, code: str, en: str, fa: str, enabled: bool = True) -> dict:
    r = await admin.post("/api/admin/geo/countries", json={"code": code, "name_en": en, "name_fa": fa, "enabled": enabled})
    assert r.status_code == 201, r.text
    return r.json()


async def _city(admin, country_id: str, slug: str, en: str, fa: str, lat=None, lng=None, **extra) -> dict:
    body = {"slug": slug, "name_en": en, "name_fa": fa, "latitude": lat, "longitude": lng, **extra}
    r = await admin.post(f"/api/admin/geo/countries/{country_id}/cities", json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def _world(admin) -> dict:
    """Two countries (one with a region), five cities; one city and one country are disabled."""
    ca = await _country(admin, "CA", "Canada", "کانادا")
    de = await _country(admin, "DE", "Germany", "آلمان")
    hidden = await _country(admin, "FR", "France", "فرانسه", enabled=False)
    r = await admin.post(f"/api/admin/geo/countries/{ca['id']}/regions", json={"name_en": "Ontario", "name_fa": "انتاریو"})
    ontario = r.json()
    return {
        "ca": ca,
        "de": de,
        "ontario": ontario,
        "toronto": await _city(admin, ca["id"], "toronto", "Toronto", "تورنتو", 43.6532, -79.3832, region_id=ontario["id"]),
        "vancouver": await _city(admin, ca["id"], "vancouver", "Vancouver", "ونکوور", 49.2827, -123.1207),
        "berlin": await _city(admin, de["id"], "berlin", "Berlin", "برلین", 52.52, 13.405),
        "koln": await _city(admin, de["id"], "koln", "Cologne", "کلن", 50.9375, 6.9603, enabled=False),
        "paris": await _city(admin, hidden["id"], "paris", "Paris", "پاریس", 48.8566, 2.3522),
    }


def titles(body: dict) -> list[str]:
    return [r["title_en"] for r in body["results"]]


# ---------- normalization ----------


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("كتاب", "کتاب"),  # Arabic kaf
        ("ميلاد", "میلاد"),  # Arabic yeh
        ("مُحَمَّد", "محمد"),  # harakat
        ("تهـــران", "تهران"),  # tatweel
        ("آرایشگاه", "ارایشگاه"),  # alef madda
        ("۱۲۳ ٤٥", "123 45"),  # Persian and Arabic-Indic digits
        ("Café  OLÉ", "cafe ole"),
        ("می‌خواهم", "می خواهم"),  # ZWNJ treated as a space
        ("⁧تورنتو⁩", "تورنتو"),  # bidi isolates
    ],
)
def test_normalize(typed, expected):
    assert normalize(typed) == expected


def test_zwnj_forms_meet():
    assert joined("می‌خواهم") == joined("میخواهم") == "میخواهم"
    v = variants("کسب‌وکار")
    assert "کسب وکار" in v and "کسبوکار" in v


# ---------- search ----------


async def test_search_is_public_and_empty_without_places(client):
    r = await client.get("/api/search", params={"q": "toronto"})
    assert r.status_code == 200
    body = r.json()
    assert body["results"] == [] and body["total"] == 0 and body["sponsored"] == []
    assert set(body["kinds"]) == {"city", "country"}


async def test_search_finds_places_in_both_languages_and_spellings(admin, client):
    await _world(admin)
    assert titles((await client.get("/api/search", params={"q": "Toronto"})).json())[0] == "Toronto"
    assert titles((await client.get("/api/search", params={"q": "تورنتو"})).json())[0] == "Toronto"
    # A typo still finds it; Arabic letters find the Persian name.
    assert "Toronto" in titles((await client.get("/api/search", params={"q": "toronot"})).json())
    assert titles((await client.get("/api/search", params={"q": "برلين"})).json())[0] == "Berlin"
    # Persian digits and a country name match the cities in that country.
    found = titles((await client.get("/api/search", params={"q": "کانادا"})).json())
    assert found[0] == "Canada" and {"Toronto", "Vancouver"} <= set(found)


async def test_search_never_shows_disabled_places(admin, client):
    w = await _world(admin)
    for q in ("Paris", "پاریس", "France", "Cologne", "کلن"):
        assert titles((await client.get("/api/search", params={"q": q})).json()) == [], q
    # Disabling a region hides its cities; enabling it brings them back.
    await admin.patch(f"/api/admin/geo/regions/{w['ontario']['id']}", json={"enabled": False})
    assert "Toronto" not in titles((await client.get("/api/search", params={"q": "toronto"})).json())
    await admin.patch(f"/api/admin/geo/regions/{w['ontario']['id']}", json={"enabled": True})
    assert "Toronto" in titles((await client.get("/api/search", params={"q": "toronto"})).json())
    # Disabling a country hides it and its cities.
    await admin.patch(f"/api/admin/geo/countries/{w['de']['id']}", json={"enabled": False})
    assert titles((await client.get("/api/search", params={"q": "berlin"})).json()) == []
    # Renaming is picked up at once.
    await admin.patch(f"/api/admin/geo/cities/{w['vancouver']['id']}", json={"name_en": "Vancouver BC"})
    assert titles((await client.get("/api/search", params={"q": "vancouver"})).json()) == ["Vancouver BC"]


async def test_search_ranks_exact_matches_first(admin, client):
    ca = await _country(admin, "CA", "Canada", "کانادا")
    await _city(admin, ca["id"], "london", "London", "لندن")
    await _city(admin, ca["id"], "new-london", "New Londonderry", "نیو لندندری")
    assert titles((await client.get("/api/search", params={"q": "london"})).json())[0] == "London"


async def test_search_filters_sort_and_pages(admin, client):
    w = await _world(admin)
    body = (await client.get("/api/search", params={"country": "ca", "kind": "city", "sort": "name"})).json()
    assert titles(body) == ["Toronto", "Vancouver"]
    assert body["facets"] == {"city": 2, "country": 1}
    body = (await client.get("/api/search", params={"region": w["ontario"]["id"], "kind": "city"})).json()
    assert titles(body) == ["Toronto"]
    # Persian names sort in Persian.
    body = (await client.get("/api/search", params={"kind": "city", "sort": "name", "locale": "fa"})).json()
    assert [r["title_fa"] for r in body["results"]] == sorted(r["title_fa"] for r in body["results"])
    # Within 50 km of a point in Toronto, nearest first, with the distance.
    near = {"lat": 43.65, "lng": -79.38, "radius_km": 50, "sort": "distance"}
    body = (await client.get("/api/search", params=near)).json()
    assert titles(body) == ["Toronto"] and body["results"][0]["distance_km"] < 5
    # Pages.
    p1 = (await client.get("/api/search", params={"size": 2, "page": 1, "sort": "name"})).json()
    p2 = (await client.get("/api/search", params={"size": 2, "page": 2, "sort": "name"})).json()
    assert p1["total"] == p2["total"] == 5 and len(p1["results"]) == 2
    assert not set(titles(p1)) & set(titles(p2))
    # A place that isn't public, or a bad range, is refused.
    assert (await client.get("/api/search", params={"country": "FR"})).json()["detail"]["code"] == "place_not_found"
    assert (await client.get("/api/search", params={"city": w["koln"]["id"]})).status_code == 404
    r = await client.get("/api/search", params={"date_from": "2026-12-10", "date_to": "2026-12-01"})
    assert r.status_code == 422
    assert (await client.get("/api/search", params={"lat": 1})).status_code == 422
    assert (await client.get("/api/search", params={"q": "x" * 121})).status_code == 422
    assert (await client.get("/api/search", params={"sort": "price"})).status_code == 422


async def test_no_match_returns_nothing_and_unregistered_kinds_are_ignored(admin, client):
    await _world(admin)
    assert titles((await client.get("/api/search", params={"q": "zzzzqqq"})).json()) == []
    # Businesses and events don't exist yet: asking only for them finds nothing (not everything), without an error.
    body = (await client.get("/api/search", params={"q": "toronto", "kind": "business"})).json()
    assert body["total"] == 0 and body["results"] == [] and "business" not in body["kinds"]
    body = (await client.get("/api/search", params={"q": "toronto", "kind": ["business", "city"]})).json()
    assert titles(body) == ["Toronto"]


async def test_sponsored_results_must_match_the_query(admin, client, monkeypatch):
    w = await _world(admin)

    async def paid(db, kinds, country_id, city_id, **_):
        return [("city", str(w["berlin"]["id"])), ("city", str(w["toronto"]["id"]))]

    monkeypatch.setattr(search_service, "SPONSORED_SOURCES", [paid])
    body = (await client.get("/api/search", params={"q": "toronto"})).json()
    # Berlin is paid for but doesn't match "toronto", so it isn't shown; Toronto is labelled.
    assert [x["title_en"] for x in body["sponsored"]] == ["Toronto"] and body["sponsored"][0]["sponsored"] is True
    assert all(not r["sponsored"] for r in body["results"])
    await admin.put("/api/admin/settings", json={"values": {"search.sponsored_per_page": 0}})
    assert (await client.get("/api/search", params={"q": "toronto"})).json()["sponsored"] == []


async def test_suggestions(admin, client):
    await _world(admin)
    items = (await client.get("/api/search/suggest", params={"q": "تور"})).json()["items"]
    assert items[0]["title_en"] == "Toronto" and items[0]["path"] == "/places/ca/toronto"
    items = (await client.get("/api/search/suggest", params={"q": "ber"})).json()["items"]
    assert [i["title_en"] for i in items] == ["Berlin"]
    assert (await client.get("/api/search/suggest", params={"q": ""})).json()["items"] == []
    assert (await client.get("/api/search/suggest", params={"q": "par"})).json()["items"] == []


async def test_search_is_rate_limited(client, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "rl_search", "3/60")
    codes = [(await client.get("/api/search/suggest", params={"q": "a"})).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


# ---------- public place pages ----------


async def test_public_country_and_city(admin, client):
    w = await _world(admin)
    c = (await client.get("/api/geo/countries/ca")).json()
    assert c["name_fa"] == "کانادا" and c["cities"] == 2 and [r["name_en"] for r in c["regions"]] == ["Ontario"]
    city = (await client.get("/api/geo/countries/CA/cities/toronto")).json()
    assert city["region"]["name_en"] == "Ontario" and city["country"]["code"] == "CA" and city["latitude"] == 43.6532
    assert (await client.get("/api/geo/countries/fr")).status_code == 404
    assert (await client.get("/api/geo/countries/de/cities/koln")).status_code == 404
    assert (await client.get("/api/geo/countries/fr/cities/paris")).status_code == 404
    await admin.patch(f"/api/admin/geo/regions/{w['ontario']['id']}", json={"enabled": False})
    assert (await client.get("/api/geo/countries/ca/cities/toronto")).status_code == 404
    assert [x["slug"] for x in (await client.get("/api/geo/countries/ca/cities")).json()] == ["vancouver"]


async def test_nearest_city(admin, client):
    await _world(admin)
    r = await client.get("/api/geo/nearest", params={"lat": 48.85, "lng": 2.35})  # Paris is disabled
    assert r.json()["slug"] == "berlin"
    r = await client.get("/api/geo/nearest", params={"lat": 49.0, "lng": -123.0})
    assert r.json()["slug"] == "vancouver" and r.json()["country"]["code"] == "CA"
    assert (await client.get("/api/geo/nearest", params={"lat": 91, "lng": 0})).status_code == 422


async def test_no_nearest_without_coordinates(admin, client):
    ca = await _country(admin, "CA", "Canada", "کانادا")
    await _city(admin, ca["id"], "toronto", "Toronto", "تورنتو")
    assert (await client.get("/api/geo/nearest", params={"lat": 1, "lng": 1})).json()["detail"]["code"] == "no_nearby_city"


class StubGeoIp:
    def __init__(self, place):
        self.place, self.seen = place, []

    def lookup(self, ip):
        self.seen.append(ip)
        return self.place


async def test_ip_location_needs_database_and_setting(admin, client):
    await _world(admin)
    # No database configured.
    assert (await client.post("/api/geo/locate")).json()["detail"]["code"] == "geoip_unavailable"
    assert (await client.get("/api/config")).json()["ip_location"] is False
    stub = StubGeoIp(IpPlace("CA", 43.7, -79.4))
    app.dependency_overrides[get_geoip] = lambda: stub
    try:
        # The database exists but the administrator hasn't switched it on.
        assert (await client.post("/api/geo/locate")).json()["detail"]["code"] == "geoip_unavailable"
        await admin.put("/api/admin/settings", json={"values": {"discovery.ip_location": True}})
        r = await client.post("/api/geo/locate")
        assert r.status_code == 200, r.text
        assert r.json()["country"]["code"] == "CA" and r.json()["city"]["slug"] == "toronto"
        # A country that isn't public isn't revealed.
        stub.place = IpPlace("FR", 48.85, 2.35)
        assert (await client.post("/api/geo/locate")).json()["detail"]["code"] == "location_unknown"
        stub.place = None
        assert (await client.post("/api/geo/locate")).status_code == 404
        # GET isn't accepted: it must be a deliberate request.
        assert (await client.get("/api/geo/locate")).status_code == 405
    finally:
        app.dependency_overrides.pop(get_geoip, None)


async def test_ip_location_stores_nothing(admin, client, db):
    from sqlalchemy import text

    await _world(admin)
    await admin.put("/api/admin/settings", json={"values": {"discovery.ip_location": True}})
    app.dependency_overrides[get_geoip] = lambda: StubGeoIp(IpPlace("CA", 43.7, -79.4))
    try:
        before = (await db.execute(text("SELECT count(*) FROM audit_log"))).scalar()
        assert (await client.post("/api/geo/locate")).status_code == 200
        assert (await db.execute(text("SELECT count(*) FROM audit_log"))).scalar() == before
    finally:
        app.dependency_overrides.pop(get_geoip, None)


# ---------- saved place ----------


async def test_saved_place_on_the_account(admin, client):
    w = await _world(admin)
    r = await client.put("/api/me/location", json={"country": "CA"})
    assert r.status_code == 401
    m = await member_client("m@example.com")
    try:
        assert (await m.get("/api/me")).json()["home_place"] is None
        r = await m.put("/api/me/location", json={"country": "ca", "city_id": w["toronto"]["id"]})
        assert r.status_code == 200, r.text
        assert r.json()["home_place"]["city"]["slug"] == "toronto"
        # A city in another country, a disabled city or a disabled country is refused.
        for body in (
            {"country": "CA", "city_id": w["berlin"]["id"]},
            {"country": "DE", "city_id": w["koln"]["id"]},
            {"country": "FR"},
        ):
            r = await m.put("/api/me/location", json=body)
            assert r.status_code == 404 and r.json()["detail"]["code"] == "place_not_found", body
        assert (await m.put("/api/me/location", json={"city_id": w["toronto"]["id"]})).status_code == 422
        # A country alone is fine.
        assert (await m.put("/api/me/location", json={"country": "DE"})).json()["home_place"]["city"] is None
        # When the saved city is disabled later, it is no longer shown as saved.
        await m.put("/api/me/location", json={"country": "CA", "city_id": w["vancouver"]["id"]})
        await admin.patch(f"/api/admin/geo/cities/{w['vancouver']['id']}", json={"enabled": False})
        assert (await m.get("/api/me")).json()["home_place"]["city"] is None
        # Clearing.
        assert (await m.put("/api/me/location", json={"country": None})).json()["home_place"] is None
    finally:
        await m.aclose()


# ---------- home page ----------


async def test_home_page_sections_without_content(client):
    body = (await client.get("/api/discover/home")).json()
    keys = [s["key"] for s in body["sections"]]
    assert keys[0] == "places" and set(keys) >= {"categories", "featured_businesses", "upcoming_events", "popular_cities"}
    by_key = {s["key"]: s for s in body["sections"]}
    # Nothing is invented: no businesses, events or categories exist, and their features are off.
    for k in ("categories", "featured_businesses", "recent_businesses", "upcoming_events", "featured_events"):
        assert by_key[k]["available"] is False and by_key[k]["items"] == []
    assert by_key["register_business"]["available"] is False  # the directory switch is off
    assert by_key["popular_cities"]["items"] == []


async def test_popular_cities_are_chosen_by_administrators(admin, client):
    w = await _world(admin)
    ids = [w["berlin"]["id"], w["toronto"]["id"], w["koln"]["id"]]
    r = await admin.put("/api/admin/homepage/cities", json={"city_ids": ids})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "place_not_found"  # Cologne is disabled
    r = await admin.put("/api/admin/homepage/cities", json={"city_ids": ids[:2]})
    assert r.status_code == 200 and [c["slug"] for c in r.json()["cities"]] == ["berlin", "toronto"]
    home = (await client.get("/api/discover/home")).json()
    cities = next(s for s in home["sections"] if s["key"] == "popular_cities")["items"]
    assert [c["slug"] for c in cities] == ["berlin", "toronto"]
    # For a chosen country, only its cities.
    home = (await client.get("/api/discover/home", params={"country": "CA"})).json()
    assert [c["slug"] for c in next(s for s in home["sections"] if s["key"] == "popular_cities")["items"]] == ["toronto"]
    assert home["country"]["code"] == "CA"
    # A chosen city that is later disabled stays in the admin list (marked) but leaves the public page.
    await admin.patch(f"/api/admin/geo/cities/{w['berlin']['id']}", json={"enabled": False})
    assert [c["visible"] for c in (await admin.get("/api/admin/homepage")).json()["cities"]] == [False, True]
    home = (await client.get("/api/discover/home")).json()
    assert [c["slug"] for c in next(s for s in home["sections"] if s["key"] == "popular_cities")["items"]] == ["toronto"]
    log = (await admin.get("/api/admin/audit", params={"action": "homepage.cities_updated"})).json()
    assert log["total"] == 1


async def test_sections_can_be_switched_off_and_reordered(admin, client):
    state = (await admin.get("/api/admin/homepage")).json()["sections"]
    movable = [s["key"] for s in state if not s["fixed"]]
    new = list(reversed(movable))
    body = {"sections": [{"key": k, "enabled": k != "upcoming_events"} for k in new]}
    r = await admin.put("/api/admin/homepage/sections", json=body)
    assert r.status_code == 200, r.text
    keys = [s["key"] for s in (await client.get("/api/discover/home")).json()["sections"]]
    assert keys == ["places"] + [k for k in new if k != "upcoming_events"]
    # Every section exactly once; "places" can't be moved or switched off.
    for bad in (body["sections"][:-1], body["sections"] + [body["sections"][0]], [{"key": "places", "enabled": False}]):
        r = await admin.put("/api/admin/homepage/sections", json={"sections": bad})
        assert r.status_code == 422
    log = (await admin.get("/api/admin/audit", params={"action": "homepage.sections_updated"})).json()
    assert log["total"] == 1


async def test_entry_points_follow_the_feature_switches(admin, client):
    await admin.put("/api/admin/features/directory", json={"enabled": True})
    by_key = {s["key"]: s for s in (await client.get("/api/discover/home")).json()["sections"]}
    assert by_key["register_business"]["available"] is True and by_key["publish_event"]["available"] is False
    # Businesses exist since Phase 3: their shelf is available (and empty); featured placement is paid (Phase 6).
    assert by_key["recent_businesses"]["available"] is True and by_key["recent_businesses"]["items"] == []
    assert by_key["featured_businesses"]["available"] is False


async def test_homepage_administration_needs_permission(client):
    assert (await client.get("/api/admin/homepage")).status_code == 401
    assert (await client.post("/api/admin/search/reindex")).status_code == 401
    m = await member_client("m@example.com")
    mod = await client_with_role("mod@example.com", "moderator")
    try:
        for c in (m, mod):
            assert (await c.get("/api/admin/homepage")).status_code == 403
            assert (await c.put("/api/admin/homepage/cities", json={"city_ids": []})).status_code == 403
            assert (await c.put("/api/admin/homepage/sections", json={"sections": []})).status_code == 403
            assert (await c.post("/api/admin/search/reindex")).status_code == 403
    finally:
        await m.aclose()
        await mod.aclose()
    adm = await client_with_role("adm@example.com", "administrator")
    try:
        assert (await adm.get("/api/admin/homepage")).status_code == 200
        assert (await adm.get("/api/admin/search")).status_code == 200
    finally:
        await adm.aclose()


async def test_reindex_rebuilds_the_index(admin, client, db):
    from sqlalchemy import text

    await _world(admin)
    await db.execute(text("DELETE FROM search_documents"))
    await db.commit()
    assert titles((await client.get("/api/search", params={"q": "toronto"})).json()) == []
    r = await admin.post("/api/admin/search/reindex")
    assert r.status_code == 200
    # The rebuild runs as a background job (inline in tests).
    assert r.status_code == 200 and r.json()["queued"] is True
    r = await admin.get("/api/admin/search")
    assert {k["kind"]: k["documents"] for k in r.json()["kinds"]} == {
        "city": 3,
        "country": 2,
        "business": 0,
        "category": 0,
        "event": 0,
        "organizer": 0,
    }
    assert titles((await client.get("/api/search", params={"q": "toronto"})).json()) == ["Toronto"]
    log = (await admin.get("/api/admin/audit", params={"action": "search.reindexed"})).json()
    assert log["total"] == 1


# ---------- map and sitemap ----------


async def test_map_pins_and_sitemap(admin, client):
    w = await _world(admin)
    pins = (await client.get("/api/discover/map")).json()["pins"]
    assert {p["title_en"] for p in pins} == {"Toronto", "Vancouver", "Berlin"}
    body = (await client.get("/api/discover/map", params={"country": "CA", "city": w["toronto"]["id"]})).json()
    assert body["center"]["latitude"] == 43.6532 and [p["title_en"] for p in body["pins"]] == ["Toronto"]
    sm = (await client.get("/api/discover/sitemap")).json()
    assert [c["code"] for c in sm["countries"]] == ["CA", "DE"]
    assert [(c["country_code"], c["slug"]) for c in sm["cities"]] == [("CA", "toronto"), ("CA", "vancouver"), ("DE", "berlin")]


async def test_public_routes_need_no_account(admin):
    await _world(admin)
    c = new_client()
    try:
        for path in ("/api/search?q=a", "/api/search/suggest?q=a", "/api/discover/home", "/api/discover/map", "/api/discover/sitemap"):
            assert (await c.get(path)).status_code == 200, path
    finally:
        await c.aclose()
