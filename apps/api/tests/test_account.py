from tests.conftest import PASSWORD, last_mail, login, new_client, signup


async def test_profile_update_and_language(client):
    await signup(client, "n@example.com", "Nima")
    r = await client.patch("/api/me", json={"display_name": "  Nima   Rad ", "locale": "fa"})
    assert r.status_code == 200 and r.json()["display_name"] == "Nima Rad" and r.json()["locale"] == "fa"
    r = await client.patch("/api/me", json={"locale": "de"})
    assert r.status_code == 422
    r = await client.patch("/api/me", json={"display_name": "   "})
    assert r.status_code == 422


async def test_sessions_list_and_revoke(client):
    await signup(client, "s@example.com")
    async with new_client() as phone:
        await login(phone, "s@example.com")
        sessions = (await client.get("/api/me/sessions")).json()
        assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1
        other = next(s for s in sessions if not s["current"])
        assert (await client.delete(f"/api/me/sessions/{other['id']}")).status_code == 204
        assert (await phone.get("/api/me")).status_code == 401


async def test_cannot_revoke_someone_elses_session(client):
    await signup(client, "a@example.com")
    async with new_client() as b:
        await signup(b, "b@example.com")
        theirs = (await b.get("/api/me/sessions")).json()[0]["id"]
        r = await client.delete(f"/api/me/sessions/{theirs}")
        assert r.status_code == 404
        assert (await b.get("/api/me")).status_code == 200


async def test_revoke_other_sessions(client):
    await signup(client, "ro@example.com")
    async with new_client() as c2, new_client() as c3:
        await login(c2, "ro@example.com")
        await login(c3, "ro@example.com")
        r = await client.post("/api/me/sessions/revoke-others")
        assert r.json()["revoked"] == 2
        assert (await c2.get("/api/me")).status_code == 401
        assert (await client.get("/api/me")).status_code == 200


async def test_password_change_keeps_this_session_only(client):
    await signup(client, "pc@example.com", locale="fa")
    async with new_client() as other:
        await login(other, "pc@example.com")
        r = await client.post("/api/me/password", json={"current_password": "Wrong-pass-1", "new_password": "Another-pass-77"})
        assert r.json()["detail"]["code"] == "wrong_password"
        r = await client.post("/api/me/password", json={"current_password": PASSWORD, "new_password": "weak"})
        assert r.json()["detail"]["code"] == "weak_password" and r.json()["detail"]["field"] == "new_password"
        r = await client.post("/api/me/password", json={"current_password": PASSWORD, "new_password": "Another-pass-77"})
        assert r.status_code == 204
        assert (await client.get("/api/me")).status_code == 200
        assert (await other.get("/api/me")).status_code == 401
    # The notice is in the account's language.
    assert last_mail("pc@example.com").subject == "رمز عبورت عوض شد"
