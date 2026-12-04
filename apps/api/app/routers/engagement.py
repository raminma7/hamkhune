"""Engagement for members (Phase 8): favorite and follow businesses, the feed and recommendations, notification and
marketing settings with double opt-in, one-click unsubscribing, browser push subscriptions, opt-in viewing history and
referrals. Every route works on the signed-in member's own data only; nothing here can read another person's settings.
"""

import hashlib
import hmac
import uuid
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Form, Query, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import Db, Principal, client_ip, require
from app.core.errors import ApiError
from app.models import (
    BusinessCategory,
    BusinessFavorite,
    BusinessFollow,
    City,
    ConsentRecord,
    Country,
    EventCategory,
    EventSave,
    MemberSettings,
    PushSubscription,
    Referral,
    ReferralInvite,
    SearchDocument,
    ViewHistory,
)
from app.models.base import utcnow
from app.services import consent, engagement, push, search, trust
from app.services import email as mail
from app.services.analytics import privacy_signal
from app.services.notifications import FREQUENCIES, Outgoing, member_settings, send_outgoing
from app.services.privacy import mask_email
from app.services.registry import get_setting, is_enabled

router = APIRouter(tags=["engagement"])


# ---------- favorites and follows of businesses ----------


@router.get("/businesses/{business_id}/engagement")
async def business_engagement(business_id: uuid.UUID, db: Db, p: Principal = require()):
    """Whether the member favorited and follows this business (the public page is rendered without the session)."""
    fav = await db.get(BusinessFavorite, (business_id, p.user.id))
    fol = await db.get(BusinessFollow, (business_id, p.user.id))
    return {"favorite": fav is not None, "following": fol is not None}


async def _toggle(db, model, business_id: uuid.UUID, p: Principal, on: bool) -> None:
    if on:
        await ratelimit.hit(f"follow:{p.user.id}", get_settings().rl_follow)
        await engagement.public_business(db, business_id)
        await db.execute(insert(model).values(business_id=business_id, user_id=p.user.id).on_conflict_do_nothing())
    else:
        await db.execute(delete(model).where(model.business_id == business_id, model.user_id == p.user.id))
    await db.commit()


@router.put("/businesses/{business_id}/favorite", status_code=204)
async def favorite(business_id: uuid.UUID, db: Db, p: Principal = require()):
    await _toggle(db, BusinessFavorite, business_id, p, True)


@router.delete("/businesses/{business_id}/favorite", status_code=204)
async def unfavorite(business_id: uuid.UUID, db: Db, p: Principal = require()):
    await _toggle(db, BusinessFavorite, business_id, p, False)


@router.put("/businesses/{business_id}/follow", status_code=204)
async def follow(business_id: uuid.UUID, db: Db, p: Principal = require()):
    await _toggle(db, BusinessFollow, business_id, p, True)


@router.delete("/businesses/{business_id}/follow", status_code=204)
async def unfollow(business_id: uuid.UUID, db: Db, p: Principal = require()):
    await _toggle(db, BusinessFollow, business_id, p, False)


async def _ids(db, model, user_id) -> list[uuid.UUID]:
    return list((await db.execute(select(model.business_id).where(model.user_id == user_id).order_by(model.created_at.desc()))).scalars())


@router.get("/me/favorites")
async def my_favorites(db: Db, p: Principal = require()):
    """Favorite businesses that are still public, and how many saved events there are."""
    saved = await db.scalar(select(func.count()).select_from(EventSave).where(EventSave.user_id == p.user.id))
    return {"businesses": await engagement.business_cards(db, await _ids(db, BusinessFavorite, p.user.id)), "saved_events": saved or 0}


@router.get("/me/following/businesses")
async def my_followed_businesses(db: Db, p: Principal = require()):
    return {"items": await engagement.business_cards(db, await _ids(db, BusinessFollow, p.user.id))}


# ---------- feed and recommendations ----------


@router.get("/me/feed")
async def my_feed(db: Db, p: Principal = require()):
    return {"items": await engagement.feed(db, p.user)}


@router.get("/me/recommendations")
async def my_recommendations(db: Db, p: Principal = require(), limit: int = Query(12, ge=1, le=30)):
    return await engagement.recommendations(db, p.user, limit)


# ---------- settings ----------


def _settings_out(st: MemberSettings) -> dict:
    return {
        "country_ids": [str(i) for i in st.country_ids or []],
        "city_ids": [str(i) for i in st.city_ids or []],
        "business_category_ids": [str(i) for i in st.business_category_ids or []],
        "event_category_ids": [str(i) for i in st.event_category_ids or []],
        "frequency": st.frequency,
        "reminder_day": st.reminder_day,
        "reminder_week": st.reminder_week,
        "newsletter": st.newsletter,
        "marketing": st.marketing,
        "history": st.history_enabled_at is not None,
        # Phase 9: counted (anonymously) in the statistics unless switched off.
        "analytics": st.analytics is not False,
    }


async def _settings_payload(db, p: Principal) -> dict:
    st = await member_settings(db, p.user.id)
    days = int(await get_setting(db, "engagement.history_days"))
    return _settings_out(st) | {
        "push": {"available": push.configured(), "public_key": push.public_key()},
        "marketing_available": await consent.marketing_ready(db),
        "newsletter_available": bool(await get_setting(db, "newsletter.enabled")) and await consent.marketing_ready(db),
        "history_days": days,
        "texts": {k: consent.text_for(k, p.user.locale, days) for k in ("newsletter", "marketing", "history")},
        "text_versions": {k: v["version"] for k, v in consent.TEXTS.items()},
    }


@router.get("/me/settings")
async def get_settings_route(request: Request, db: Db, p: Principal = require()):
    # Whether this browser sends Do Not Track or Global Privacy Control (then nothing is counted, whatever the switch).
    return await _settings_payload(db, p) | {"privacy_signal": privacy_signal(request)}


class SettingsIn(BaseModel):
    country_ids: list[uuid.UUID] | None = Field(None, max_length=10)
    city_ids: list[uuid.UUID] | None = Field(None, max_length=20)
    business_category_ids: list[uuid.UUID] | None = Field(None, max_length=50)
    event_category_ids: list[uuid.UUID] | None = Field(None, max_length=50)
    frequency: Literal["instant", "daily", "weekly"] | None = None
    reminder_day: bool | None = None
    reminder_week: bool | None = None
    analytics: bool | None = None


async def _known(db, model, ids: list[uuid.UUID], field: str, *, enabled: bool = True) -> list[uuid.UUID]:
    ids = list(dict.fromkeys(ids))
    if not ids:
        return []
    stmt = select(model.id).where(model.id.in_(ids))
    if enabled:
        stmt = stmt.where(model.enabled)
    found = set((await db.execute(stmt)).scalars())
    if found != set(ids):
        raise ApiError(422, "invalid_input", "Choose from the list.", field=field)
    return ids


@router.put("/me/settings")
async def put_settings(body: SettingsIn, request: Request, db: Db, p: Principal = require()):
    st = await db.get(MemberSettings, p.user.id)
    if st is None:
        st = await member_settings(db, p.user.id)
        db.add(st)
    if body.country_ids is not None:
        st.country_ids = await _known(db, Country, body.country_ids, "country_ids")
    if body.city_ids is not None:
        st.city_ids = await _known(db, City, body.city_ids, "city_ids")
    if body.business_category_ids is not None:
        st.business_category_ids = await _known(db, BusinessCategory, body.business_category_ids, "business_category_ids")
    if body.event_category_ids is not None:
        st.event_category_ids = await _known(db, EventCategory, body.event_category_ids, "event_category_ids")
    if body.frequency is not None:
        assert body.frequency in FREQUENCIES
        st.frequency = body.frequency
    if body.reminder_day is not None:
        st.reminder_day = body.reminder_day
    if body.reminder_week is not None:
        st.reminder_week = body.reminder_week
    if body.analytics is not None:
        st.analytics = body.analytics
    await db.commit()
    return await _settings_payload(db, p) | {"privacy_signal": privacy_signal(request)}


# ---------- marketing consent (double opt-in) ----------


class ConsentIn(BaseModel):
    purposes: list[Literal["newsletter", "marketing"]] = Field(min_length=1, max_length=2)
    # The version of the words the member saw; refused if they changed meanwhile, so the record is exact.
    versions: dict[str, str] = Field(default_factory=dict)


@router.post("/me/consent")
async def give_consent(body: ConsentIn, request: Request, db: Db, p: Principal = require()):
    if not await consent.marketing_ready(db):
        raise ApiError(409, "marketing_unavailable", "Marketing email isn't available yet.")
    if "newsletter" in body.purposes and not await get_setting(db, "newsletter.enabled"):
        raise ApiError(409, "newsletter_unavailable", "The newsletter isn't available yet.")
    for k in body.purposes:
        if body.versions.get(k, consent.TEXTS[k]["version"]) != consent.TEXTS[k]["version"]:
            raise ApiError(409, "consent_text_changed", "The wording changed; read it again.")
    await trust.limit(db, f"consent:{p.user.id}", get_settings().rl_email, user=p.user, ip=client_ip(request))
    out = await consent.grant(db, p.user, list(dict.fromkeys(body.purposes)), locale=p.user.locale, ip=client_ip(request))
    await db.commit()
    await send_outgoing(out)
    return await _settings_payload(db, p)


@router.delete("/me/consent/{purpose}")
async def withdraw_consent(purpose: Literal["newsletter", "marketing"], request: Request, db: Db, p: Principal = require()):
    await consent.withdraw(db, p.user, purpose, source="preferences", ip=client_ip(request))
    await db.commit()
    return await _settings_payload(db, p)


@router.get("/me/consent/records")
async def consent_records(db: Db, p: Principal = require()):
    """The member's own consent history: what they agreed to or withdrew, when and in which words."""
    rows = (
        await db.execute(
            select(ConsentRecord).where(ConsentRecord.user_id == p.user.id).order_by(ConsentRecord.created_at.desc()).limit(100)
        )
    ).scalars()
    return {
        "items": [
            {
                "purpose": r.purpose,
                "action": r.action,
                "text": r.text,
                "version": r.text_version,
                "locale": r.locale,
                "source": r.source,
                "created_at": r.created_at,
            }
            for r in rows
        ]
    }


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=500)


@router.post("/consent/confirm")
async def confirm_consent(body: TokenIn, request: Request, db: Db):
    """The link in the confirmation email (no session needed: the signed token says who)."""
    await ratelimit.hit(f"consent-confirm:{client_ip(request)}", get_settings().rl_login)
    _, done = await consent.confirm(db, body.token, ip=client_ip(request))
    await db.commit()
    return {"confirmed": done}


# ---------- unsubscribe ----------


@router.get("/unsubscribe")
async def describe_unsubscribe(request: Request, db: Db, token: str = Query(min_length=10, max_length=500)):
    """What the link would do, shown on the page before the member presses the button (link scanners only GET)."""
    await ratelimit.hit(f"unsub:{client_ip(request)}", get_settings().rl_search)
    uid, purpose = consent.parse_unsubscribe(token)
    from app.models import User  # noqa: PLC0415

    user = await db.get(User, uid)
    if user is None:
        raise ApiError(400, "invalid_token", "This link isn't valid.")
    return {"purpose": purpose, "email": mask_email(user.email)}


@router.post("/unsubscribe")
async def unsubscribe(body: TokenIn, request: Request, db: Db):
    await ratelimit.hit(f"unsub:{client_ip(request)}", get_settings().rl_search)
    user, purpose = await consent.apply_unsubscribe(db, body.token, source="unsubscribe", ip=client_ip(request))
    await db.commit()
    return {"purpose": purpose, "email": mask_email(user.email), "done": True}


@router.post("/unsubscribe/one-click")
async def unsubscribe_one_click(
    request: Request, db: Db, token: str = Query(min_length=10, max_length=500), list_unsubscribe: str = Form("", alias="List-Unsubscribe")
):
    """RFC 8058: mail programs POST "List-Unsubscribe=One-Click" here; no page, no session."""
    await ratelimit.hit(f"unsub:{client_ip(request)}", get_settings().rl_search)
    await consent.apply_unsubscribe(db, token, source="one_click", ip=client_ip(request))
    await db.commit()
    return {"done": True}


# ---------- browser push ----------

# Push services of the browsers we support. A subscription to any other host is refused, so the worker never posts to
# an address a member typed.
PUSH_HOSTS = (
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
    "push.services.mozilla.com",
    "web.push.apple.com",
    "notify.windows.com",
    "push.apple.com",
)


def _push_host_ok(endpoint: str) -> bool:
    parts = urlsplit(endpoint)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == h or host.endswith("." + h) for h in PUSH_HOSTS)


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class PushIn(BaseModel):
    endpoint: str = Field(min_length=20, max_length=1000)
    keys: PushKeys


@router.get("/push/config")
async def push_config():
    return {"available": push.configured(), "public_key": push.public_key()}


@router.post("/me/push/subscriptions", status_code=201)
async def add_push(body: PushIn, request: Request, db: Db, p: Principal = require()):
    if not push.configured():
        raise ApiError(409, "push_unavailable", "Browser notifications aren't available yet.")
    if not _push_host_ok(body.endpoint):
        raise ApiError(422, "invalid_input", "This browser's push service isn't supported.", field="endpoint")
    await ratelimit.hit(f"follow:{p.user.id}", get_settings().rl_follow)
    row = (await db.execute(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))).scalar_one_or_none()
    if row is None:
        db.add(
            PushSubscription(
                user_id=p.user.id,
                endpoint=body.endpoint,
                p256dh=body.keys.p256dh,
                auth=body.keys.auth,
                user_agent=(request.headers.get("user-agent") or "")[:300],
            )
        )
    else:  # the same browser, maybe signed in as someone else now
        row.user_id, row.p256dh, row.auth, row.failures = p.user.id, body.keys.p256dh, body.keys.auth, 0
    await db.commit()
    count = await db.scalar(select(func.count()).select_from(PushSubscription).where(PushSubscription.user_id == p.user.id))
    return {"subscriptions": count}


class EndpointIn(BaseModel):
    endpoint: str = Field(min_length=20, max_length=1000)


@router.post("/me/push/unsubscribe")
async def remove_push(body: EndpointIn, db: Db, p: Principal = require()):
    await db.execute(delete(PushSubscription).where(PushSubscription.endpoint == body.endpoint, PushSubscription.user_id == p.user.id))
    await db.commit()
    count = await db.scalar(select(func.count()).select_from(PushSubscription).where(PushSubscription.user_id == p.user.id))
    return {"subscriptions": count}


@router.get("/me/push")
async def push_state(db: Db, p: Principal = require()):
    count = await db.scalar(select(func.count()).select_from(PushSubscription).where(PushSubscription.user_id == p.user.id))
    return {"available": push.configured(), "public_key": push.public_key(), "subscriptions": count or 0}


@router.post("/me/push/test", status_code=202)
async def push_test(db: Db, p: Principal = require()):
    """Sends a test notification to the member's browsers."""
    if not push.configured():
        raise ApiError(409, "push_unavailable", "Browser notifications aren't available yet.")
    await ratelimit.hit(f"push-test:{p.user.id}", "5/600")
    from app.jobs import enqueue  # noqa: PLC0415

    await enqueue("send_push", user_id=str(p.user.id), kind="push.test", locale=p.user.locale, params={}, link="/account/notifications")
    return {"queued": True}


# ---------- viewing history (opt-in) ----------


class HistoryIn(BaseModel):
    enabled: bool


@router.put("/me/history")
async def set_history(body: HistoryIn, request: Request, db: Db, p: Principal = require()):
    st = await db.get(MemberSettings, p.user.id)
    if st is None:
        st = await member_settings(db, p.user.id)
        db.add(st)
    if body.enabled and st.history_enabled_at is None:
        st.history_enabled_at = utcnow()
        await consent.record(db, p.user, "history", "granted", locale=p.user.locale, source="preferences", ip=client_ip(request))
    elif not body.enabled and st.history_enabled_at is not None:
        st.history_enabled_at = None
        await db.execute(delete(ViewHistory).where(ViewHistory.user_id == p.user.id))
        await consent.record(db, p.user, "history", "withdrawn", locale=p.user.locale, source="preferences", ip=client_ip(request))
    await db.commit()
    return await _settings_payload(db, p)


@router.delete("/me/history", status_code=204)
async def clear_history(db: Db, p: Principal = require()):
    await db.execute(delete(ViewHistory).where(ViewHistory.user_id == p.user.id))
    await db.commit()


class ViewIn(BaseModel):
    kind: Literal["business", "event", "organizer"]
    id: uuid.UUID


@router.post("/me/history/views", status_code=204)
async def add_view(body: ViewIn, db: Db, p: Principal = require()):
    try:
        await ratelimit.hit(f"history:{p.user.id}", get_settings().rl_history)
    except ApiError:
        return None
    if await engagement.record_view(db, p.user, body.kind, body.id):
        await db.commit()
    return None


@router.get("/me/history")
async def my_history(db: Db, p: Principal = require()):
    """What the member viewed (still public), newest first: they can see exactly what is kept."""
    rows = (
        await db.execute(
            select(ViewHistory.kind, ViewHistory.item_id, func.max(ViewHistory.day).label("last"), func.sum(ViewHistory.views))
            .where(ViewHistory.user_id == p.user.id)
            .group_by(ViewHistory.kind, ViewHistory.item_id)
            .order_by(func.max(ViewHistory.day).desc())
            .limit(100)
        )
    ).all()
    docs = {
        (d.kind, d.item_id): d
        for d in (await db.execute(select(SearchDocument).where(SearchDocument.item_id.in_([str(r[1]) for r in rows] or [""])))).scalars()
    }
    items = []
    for kind, iid, last, views in rows:
        d = docs.get((kind, str(iid)))
        if d is not None:
            items.append(search.doc_out(d) | {"last_viewed": last.isoformat(), "views": int(views or 0)})
    return {"items": items}


# ---------- referrals ----------


@router.get("/me/referrals")
async def my_referrals(db: Db, p: Principal = require()):
    enabled = bool(await get_setting(db, "referrals.enabled"))
    code = await engagement.referral_code(db, p.user) if enabled else None
    await db.commit()
    rows = list((await db.execute(select(Referral).where(Referral.referrer_id == p.user.id))).scalars())
    cfg = await engagement.reward_config(db)
    return {
        "enabled": enabled,
        "code": code,
        "link": mail.link(f"/sign-up?ref={code}", p.user.locale) if code else None,
        "joined": len(rows),
        "confirmed": sum(1 for r in rows if r.confirmed_at),
        "rewards": {"available": cfg is not None, "days": cfg[0] if cfg else 0, "placement": cfg[1] if cfg else None},
        "granted_days": sum(r.reward_days for r in rows if r.reward == "granted"),
    }


class InviteIn(BaseModel):
    email: EmailStr


def _email_hash(email: str) -> str:
    return hmac.new(get_settings().secret_key.encode(), f"invite:{email.lower()}".encode(), hashlib.sha256).hexdigest()


@router.post("/me/referrals/invite", status_code=202)
async def invite(body: InviteIn, request: Request, db: Db, p: Principal = require()):
    """Emails one invitation from the member. Each address is invited at most once in 90 days by anyone; we keep only a
    keyed hash of it."""
    if not await get_setting(db, "referrals.enabled"):
        raise ApiError(409, "referrals_unavailable", "Invitations aren't available.")
    await trust.limit(db, f"invite:{p.user.id}", get_settings().rl_invite, user=p.user, ip=client_ip(request))
    email = body.email.lower()
    if email == p.user.email:
        raise ApiError(422, "invalid_input", "That's your own address.", field="email")
    from datetime import timedelta  # noqa: PLC0415

    from app.models import User  # noqa: PLC0415

    h = _email_hash(email)
    recent = await db.scalar(
        select(ReferralInvite.id).where(ReferralInvite.email_hash == h, ReferralInvite.created_at > utcnow() - timedelta(days=90))
    )
    exists = await db.scalar(select(User.id).where(User.email == email))
    # The same answer whatever happened, so nobody can learn who is already a member.
    if recent or exists:
        return {"sent": True}
    db.add(ReferralInvite(referrer_id=p.user.id, email_hash=h))
    code = await engagement.referral_code(db, p.user)
    await db.commit()
    locale = p.user.locale
    out = [Outgoing(email, "referral_invite", locale, {"inviter": p.user.display_name, "link": mail.link(f"/sign-up?ref={code}", locale)})]
    await send_outgoing(out)
    return {"sent": True}


# ---------- public helpers ----------


@router.get("/engagement/status")
async def engagement_status(db: Db):
    """What is switched on, for the web app's menus and honest "not available" states."""
    return {
        "community": await is_enabled(db, "community"),
        "push": push.configured(),
        "newsletter": bool(await get_setting(db, "newsletter.enabled")) and await consent.marketing_ready(db),
        "marketing": await consent.marketing_ready(db),
        "referrals": bool(await get_setting(db, "referrals.enabled")),
    }
