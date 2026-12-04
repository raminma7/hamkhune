import httpx
import pytest
from fastapi import FastAPI

from app.core.db import SessionLocal
from app.services.registry import FEATURES, is_enabled, require_feature
from tests.conftest import PASSWORD, admin_client, client_with_role, member_client, new_client


@pytest.fixture
async def admin():
    c = await admin_client()
    yield c
    await c.aclose()


async def test_only_administrators_change_settings_and_features(client):
    assert (await client.get("/api/admin/settings")).status_code == 401
    m = await member_client("m@example.com")
    mod = await client_with_role("mod@example.com", "moderator")
    for c in (m, mod):
        assert (await c.get("/api/admin/settings")).status_code == 403
        assert (await c.put("/api/admin/settings", json={"values": {"registration.open": False}})).status_code == 403
        assert (await c.get("/api/admin/features")).status_code == 403
        assert (await c.put("/api/admin/features/events", json={"enabled": True})).status_code == 403
    await m.aclose()
    await mod.aclose()


async def test_settings_are_validated_against_the_registry(admin):
    rows = {s["key"]: s for s in (await admin.get("/api/admin/settings")).json()}
    assert rows["registration.open"]["value"] is True and rows["media.max_upload_mb"]["max"] == 50
    for bad in (
        {"nope.key": 1},
        {"registration.open": "yes"},
        {"media.max_upload_mb": 0},
        {"media.max_upload_mb": 51},
        {"media.max_upload_mb": True},
        {"contact.email": "not-an-email"},
    ):
        r = await admin.put("/api/admin/settings", json={"values": bad})
        assert r.status_code == 422, bad
        assert r.json()["detail"]["code"] in ("unknown_setting", "invalid_setting")
    r = await admin.put("/api/admin/settings", json={"values": {"contact.email": " hello@example.org ", "media.max_upload_mb": 5}})
    assert r.status_code == 200
    rows = {s["key"]: s for s in r.json()}
    assert rows["contact.email"]["value"] == "hello@example.org" and rows["media.max_upload_mb"]["value"] == 5
    log = (await admin.get("/api/admin/audit?action=settings.updated")).json()["items"]
    assert log[0]["data"]["changes"]["media.max_upload_mb"] == [10, 5]


async def test_public_config_shows_only_public_settings(admin):
    cfg = (await new_client().get("/api/config")).json()
    assert set(cfg["settings"]) == {
        "registration.open",
        "contact.email",
        "media.max_upload_mb",
        "map.style_url",
        "discovery.ip_location",
        "directory.rating_min_reviews",
        "directory.gallery_max",
        "events.default_duration_hours",
        "events.gallery_max",
        "moderation.appeal_days",
        "ticketing.hold_minutes",
        "ticketing.refund_fee_on_request",
        "ticketing.max_per_order",
        # Phase 8: how long viewing history is kept (shown next to the switch) and whether invitations are on.
        "engagement.history_days",
        "referrals.enabled",
        "referrals.reward_days",
        # Phase 9: the smallest count shown ("fewer than N").
        "analytics.min_count",
    }
    assert cfg["features"] == [] and cfg["locales"] == ["fa", "en"]


async def test_registration_can_be_closed(admin):
    await admin.put("/api/admin/settings", json={"values": {"registration.open": False}})
    c = new_client()
    r = await c.post("/api/auth/register", json={"display_name": "N", "email": "n@example.com", "password": PASSWORD})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "registration_closed"
    await admin.put("/api/admin/settings", json={"values": {"registration.open": True}})
    r = await c.post("/api/auth/register", json={"display_name": "N", "email": "n@example.com", "password": PASSWORD})
    assert r.status_code == 202


async def test_features_are_off_and_paid_ones_stay_off(admin):
    feats = {f["key"]: f for f in (await admin.get("/api/admin/features")).json()}
    assert all(not f["enabled"] for f in feats.values())
    assert feats["ticketing"]["paid"] and not feats["ticketing"]["commercial_ready"]
    for paid in ("memberships", "advertising", "event_promotion", "ticketing"):
        r = await admin.put(f"/api/admin/features/{paid}", json={"enabled": True})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "commercial_not_configured"
    assert (await admin.put("/api/admin/features/unknown", json={"enabled": True})).status_code == 404

    r = await admin.put("/api/admin/features/events", json={"enabled": True})
    assert r.status_code == 200 and r.json()["enabled"]
    assert (await new_client().get("/api/config")).json()["features"] == ["events"]
    audit = (await admin.get("/api/admin/audit?action=feature.")).json()["items"]
    assert audit[0]["target_id"] == "events"


async def test_feature_limited_to_countries(admin):
    r = await admin.put("/api/admin/features/directory", json={"enabled": True, "country_codes": ["CA"]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "unknown_country"
    await admin.post("/api/admin/geo/countries", json={"code": "CA", "name_en": "Canada", "name_fa": "کانادا"})
    r = await admin.put("/api/admin/features/directory", json={"enabled": True, "country_codes": ["CA"]})
    assert r.status_code == 200
    async with SessionLocal() as db:
        assert await is_enabled(db, "directory", "ca")
        assert not await is_enabled(db, "directory", "DE")
        assert await is_enabled(db, "directory")
        assert not await is_enabled(db, "reviews")
    # A country a feature is limited to can't be deleted.
    cid = (await admin.get("/api/admin/geo/countries")).json()["items"][0]["id"]
    assert (await admin.delete(f"/api/admin/geo/countries/{cid}")).status_code == 409


async def test_require_feature_guards_routes_on_the_server(admin):
    app = FastAPI()

    @app.get("/x", dependencies=[require_feature("community")])
    async def x():
        return {"ok": True}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/x")
        assert r.status_code == 404 and r.json()["detail"]["code"] == "feature_disabled"
        await admin.put("/api/admin/features/community", json={"enabled": True})
        assert (await c.get("/x")).status_code == 200
    with pytest.raises(ValueError):
        require_feature("nonexistent")
    assert {f.key for f in FEATURES if f.paid} == {"memberships", "advertising", "event_promotion", "ticketing"}
