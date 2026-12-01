import pytest

from tests.conftest import admin_client, client_with_role, member_client, new_client


@pytest.fixture
async def admin():
    c = await admin_client()
    yield c
    await c.aclose()


async def _setup(admin, *, tz="Europe/Berlin", currency="EUR"):
    r = await admin.post("/api/admin/timezones", json={"name": tz})
    assert r.status_code == 201, r.text
    r = await admin.post("/api/admin/currencies", json={"code": currency.lower(), "name_en": "Euro", "name_fa": "یورو", "symbol": "€"})
    assert r.status_code == 201, r.text
    assert r.json()["code"] == currency
    cur = r.json()["id"]
    r = await admin.post(
        "/api/admin/geo/countries",
        json={"code": "de", "name_en": "Germany", "name_fa": "آلمان", "enabled": True, "default_currency_id": cur, "default_timezone": tz},
    )
    assert r.status_code == 201, r.text
    return r.json(), cur


async def test_nothing_is_seeded(client):
    assert (await client.get("/api/geo/countries")).json() == []
    assert (await client.get("/api/currencies")).json() == []
    assert (await client.get("/api/timezones")).json() == []


async def test_guests_and_members_cannot_manage_geography(client):
    for path in ("/api/admin/geo/countries", "/api/admin/currencies", "/api/admin/timezones"):
        assert (await client.get(path)).status_code == 401
    m = await member_client("m@example.com")
    for path in ("/api/admin/geo/countries", "/api/admin/currencies", "/api/admin/timezones"):
        r = await m.get(path)
        assert r.status_code == 403, path
    r = await m.post("/api/admin/geo/countries", json={"code": "FR", "name_en": "France", "name_fa": "فرانسه"})
    assert r.status_code == 403
    # A moderator reviews content but doesn't manage places.
    mod = await client_with_role("mod@example.com", "moderator")
    assert (await mod.get("/api/admin/geo/countries")).status_code == 403
    await m.aclose()
    await mod.aclose()


async def test_country_region_city_hierarchy(admin):
    country, _ = await _setup(admin)
    cid = country["id"]
    assert country["default_currency"] == "EUR" and country["default_timezone"] == "Europe/Berlin"

    r = await admin.post(f"/api/admin/geo/countries/{cid}/regions", json={"name_en": "Bavaria", "name_fa": "باواریا", "code": "BY"})
    assert r.status_code == 201
    region = r.json()["id"]
    r = await admin.post(
        f"/api/admin/geo/countries/{cid}/cities",
        json={
            "slug": "munich",
            "name_en": "Munich",
            "name_fa": "مونیخ",
            "region_id": region,
            "timezone": "Europe/Berlin",
            "latitude": 48.1351,
        },
    )
    assert r.status_code == 201, r.text
    city = r.json()
    assert city["latitude"] == pytest.approx(48.1351)
    r = await admin.post(f"/api/admin/geo/countries/{cid}/cities", json={"slug": "berlin", "name_en": "Berlin", "name_fa": "برلین"})
    assert r.status_code == 201

    # Same address name twice in one country.
    r = await admin.post(f"/api/admin/geo/countries/{cid}/cities", json={"slug": "berlin", "name_en": "B", "name_fa": "ب"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "slug_taken"
    # Region of another country.
    r = await admin.post("/api/admin/geo/countries", json={"code": "AT", "name_en": "Austria", "name_fa": "اتریش"})
    at = r.json()["id"]
    r = await admin.post(
        f"/api/admin/geo/countries/{at}/cities", json={"slug": "vienna", "name_en": "Vienna", "name_fa": "وین", "region_id": region}
    )
    assert r.status_code == 422 and r.json()["detail"]["code"] == "region_mismatch"

    pub = new_client()
    assert [c["code"] for c in (await pub.get("/api/geo/countries")).json()] == ["DE"]
    cities = (await pub.get("/api/geo/countries/de/cities")).json()
    assert {c["slug"] for c in cities} == {"munich", "berlin"}
    assert (await pub.get(f"/api/geo/countries/DE/cities?region={region}")).json()[0]["name_fa"] == "مونیخ"

    # Disabling a region hides its cities; disabling the country hides everything.
    r = await admin.patch(f"/api/admin/geo/regions/{region}", json={"enabled": False})
    assert r.status_code == 200
    assert {c["slug"] for c in (await pub.get("/api/geo/countries/DE/cities")).json()} == {"berlin"}
    assert (await pub.get("/api/geo/countries/DE/regions")).json() == []
    await admin.patch(f"/api/admin/geo/countries/{cid}", json={"enabled": False})
    assert (await pub.get("/api/geo/countries")).json() == []
    assert (await pub.get("/api/geo/countries/DE/cities")).status_code == 404
    # AT was never enabled.
    assert (await pub.get("/api/geo/countries/AT/cities")).status_code == 404
    await pub.aclose()

    # Used rows can't be deleted.
    r = await admin.delete(f"/api/admin/geo/countries/{cid}")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "in_use"
    r = await admin.delete(f"/api/admin/geo/regions/{region}")
    assert r.status_code == 409
    assert (await admin.delete(f"/api/admin/geo/cities/{city['id']}")).status_code == 204
    assert (await admin.delete(f"/api/admin/geo/regions/{region}")).status_code == 204
    assert (await admin.delete(f"/api/admin/geo/countries/{at}")).status_code == 204

    audit = (await admin.get("/api/admin/audit?action=geo.")).json()["items"]
    actions = {a["action"] for a in audit}
    assert {"geo.country_created", "geo.region_created", "geo.city_created", "geo.region_updated", "geo.city_deleted"} <= actions


async def test_validation(admin):
    for bad in ({"code": "Germany", "name_en": "x", "name_fa": "x"}, {"code": "DE", "name_en": " ", "name_fa": "x"}, {"code": "D1"}):
        r = await admin.post("/api/admin/geo/countries", json=bad)
        assert r.status_code == 422, bad
    r = await admin.post(
        "/api/admin/geo/countries", json={"code": "DE", "name_en": "Germany", "name_fa": "آلمان", "default_timezone": "Europe/Berlin"}
    )
    assert r.status_code == 422 and r.json()["detail"]["code"] == "unknown_timezone"  # not added yet
    r = await admin.post("/api/admin/geo/countries", json={"code": "DE", "name_en": "Germany", "name_fa": "آلمان"})
    assert r.status_code == 201
    r = await admin.post("/api/admin/geo/countries", json={"code": "de", "name_en": "Germany", "name_fa": "آلمان"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "code_taken"
    cid = r.json() and (await admin.get("/api/admin/geo/countries")).json()["items"][0]["id"]
    r = await admin.post(f"/api/admin/geo/countries/{cid}/cities", json={"slug": "Not A Slug", "name_en": "x", "name_fa": "x"})
    assert r.status_code == 422
    r = await admin.post(f"/api/admin/geo/countries/{cid}/cities", json={"slug": "x", "name_en": "x", "name_fa": "x", "latitude": 91})
    assert r.status_code == 422


async def test_timezones_come_from_the_iana_database(admin):
    r = await admin.post("/api/admin/timezones", json={"name": "Mars/Olympus"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "unknown_timezone"
    avail = (await admin.get("/api/admin/timezones/available?q=toronto")).json()
    assert [z["name"] for z in avail] == ["America/Toronto"]
    r = await admin.post("/api/admin/timezones", json={"name": "America/Toronto", "label_fa": "تورنتو"})
    assert r.status_code == 201 and r.json()["offset"] in (-300, -240)
    assert (await admin.get("/api/admin/timezones/available?q=toronto")).json() == []
    r = await admin.patch("/api/admin/timezones/America/Toronto", json={"enabled": False})
    assert r.status_code == 200 and r.json()["enabled"] is False
    assert (await new_client().get("/api/timezones")).json() == []
    # A disabled timezone can't be chosen.
    r = await admin.post(
        "/api/admin/geo/countries", json={"code": "CA", "name_en": "Canada", "name_fa": "کانادا", "default_timezone": "America/Toronto"}
    )
    assert r.status_code == 422
    assert (await admin.delete("/api/admin/timezones/America/Toronto")).status_code == 204


async def test_currency_in_use_and_disabled(admin):
    country, cur = await _setup(admin)
    r = await admin.delete(f"/api/admin/currencies/{cur}")
    assert r.status_code == 409
    r = await admin.patch(f"/api/admin/currencies/{cur}", json={"enabled": False, "minor_units": 0})
    assert r.status_code == 200 and r.json()["countries"] == 1
    assert (await new_client().get("/api/currencies")).json() == []
    r = await admin.post(
        "/api/admin/geo/countries", json={"code": "FR", "name_en": "France", "name_fa": "فرانسه", "default_currency_id": cur}
    )
    assert r.status_code == 422 and r.json()["detail"]["code"] == "unknown_currency"
    r = await admin.post("/api/admin/currencies", json={"code": "EURO", "name_en": "x", "name_fa": "x"})
    assert r.status_code == 422
