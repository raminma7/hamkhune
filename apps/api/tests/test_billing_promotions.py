"""Paid placements (Phase 6): fixed packages, pay first, then review; slot limits, holds, rejection refunds, promotion
days from plans, always labelled sponsored, automatic expiry, statistics; the newsletter placement is a hook only."""

from datetime import date, timedelta

from sqlalchemy import select, update

from app.core.db import SessionLocal
from app.models import Campaign, Payment, PromotionCredit
from app.models.base import utcnow
from app.services import promotions
from app.services.payments import FakeProvider
from tests import billkit as bk
from tests import evkit
from tests.conftest import admin_client, client_with_role, member_client
from tests.dirkit import setup_world


async def placement(admin, key: str, *, enabled: bool = True, max_live: int = 1):
    r = await admin.put(f"/api/admin/billing/placements/{key}", json={"enabled": enabled, "max_live": max_live})
    return r


async def package(admin, cur: dict, *, placement_key: str = "home", subject: str = "business", days: int = 7, amount: int = 4000) -> dict:
    r = await admin.post(
        "/api/admin/billing/packages",
        json={
            "placement": placement_key,
            "subject": subject,
            "name_en": "Test week",
            "name_fa": "هفته‌ی آزمایشی",
            "duration_days": days,
            "enabled": True,
        },
    )
    assert r.status_code == 201, r.text
    pkg = r.json()
    r = await admin.post(
        f"/api/admin/billing/packages/{pkg['id']}/prices", json={"currency_id": cur["id"], "amount_minor": amount, "enabled": True}
    )
    assert r.status_code == 201, r.text
    return r.json()


async def ads_on(admin, *, max_live: int = 1, feature: str = "advertising", subject: str = "business") -> dict:
    cur = await bk.currency(admin)
    assert (await placement(admin, "home", max_live=max_live)).status_code == 200
    pkg = await package(admin, cur, subject=subject)
    r = await admin.put(f"/api/admin/features/{feature}", json={"enabled": True})
    assert r.status_code == 200, r.text
    return pkg


async def buy(owner, pkg: dict, *, business_id=None, event_id=None, starts_on: date | None = None):
    body = {"package_id": pkg["id"], "starts_on": (starts_on or date.today()).isoformat()}
    body |= {"business_id": business_id} if business_id else {"event_id": event_id}
    return await owner.post("/api/me/promotions/checkout", json=body)


async def home_featured(c) -> list[dict]:
    body = (await c.get("/api/discover/home")).json()
    sec = next((s for s in body["sections"] if s["key"] == "featured_businesses"), None)
    return sec["items"] if sec else []


async def test_placements_and_newsletter_hook():
    admin = await admin_client()
    items = (await admin.get("/api/admin/billing/placements")).json()["items"]
    assert {x["key"] for x in items} >= {"home", "country", "city", "category", "search", "newsletter"}
    assert all(x["enabled"] is False for x in items)
    news = next(x for x in items if x["key"] == "newsletter")
    assert news["available"] is False
    r = await placement(admin, "newsletter")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "placement_unavailable"
    # Promotions can't be switched on without a priced package in an enabled placement.
    r = await admin.put("/api/admin/features/advertising", json={"enabled": True})
    assert r.status_code == 409
    await admin.aclose()


async def test_buy_review_feature_and_expire():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    pkg = await ads_on(admin)
    offers = (await owner.get("/api/me/promotions/offers", params={"business_id": b["id"]})).json()
    assert offers["available"] is True and offers["items"][0]["id"] == pkg["id"]
    tg = offers["targets"]
    assert tg["country"]["id"] == w["ca"]["id"] and len(tg["cities"]) == 1 and len(tg["categories"]) >= 1
    r = await buy(owner, pkg, business_id=b["id"])
    assert r.status_code == 200, r.text
    out = r.json()
    # Nothing shows before the payment and the review.
    assert await home_featured(admin) == []
    await bk.complete(out["payment_id"])
    async with SessionLocal() as db:
        c = await db.get(Campaign, out["campaign_id"])
        assert c.status == "pending"
    assert await home_featured(admin) == []
    r = await admin.post(f"/api/admin/moderation/campaign/{out['campaign_id']}/transition", json={"status": "published"})
    assert r.status_code == 200, r.text
    items = await home_featured(admin)
    assert [x["id"] for x in items] == [b["id"]] and items[0]["sponsored"] is True
    assert items[0]["campaign_id"] == out["campaign_id"]
    # Shown once: an impression is counted (moved to the database by the hourly job).
    async with SessionLocal() as db:
        await promotions.tick(db)  # notices and statistics
        await db.commit()
    mine = (await owner.get("/api/me/promotions", params={"business_id": b["id"]})).json()["items"]
    assert mine[0]["state"] == "live" and mine[0]["stats"]["impressions"] >= 1
    # Click beacon.
    assert (await owner.post(f"/api/promo/{out['campaign_id']}/click")).status_code == 204
    # It ends by itself.
    async with SessionLocal() as db:
        await db.execute(update(Campaign).where(Campaign.id == c.id).values(ends_at=utcnow() - timedelta(minutes=1)))
        await db.commit()
    assert await home_featured(admin) == []
    async with SessionLocal() as db:
        await promotions.tick(db)
        await db.commit()
    from app.models import Notification

    async with SessionLocal() as db:
        kinds = set((await db.execute(select(Notification.kind))).scalars())
    assert {"campaign.started", "campaign.ended"} <= kinds
    for c_ in (admin, owner):
        await c_.aclose()


async def test_slot_limit_and_holds():
    admin = await admin_client()
    w = await setup_world(admin)
    a = await member_client("a@example.org")
    bo = await member_client("b@example.org")
    ba = await bk.business(a, admin, w, "First")
    bb = await bk.business(bo, admin, w, "Second")
    pkg = await ads_on(admin, max_live=1)
    r = await buy(a, pkg, business_id=ba["id"])
    assert r.status_code == 200
    # The only slot is held while the first checkout is open.
    r = await buy(bo, pkg, business_id=bb["id"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "slot_unavailable"
    avail = (await bo.get("/api/me/promotions/availability", params={"placement": "home", "days": 7})).json()["starts"]
    assert date.today().isoformat() not in avail and (date.today() + timedelta(days=7)).isoformat() in avail
    # The next free week is fine.
    r = await buy(bo, pkg, business_id=bb["id"], starts_on=date.today() + timedelta(days=7))
    assert r.status_code == 200, r.text
    # An abandoned hold is released by the hourly job.
    async with SessionLocal() as db:
        await db.execute(update(Campaign).values(hold_until=utcnow() - timedelta(minutes=1)))
        await db.commit()
        await promotions.tick(db)
        await db.commit()
    r = await buy(bo, pkg, business_id=bb["id"])
    assert r.status_code == 200, r.text
    for c in (admin, a, bo):
        await c.aclose()


async def test_rejection_refunds_in_full():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    pkg = await ads_on(admin)
    out = (await buy(owner, pkg, business_id=b["id"])).json()
    await bk.complete(out["payment_id"])
    r = await admin.post(f"/api/admin/moderation/campaign/{out['campaign_id']}/transition", json={"status": "rejected", "reason": "spam"})
    assert r.status_code == 200, r.text
    pay = await bk.payment(out["payment_id"])
    assert pay.status == "refunded" and pay.refunded_minor == pay.total_minor == 4000
    assert FakeProvider.refunds and FakeProvider.refunds[-1]["amount"] == 4000
    for c in (admin, owner):
        await c.aclose()


async def test_promotion_ownership_and_permissions():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    pkg = await ads_on(admin)
    stranger = await member_client("x@example.org")
    assert (await buy(stranger, pkg, business_id=b["id"])).status_code == 404
    assert (await stranger.get("/api/me/promotions/offers", params={"business_id": b["id"]})).status_code == 404
    assert (await stranger.get("/api/me/promotions", params={"business_id": b["id"]})).status_code == 404
    member = await member_client("m@example.org")
    for path in ("campaigns", "payments", "subscriptions", "disputes", "reconciliation", "placements", "tax-rates", "overview"):
        assert (await member.get(f"/api/admin/billing/{path}")).status_code == 403, path
    mod = await client_with_role("mod@example.org", "moderator")
    r = await mod.post(
        "/api/admin/billing/campaigns",
        json={"placement": "home", "business_id": b["id"], "starts_on": date.today().isoformat(), "days": 3, "note": "Partner"},
    )
    assert r.status_code == 403
    # Administrators' campaigns without payment need a fresh code and are audited.
    await bk.stale()
    body = {"placement": "home", "business_id": b["id"], "starts_on": date.today().isoformat(), "days": 3, "note": "Partner"}
    r = await admin.post("/api/admin/billing/campaigns", json=body)
    assert r.status_code == 403
    await bk.step_up(admin)
    r = await admin.post("/api/admin/billing/campaigns", json=body)
    assert r.status_code == 201, r.text
    assert r.json()["state"] == "live" and r.json()["source"] == "admin"
    assert [x["id"] for x in await home_featured(admin)] == [b["id"]]
    for c in (admin, owner, stranger, member, mod):
        await c.aclose()


async def test_plan_promotion_days():
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    await ads_on(admin, max_live=3)
    _, pr, _ = await bk.paid_plan(admin, promotion_credits={"home": 5})
    await bk.subscribe(owner, admin, b, pr)
    m = (await owner.get(f"/api/me/businesses/{b['id']}/membership")).json()
    assert m["credits"].get("home") == 5
    body = {"business_id": b["id"], "placement": "home", "days": 6, "starts_on": date.today().isoformat()}
    r = await owner.post("/api/me/promotions/credit", json=body)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "no_credits"
    r = await owner.post("/api/me/promotions/credit", json=body | {"days": 3})
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    assert (await owner.get(f"/api/me/businesses/{b['id']}/membership")).json()["credits"]["home"] == 2
    # Rejected: the days come back.
    r = await admin.post(f"/api/admin/moderation/campaign/{cid}/transition", json={"status": "rejected", "reason": "spam"})
    assert r.status_code == 200, r.text
    assert (await owner.get(f"/api/me/businesses/{b['id']}/membership")).json()["credits"]["home"] == 5
    async with SessionLocal() as db:
        assert len(list((await db.execute(select(PromotionCredit))).scalars())) == 3
    for c in (admin, owner):
        await c.aclose()


async def test_event_promotion_by_organizer():
    admin = await admin_client()
    w = await evkit.setup_world(admin)
    org = await member_client("org@example.org")
    o, e = await evkit.live_event(org, admin, w)
    cur = w["cad"]
    assert (await placement(admin, "home", max_live=2)).status_code == 200
    pkg = await package(admin, cur, subject="event")
    assert (await admin.put("/api/admin/features/event_promotion", json={"enabled": True})).status_code == 200
    detail = (await org.get(f"/api/me/events/{e['id']}")).json()
    assert detail["promotion"]["available"] is True and detail["ticketing"]["available"] is False
    out = (await buy(org, pkg, event_id=e["id"])).json()
    await bk.complete(out["payment_id"])
    r = await admin.post(f"/api/admin/moderation/campaign/{out['campaign_id']}/transition", json={"status": "published"})
    assert r.status_code == 200
    body = (await admin.get("/api/discover/home")).json()
    sec = next(s for s in body["sections"] if s["key"] == "featured_events")
    assert [x["id"] for x in sec["items"]] == [e["id"]] and sec["items"][0]["sponsored"] is True
    detail = (await org.get(f"/api/me/events/{e['id']}")).json()
    assert detail["promotion"]["promotion"] == "featured"
    stranger = await member_client("x@example.org")
    assert (await buy(stranger, pkg, event_id=e["id"])).status_code == 404
    async with SessionLocal() as db:
        pay = await db.scalar(select(Payment).where(Payment.organizer_id == o["id"]))
        assert pay is not None and pay.status == "succeeded"
    for c in (admin, org, stranger):
        await c.aclose()


async def test_country_city_category_and_search_placements():
    """Each targeted placement shows only on its own listing (labelled sponsored), never anywhere else."""
    admin = await admin_client()
    w = await setup_world(admin)
    owner = await member_client("owner@example.org")
    b = await bk.business(owner, admin, w)
    cur = await bk.currency(admin)
    tg = None
    bought = {}
    for key in ("country", "city", "category"):
        assert (await placement(admin, key)).status_code == 200
        pkg = await package(admin, cur, placement_key=key)
        if tg is None:
            assert (await admin.put("/api/admin/features/advertising", json={"enabled": True})).status_code == 200
            tg = (await owner.get("/api/me/promotions/offers", params={"business_id": b["id"]})).json()["targets"]
        target = {
            "country": {"country_id": tg["country"]["id"]},
            "city": {"city_id": tg["cities"][0]["id"]},
            "category": {"category": tg["categories"][0]["key"]},
            "search": {},
        }[key]
        body = {"package_id": pkg["id"], "business_id": b["id"], "starts_on": date.today().isoformat(), "target": target}
        if key != "search":
            # A targeted placement needs its target.
            r = await owner.post("/api/me/promotions/checkout", json=body | {"target": {}})
            assert r.status_code == 422 and r.json()["detail"]["code"] == "target_required"
        r = await owner.post("/api/me/promotions/checkout", json=body)
        assert r.status_code == 200, r.text
        bought[key] = r.json()["campaign_id"]
        await bk.complete(r.json()["payment_id"])
        r = await admin.post(f"/api/admin/moderation/campaign/{bought[key]}/transition", json={"status": "published"})
        assert r.status_code == 200, r.text

    async def shown(**params) -> list[tuple[str, str]]:
        body = (await admin.get("/api/search", params=params)).json()
        assert all(x["sponsored"] for x in body["sponsored"])
        return [(x["id"], x.get("campaign_id")) for x in body["sponsored"]]

    city_id = tg["cities"][0]["id"]
    other = w["vancouver"]["id"] if w["toronto"]["id"] == city_id else w["toronto"]["id"]
    cat = tg["categories"][0]["key"]
    # Each listing is served by its own campaign, labelled sponsored.
    assert await shown(country="CA") == [(b["id"], bought["country"])]
    assert await shown(city=city_id) == [(b["id"], bought["city"])]
    assert await shown(category=cat) == [(b["id"], bought["category"])]
    assert await shown(city=other) == []
    # Nothing on the home page (no "home" campaign).
    assert await home_featured(admin) == []
    # "search": above matching search results only.
    assert (await placement(admin, "search")).status_code == 200
    pkg = await package(admin, cur, placement_key="search")
    r = await owner.post(
        "/api/me/promotions/checkout",
        json={"package_id": pkg["id"], "business_id": b["id"], "starts_on": date.today().isoformat(), "target": {}},
    )
    assert r.status_code == 200, r.text
    await bk.complete(r.json()["payment_id"])
    cid = r.json()["campaign_id"]
    assert (await admin.post(f"/api/admin/moderation/campaign/{cid}/transition", json={"status": "published"})).status_code == 200
    assert await shown(q="Shandiz") == [(b["id"], cid)]
    assert await shown(q="nothing like it") == []
    await admin.aclose()
    await owner.aclose()


async def test_a_campaign_that_ended_today_frees_its_slot():
    admin = await admin_client()
    w = await setup_world(admin)
    a = await member_client("a@example.org")
    bo = await member_client("b@example.org")
    ba = await bk.business(a, admin, w, "First")
    bb = await bk.business(bo, admin, w, "Second")
    pkg = await ads_on(admin, max_live=1)
    r = await buy(a, pkg, business_id=ba["id"])
    assert r.status_code == 200
    await bk.complete(r.json()["payment_id"])
    cid = r.json()["campaign_id"]
    assert (await admin.post(f"/api/admin/moderation/campaign/{cid}/transition", json={"status": "published"})).status_code == 200
    today = utcnow().date().isoformat()
    avail = (await bo.get("/api/me/promotions/availability", params={"placement": "home", "days": 7})).json()["starts"]
    assert today not in avail
    # It ends early (as after a refund): the rest of today is free again.
    async with SessionLocal() as db:
        await db.execute(update(Campaign).where(Campaign.id == cid).values(ends_at=utcnow() - timedelta(minutes=1)))
        await db.commit()
    avail = (await bo.get("/api/me/promotions/availability", params={"placement": "home", "days": 7})).json()["starts"]
    assert today in avail
    assert (await buy(bo, pkg, business_id=bb["id"], starts_on=utcnow().date())).status_code == 200
    for c in (admin, a, bo):
        await c.aclose()
