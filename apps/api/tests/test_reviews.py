"""Phase 3: reviews and ratings (moderation, protection against spam and manipulation, history, replies, reports) and
special offers (dates, terms, codes, automatic expiry)."""

from datetime import UTC, datetime, timedelta

import pytest

from tests.conftest import admin_client, member_client, new_client
from tests.dirkit import approval, create_business, publish, setup_world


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


@pytest.fixture
async def biz(admin, w, owner):
    b = await create_business(owner, w)
    return await publish(owner, admin, b)


async def _reviewer(n: int):
    return await member_client(f"r{n}@example.com", f"Reviewer {n}")


async def _review(c, b, rating=4, body="Great kebab and kind staff.", **extra):
    return await c.post(f"/api/businesses/{b['id']}/reviews", json={"rating": rating, "body": body, **extra})


async def _approve(admin, review_id):
    r = await admin.post(f"/api/admin/moderation/review/{review_id}/transition", json={"status": "published"})
    assert r.status_code == 200, r.text


# ---------- writing and moderation ----------


async def test_reviews_wait_for_approval_and_the_rating_needs_a_minimum(admin, biz, owner, client):
    reviewers = [await _reviewer(i) for i in range(3)]
    try:
        ids = []
        for i, c in enumerate(reviewers):
            r = await _review(c, biz, rating=5 - i, body=f"Review number {i}: lovely food.")
            assert r.status_code == 201 and r.json()["status"] == "pending"
            ids.append(r.json()["id"])
        page = (await client.get(f"/api/businesses/{biz['id']}/reviews")).json()
        assert page["total"] == 0 and page["rating"]["count"] == 0
        await _approve(admin, ids[0])
        await _approve(admin, ids[1])
        page = (await client.get(f"/api/businesses/{biz['id']}/reviews")).json()
        # Two published reviews: shown, but the average waits for the minimum (3 by default).
        assert page["total"] == 2 and page["rating"] == {"count": 2, "average": None, "minimum": 3}
        await _approve(admin, ids[2])
        page = (await client.get(f"/api/businesses/{biz['id']}/reviews", params={"sort": "lowest"})).json()
        assert page["rating"]["average"] == 4.0 and [x["rating"] for x in page["items"]] == [3, 4, 5]
        assert page["distribution"] == {"1": 0, "2": 0, "3": 1, "4": 1, "5": 1}
        # The search document carries the rating for result cards.
        hit = (await client.get("/api/search", params={"kind": "business", "q": "shandiz"})).json()["results"][0]
        assert hit["data"]["rating"] == 4.0 and hit["data"]["reviews"] == 3
        # The business is told about published reviews.
        kinds = [n["kind"] for n in (await owner.get("/api/me/notifications")).json()["items"]]
        assert kinds.count("review.published") == 3
        # The minimum is a setting.
        await admin.put("/api/admin/settings", json={"values": {"directory.rating_min_reviews": 5}})
        assert (await client.get(f"/api/businesses/{biz['slug']}")).json()["rating"]["average"] is None
    finally:
        for c in reviewers:
            await c.aclose()


async def test_without_approval_reviews_publish_at_once_unless_suspicious(admin, w, biz, owner):
    await approval(admin, reviews=False)
    other = await create_business(owner, w, "Second Place")
    other = await publish(owner, admin, other)
    c = await _reviewer(1)
    try:
        text = "Absolutely the best kebab in the whole city, go there!"
        assert (await _review(c, biz, body=text)).json()["status"] == "published"
        # The same text on another business waits for a moderator.
        assert (await _review(c, other, body=text)).json()["status"] == "pending"
    finally:
        await c.aclose()
    c = await _reviewer(2)
    try:
        spam = "Cheap deals https://a.example https://b.example https://c.example"
        assert (await _review(c, biz, body=spam)).json()["status"] == "pending"
    finally:
        await c.aclose()


async def test_rating_manipulation_is_refused(admin, w, biz, owner):
    c = await _reviewer(1)
    try:
        assert (await _review(c, biz)).status_code == 201
        # One review per person and business.
        assert (await _review(c, biz, rating=1)).json()["detail"]["code"] == "already_reviewed"
        for bad in ({"rating": 0}, {"rating": 6}, {"body": "short"}):
            assert (await _review(c, biz, **bad)).status_code in (409, 422)
    finally:
        await c.aclose()
    # Owners and managers can't review their own business.
    r = await _review(owner, biz)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "own_business"
    # New accounts wait before they can review.
    await admin.put("/api/admin/settings", json={"values": {"directory.review_min_account_hours": 24}})
    c = await _reviewer(2)
    try:
        r = await _review(c, biz)
        assert r.status_code == 403 and r.json()["detail"]["code"] == "account_too_new"
    finally:
        await c.aclose()
    # Guests can't review; drafts can't be reviewed.
    assert (await _review(new_client(), biz)).status_code == 401
    draft = await create_business(owner, w, "Draft Place")
    c = await _reviewer(3)
    try:
        assert (await _review(c, draft)).status_code == 404
    finally:
        await c.aclose()


async def test_reviews_are_rate_limited(admin, w, owner, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "rl_review", "2/3600")
    places = []
    for i in range(3):
        b = await create_business(owner, w, f"Place {i}")
        places.append(await publish(owner, admin, b))
    c = await _reviewer(1)
    try:
        assert (await _review(c, places[0], body="Very good place number one.")).status_code == 201
        assert (await _review(c, places[1], body="Very good place number two.")).status_code == 201
        assert (await _review(c, places[2], body="Very good place number three.")).status_code == 429
    finally:
        await c.aclose()


async def test_authors_edit_with_history_and_delete_their_own(admin, biz, client):
    c = await _reviewer(1)
    try:
        rid = (await _review(c, biz)).json()["id"]
        await _approve(admin, rid)
        r = await c.patch(f"/api/reviews/{rid}", json={"rating": 2, "body": "Changed my mind after a second visit."})
        # With approval on, the edit goes back to the queue.
        assert r.status_code == 200 and r.json()["status"] == "pending" and r.json()["rating"] == 2
        assert (await client.get(f"/api/businesses/{biz['id']}/reviews")).json()["total"] == 0
        await _approve(admin, rid)
        history = (await admin.get(f"/api/admin/moderation/review/{rid}/history")).json()
        assert [h["to_status"] for h in history][:3] == ["published", "pending", "published"]
        other = await _reviewer(2)
        try:
            assert (await other.patch(f"/api/reviews/{rid}", json={"rating": 5, "body": "Hijacked review text."})).status_code == 404
            assert (await other.delete(f"/api/reviews/{rid}")).status_code == 404
        finally:
            await other.aclose()
        assert (await c.delete(f"/api/reviews/{rid}")).status_code == 204
        assert (await client.get(f"/api/businesses/{biz['id']}/reviews")).json()["total"] == 0
        # Deleting archives it (history kept) and allows a new review later.
        assert (await _review(c, biz, body="Trying again, it was fine.")).status_code == 201
        from sqlalchemy import func, select

        from app.core.db import SessionLocal
        from app.models import ReviewRevision

        async with SessionLocal() as db:
            assert await db.scalar(select(func.count(ReviewRevision.id)).where(ReviewRevision.review_id == rid)) == 1
    finally:
        await c.aclose()


async def test_owners_reply_and_report_but_cannot_delete_negative_reviews(admin, biz, owner, client):
    c = await _reviewer(1)
    try:
        rid = (await _review(c, biz, rating=1, body="Cold food and a long wait.")).json()["id"]
        await _approve(admin, rid)
        # No way to delete or change someone else's review.
        assert (await owner.delete(f"/api/reviews/{rid}")).status_code == 404
        assert (await owner.patch(f"/api/reviews/{rid}", json={"rating": 5, "body": "Owner rewrote this review."})).status_code == 404
        assert (
            await owner.post(f"/api/admin/moderation/review/{rid}/transition", json={"status": "suspended", "reason": "spam"})
        ).status_code == 403
        # Reply in public (once; writing again replaces it).
        r = await owner.put(f"/api/reviews/{rid}/reply", json={"body": "Sorry! Please come back, the next tea is on us."})
        assert r.status_code == 200
        r = await owner.put(f"/api/reviews/{rid}/reply", json={"body": "Sorry about the wait. We've added staff."})
        page = (await client.get(f"/api/businesses/{biz['id']}/reviews")).json()
        assert page["items"][0]["reply"]["body"] == "Sorry about the wait. We've added staff."
        assert any(n["kind"] == "review.replied" for n in (await c.get("/api/me/notifications")).json()["items"])
        # Strangers can't reply.
        assert (await c.put(f"/api/reviews/{rid}/reply", json={"body": "Fake owner reply."})).status_code == 404
        # The owner reports it; a moderator decides.
        r = await owner.post(
            "/api/reports", json={"target_type": "review", "target_id": rid, "reason": "offensive", "details": "Not true."}
        )
        assert r.status_code == 201
        reports = (await admin.get("/api/admin/reports")).json()["items"]
        assert reports[0]["target"]["rating"] == 1
        # A legitimate negative review stays: the moderator dismisses the report.
        await admin.post(f"/api/admin/reports/{reports[0]['id']}/dismiss", json={"note": "A real experience."})
        assert (await client.get(f"/api/businesses/{biz['id']}/reviews")).json()["total"] == 1
        # A moderator can suspend one that breaks the rules; the rating follows.
        r = await admin.post(f"/api/admin/moderation/review/{rid}/transition", json={"status": "suspended", "reason": "offensive"})
        assert r.status_code == 200
        assert (await client.get(f"/api/businesses/{biz['id']}/reviews")).json()["rating"]["count"] == 0
        assert (await c.patch(f"/api/reviews/{rid}", json={"rating": 3, "body": "Trying to edit a hidden one."})).status_code == 409
    finally:
        await c.aclose()


async def test_members_report_incorrect_business_information(admin, biz, owner):
    c = await _reviewer(1)
    try:
        r = await c.post(
            "/api/reports",
            json={"target_type": "business", "target_id": biz["id"], "reason": "wrong_info", "details": "Moved to Bloor St."},
        )
        assert r.status_code == 201
        assert (
            await c.post("/api/reports", json={"target_type": "business", "target_id": biz["id"], "reason": "wrong_info"})
        ).status_code == 409
    finally:
        await c.aclose()
    assert any(n["kind"] == "business.info_reported" for n in (await owner.get("/api/me/notifications")).json()["items"])
    assert (await admin.get("/api/admin/reports")).json()["items"][0]["target"]["slug"] == biz["slug"]


async def test_reviews_need_the_reviews_feature(admin, biz):
    await admin.put("/api/admin/features/reviews", json={"enabled": False})
    c = await _reviewer(1)
    try:
        assert (await _review(c, biz)).json()["detail"]["code"] == "feature_disabled"
        assert (await c.get(f"/api/businesses/{biz['id']}/reviews")).status_code == 404
    finally:
        await c.aclose()


# ---------- offers ----------


def _when(days: float) -> str:
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


async def test_offers_show_between_their_dates_and_expire(admin, biz, owner, client):
    base = {"title_en": "Nowruz menu", "title_fa": "منوی نوروزی", "terms_en": "Dine-in only.", "terms_fa": "فقط در رستوران."}
    r = await owner.post(
        f"/api/me/businesses/{biz['id']}/offers", json=base | {"code": "NOWRUZ-10", "starts_at": _when(-1), "ends_at": _when(5)}
    )
    assert r.status_code == 201 and r.json()["state"] == "active"
    active = r.json()
    later = await owner.post(
        f"/api/me/businesses/{biz['id']}/offers", json=base | {"title_en": "Yalda", "starts_at": _when(10), "ends_at": _when(20)}
    )
    assert later.json()["state"] == "scheduled"
    for bad in (
        {"starts_at": _when(2), "ends_at": _when(1)},
        {"starts_at": _when(-3), "ends_at": _when(-1)},
        {"code": "no spaces!", "starts_at": _when(0), "ends_at": _when(1)},
        {"title_en": "", "title_fa": "", "starts_at": _when(0), "ends_at": _when(1)},
        {"starts_at": "2027-01-01T10:00:00", "ends_at": "2027-01-02T10:00:00"},  # without a timezone
    ):
        assert (await owner.post(f"/api/me/businesses/{biz['id']}/offers", json=base | bad)).status_code == 422, bad
    page = (await client.get(f"/api/businesses/{biz['slug']}")).json()
    assert [o["title_fa"] for o in page["offers"]] == ["منوی نوروزی"] and page["offers"][0]["code"] == "NOWRUZ-10"
    assert (await client.get("/api/search", params={"kind": "business", "offers": "true"})).json()["total"] == 1
    # It ends: hidden at once, and the hourly job archives it.
    from sqlalchemy import update

    from app.core.db import SessionLocal
    from app.jobs.tasks import expire_offers
    from app.models import Offer

    async with SessionLocal() as db:
        await db.execute(update(Offer).where(Offer.id == active["id"]).values(ends_at=datetime.now(UTC) - timedelta(minutes=1)))
        await db.commit()
    assert (await client.get(f"/api/businesses/{biz['slug']}")).json()["offers"] == []
    assert (await expire_offers({}))["expired"] == 1
    assert (await client.get("/api/search", params={"kind": "business", "offers": "true"})).json()["total"] == 0
    mine = (await owner.get(f"/api/me/businesses/{biz['id']}/offers")).json()["items"]
    assert [o["title_en"] for o in mine] == ["Yalda"]


async def test_offers_belong_to_their_business(admin, w, biz, owner):
    o = (
        await owner.post(f"/api/me/businesses/{biz['id']}/offers", json={"title_en": "Tea", "starts_at": _when(0), "ends_at": _when(3)})
    ).json()
    other = await member_client("other@example.com")
    try:
        mine = await create_business(other, w, "Other Place")
        assert (
            await other.put(
                f"/api/me/businesses/{biz['id']}/offers/{o['id']}", json={"title_en": "X", "starts_at": _when(0), "ends_at": _when(1)}
            )
        ).status_code == 404
        # Not through their own business either.
        assert (await other.delete(f"/api/me/businesses/{mine['id']}/offers/{o['id']}")).status_code == 404
    finally:
        await other.aclose()
    assert (await owner.delete(f"/api/me/businesses/{biz['id']}/offers/{o['id']}")).status_code == 204
    # Moderators can suspend an offer after a report.
    o2 = (
        await owner.post(f"/api/me/businesses/{biz['id']}/offers", json={"title_en": "Free", "starts_at": _when(0), "ends_at": _when(3)})
    ).json()
    r = await admin.post(f"/api/admin/moderation/offer/{o2['id']}/transition", json={"status": "suspended", "reason": "fraud"})
    assert r.status_code == 200
    assert (await new_client().get(f"/api/businesses/{biz['slug']}")).json()["offers"] == []
