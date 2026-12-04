import pytest

from tests.conftest import admin_client, confirm_code, login, new_client, role_id, signup


@pytest.fixture
async def admin():
    c = await admin_client()
    yield c
    await c.aclose()


async def _user(email: str, *roles: str, admin=None) -> tuple:
    """A verified account with extra roles granted by the super administrator."""
    c = new_client()
    me = await signup(c, email)
    if roles:
        ids = [await role_id(admin, "member")] + [await role_id(admin, k) for k in roles]
        r = await admin.put(f"/api/admin/users/{me['id']}/roles", json={"role_ids": ids})
        assert r.status_code == 200, r.text
        await confirm_code(c, email)
    return c, me


async def test_members_cannot_use_admin_routes(client):
    await signup(client, "m@example.com")
    for path in ("/api/admin/users", "/api/admin/roles", "/api/admin/audit", "/api/admin/overview"):
        r = await client.get(path)
        assert r.status_code == 403 and r.json()["detail"]["code"] == "forbidden", path


async def test_guests_get_401(client):
    assert (await client.get("/api/admin/users")).status_code == 401


async def test_one_account_many_roles(admin):
    c, me = await _user("multi@example.com", "business_owner", "event_organizer", "moderator", admin=admin)
    mine = (await c.get("/api/me")).json()
    assert {r["key"] for r in mine["roles"]} == {"member", "business_owner", "event_organizer", "moderator"}
    assert set(mine["permissions"]) == {
        "admin.access",
        "users.read",
        "users.suspend",
        "media.upload",
        "media.manage",
        "moderation.review",
        "reports.manage",
        # The business owner role (and the member role) since Phase 3; the moderator checks business verification.
        "business.create",
        "business.manage",
        "review.write",
        # The event organizer role (and the member role) since Phase 4; the moderator checks organizer verification.
        "organizer.create",
        "event.manage",
        "organizers.verify",
        "businesses.verify",
        # Phase 5: appeals and abuse signals.
        "appeals.review",
        "signals.review",
        # Phase 8: members propose community groups; moderators look after them.
        "group.create",
        "community.manage",
    }
    # The moderator role lets them read users but not the activity log.
    assert (await c.get("/api/admin/users")).status_code == 200
    assert (await c.get("/api/admin/audit")).status_code == 403
    await c.aclose()


async def test_user_list_search_and_filters(admin):
    await _user("darya@example.com", admin=admin)
    await _user("kaveh@example.com", "event_organizer", admin=admin)
    r = (await admin.get("/api/admin/users", params={"q": "darya"})).json()
    assert r["total"] == 1 and r["items"][0]["email"] == "d***@e***.com"  # masked
    r = (await admin.get("/api/admin/users", params={"role": "event_organizer"})).json()
    assert [u["display_name"] for u in r["items"]] == ["Shirin"] and r["items"][0]["email"] == "k***@e***.com"
    # LIKE wildcards are literal.
    assert (await admin.get("/api/admin/users", params={"q": "%"})).json()["total"] == 0
    r = (await admin.get("/api/admin/users", params={"size": 1, "page": 2})).json()
    assert r["total"] == 3 and len(r["items"]) == 1


async def test_role_changes_are_audited(admin):
    _, me = await _user("o@example.com", "business_owner", admin=admin)
    log = (await admin.get("/api/admin/audit", params={"action": "admin.user_roles"})).json()
    assert log["total"] == 1
    e = log["items"][0]
    assert e["target_id"] == me["id"] and e["data"]["added"] == ["business_owner"] and e["actor_email"] == "r***@e***.org"


async def test_member_role_cannot_be_removed(admin):
    _, me = await _user("keep@example.com", admin=admin)
    r = await admin.put(f"/api/admin/users/{me['id']}/roles", json={"role_ids": []})
    assert r.json()["detail"]["code"] == "member_required"


async def test_nobody_changes_their_own_roles(admin):
    me = (await admin.get("/api/me")).json()
    r = await admin.put(f"/api/admin/users/{me['id']}/roles", json={"role_ids": [await role_id(admin, "member")]})
    assert r.json()["detail"]["code"] == "self_action"


async def test_administrators_cannot_grant_super_admin(admin):
    a, _ = await _user("adm@example.com", "administrator", admin=admin)
    _, target = await _user("t@example.com", admin=admin)
    ids = [await role_id(a, "member"), await role_id(a, "super_admin")]
    r = await a.put(f"/api/admin/users/{target['id']}/roles", json={"role_ids": ids})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "higher_privileges"
    await a.aclose()


async def test_moderators_cannot_grant_roles(admin):
    m, _ = await _user("mod@example.com", "moderator", admin=admin)
    _, target = await _user("t2@example.com", admin=admin)
    r = await m.put(f"/api/admin/users/{target['id']}/roles", json={"role_ids": []})
    assert r.status_code == 403
    await m.aclose()


async def test_custom_roles_only_with_held_permissions(admin):
    r = await admin.post(
        "/api/admin/roles",
        json={
            "key": "support_lead",
            "name_en": "Support lead",
            "name_fa": "سرپرست پشتیبانی",
            "permissions": ["admin.access", "users.read"],
        },
    )
    assert r.status_code == 201, r.text
    custom = r.json()
    assert custom["permissions"] == ["admin.access", "users.read"] and not custom["is_system"]
    r = await admin.post("/api/admin/roles", json={"key": "bad", "name_en": "B", "name_fa": "ب", "permissions": ["nope.x"]})
    assert r.json()["detail"]["code"] == "unknown_permission"
    r = await admin.post("/api/admin/roles", json={"key": "administrator", "name_en": "B", "name_fa": "ب"})
    assert r.json()["detail"]["code"] == "role_exists"

    m, _ = await _user("mod2@example.com", "moderator", admin=admin)
    # A moderator has no roles.manage at all.
    assert (await m.post("/api/admin/roles", json={"key": "x_role", "name_en": "X", "name_fa": "ا"})).status_code == 403
    await m.aclose()

    # Someone who manages roles but lacks audit.read can't create a role that grants it.
    r = await admin.post(
        "/api/admin/roles",
        json={"key": "role_maker", "name_en": "Role maker", "name_fa": "نقش‌ساز", "permissions": ["admin.access", "roles.manage"]},
    )
    maker, _ = await _user("maker@example.com", "role_maker", admin=admin)
    r = await maker.post("/api/admin/roles", json={"key": "auditor", "name_en": "A", "name_fa": "ا", "permissions": ["audit.read"]})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "higher_privileges"
    await maker.aclose()


async def test_system_roles_are_immutable(admin):
    rid = await role_id(admin, "moderator")
    r = await admin.patch(f"/api/admin/roles/{rid}", json={"permissions": ["audit.read"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "system_role"
    assert (await admin.delete(f"/api/admin/roles/{rid}")).status_code == 409


async def test_edit_and_delete_custom_role(admin):
    custom = (await admin.post("/api/admin/roles", json={"key": "editor", "name_en": "Editor", "name_fa": "ویراستار"})).json()
    c, me = await _user("ed@example.com", "editor", admin=admin)
    r = await admin.patch(f"/api/admin/roles/{custom['id']}", json={"permissions": ["admin.access", "users.read"]})
    assert r.status_code == 200 and r.json()["users"] == 1
    # Now an administrator: administrative routes wait for the emailed code, then work at once.
    r = await c.get("/api/admin/users")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "mfa_required"
    await confirm_code(c, "ed@example.com")
    assert (await c.get("/api/admin/users")).status_code == 200
    assert (await admin.delete(f"/api/admin/roles/{custom['id']}")).status_code == 204
    assert (await c.get("/api/admin/users")).status_code == 403
    log = (await admin.get("/api/admin/audit", params={"action": "admin.role_deleted"})).json()
    assert log["items"][0]["data"] == {"key": "editor", "users": 1}
    await c.aclose()


async def test_suspend_and_reactivate(admin):
    c, me = await _user("bad@example.com", admin=admin)
    r = await admin.post(f"/api/admin/users/{me['id']}/suspend", json={"reason": "Spam"})
    assert r.status_code == 200 and r.json()["status"] == "suspended"
    assert (await c.get("/api/me")).status_code == 401  # signed out
    assert (await login(c, "bad@example.com")).json()["detail"]["code"] == "account_suspended"
    detail = (await admin.get(f"/api/admin/users/{me['id']}")).json()
    assert detail["suspended_reason"] == "Spam" and detail["active_sessions"] == 0
    assert (await admin.post(f"/api/admin/users/{me['id']}/reactivate")).json()["status"] == "active"
    assert (await login(c, "bad@example.com")).status_code == 200
    actions = [e["action"] for e in (await admin.get("/api/admin/audit", params={"target_id": me["id"]})).json()["items"]]
    assert "admin.user_suspended" in actions and "admin.user_reactivated" in actions
    await c.aclose()


async def test_cannot_suspend_self_or_higher(admin):
    me = (await admin.get("/api/me")).json()
    assert (await admin.post(f"/api/admin/users/{me['id']}/suspend", json={"reason": "x"})).json()["detail"]["code"] == "self_action"
    a, _ = await _user("a2@example.com", "administrator", admin=admin)
    r = await a.post(f"/api/admin/users/{me['id']}/suspend", json={"reason": "x"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "higher_privileges"
    m, _ = await _user("m3@example.com", "moderator", admin=admin)
    _, admin2 = await _user("a3@example.com", "administrator", admin=admin)
    r = await m.post(f"/api/admin/users/{admin2['id']}/suspend", json={"reason": "x"})
    assert r.json()["detail"]["code"] == "higher_privileges"
    await a.aclose()
    await m.aclose()


async def test_unknown_user_is_404(admin):
    r = await admin.get("/api/admin/users/00000000-0000-0000-0000-000000000000")
    assert r.status_code == 404


async def test_audit_never_holds_secrets(admin):
    c, _ = await _user("sec@example.com", admin=admin)
    await c.post("/api/me/password", json={"current_password": "Correct-horse-42", "new_password": "Changed-pass-55"})
    items = (await admin.get("/api/admin/audit", params={"size": 100})).json()["items"]
    blob = str(items)
    assert "Correct-horse-42" not in blob and "Changed-pass-55" not in blob and "token" not in blob
    await c.aclose()


async def test_overview_counts(admin):
    await _user("c1@example.com", admin=admin)
    o = (await admin.get("/api/admin/overview")).json()
    assert o["users"] == 2 and o["verified"] == 2 and o["suspended"] == 0
