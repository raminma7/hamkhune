"""Phase 3: claiming unclaimed listings (phone code, documents), verification, managers, invitations and transfers."""

import re

import pytest

from app.core.config import get_settings
from app.services import sms
from tests.conftest import admin_client, last_mail, mail, member_client, new_client
from tests.dirkit import create_business, publish, setup_world, upload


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
async def claimant():
    c = await member_client("claim@example.com", "Claimant", locale="fa")
    yield c
    await c.aclose()


@pytest.fixture
def sms_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "sms_backend", "memory")
    sms.OUTBOX.clear()
    yield
    sms.OUTBOX.clear()


async def _unclaimed(admin, w, phone="+1 416 555 0199") -> dict:
    r = await admin.post(
        "/api/admin/directory/businesses",
        json={
            "name": "Ferdowsi Books",
            "phone": phone,
            "description_en": "Books.",
            "location": {"city_id": w["toronto"]["id"]},
            "category_ids": [w["food"]["id"]],
        },
    )
    assert r.status_code == 201, r.text
    b = r.json()
    assert (await admin.post(f"/api/me/businesses/{b['id']}/submit")).json()["status"] == "published"
    return b


def _code() -> str:
    return re.search(r"\b(\d{6})\b", sms.OUTBOX[-1].text).group(1)


# ---------- claims by phone ----------


async def test_phone_claim_is_off_without_an_sms_provider(admin, w, claimant):
    b = await _unclaimed(admin, w)
    page = (await claimant.get(f"/api/businesses/{b['slug']}")).json()
    assert page["claimable"] is True and page["phone_claim"] is False
    r = await claimant.post(f"/api/businesses/{b['id']}/claims", json={"method": "phone"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "phone_claim_unavailable"


async def test_claim_by_a_code_sent_to_the_listed_phone(admin, w, claimant, client, sms_on):
    b = await _unclaimed(admin, w)
    page = (await claimant.get(f"/api/businesses/{b['slug']}")).json()
    assert page["phone_claim"] is True and page["phone_masked"].endswith("99") and "555" not in page["phone_masked"]
    r = await claimant.post(f"/api/businesses/{b['id']}/claims", json={"method": "phone"})
    assert r.status_code == 201, r.text
    claim = r.json()
    # The code goes to the listing's phone, in the claimant's language; never to a number they type.
    assert sms.OUTBOX[-1].to == "+14165550199" and "کد تأیید" in sms.OUTBOX[-1].text
    code = _code()
    wrong = "000000" if code != "000000" else "111111"
    r = await claimant.post(f"/api/claims/{claim['id']}/verify", json={"code": wrong})
    assert r.status_code == 422 and r.json()["detail"]["attempts_left"] == 4
    other = await member_client("other@example.com")
    try:
        # Someone else can't use the claim.
        assert (await other.post(f"/api/claims/{claim['id']}/verify", json={"code": code})).status_code == 404
    finally:
        await other.aclose()
    r = await claimant.post(f"/api/claims/{claim['id']}/verify", json={"code": code})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    mine = (await claimant.get(f"/api/me/businesses/{b['id']}")).json()
    assert mine["role"] == "owner" and mine["verification"] == "verified"
    page = (await client.get(f"/api/businesses/{b['slug']}")).json()
    assert page["claimed"] is True and page["claimable"] is False and page["verification"] == "verified"
    # A claimed listing can't be claimed again.
    r = await claimant.post(f"/api/businesses/{b['id']}/claims", json={"method": "phone"})
    assert r.json()["detail"]["code"] == "already_claimed"


async def test_phone_codes_expire_after_five_attempts(admin, w, claimant, sms_on):
    b = await _unclaimed(admin, w)
    claim = (await claimant.post(f"/api/businesses/{b['id']}/claims", json={"method": "phone"})).json()
    code = _code()
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        await claimant.post(f"/api/claims/{claim['id']}/verify", json={"code": wrong})
    r = await claimant.post(f"/api/claims/{claim['id']}/verify", json={"code": code})
    assert r.status_code == 410 and r.json()["detail"]["code"] == "code_expired"
    # A new code works.
    assert (await claimant.post(f"/api/claims/{claim['id']}/resend")).status_code == 200
    assert (await claimant.post(f"/api/claims/{claim['id']}/verify", json={"code": _code()})).status_code == 200


async def test_a_phone_the_owner_typed_cant_prove_a_claim(admin, w, owner, claimant, sms_on):
    b = await create_business(owner, w, phone="+1 416 555 0123")
    await publish(owner, admin, b)
    page = (await claimant.get(f"/api/businesses/{b['slug']}")).json()
    assert page["claimable"] is False and page["phone_claim"] is False
    # And when an administrator's number is changed by an owner, the phone method stops.
    u = await _unclaimed(admin, w)
    await admin.patch(f"/api/me/businesses/{u['id']}", json={"phone": "+1 416 555 0100"})
    assert (await claimant.get(f"/api/businesses/{u['slug']}")).json()["phone_claim"] is True


# ---------- claims by documents ----------


async def test_claim_with_documents_reviewed_by_a_moderator(admin, w, claimant, client):
    b = await _unclaimed(admin, w)
    doc = await upload(claimant, pdf=True)
    assert (await claimant.post(f"/api/businesses/{b['id']}/claims", json={"method": "documents"})).json()["detail"][
        "code"
    ] == "documents_required"
    other = await member_client("other@example.com")
    try:
        theirs = await upload(other, pdf=True)
        r = await claimant.post(f"/api/businesses/{b['id']}/claims", json={"method": "documents", "document_ids": [theirs["id"]]})
        assert r.json()["detail"]["code"] == "invalid_media"
        # A second claimant for the same listing.
        rival = (await other.post(f"/api/businesses/{b['id']}/claims", json={"method": "documents", "document_ids": [theirs["id"]]})).json()
    finally:
        await other.aclose()
    r = await claimant.post(
        f"/api/businesses/{b['id']}/claims", json={"method": "documents", "document_ids": [doc["id"]], "message": "I run it."}
    )
    assert r.status_code == 201
    claim = r.json()
    queue = (await admin.get("/api/admin/directory/claims")).json()["items"]
    assert {x["id"] for x in queue} == {claim["id"], rival["id"]}
    item = next(x for x in queue if x["id"] == claim["id"])
    assert item["documents"][0]["url"].endswith("/file") and item["user"]["email"] == "claim@example.com"
    # Reviewers can open the private document; nobody else can.
    assert (await admin.get(item["documents"][0]["url"])).status_code == 200
    assert (await client.get(item["documents"][0]["url"])).status_code == 404
    r = await admin.post(f"/api/admin/directory/claims/{claim['id']}/approve", json={})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    mine = (await claimant.get(f"/api/me/businesses/{b['id']}")).json()
    assert mine["role"] == "owner" and mine["verification"] == "verified"
    assert last_mail("claim@example.com").subject == "درخواستت تأیید شد"
    # The rival's request closes; approving it now is refused.
    assert (await admin.post(f"/api/admin/directory/claims/{rival['id']}/approve", json={})).status_code == 409
    assert (await admin.get("/api/admin/audit", params={"action": "directory.claim_approved"})).json()["total"] == 1


async def test_rejecting_a_claim_needs_a_reason_and_tells_the_claimant(admin, w, claimant):
    b = await _unclaimed(admin, w)
    doc = await upload(claimant, pdf=True)
    claim = (await claimant.post(f"/api/businesses/{b['id']}/claims", json={"method": "documents", "document_ids": [doc["id"]]})).json()
    assert (await admin.post(f"/api/admin/directory/claims/{claim['id']}/reject", json={})).json()["detail"]["code"] == "reason_required"
    r = await admin.post(f"/api/admin/directory/claims/{claim['id']}/reject", json={"reason": "fraud", "note": "Not the same company."})
    assert r.json()["status"] == "rejected"
    assert "تأیید نشد" in last_mail("claim@example.com").subject
    mine = (await claimant.get("/api/me/claims")).json()["items"][0]
    assert mine["status"] == "rejected" and mine["reason"] == "fraud"
    assert (await claimant.get(f"/api/me/businesses/{b['id']}")).status_code == 404


async def test_only_reviewers_decide_claims(admin, w, claimant, owner):
    b = await _unclaimed(admin, w)
    doc = await upload(claimant, pdf=True)
    claim = (await claimant.post(f"/api/businesses/{b['id']}/claims", json={"method": "documents", "document_ids": [doc["id"]]})).json()
    for c in (claimant, owner):
        assert (await c.get("/api/admin/directory/claims")).status_code == 403
        assert (await c.post(f"/api/admin/directory/claims/{claim['id']}/approve", json={})).status_code == 403
    assert (await new_client().post(f"/api/admin/directory/claims/{claim['id']}/approve", json={})).status_code == 401


# ---------- verification of an owned business ----------


async def test_owners_request_verification_with_documents(admin, w, owner):
    b = await create_business(owner, w)
    await publish(owner, admin, b)
    doc = await upload(owner, pdf=True)
    r = await owner.post(f"/api/me/businesses/{b['id']}/verification", json={"document_ids": [doc["id"]]})
    assert r.status_code == 201 and r.json()["kind"] == "verification"
    assert (await owner.get(f"/api/me/businesses/{b['id']}")).json()["verification_request"]["status"] == "pending"
    claim = (await admin.get("/api/admin/directory/claims")).json()["items"][0]
    await admin.post(f"/api/admin/directory/claims/{claim['id']}/approve", json={})
    x = (await owner.get(f"/api/me/businesses/{b['id']}")).json()
    assert x["verification"] == "verified" and x["membership"]["plan"] == "free"  # verified on the free plan
    assert last_mail("owner@example.com").subject == "Your business is verified"
    r = await owner.post(f"/api/me/businesses/{b['id']}/verification", json={"document_ids": [doc["id"]]})
    assert r.json()["detail"]["code"] == "already_verified"
    # Administrators can also remove the badge.
    await admin.post(f"/api/admin/directory/businesses/{b['id']}/verification", json={"verified": False})
    assert (await owner.get(f"/api/me/businesses/{b['id']}")).json()["verification"] == "unverified"


# ---------- managers ----------


async def test_managers_are_invited_and_can_edit_but_not_own(admin, w, owner):
    b = await create_business(owner, w)
    r = await owner.post(f"/api/me/businesses/{b['id']}/team/invites", json={"email": "manager@example.com"})
    assert r.status_code == 201
    mgr = await member_client("manager@example.com", "Manager")
    wrong = await member_client("wrong@example.com")
    try:
        # The invitation reached the address (no account existed when it was sent).
        link = next(x for m in mail.OUTBOX if m.to == "manager@example.com" for x in m.links if "/business-invites/" in x)
        token = link.rsplit("/", 1)[1]
        assert (await wrong.post(f"/api/me/business-invites/{token}/accept")).json()["detail"]["code"] == "invite_wrong_account"
        assert (await mgr.post(f"/api/me/business-invites/{token}/accept")).status_code == 200
        assert (await mgr.post(f"/api/me/business-invites/{token}/accept")).json()["detail"]["code"] == "invite_invalid"
        team = (await owner.get(f"/api/me/businesses/{b['id']}/team")).json()
        assert sorted(m["role"] for m in team["members"]) == ["manager", "owner"]
        # Managers edit the business…
        assert (await mgr.patch(f"/api/me/businesses/{b['id']}", json={"description_en": "Updated."})).status_code == 200
        assert (await mgr.get(f"/api/me/businesses/{b['id']}")).json()["role"] == "manager"
        assert "business_owner" in {r["key"] for r in (await mgr.get("/api/me")).json()["roles"]}
        # …but can't invite, transfer, archive or close for good, and can't remove the owner.
        assert (await mgr.post(f"/api/me/businesses/{b['id']}/team/invites", json={"email": "x@example.com"})).status_code == 404
        assert (await mgr.post(f"/api/me/businesses/{b['id']}/transfer", json={"email": "wrong@example.com"})).status_code == 404
        assert (await mgr.post(f"/api/me/businesses/{b['id']}/archive")).status_code == 404
        assert (await mgr.put(f"/api/me/businesses/{b['id']}/operating", json={"status": "permanently_closed"})).status_code == 404
        owner_id = next(m["user_id"] for m in team["members"] if m["role"] == "owner")
        assert (await mgr.delete(f"/api/me/businesses/{b['id']}/team/{owner_id}")).status_code == 404
        assert (await owner.delete(f"/api/me/businesses/{b['id']}/team/{owner_id}")).json()["detail"]["code"] == "owner_cannot_leave"
        # A manager can leave; then the business is gone for them.
        mgr_id = next(m["user_id"] for m in team["members"] if m["role"] == "manager")
        assert (await mgr.delete(f"/api/me/businesses/{b['id']}/team/{mgr_id}")).status_code == 204
        assert (await mgr.get(f"/api/me/businesses/{b['id']}")).status_code == 404
    finally:
        await mgr.aclose()
        await wrong.aclose()


# ---------- transfer ----------


async def test_ownership_transfer_needs_the_new_owner_to_accept(admin, w, owner):
    b = await create_business(owner, w)
    new = await member_client("new@example.com", "New owner")
    other = await member_client("other@example.com")
    try:
        r = await owner.post(f"/api/me/businesses/{b['id']}/transfer", json={"email": "nobody@example.com"})
        assert r.json()["detail"]["code"] == "user_not_found"
        r = await owner.post(f"/api/me/businesses/{b['id']}/transfer", json={"email": "new@example.com", "keep_as_manager": True})
        assert r.status_code == 201
        assert (await owner.get(f"/api/me/businesses/{b['id']}")).json()["transfer"]["to_email"] == "new@example.com"
        link = next(x for x in last_mail("new@example.com").links if "/business-transfers/" in x)
        token = link.rsplit("/", 1)[1]
        # Only the chosen account can see or accept it.
        assert (await other.get(f"/api/me/business-transfers/{token}")).status_code == 410
        assert (await other.post(f"/api/me/business-transfers/{token}/accept")).status_code == 410
        assert (await new.get(f"/api/me/business-transfers/{token}")).json()["business"]["name"] == "Shandiz Kitchen"
        assert (await new.post(f"/api/me/business-transfers/{token}/accept")).json()["status"] == "accepted"
        assert (await new.get(f"/api/me/businesses/{b['id']}")).json()["role"] == "owner"
        assert (await owner.get(f"/api/me/businesses/{b['id']}")).json()["role"] == "manager"
        assert (await new.post(f"/api/me/business-transfers/{token}/accept")).status_code == 410
        assert (await admin.get("/api/admin/audit", params={"action": "business.transferred"})).json()["total"] == 1
        # The new owner can hand it on and the old owner (now a manager) can't stop it.
        r = await new.post(f"/api/me/businesses/{b['id']}/transfer", json={"email": "other@example.com", "keep_as_manager": False})
        assert r.status_code == 201
        assert (await owner.delete(f"/api/me/businesses/{b['id']}/transfer")).status_code == 404
        token2 = next(x for x in last_mail("other@example.com").links if "/business-transfers/" in x).rsplit("/", 1)[1]
        assert (await other.post(f"/api/me/business-transfers/{token2}/decline")).json()["status"] == "declined"
        assert (await new.get(f"/api/me/businesses/{b['id']}")).json()["role"] == "owner"
    finally:
        await new.aclose()
        await other.aclose()


async def test_administrators_assign_owners(admin, w, claimant):
    b = await _unclaimed(admin, w)
    r = await admin.post(f"/api/admin/directory/businesses/{b['id']}/owner", json={"email": "claim@example.com"})
    assert r.status_code == 200
    assert (await claimant.get(f"/api/me/businesses/{b['id']}")).json()["role"] == "owner"
    assert (await claimant.post(f"/api/admin/directory/businesses/{b['id']}/owner", json={"email": "claim@example.com"})).status_code == 403
