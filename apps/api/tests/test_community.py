"""Phase 8 community groups: proposing and approving groups, public / closed / private visibility (private is 404 for
everyone but members), joining and requests, posts and comments with moderation and reports, group admins' controls,
invitations, rate limits and the administration's masked view. Every group, post and member is test data."""

from sqlalchemy import update

from app.core.db import SessionLocal
from app.models import User
from app.services import email as mail
from tests.conftest import admin_client, client_with_role, last_mail, member_client, new_client


async def world():
    admin = await admin_client()
    assert (await admin.put("/api/admin/features/community", json={"enabled": True})).status_code == 200
    r = await admin.post("/api/admin/geo/countries", json={"code": "CA", "name_en": "Canada", "name_fa": "کانادا", "enabled": True})
    ca = r.json()
    r = await admin.post("/api/admin/timezones", json={"name": "America/Toronto"})
    r = await admin.post(
        f"/api/admin/geo/countries/{ca['id']}/cities",
        json={
            "slug": "toronto",
            "name_en": "Toronto",
            "name_fa": "تورنتو",
            "latitude": 43.65,
            "longitude": -79.38,
            "timezone": "America/Toronto",
        },
    )
    toronto = r.json()
    # The accounts in these tests are minutes old; posts from new accounts wait for a reviewer by default (tested below).
    for t in ("group_post", "group_comment"):
        r = await admin.put(
            f"/api/admin/moderation/rules/{t}",
            json={"min_account_hours": 0, "auto_hold_reports": 3, "hold_flagged": True, "note_required": False},
        )
        assert r.status_code == 200, r.text
    return admin, ca, toronto


async def make_group(owner, admin, ca, toronto, name="Toronto Persians", privacy="public", **extra) -> dict:
    r = await owner.post(
        "/api/groups",
        json={
            "name": name,
            "description": "Persian speakers in Toronto.",
            "country_id": ca["id"],
            "city_id": toronto["id"],
            "privacy": privacy,
            **extra,
        },
    )
    assert r.status_code == 201, r.text
    g = r.json()
    assert g["status"] == "pending"  # a moderator approves new groups by default
    r = await admin.post(f"/api/admin/moderation/group/{g['id']}/transition", json={"status": "published"})
    assert r.status_code == 200, r.text
    return (await owner.get(f"/api/groups/{g['slug']}")).json()


async def test_groups_need_the_feature_and_permission(client):
    admin = await admin_client()
    assert (await client.get("/api/groups")).status_code == 404  # community is off by default
    assert (await admin.put("/api/admin/features/community", json={"enabled": True})).status_code == 200
    assert (await client.get("/api/groups")).json()["items"] == []
    assert (await client.post("/api/groups", json={})).status_code == 401
    await admin.aclose()


async def test_propose_approve_and_reject_with_a_reason(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "rl_group", "20/86400")
    admin, ca, toronto = await world()
    owner = await member_client("owner@example.org", "Owner")
    g = await make_group(owner, admin, ca, toronto)
    assert g["status"] == "published" and g["membership"]["role"] == "owner" and g["member_count"] == 1
    # The same name in the same city is refused; an unknown place too.
    r = await owner.post("/api/groups", json={"name": "toronto  persians", "country_id": ca["id"], "city_id": toronto["id"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "group_exists"
    r = await owner.post("/api/groups", json={"name": "Elsewhere", "country_id": ca["id"], "city_id": ca["id"]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_place"
    # A rejected proposal comes back with the reason and can be sent again.
    r = await owner.post("/api/groups", json={"name": "Spam group", "country_id": ca["id"]})
    sg = r.json()
    r = await admin.post(f"/api/admin/moderation/group/{sg['id']}/transition", json={"status": "rejected", "reason": "spam"})
    assert r.status_code == 200
    mine = (await owner.get("/api/me/groups")).json()
    assert mine["proposals"][0]["status"] == "rejected" and mine["proposals"][0]["reason"] == "spam"
    # Not visible to anyone else while it isn't published.
    other = await member_client("other@example.org")
    assert (await other.get(f"/api/groups/{sg['slug']}")).status_code == 404
    assert (await owner.post(f"/api/groups/{sg['slug']}/submit")).json()["status"] == "pending"
    # The cap on groups per member.
    await admin.put("/api/admin/settings", json={"values": {"community.max_groups_per_member": 2}})
    r = await owner.post("/api/groups", json={"name": "Third group", "country_id": ca["id"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "group_limit"
    for c in (admin, owner, other):
        await c.aclose()


async def test_private_groups_are_404_for_non_members_and_closed_posts_are_members_only(client):
    admin, ca, toronto = await world()
    owner = await member_client("owner@example.org", "Owner")
    priv = await make_group(owner, admin, ca, toronto, "Secret circle", privacy="private")
    closed = await make_group(owner, admin, ca, toronto, "Closed circle", privacy="closed")
    stranger = await member_client("s@example.org", "Stranger")
    for c in (client, stranger):
        assert (await c.get(f"/api/groups/{priv['slug']}")).status_code == 404
        assert (await c.get(f"/api/groups/{priv['slug']}/posts")).status_code == 404
        assert (await c.get(f"/api/groups/{priv['id']}")).status_code == 404
        names = [g["name"] for g in (await c.get("/api/groups")).json()["items"]]
        assert "Secret circle" not in names and "Closed circle" in names
    assert (await stranger.post(f"/api/groups/{priv['slug']}/join")).status_code == 404
    assert (await stranger.post(f"/api/groups/{priv['slug']}/posts", json={"title": "Hello", "body": "x"})).status_code == 404
    assert (await stranger.get(f"/api/groups/{priv['slug']}/manage")).status_code == 404
    # Closed: the description is visible, posts and members are not.
    r = await stranger.get(f"/api/groups/{closed['slug']}")
    assert r.status_code == 200 and r.json()["description"]
    r = await stranger.get(f"/api/groups/{closed['slug']}/posts")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "members_only"
    assert (await stranger.get(f"/api/groups/{closed['slug']}/members")).status_code == 403
    assert (await stranger.get(f"/api/groups/{closed['slug']}/manage")).status_code == 403
    for c in (admin, owner, stranger):
        await c.aclose()


async def test_join_requests_invitations_and_member_controls():
    admin, ca, toronto = await world()
    owner = await member_client("owner@example.org", "Owner")
    closed = await make_group(owner, admin, ca, toronto, "Closed circle", privacy="closed")
    priv = await make_group(owner, admin, ca, toronto, "Secret circle", privacy="private")
    m = await member_client("m@example.org", "Mina")
    mid = (await m.get("/api/me")).json()["id"]
    r = await m.post(f"/api/groups/{closed['slug']}/join")
    assert r.json()["membership"]["status"] == "requested"
    owner_notes = [n["kind"] for n in (await owner.get("/api/me/notifications")).json()["items"]]
    assert "group.join_requested" in owner_notes
    # Only group admins decide; a member can't approve themselves.
    assert (await m.post(f"/api/groups/{closed['slug']}/requests/{mid}/approve")).status_code == 403
    assert (await owner.post(f"/api/groups/{closed['slug']}/requests/{mid}/approve")).status_code == 200
    assert (await m.get(f"/api/groups/{closed['slug']}/posts")).status_code == 200
    # Members see names and roles, never email addresses.
    members = (await m.get(f"/api/groups/{closed['slug']}/members")).json()["items"]
    assert {x["role"] for x in members} == {"owner", "member"} and all("email" not in x for x in members)
    # Private: by emailed invitation only; a forwarded link doesn't let someone else in.
    r = await owner.post(f"/api/groups/{priv['slug']}/invites", json={"email": "m@example.org"})
    assert r.status_code == 201 and r.json()["email"] != "m@example.org"
    link = next(x for x in last_mail("m@example.org").links if "/group-invites/" in x)
    token = link.rsplit("/", 1)[1]
    other = await member_client("x@example.org", "X")
    r = await other.post(f"/api/group-invites/{token}/accept")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "invite_other_account"
    assert (await m.post(f"/api/group-invites/{token}/accept")).json() == {"slug": priv["slug"]}
    assert (await m.get(f"/api/groups/{priv['slug']}")).status_code == 200
    assert (await m.post(f"/api/group-invites/{token}/accept")).status_code == 400  # single use
    # Ban: a private group disappears again; the owner can't be removed and must hand over before leaving.
    assert (await owner.post(f"/api/groups/{priv['slug']}/members/{mid}/ban")).status_code == 200
    assert (await m.get(f"/api/groups/{priv['slug']}")).status_code == 404
    oid = (await owner.get("/api/me")).json()["id"]
    assert (await m.post(f"/api/groups/{closed['slug']}/members/{oid}/remove")).status_code == 403
    r = await owner.post(f"/api/groups/{closed['slug']}/leave")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "owner_must_transfer"
    assert (await owner.post(f"/api/groups/{closed['slug']}/transfer", json={"user_id": mid})).status_code == 200
    assert (await owner.post(f"/api/groups/{closed['slug']}/leave")).status_code == 200
    assert (await m.get(f"/api/groups/{closed['slug']}")).json()["membership"]["role"] == "owner"
    # Every group admin action is in the activity log.
    actions = {x["action"] for x in (await admin.get("/api/admin/audit", params={"q": "group"})).json()["items"]}
    assert {"group.member_approved", "group.invited", "group.member_banned", "group.ownership_transferred"} <= actions
    for c in (admin, owner, m, other):
        await c.aclose()


async def test_posts_comments_announcements_and_group_admin_hide():
    admin, ca, toronto = await world()
    owner = await member_client("owner@example.org", "Owner")
    g = await make_group(owner, admin, ca, toronto)
    m = await member_client("m@example.org", "Mina")
    stranger = await member_client("s@example.org", "S")
    assert (await stranger.post(f"/api/groups/{g['slug']}/posts", json={"title": "Hello all", "body": "x"})).status_code == 403
    await m.post(f"/api/groups/{g['slug']}/join")
    r = await m.post(f"/api/groups/{g['slug']}/posts", json={"title": "Hello all", "body": "Any Nowruz events? https://example.org"})
    assert r.status_code == 201 and r.json()["status"] == "published", r.text
    post = r.json()
    # Announcements are for group admins; members get one notice each (never twice).
    r = await m.post(f"/api/groups/{g['slug']}/posts", json={"title": "Big news", "body": "x", "kind": "announcement"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "group_admin_required"
    mail.OUTBOX.clear()
    r = await owner.post(f"/api/groups/{g['slug']}/posts", json={"title": "Picnic on Sunday", "body": "Bring tea.", "kind": "announcement"})
    assert r.status_code == 201
    ann = r.json()
    assert [x.to for x in mail.OUTBOX] == ["m@example.org"]
    assert (await owner.post(f"/api/groups/{g['slug']}/posts/{ann['id']}/moderate", json={"action": "pin"})).status_code == 200
    posts = (await stranger.get(f"/api/groups/{g['slug']}/posts")).json()["items"]
    assert posts[0]["id"] == ann["id"] and posts[0]["pinned"] is True  # public group: anyone reads; pinned first
    # One level of comments; the post's author hears about it.
    r = await owner.post(f"/api/groups/{g['slug']}/posts/{post['id']}/comments", json={"body": "Yes! See the events page."})
    assert r.status_code == 201
    assert "group.post_reply" in [n["kind"] for n in (await m.get("/api/me/notifications")).json()["items"]]
    detail = (await m.get(f"/api/groups/{g['slug']}/posts/{post['id']}")).json()
    assert detail["comment_count"] == 1 and len(detail["comments"]) == 1
    # Lock comments; only the author edits; group admins hide a post in their group.
    assert (await owner.post(f"/api/groups/{g['slug']}/posts/{post['id']}/moderate", json={"action": "lock"})).status_code == 200
    r = await m.post(f"/api/groups/{g['slug']}/posts/{post['id']}/comments", json={"body": "more"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "post_locked"
    assert (await owner.patch(f"/api/groups/{g['slug']}/posts/{post['id']}", json={"title": "Changed"})).status_code == 404
    assert (await m.post(f"/api/groups/{g['slug']}/posts/{post['id']}/moderate", json={"action": "hide"})).status_code == 403
    assert (await owner.post(f"/api/groups/{g['slug']}/posts/{post['id']}/moderate", json={"action": "hide"})).status_code == 200
    assert (await stranger.get(f"/api/groups/{g['slug']}/posts/{post['id']}")).status_code == 404
    assert (await m.get(f"/api/groups/{g['slug']}/posts/{post['id']}")).json()["hidden"] is True  # the author still sees it
    for c in (admin, owner, m, stranger):
        await c.aclose()


async def test_reports_go_to_the_moderation_queue_and_respect_visibility():
    admin, ca, toronto = await world()
    owner = await member_client("owner@example.org", "Owner")
    closed = await make_group(owner, admin, ca, toronto, "Closed circle", privacy="closed")
    r = await owner.post(f"/api/groups/{closed['slug']}/posts", json={"title": "Members only", "body": "Inside text"})
    post = r.json()
    stranger = await member_client("s@example.org", "S")
    # Someone who can't read the post can't report it (404, as if it didn't exist).
    r = await stranger.post("/api/reports", json={"target_type": "group_post", "target_id": post["id"], "reason": "spam"})
    assert r.status_code == 404
    m = await member_client("m@example.org", "M")
    mid = (await m.get("/api/me")).json()["id"]
    await m.post(f"/api/groups/{closed['slug']}/join")
    await owner.post(f"/api/groups/{closed['slug']}/requests/{mid}/approve")
    r = await m.post("/api/reports", json={"target_type": "group_post", "target_id": post["id"], "reason": "spam"})
    assert r.status_code == 201, r.text
    # A moderator sees it in the shared queue and suspends the post with a reason.
    mod = await client_with_role("mod@example.org", "moderator")
    reports = (await mod.get("/api/admin/reports", params={"target_type": "group_post"})).json()["items"]
    assert reports and reports[0]["target_id"] == post["id"]
    r = await mod.post(f"/api/admin/moderation/group_post/{post['id']}/transition", json={"status": "suspended", "reason": "spam"})
    assert r.status_code == 200, r.text
    assert (await m.get(f"/api/groups/{closed['slug']}/posts/{post['id']}")).status_code == 404
    assert "content.suspended" in [n["kind"] for n in (await owner.get("/api/me/notifications")).json()["items"]]
    # The administration's view masks emails.
    r = await mod.get(f"/api/admin/community/groups/{closed['id']}")
    assert r.status_code == 200
    emails = [x["email"] for x in r.json()["members"]]
    assert "m@example.org" not in emails and all("*" in e or "•" in e or "…" in e for e in emails)
    assert (await m.get("/api/admin/community/groups")).status_code == 403
    for c in (admin, owner, stranger, m, mod):
        await c.aclose()


async def test_new_accounts_posts_wait_for_review_by_default():
    admin = await admin_client()
    await admin.put("/api/admin/features/community", json={"enabled": True})
    r = await admin.post("/api/admin/geo/countries", json={"code": "CA", "name_en": "Canada", "name_fa": "کانادا", "enabled": True})
    ca = r.json()
    owner = await member_client("owner@example.org", "Owner")
    r = await owner.post("/api/groups", json={"name": "Group one", "country_id": ca["id"]})
    g = r.json()
    await admin.post(f"/api/admin/moderation/group/{g['id']}/transition", json={"status": "published"})
    r = await owner.post(f"/api/groups/{g['slug']}/posts", json={"title": "First post", "body": "Hello"})
    assert r.json()["status"] == "pending"  # the account is minutes old
    async with SessionLocal() as db:
        await db.execute(update(User).values(created_at=User.created_at - __import__("datetime").timedelta(days=3)))
        await db.commit()
    r = await owner.post(f"/api/groups/{g['slug']}/posts", json={"title": "Second post", "body": "Hello again"})
    assert r.json()["status"] == "published"
    # Repeated text from the same account across posts is held as suspicious.
    long = "Cheap tickets for every concert in Toronto, message me now for the best price ever offered here."
    statuses = []
    for i in range(4):
        r = await owner.post(f"/api/groups/{g['slug']}/posts", json={"title": f"Deal {i}", "body": long})
        statuses.append(r.json().get("status") or r.json()["detail"]["code"])
    # Held for review, and the account is flagged, so its limits tighten.
    assert statuses[:2] == ["published", "published"] and statuses[2] == "pending", statuses
    await admin.aclose()
    await owner.aclose()


async def test_posting_is_rate_limited(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "rl_post", "2/3600")
    admin, ca, toronto = await world()
    owner = await member_client("owner@example.org", "Owner")
    g = await make_group(owner, admin, ca, toronto)
    codes = [(await owner.post(f"/api/groups/{g['slug']}/posts", json={"title": f"Post {i}", "body": "x"})).status_code for i in range(3)]
    assert codes == [201, 201, 429]
    await admin.aclose()
    await owner.aclose()


async def test_anonymous_cannot_post_or_join(client):
    admin, ca, toronto = await world()
    owner = await member_client("owner@example.org", "Owner")
    g = await make_group(owner, admin, ca, toronto)
    assert (await client.post(f"/api/groups/{g['slug']}/join")).status_code == 401
    assert (await client.post(f"/api/groups/{g['slug']}/posts", json={"title": "Hello", "body": "x"})).status_code == 401
    assert (await new_client().get(f"/api/groups/{g['slug']}")).json()["can"]["join"] is False
    await admin.aclose()
    await owner.aclose()
