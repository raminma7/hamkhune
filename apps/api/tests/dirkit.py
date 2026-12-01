"""Helpers for the directory tests (Phase 3): places, categories and businesses created through the API, as test data
only."""

import io

from PIL import Image

from tests.conftest import admin_client


async def setup_world(admin, *, reviews_age_hours: int = 0) -> dict:
    """Directory and reviews on; a country with two cities in different timezones; two categories with a subcategory."""
    assert (await admin.put("/api/admin/features/directory", json={"enabled": True})).status_code == 200
    assert (await admin.put("/api/admin/features/reviews", json={"enabled": True})).status_code == 200
    r = await admin.put("/api/admin/settings", json={"values": {"directory.review_min_account_hours": reviews_age_hours}})
    assert r.status_code == 200, r.text
    for tz in ("America/Toronto", "Asia/Tokyo"):
        r = await admin.post("/api/admin/timezones", json={"name": tz})
        assert r.status_code in (201, 409), r.text
    r = await admin.post("/api/admin/geo/countries", json={"code": "CA", "name_en": "Canada", "name_fa": "کانادا", "enabled": True})
    ca = r.json()
    city = {}
    for slug, en, fa, lat, lng, tz in (
        ("toronto", "Toronto", "تورنتو", 43.6532, -79.3832, "America/Toronto"),
        ("vancouver", "Vancouver", "ونکوور", 49.2827, -123.1207, "Asia/Tokyo"),  # a far-away zone on purpose
    ):
        r = await admin.post(
            f"/api/admin/geo/countries/{ca['id']}/cities",
            json={"slug": slug, "name_en": en, "name_fa": fa, "latitude": lat, "longitude": lng, "timezone": tz},
        )
        assert r.status_code == 201, r.text
        city[slug] = r.json()
    food = await category(admin, "food", "Restaurants and cafes", "رستوران و کافه", icon="food")
    health = await category(admin, "health", "Healthcare", "سلامت", icon="health")
    dentist = await category(admin, "dentist", "Dentists", "دندانپزشک", parent_id=health["id"], icon="health")
    return {"ca": ca, **city, "food": food, "health": health, "dentist": dentist}


async def category(admin, key: str, en: str, fa: str, **extra) -> dict:
    r = await admin.post("/api/admin/directory/categories", json={"key": key, "name_en": en, "name_fa": fa, **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def approval(admin, *, businesses: bool | None = None, reviews: bool | None = None) -> None:
    values = {}
    if businesses is not None:
        values["directory.business_pre_approval"] = businesses
    if reviews is not None:
        values["directory.review_pre_approval"] = reviews
    r = await admin.put("/api/admin/settings", json={"values": values})
    assert r.status_code == 200, r.text


async def create_business(c, w: dict, name: str = "Shandiz Kitchen", *, city: str = "toronto", cats=("food",), **extra) -> dict:
    body = {
        "name": name,
        "description_en": "Persian home cooking.",
        "description_fa": "غذای خونگی ایرانی.",
        "languages": ["fa", "en"],
        "location": {"city_id": w[city]["id"], "address": "1 Yonge St"},
        "category_ids": [w[k]["id"] for k in cats],
        **extra,
    }
    r = await c.post("/api/me/businesses", json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def publish(c, admin, b: dict) -> dict:
    """Submits and (when approval is needed) approves a business."""
    r = await c.post(f"/api/me/businesses/{b['id']}/submit")
    assert r.status_code == 200, r.text
    if r.json()["status"] == "pending":
        r = await admin.post(f"/api/admin/moderation/business/{b['id']}/transition", json={"status": "published"})
        assert r.status_code == 200, r.text
    return (await c.get(f"/api/me/businesses/{b['id']}")).json()


def png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (20, 120, 110)).save(buf, "PNG")
    return buf.getvalue()


async def upload(c, *, pdf: bool = False) -> dict:
    if pdf:
        files = {"file": ("licence.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF", "application/pdf")}
    else:
        files = {"file": ("photo.png", png(), "image/png")}
    r = await c.post("/api/media", files=files)
    assert r.status_code == 201, r.text
    return r.json()


async def search(c, **params) -> dict:
    r = await c.get("/api/search", params={"kind": "business", **params})
    assert r.status_code == 200, r.text
    return r.json()


def names(body: dict) -> list[str]:
    return [x["title_en"] for x in body["results"]]


__all__ = ["admin_client"]
