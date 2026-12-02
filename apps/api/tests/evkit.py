"""Helpers for the events tests (Phase 4): places, categories, currencies, organizers and events created through the
API, as test data only."""

from datetime import date, datetime, timedelta

from tests.dirkit import upload  # noqa: F401 - re-exported for the event tests


def future(days: int = 30, hour: int = 19, minute: int = 30) -> str:
    """A local wall-clock time `days` from today, as the organizer types it."""
    d = date.today() + timedelta(days=days)
    return datetime(d.year, d.month, d.day, hour, minute).strftime("%Y-%m-%dT%H:%M")


async def setup_world(admin, *, events_approval: bool = False, organizers_approval: bool = False) -> dict:
    """Events on; a country with two cities in different timezones; two categories; a currency."""
    assert (await admin.put("/api/admin/features/events", json={"enabled": True})).status_code == 200
    await approval(admin, events=events_approval, organizers=organizers_approval)
    for tz in ("America/Toronto", "Europe/London"):
        r = await admin.post("/api/admin/timezones", json={"name": tz})
        assert r.status_code in (201, 409), r.text
    r = await admin.post("/api/admin/currencies", json={"code": "CAD", "name_en": "Canadian dollar", "name_fa": "دلار کانادا"})
    assert r.status_code == 201, r.text
    cad = r.json()
    r = await admin.post("/api/admin/geo/countries", json={"code": "CA", "name_en": "Canada", "name_fa": "کانادا", "enabled": True})
    ca = r.json()
    r = await admin.post(
        "/api/admin/geo/countries", json={"code": "GB", "name_en": "United Kingdom", "name_fa": "بریتانیا", "enabled": True}
    )
    gb = r.json()
    city = {}
    for country, slug, en, fa, lat, lng, tz in (
        (ca, "toronto", "Toronto", "تورنتو", 43.6532, -79.3832, "America/Toronto"),
        (gb, "london", "London", "لندن", 51.5072, -0.1276, "Europe/London"),
    ):
        r = await admin.post(
            f"/api/admin/geo/countries/{country['id']}/cities",
            json={"slug": slug, "name_en": en, "name_fa": fa, "latitude": lat, "longitude": lng, "timezone": tz},
        )
        assert r.status_code == 201, r.text
        city[slug] = r.json()
    concert = await category(admin, "concerts", "Concerts", "کنسرت", icon="music")
    nowruz = await category(admin, "nowruz", "Nowruz celebrations", "جشن نوروز", icon="sparkle")
    return {"ca": ca, "gb": gb, **city, "concerts": concert, "nowruz": nowruz, "cad": cad}


async def category(admin, key: str, en: str, fa: str, **extra) -> dict:
    r = await admin.post("/api/admin/events/categories", json={"key": key, "name_en": en, "name_fa": fa, **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def approval(admin, *, events: bool | None = None, organizers: bool | None = None) -> None:
    values = {}
    if events is not None:
        values["events.event_pre_approval"] = events
    if organizers is not None:
        values["events.organizer_pre_approval"] = organizers
    r = await admin.put("/api/admin/settings", json={"values": values})
    assert r.status_code == 200, r.text


async def create_organizer(c, name: str = "Avaye Mehr", **extra) -> dict:
    body = {"name": name, "description_en": "Persian music nights.", "description_fa": "شب‌های موسیقی ایرانی.", **extra}
    r = await c.post("/api/me/organizers", json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def publish_organizer(c, admin, o: dict) -> dict:
    r = await c.post(f"/api/me/organizers/{o['id']}/submit")
    assert r.status_code == 200, r.text
    if r.json()["status"] == "pending":
        r = await admin.post(f"/api/admin/moderation/organizer/{o['id']}/transition", json={"status": "published"})
        assert r.status_code == 200, r.text
    return (await c.get(f"/api/me/organizers/{o['id']}")).json()


async def create_event(c, w: dict, o: dict, title: str = "Yalda Night", *, city: str = "toronto", cat: str = "concerts", **extra) -> dict:
    body = {
        "title": title,
        "description_en": "Poetry, music and pomegranates.",
        "description_fa": "شعر، موسیقی و انار.",
        "category_id": w[cat]["id"],
        "city_id": w[city]["id"],
        "starts_local": future(),
        "ends_local": future(hour=23),
        "venue_name": "Harbourfront Hall",
        "address": "235 Queens Quay W",
        "languages": ["fa", "en"],
        **extra,
    }
    r = await c.post(f"/api/me/organizers/{o['id']}/events", json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def publish_event(c, admin, e: dict) -> dict:
    r = await c.post(f"/api/me/events/{e['id']}/submit")
    assert r.status_code == 200, r.text
    if r.json()["status"] == "pending":
        r = await admin.post(f"/api/admin/moderation/event/{e['id']}/transition", json={"status": "published"})
        assert r.status_code == 200, r.text
    return (await c.get(f"/api/me/events/{e['id']}")).json()


async def live_event(c, admin, w: dict, title: str = "Yalda Night", *, organizer: dict | None = None, **extra) -> tuple[dict, dict]:
    """A published organizer (created if not given) with one published event."""
    o = organizer or await publish_organizer(c, admin, await create_organizer(c))
    e = await publish_event(c, admin, await create_event(c, w, o, title, **extra))
    return o, e


async def search_events(c, **params) -> dict:
    r = await c.get("/api/search", params={"kind": "event", **params})
    assert r.status_code == 200, r.text
    return r.json()


def titles(body: dict) -> list[str]:
    return [x["title_en"] for x in body["results"]]


def link_token(to: str, path: str) -> str:
    """The token at the end of the newest link to `path` emailed to `to`."""
    from app.services import email as mail

    for m in reversed(mail.OUTBOX):
        if m.to == to:
            for link in m.links:
                if path in link:
                    return link.rsplit("/", 1)[-1]
    raise AssertionError(f"no {path} email for {to}")
