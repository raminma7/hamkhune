import logging
import uuid
from datetime import timedelta

from sqlalchemy import any_, delete, func, or_, select, update

from app.core.db import SessionLocal
from app.models import EmailLog, EmailToken, NotificationPreference, Role, Session, User, UserRole
from app.models.base import utcnow
from app.services import email as mail
from app.services.notifications import CATEGORY_BY_KEY, CHANNELS, Outgoing, default_for, notify, send_outgoing
from app.services.registry import get_setting

log = logging.getLogger("hamkhuneh.jobs")


async def _log_result(log_id: str | None, *, error: str | None) -> None:
    if not log_id:
        return
    async with SessionLocal() as db:
        values = {"attempts": EmailLog.attempts + 1}
        if error is None:
            values |= {"status": "sent", "sent_at": utcnow(), "last_error": None}
        else:
            values |= {"status": "failed", "last_error": error[:500]}
        await db.execute(update(EmailLog).where(EmailLog.id == uuid.UUID(log_id)).values(**values))
        await db.commit()


async def send_email(
    ctx,
    *,
    to: str,
    subject: str,
    text: str,
    locale: str,
    log_id: str | None = None,
    headers: dict | None = None,
    stream: str = "transactional",
) -> None:
    try:
        await mail.deliver(to, subject, text, locale, headers, stream)
    except Exception as e:
        await _log_result(log_id, error=f"{type(e).__name__}: {e}")
        raise
    await _log_result(log_id, error=None)


async def send_announcement(
    ctx,
    *,
    title_en: str,
    title_fa: str,
    body_en: str,
    body_fa: str,
    roles: list[str] | None = None,
    locales: list[str] | None = None,
    country_id: str | None = None,
    city_id: str | None = None,
    email: bool = False,
) -> dict:
    """Fans an administrator's announcement out to every matching active, verified account, in batches."""
    cat = CATEGORY_BY_KEY["announcements"]
    sent = 0
    last: uuid.UUID | None = None
    async with SessionLocal() as db:
        email_on = email and bool(await get_setting(db, "notifications.email_enabled"))
    while True:
        async with SessionLocal() as db:
            stmt = audience(roles, locales, country_id, city_id).order_by(User.id).limit(500)
            if last is not None:
                stmt = stmt.where(User.id > last)
            users = list((await db.execute(stmt)).scalars())
            if not users:
                break
            last = users[-1].id
            prefs_rows = (
                await db.execute(
                    select(NotificationPreference).where(
                        NotificationPreference.user_id.in_([u.id for u in users]), NotificationPreference.category == "announcements"
                    )
                )
            ).scalars()
            stored: dict[uuid.UUID, dict] = {}
            for p in prefs_rows:
                stored.setdefault(p.user_id, {})[("announcements", p.channel)] = p.enabled
            out: list[Outgoing] = []
            for u in users:
                prefs = {("announcements", ch): stored.get(u.id, {}).get(("announcements", ch), default_for(cat, ch)) for ch in CHANNELS}
                fa = u.locale == "fa"
                out += await notify(
                    db,
                    u,
                    "admin.announcement",
                    prefs=prefs,
                    email_on=email_on,
                    email_params={"title": title_fa if fa else title_en, "body": body_fa if fa else body_en},
                    title_en=title_en,
                    title_fa=title_fa,
                    body_en=body_en,
                    body_fa=body_fa,
                )
            await db.commit()
            if email_on:
                await send_outgoing(out)
            sent += len(users)
    return {"recipients": sent}


def audience(roles: list[str] | None, locales: list[str] | None, country_id=None, city_id=None):
    """Active, verified accounts with these roles and languages; with a place, those who saved or chose it."""
    from app.models import City, MemberSettings

    stmt = select(User).where(User.status == "active", User.email_verified_at.is_not(None))
    if city_id:
        cid = uuid.UUID(str(city_id))
        chose = select(MemberSettings.user_id).where(cid == any_(MemberSettings.city_ids))
        stmt = stmt.where(or_(User.home_city_id == cid, User.id.in_(chose)))
    elif country_id:
        nid = uuid.UUID(str(country_id))
        chose = select(MemberSettings.user_id).where(
            or_(
                nid == any_(MemberSettings.country_ids),
                MemberSettings.city_ids.overlap(select(func.array_agg(City.id)).where(City.country_id == nid).scalar_subquery()),
            )
        )
        stmt = stmt.where(or_(User.home_country_id == nid, User.id.in_(chose)))
    if roles:
        stmt = stmt.where(User.id.in_(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id).where(Role.key.in_(roles))))
    if locales:
        stmt = stmt.where(User.locale.in_(locales))
    return stmt


async def cleanup_expired(ctx) -> dict:
    """Removes sessions and email links that can no longer be used (kept a week for the account's session list)."""
    cutoff = utcnow() - timedelta(days=7)
    async with SessionLocal() as db:
        s = await db.execute(delete(Session).where(or_(Session.expires_at < cutoff, Session.revoked_at < cutoff)))
        t = await db.execute(delete(EmailToken).where(or_(EmailToken.expires_at < cutoff, EmailToken.used_at < cutoff)))
        await db.commit()
    return {"sessions": s.rowcount, "tokens": t.rowcount}


async def expire_offers(ctx) -> dict:
    """Archives offers whose end date has passed (they already stopped showing at that moment) and refreshes their
    businesses' search documents."""
    import app.services.reviews  # noqa: F401 - registers the directory kinds
    from app.models import ModerationEvent, Offer
    from app.services.directory import reindex_business

    async with SessionLocal() as db:
        offers = list((await db.execute(select(Offer).where(Offer.status == "published", Offer.ends_at <= utcnow()).limit(1000))).scalars())
        for o in offers:
            o.status, o.status_changed_at = "archived", utcnow()
            db.add(ModerationEvent(target_type="offer", target_id=str(o.id), from_status="published", to_status="archived", note="expired"))
        for bid in {o.business_id for o in offers}:
            await reindex_business(db, bid)
        await db.commit()
    return {"expired": len(offers)}


async def reindex_search(ctx, *, actor_id: str | None = None) -> dict:
    """Rebuilds the whole search index from the source rows (the administrators' "Rebuild search index")."""
    import app.services.events  # noqa: F401 - registers the event kinds
    import app.services.reviews  # noqa: F401
    from app.services.audit import audit
    from app.services.search import reindex

    async with SessionLocal() as db:
        counts = await reindex(db)
        audit(db, "search.reindexed", actor_id=uuid.UUID(actor_id) if actor_id else None, target_type="search", documents=counts)
        await db.commit()
    return counts


async def refresh_geoip(ctx) -> dict:
    """Downloads the newest GeoLite2 database when HK_MAXMIND_ACCOUNT_ID and HK_MAXMIND_LICENSE_KEY are set (MaxMind's
    licence asks for updates within 30 days), checks it, and swaps it in. Does nothing otherwise."""
    from app.core.config import get_settings
    from app.services import geoip

    s = get_settings()
    if not (s.maxmind_account_id and s.maxmind_license_key and s.geoip_db):
        return {"skipped": True}
    path = await geoip.download_update(s)
    geoip.reload()
    return {"updated": path}


async def _fan_out(event_id: str, audience, kind: str, *, link_of, params_of) -> int:
    """Tells every account in `audience` (a select of user ids) about an event, in batches, respecting each
    person's preferences for the "events" category."""
    import app.services.events  # noqa: F401 - registers the event kinds
    from app.models import Event

    sent = 0
    last: uuid.UUID | None = None
    while True:
        async with SessionLocal() as db:
            e = await db.get(Event, uuid.UUID(event_id))
            if e is None:
                return sent
            stmt = (
                select(User)
                .where(User.id.in_(audience), User.status == "active", User.email_verified_at.is_not(None))
                .order_by(User.id)
                .limit(500)
            )
            if last is not None:
                stmt = stmt.where(User.id > last)
            users = list((await db.execute(stmt)).scalars())
            if not users:
                break
            last = users[-1].id
            email_on = bool(await get_setting(db, "notifications.email_enabled"))
            out: list[Outgoing] = []
            for u in users:
                out += await notify(
                    db,
                    u,
                    kind,
                    link=link_of(e),
                    email_on=email_on,
                    email_params=params_of(e, u, email=True),
                    **params_of(e, u, email=False),
                )
            await db.commit()
            await send_outgoing(out)
            sent += len(users)
    return sent


async def notify_followers(ctx, *, event_id: str) -> dict:
    """Tells the organizer's followers about an event published for the first time."""
    from app.models import Event, Organizer, OrganizerFollow
    from app.services.events import event_public, when_text

    async with SessionLocal() as db:
        e = await db.get(Event, uuid.UUID(event_id))
        if e is None or not await event_public(db, e):
            return {"recipients": 0}
        o = await db.get(Organizer, e.organizer_id)
        name = o.name
    audience = select(OrganizerFollow.user_id).where(OrganizerFollow.organizer_id == e.organizer_id)

    def params(ev, u, *, email: bool) -> dict:
        if email:
            return {"organizer": name, "event": ev.title, "when": when_text(ev, u.locale)}
        return {"organizer": name, "event": ev.title, "starts_at": ev.starts_at.isoformat() if ev.starts_at else None, "tz": ev.timezone}

    n = await _fan_out(event_id, audience, "event.followed_published", link_of=lambda ev: f"/events/{ev.slug}", params_of=params)
    return {"recipients": n}


async def notify_savers(ctx, *, event_id: str, change: str) -> dict:
    """Tells everyone who saved an event that it was rescheduled, postponed, cancelled or restored."""
    from app.models import EventSave
    from app.services.events import when_text

    audience = select(EventSave.user_id).where(EventSave.event_id == uuid.UUID(event_id))

    def params(ev, u, *, email: bool) -> dict:
        note = ev.status_note_fa if u.locale == "fa" else ev.status_note_en
        base = {"event": ev.title, "change": change, "note": note or ev.status_note_en or ev.status_note_fa}
        if email:
            return base | {"when": when_text(ev, u.locale)}
        return base | {"starts_at": ev.starts_at.isoformat() if ev.starts_at else None, "tz": ev.timezone}

    n = await _fan_out(event_id, audience, "event.saved_changed", link_of=lambda ev: f"/events/{ev.slug}", params_of=params)
    return {"recipients": n}


async def archive_past_events(ctx) -> dict:
    """Moves events that have ended to "past": out of search and upcoming lists, never deleted."""
    import app.services.reviews  # noqa: F401
    from app.services.events import archive_past

    async with SessionLocal() as db:
        n = await archive_past(db)
        await db.commit()
    return {"archived": n}


async def purge_trust_data(ctx) -> dict:
    """Deletes hashed network events and text fingerprints older than `trust.retention_days`."""
    from app.services.trust import purge

    async with SessionLocal() as db:
        n = await purge(db)
        await db.commit()
    return {"deleted": n}


async def billing_expire(ctx) -> dict:
    """Ends grace periods, administrators' grants and canceled plans whose time is up (back to the free plan)."""
    from app.services import billing, promotions  # noqa: F401 - registers the campaign moderation adapter

    async with SessionLocal() as db:
        out = await billing.run_expiry(db)
        await db.commit()
    await send_outgoing(out)
    return {"notices": len(out)}


async def campaigns_tick(ctx) -> dict:
    """Starts and ends promotions (with notices), keeps event flags and moves impression and click counters."""
    from app.services import promotions

    async with SessionLocal() as db:
        out = await promotions.tick(db)
        await db.commit()
    await send_outgoing(out)
    return {"notices": len(out)}


async def billing_renewal_notices(ctx) -> dict:
    from app.services import billing

    async with SessionLocal() as db:
        out = await billing.renewal_notices(db)
        await db.commit()
    await send_outgoing(out)
    return {"notices": len(out)}


async def billing_reconcile(ctx) -> dict:
    """Compares the payment provider's recent charges with our payment records."""
    from app.services import billing
    from app.services.payments import provider

    if not provider().configured:
        return {"skipped": True}
    async with SessionLocal() as db:
        n = await billing.reconcile(db)
        await db.commit()
    return {"found": n}


async def ticketing_holds(ctx) -> dict:
    """Releases ticket holds whose checkout time is up."""
    from app.services import ticketing

    async with SessionLocal() as db:
        n = await ticketing.expire_holds(db)
        await db.commit()
    return {"released": n}


async def ticketing_payouts(ctx) -> dict:
    """Schedules organizers' payouts for ended events and sends those whose day has come."""
    from app.services import ticketing
    from app.services.payments import provider

    if not provider().connect_ready:
        return {"skipped": True}
    async with SessionLocal() as db:
        n = await ticketing.run_payouts(db)
        await db.commit()
    return {"processed": n}


async def ticket_holders_changed(ctx, *, event_id: str, change: str) -> dict:
    """Tells ticket holders that their event changed; a cancelled event also refunds every order in full."""
    import uuid

    from app.models import Event
    from app.services import ticketing

    async with SessionLocal() as db:
        e = await db.get(Event, uuid.UUID(event_id))
        if e is None:
            return {"skipped": True}
        out = await ticketing.tell_holders(db, e, change)
        if change == "cancelled":
            out += await ticketing.cancel_event(db, e)
        await db.commit()
    await send_outgoing(out)
    return {"notices": len(out)}


# ---------- Phase 8: engagement, community, newsletter, push ----------


async def send_push(ctx, *, user_id: str, kind: str, locale: str, params: dict, link: str | None = None) -> dict:
    """Sends one notification to each of the member's browsers. A subscription the push service says is gone (404/410)
    is removed; one that keeps failing (5 times) too."""
    from app.models import PushSubscription
    from app.services import push

    if not push.configured():
        return {"skipped": True}
    title, body = push.render(kind, params or {}, locale)
    payload = {"title": title, "body": body, "link": f"/{locale}{link}" if link else f"/{locale}/account/notifications", "kind": kind}
    sent = 0
    async with SessionLocal() as db:
        subs = list((await db.execute(select(PushSubscription).where(PushSubscription.user_id == uuid.UUID(user_id)))).scalars())
        for s in subs:
            try:
                status = await push.deliver(s.endpoint, s.p256dh, s.auth, payload)
            except Exception as e:  # one browser's failure must not stop the others
                log.warning("push failed: %s", type(e).__name__)
                status = 0
            if status in (404, 410):
                await db.delete(s)
            elif 200 <= status < 300:
                s.failures, s.last_sent_at = 0, utcnow()
                sent += 1
            else:
                s.failures += 1
                if s.failures >= 5:
                    await db.delete(s)
        await db.commit()
    return {"sent": sent}


async def send_reminders(ctx) -> dict:
    """Event reminders (a day before; a week before for savers who asked). Every 15 minutes; never twice."""
    import app.services.events  # noqa: F401 - registers the event kinds
    from app.services import engagement

    async with SessionLocal() as db:
        out = await engagement.send_reminders(db)
        await db.commit()
    await send_outgoing(out)
    return {"notices": len(out)}


async def local_notices(ctx) -> dict:
    """ "New events in your city", once a day at the digest hour in each city's time."""
    from app.services import engagement

    async with SessionLocal() as db:
        out = await engagement.local_notices(db)
        await db.commit()
    await send_outgoing(out)
    return {"notices": len(out)}


async def send_digests(ctx) -> dict:
    """Daily and weekly summaries, at the digest hour in each member's time."""
    from app.services import engagement

    async with SessionLocal() as db:
        out = await engagement.send_digests(db)
        await db.commit()
    await send_outgoing(out)
    return {"sent": len(out)}


async def newsletter_tick(ctx) -> dict:
    """Builds and sends the weekly newsletter editions due this hour (each place in its own time)."""
    from app.services import newsletter

    async with SessionLocal() as db:
        out = await newsletter.tick(db)
        await db.commit()
    await send_outgoing(out)
    return {"sent": len(out)}


async def purge_history(ctx) -> dict:
    """Deletes viewing history older than `engagement.history_days`, and digest items and delivery markers that have
    done their job."""
    from app.services import engagement

    async with SessionLocal() as db:
        n = await engagement.purge_history(db)
        await db.commit()
    return {"deleted": n}


async def analytics_flush(ctx) -> dict:
    """Moves buffered analytics counts (searches, search impressions and clicks, search terms) from Redis to the
    database. Each count moves once."""
    from app.services import analytics

    async with SessionLocal() as db:
        n = await analytics.flush(db)
    return {"moved": n}


async def analytics_rollup(ctx, *, day_from: str | None = None, day_to: str | None = None) -> dict:
    """Recomputes the platform facts of a range of days (default: the last three days, platform zone). Idempotent:
    every fact of those days is deleted and computed again from the source tables."""
    from datetime import date

    from app.services import analytics
    from app.services import analytics_rollup as ar

    async with SessionLocal() as db:
        today = await analytics.platform_today(db)
        d1 = date.fromisoformat(day_to) if day_to else today
        d0 = date.fromisoformat(day_from) if day_from else d1 - timedelta(days=2)
        out = await ar.rollup(db, d0, d1)
        await db.commit()
    return out


async def analytics_purge(ctx) -> dict:
    """Folds daily analytics rows older than analytics.daily_retention_days into monthly totals and deletes old search
    terms."""
    from app.services import analytics
    from app.services import analytics_rollup as ar

    async with SessionLocal() as db:
        out = await ar.purge(db, await analytics.platform_today(db))
        await db.commit()
    return out


async def notify_business_followers(ctx, *, business_id: str, kind: str, change: str | None = None, offer_id: str | None = None) -> dict:
    """Tells a business's followers about a new offer or a change (closed, open again)."""
    import app.services.reviews  # noqa: F401 - registers the directory kinds
    from app.services import engagement

    n = await engagement.business_followers_notice(business_id, kind, change=change, offer_id=offer_id)
    return {"recipients": n}


async def group_announcement(ctx, *, post_id: str) -> dict:
    """Tells a group's members about a new announcement (once each)."""
    from app.models import CommunityGroup, GroupMember, GroupPost
    from app.services import community
    from app.services.engagement import fan_out

    async with SessionLocal() as db:
        post = await db.get(GroupPost, uuid.UUID(post_id))
        g = await db.get(CommunityGroup, post.group_id) if post else None
        if post is None or g is None or g.status != "published" or not community.post_visible(post):
            return {"recipients": 0}
        group_id, slug, name, title, author = g.id, g.slug, g.name, post.title, post.author_id
    audience = select(GroupMember.user_id).where(
        GroupMember.group_id == group_id, GroupMember.status == "active", GroupMember.user_id != author
    )
    n = await fan_out(
        audience, "group.announcement", link=f"/groups/{slug}/posts/{post_id}", marker=f"gann:{post_id}", group=name, post=title
    )
    return {"recipients": n}


FUNCTIONS = [
    analytics_flush,
    analytics_rollup,
    analytics_purge,
    send_push,
    send_reminders,
    local_notices,
    send_digests,
    newsletter_tick,
    purge_history,
    notify_business_followers,
    group_announcement,
    ticketing_holds,
    ticketing_payouts,
    ticket_holders_changed,
    billing_expire,
    campaigns_tick,
    billing_renewal_notices,
    billing_reconcile,
    purge_trust_data,
    send_email,
    send_announcement,
    cleanup_expired,
    expire_offers,
    reindex_search,
    refresh_geoip,
    notify_followers,
    notify_savers,
    archive_past_events,
]
CRON = [
    ("cleanup_expired", "17 3 * * *"),
    ("expire_offers", "4 * * * *"),
    ("archive_past_events", "9 * * * *"),
    ("refresh_geoip", "41 4 * * 2"),
    ("purge_trust_data", "23 3 * * *"),
    ("billing_expire", "13 * * * *"),
    ("campaigns_tick", "2 * * * *"),
    ("billing_renewal_notices", "37 9 * * *"),
    ("billing_reconcile", "51 4 * * *"),
    ("ticketing_holds", "*/10 * * * *"),
    ("send_reminders", "*/15 * * * *"),
    ("local_notices", "7 * * * *"),
    ("send_digests", "11 * * * *"),
    ("newsletter_tick", "3 * * * *"),
    ("purge_history", "47 3 * * *"),
    ("ticketing_payouts", "29 6 * * *"),
    ("analytics_flush", "*/10 * * * *"),
    ("analytics_rollup", "19 * * * *"),
    ("analytics_purge", "33 2 * * *"),
]
