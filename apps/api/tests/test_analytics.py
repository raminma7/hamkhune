"""Phase 9: first-party analytics. Who is counted (Do Not Track, Global Privacy Control, bots, staff, the item's own team,
members who opted out, repeats), local days, search conversion and terms, active members and cohorts, the idempotent
rollup and its recalculation, small counts hidden, money kept per currency, monthly folding, and who may see what
(another owner's or organizer's numbers are a 404; reports need their permissions; exports a fresh code)."""

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, text, update

from app.models import (
    AnalyticsCohort,
    AnalyticsCounter,
    AnalyticsDay,
    AnalyticsMonth,
    AuditLog,
    BusinessStatDay,
    Currency,
    Payment,
    Plan,
    PlanPrice,
    Refund,
    Session,
    Subscription,
    User,
)
from app.models.base import utcnow
from app.services import analytics as an
from app.services import analytics_rollup as ar
from tests import dirkit, evkit
from tests.conftest import BROWSER, admin_client, client_with_role, confirm_code, member_client, new_client


def ua(n: int) -> dict:
    """A distinct browser per visitor (the repeat check keys on the address and the browser)."""
    return {"user-agent": BROWSER.replace("131.0", f"131.{n}")}


@pytest.fixture
async def admin():
    c = await admin_client()
    yield c
    await c.aclose()


@pytest.fixture
async def w(admin):
    return await dirkit.setup_world(admin)


@pytest.fixture
async def owner(w):
    c = await member_client("owner@example.com", "Owner")
    yield c
    await c.aclose()


@pytest.fixture
async def biz(admin, w, owner):
    return await dirkit.publish(owner, admin, await dirkit.create_business(owner, w))


async def flush(db):
    await an.flush(db)


async def views(owner, bid: str, **params) -> dict:
    r = await owner.get(f"/api/me/businesses/{bid}/analytics", params=params)
    assert r.status_code == 200, r.text
    return {m["key"]: m for m in r.json()["metrics"] if not m["currency"]}


# ---------- who is counted ----------


async def test_only_real_visitors_are_counted(admin, w, owner, biz):
    path = f"/api/businesses/{biz['id']}/track"
    async with new_client() as c:
        assert (await c.post(path, json={"event": "view"}, headers=ua(1))).status_code == 204
        assert (await c.post(path, json={"event": "view"}, headers=ua(1))).status_code == 204  # a repeat: not counted
        await c.post(path, json={"event": "view"}, headers=ua(2) | {"DNT": "1"})
        await c.post(path, json={"event": "view"}, headers=ua(3) | {"Sec-GPC": "1"})
        await c.post(path, json={"event": "view"}, headers={"user-agent": "Googlebot/2.1 (+http://www.google.com/bot.html)"})
        await c.post(path, json={"event": "view"}, headers={"user-agent": "python-httpx/0.28"})
        await c.post(path, json={"event": "call"}, headers=ua(4))
    await owner.post(path, json={"event": "view"}, headers=ua(5))  # the business's own team
    await admin.post(path, json={"event": "view"}, headers=ua(6))  # staff
    m = await member_client("quiet@example.com")
    r = await m.put("/api/me/settings", json={"analytics": False})
    assert r.status_code == 200 and r.json()["analytics"] is False
    await m.post(path, json={"event": "view"}, headers=ua(7))
    await m.aclose()
    v = await views(owner, biz["id"])
    assert v["business.views"]["value"] == 1
    assert v["business.calls"]["value"] == 1 and v["business.contacts"]["value"] == 1


async def test_counters_use_the_business_city_day(admin, w, owner, db):
    b = await dirkit.publish(owner, admin, await dirkit.create_business(owner, w, "Tokyo Tea", city="vancouver"))
    async with new_client() as c:
        await c.post(f"/api/businesses/{b['id']}/track", json={"event": "view"}, headers=ua(1))
    row = (await db.execute(select(BusinessStatDay).where(BusinessStatDay.business_id == uuid.UUID(b["id"])))).scalar_one()
    assert row.day == datetime.now(ZoneInfo("Asia/Tokyo")).date()  # the test city's zone, not the server's


async def test_settings_say_when_the_browser_asks_not_to_be_tracked(owner):
    r = await owner.get("/api/me/settings", headers={"Sec-GPC": "1"})
    assert r.json()["privacy_signal"] is True and r.json()["analytics"] is True
    assert (await owner.get("/api/me/settings")).json()["privacy_signal"] is False


# ---------- owners and organizers see only their own ----------


async def test_another_owner_gets_404_and_admins_use_the_report(admin, w, owner, biz):
    other = await member_client("other@example.com")
    for method, path, body in (
        ("GET", f"/api/me/businesses/{biz['id']}/analytics", None),
        ("POST", f"/api/me/businesses/{biz['id']}/analytics/export", {}),
    ):
        assert (await other.request(method, path, json=body)).status_code == 404
    await other.aclose()
    r = await owner.post(f"/api/me/businesses/{biz['id']}/analytics/export", json={"from": str(date.today() - timedelta(days=6))})
    assert r.status_code == 200 and r.json()["range"]["days"] == 7
    r = await admin.get("/api/admin/analytics/business", params={"business_id": biz["id"]})
    assert r.status_code == 200 and r.json()["subject"]["id"] == biz["id"]


async def test_another_organizer_gets_404(admin):
    w = await evkit.setup_world(admin)
    org = await member_client("org@example.com")
    o = await evkit.publish_organizer(org, admin, await evkit.create_organizer(org))
    _, e = await evkit.live_event(org, admin, w, organizer=o)
    async with new_client() as c:
        await c.post(f"/api/events/{e['id']}/track", json={"event": "view"}, headers=ua(1))
        await c.post(f"/api/events/{e['id']}/track", json={"event": "ticket"}, headers=ua(1))
    r = await org.get(f"/api/me/events/{e['id']}/analytics", params={"compare": "previous"})
    assert r.status_code == 200, r.text
    m = {x["key"]: x for x in r.json()["metrics"] if not x["currency"]}
    assert m["event.views"]["value"] == 1 and m["event.ticket_clicks"]["value"] == 1 and m["event.click_rate"]["value"] == 1.0
    assert m["event.views"]["previous"] == 0 and r.json()["compare"]["days"] == 30
    r = await org.get(f"/api/me/organizers/{o['id']}/analytics")
    assert r.status_code == 200 and r.json()["subject"]["kind"] == "organizer"
    other = await member_client("other-org@example.com")
    for path in (f"/api/me/events/{e['id']}/analytics", f"/api/me/organizers/{o['id']}/analytics"):
        assert (await other.get(path)).status_code == 404
        assert (await other.post(path + "/export", json={})).status_code == 404
    await other.aclose()
    await org.aclose()


# ---------- small counts ----------


async def test_followers_below_the_minimum_are_not_shown(admin, w, owner, biz):
    fans = []
    for i in range(2):
        f = await member_client(f"fan{i}@example.com")
        assert (await f.put(f"/api/businesses/{biz['id']}/follow")).status_code in (200, 204)
        fans.append(f)
    v = await views(owner, biz["id"])
    assert v["business.followers"]["value"] is None and v["business.followers"]["suppressed"] is True
    r = await owner.get(f"/api/me/businesses/{biz['id']}/analytics")
    series = next(s for s in r.json()["series"] if s["key"] == "business.new_followers")
    assert series["granularity"] == "week"  # never per day
    assert (await admin.put("/api/admin/settings", json={"values": {"analytics.min_count": 2}})).status_code == 200
    v = await views(owner, biz["id"])
    assert v["business.followers"]["value"] == 2
    for f in fans:
        await f.aclose()


# ---------- search ----------


async def test_search_conversion_and_terms(admin, w, owner, biz, db):
    sids = []
    async with new_client() as c:
        for i in range(5):
            r = await c.get("/api/search", params={"q": "Shandiz", "track": "true"}, headers=ua(i))
            assert r.status_code == 200
            sids.append(r.json()["sid"])
        r = await c.get("/api/search", params={"q": "416 555 0199", "track": "true"}, headers=ua(9))  # a phone number: never kept
        assert r.json()["sid"]
        r = await c.get("/api/search", params={"q": "Shandiz", "track": "true"}, headers=ua(8) | {"DNT": "1"})
        assert r.json()["sid"] is None
        r = await c.get("/api/search", params={"q": "Shandiz"}, headers=ua(7))  # not the search page: not counted
        assert r.json()["sid"] is None
        for _ in range(2):  # the same search clicked twice converts once
            await c.post("/api/search/click", json={"sid": sids[0], "kind": "business", "id": biz["id"]}, headers=ua(0))
        # An item the search didn't list can't be clicked from it.
        await c.post("/api/search/click", json={"sid": sids[1], "kind": "business", "id": str(uuid.uuid4())}, headers=ua(1))
    await flush(db)
    r = await admin.get("/api/admin/analytics/search")
    assert r.status_code == 200, r.text
    m = {x["key"]: x["value"] for x in r.json()["metrics"]}
    assert m["search.searches"] == 6 and m["search.converted"] == 1 and m["search.conversion"] == round(1 / 6, 4)
    assert [t["term"] for t in r.json()["terms"]] == ["shandiz"]  # five times: at the minimum
    v = await views(owner, biz["id"])
    assert v["business.search_impressions"]["value"] == 5 and v["business.search_clicks"]["value"] == 2


# ---------- active members ----------


async def test_active_returning_and_cohorts(admin, db):
    m = await member_client("active@example.com")
    for _ in range(3):
        await m.get("/api/me")
    today = await an.platform_today(db)
    rows = {(x.metric, x.day): x.value for x in (await db.execute(select(AnalyticsCounter))).scalars()}
    assert rows[("users.active", today)] == 1 and rows[("users.mau", today.replace(day=1))] == 1
    assert ("users.returning", today.replace(day=1)) not in rows  # new this month
    # Pretend the member was last here two months ago: today makes them returning.
    last = (today.replace(day=1) - timedelta(days=40)).replace(day=1)
    await db.execute(update(User).where(User.email == "active@example.com").values(last_active_on=last))
    await db.execute(text("DELETE FROM analytics_counters"))
    await db.commit()
    await m.get("/api/me")
    rows = {(x.metric, x.day): x.value for x in (await db.execute(select(AnalyticsCounter))).scalars()}
    assert rows[("users.returning", today.replace(day=1))] == 1
    cohorts = list((await db.execute(select(AnalyticsCohort))).scalars())
    assert cohorts and all(c.active_month == today.replace(day=1) for c in cohorts)
    r = await admin.get("/api/admin/analytics/users")
    assert r.status_code == 200, r.text
    assert {x["key"] for x in r.json()["metrics"]} >= {"users.registered", "users.active", "users.mau", "users.returning"}
    assert len(r.json()["retention"]) == 12
    await m.aclose()
    # Administrators are never counted.
    admins = (await db.execute(select(User.last_active_on).where(User.email == "root@example.org"))).scalar_one()
    assert admins is None


# ---------- rollup ----------


async def facts_rows(db) -> list[tuple]:
    rows = (await db.execute(select(AnalyticsDay).order_by(AnalyticsDay.metric, AnalyticsDay.day, AnalyticsDay.dim))).scalars()
    return [(x.day, x.metric, x.country_id, x.city_id, x.dim, x.currency, x.value) for x in rows]


async def test_rollup_is_idempotent_and_a_past_range_can_be_recalculated(admin, w, owner, biz, db):
    async with new_client() as c:
        await c.post(f"/api/businesses/{biz['id']}/track", json={"event": "view"}, headers=ua(1))
    today = await an.platform_today(db)
    await ar.rollup(db, today - timedelta(days=3), today)
    await db.commit()
    first = await facts_rows(db)
    await ar.rollup(db, today - timedelta(days=3), today)
    await db.commit()
    assert await facts_rows(db) == first  # the same numbers
    by = {(r[1], r[3] is None): r[6] for r in first if r[4] in ("", "business")}
    assert by[("businesses.new", True)] == 1 and by[("businesses.new", False)] == 1  # platform and city rows
    assert by[("engagement.views", True)] == 1
    # A source changes; a recalculation picks it up. It needs a fresh code and is audited.
    fan = await member_client("fan@example.com")
    await fan.put(f"/api/businesses/{biz['id']}/follow")
    await fan.aclose()
    body = {"from": str(today - timedelta(days=1)), "to": str(today)}
    await db.execute(update(Session).values(mfa_at=utcnow() - timedelta(minutes=20)))
    await db.commit()
    r = await admin.post("/api/admin/analytics/recalculate", json=body)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "step_up_required"
    await confirm_code(admin, "root@example.org", "step_up")
    assert (await admin.post("/api/admin/analytics/recalculate", json=body)).status_code == 202
    db.expire_all()
    rows = await facts_rows(db)
    assert any(r[1] == "engagement.follows" and r[3] is None and r[6] == 1 for r in rows)
    assert await db.scalar(select(AuditLog.id).where(AuditLog.action == "analytics.recalculated"))
    r = await admin.get("/api/admin/analytics/content", params={"city_id": w["toronto"]["id"], "compare": "year"})
    assert r.status_code == 200, r.text
    m = {x["key"]: x for x in r.json()["metrics"]}
    assert m["businesses.new"]["value"] == 1 and m["businesses.new"]["previous"] == 0
    assert r.json()["city"]["name_en"] == "Toronto"
    r = await admin.get("/api/admin/analytics/places")
    assert r.status_code == 200, r.text
    views_by_city = next(b for b in r.json()["breakdowns"] if b["key"] == "places.views" and b["level"] == "city")
    assert [(x["label_en"], x["value"]) for x in views_by_city["rows"]] == [("Toronto", 1)]
    assert {x["key"]: x["value"] for x in r.json()["metrics"]}["places.views"] == 1
    # A chosen city narrows the totals and the rows to that city.
    r = await admin.get("/api/admin/analytics/places", params={"city_id": w["toronto"]["id"], "compare": "previous"})
    m = {x["key"]: x for x in r.json()["metrics"]}
    assert m["places.views"]["value"] == 1 and m["places.views"]["previous"] == 0
    r = await admin.get("/api/admin/analytics/places", params={"city_id": w["vancouver"]["id"]})
    assert {x["key"]: x["value"] for x in r.json()["metrics"]}["places.views"] == 0
    assert all(not b["rows"] for b in r.json()["breakdowns"])
    for report in ("overview", "users", "search"):
        assert (
            await admin.get(f"/api/admin/analytics/{report}", params={"country_id": w["ca"]["id"], "compare": "previous"})
        ).status_code == 200


# ---------- money ----------


async def _currency(db, code: str, units: int = 2) -> Currency:
    c = Currency(code=code, name_en=code, name_fa=code, minor_units=units)
    db.add(c)
    await db.flush()
    return c


async def test_money_is_kept_per_currency(admin, w, owner, biz, db):
    cad, usd = await _currency(db, "CAD"), await _currency(db, "USD")
    bid = uuid.UUID(biz["id"])
    now = datetime.now(UTC)
    plan = Plan(key="pro", name_en="Pro", name_fa="حرفه‌ای", enabled=True)
    db.add(plan)
    await db.flush()
    yearly = PlanPrice(plan_id=plan.id, interval="year", currency_id=cad.id, amount_minor=12000, enabled=True)
    db.add(yearly)
    await db.flush()
    sub = Subscription(
        business_id=bid, plan_id=plan.id, price_id=yearly.id, status="active", interval="year", started_at=now - timedelta(days=5)
    )
    db.add(sub)
    await db.flush()

    def pay(cur, kind, amount, status="succeeded", paid=True):
        return Payment(
            business_id=bid,
            kind=kind,
            currency_id=cur.id,
            subtotal_minor=amount,
            total_minor=amount,
            status=status,
            idempotency_key=uuid.uuid4().hex,
            paid_at=now if paid else None,
        )

    p1 = pay(cad, "subscription", 12000)
    db.add_all([p1, pay(usd, "renewal", 999), pay(usd, "subscription", 500, "failed", paid=False)])
    await db.flush()
    db.add(Refund(payment_id=p1.id, amount_minor=2000, status="succeeded", reason="requested_by_customer"))
    await db.commit()
    today = await an.platform_today(db)
    await ar.rollup(db, today - timedelta(days=6), today)
    await db.commit()
    r = await admin.get("/api/admin/analytics/finance")
    assert r.status_code == 200, r.text
    body = r.json()
    revenue = {m["currency"]: m["value"] for m in body["metrics"] if m["key"] == "finance.revenue"}
    assert revenue == {"CAD": 12000, "USD": 999}  # two amounts, never one total
    mrr = {m["currency"]: m["value"] for m in body["metrics"] if m["key"] == "finance.mrr"}
    assert mrr == {"CAD": 1000}  # yearly ÷ 12
    refunds = {m["currency"]: m["value"] for m in body["metrics"] if m["key"] == "finance.refunds"}
    assert refunds["CAD"] == 2000
    counts = {m["key"]: m["value"] for m in body["metrics"] if not m["currency"]}
    assert counts["finance.failed_payments"] == 1 and counts["finance.new_subscriptions"] == 1
    assert "no_conversion" in body["notes"] and body["currencies"] == {"CAD": 2, "USD": 2}
    r = await admin.get("/api/admin/analytics/finance", params={"business_id": biz["id"]})
    assert {m["currency"]: m["value"] for m in r.json()["metrics"] if m["key"] == "finance.revenue"} == {"CAD": 12000, "USD": 999}


# ---------- permissions ----------


async def test_report_permissions_and_exports(admin, w, db):
    member = await member_client("m@example.com")
    assert (await member.get("/api/admin/analytics/overview")).status_code == 403
    await member.aclose()
    mod = await client_with_role("mod@example.com", "moderator")
    assert (await mod.get("/api/admin/analytics/overview")).status_code == 403
    await mod.aclose()
    # An administrator who hasn't entered the sign-in code yet.
    from tests.conftest import ADMIN, login

    fresh = new_client()
    await login(fresh, *ADMIN)
    r = await fresh.get("/api/admin/analytics/overview")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "mfa_required"
    await fresh.aclose()
    # analytics.read alone doesn't open money.
    r = await admin.post(
        "/api/admin/roles",
        json={
            "key": "reader",
            "name_en": "Reader",
            "name_fa": "خواننده",
            "description_en": "",
            "description_fa": "",
            "permissions": ["admin.access", "analytics.read"],
        },
    )
    assert r.status_code == 201, r.text
    reader = await member_client("reader@example.com")
    me = (await reader.get("/api/me")).json()
    roles = (await admin.get("/api/admin/roles")).json()
    ids = [x["id"] for x in roles if x["key"] in ("member", "reader")]
    assert (await admin.put(f"/api/admin/users/{me['id']}/roles", json={"role_ids": ids})).status_code == 200
    await confirm_code(reader, "reader@example.com")
    assert (await reader.get("/api/admin/analytics/overview")).status_code == 200
    assert (await reader.get("/api/admin/analytics/finance")).status_code == 403
    await reader.aclose()
    # Exports need a fresh code, are audited and rate-limited.
    body = {"report": "overview", "compare": "previous", "city_id": w["toronto"]["id"]}
    await db.execute(update(Session).values(mfa_at=utcnow() - timedelta(minutes=20)))
    await db.commit()
    r = await admin.post("/api/admin/analytics/export", json=body)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "step_up_required"
    await confirm_code(admin, "root@example.org", "step_up")
    r = await admin.post("/api/admin/analytics/export", json=body)
    assert r.status_code == 200, r.text
    row = (await db.execute(select(AuditLog).where(AuditLog.action == "analytics.exported"))).scalar_one()
    assert row.data["report"] == "overview" and row.data["filters"]["city_id"] == w["toronto"]["id"]
    for _ in range(9):
        await admin.post("/api/admin/analytics/export", json=body)
    assert (await admin.post("/api/admin/analytics/export", json=body)).status_code == 429


async def test_ranges_are_checked(admin):
    r = await admin.get("/api/admin/analytics/overview", params={"from": "2026-05-01", "to": "2026-04-01"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "analytics_range_invalid"
    r = await admin.get("/api/admin/analytics/overview", params={"from": "2020-01-01", "to": "2026-04-01"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "analytics_range_too_long"
    r = await admin.get("/api/admin/analytics/overview")
    assert r.status_code == 200 and r.json()["range"]["days"] == 30 and r.json()["granularity"] == "day"


# ---------- keeping data ----------


async def test_old_days_fold_into_months_and_still_count(admin, w, owner, biz, db):
    assert (await admin.put("/api/admin/settings", json={"values": {"analytics.daily_retention_days": 400}})).status_code == 200
    today = await an.platform_today(db)
    old = today - timedelta(days=500)
    db.add(BusinessStatDay(business_id=uuid.UUID(biz["id"]), day=old, views=7))
    await db.commit()
    out = await ar.purge(db, today)
    await db.commit()
    assert out["folded"] >= 1
    assert not (await db.execute(select(BusinessStatDay).where(BusinessStatDay.day == old))).first()
    month = (await db.execute(select(AnalyticsMonth).where(AnalyticsMonth.source == "business"))).scalar_one()
    assert month.month == old.replace(day=1) and month.value == 7 and month.metric == "views"
    v = await views(owner, biz["id"], **{"from": str(old.replace(day=1)), "to": str(today)})
    assert v["business.views"]["value"] == 7
