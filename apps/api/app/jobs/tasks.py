import logging
import uuid
from datetime import timedelta

from sqlalchemy import delete, or_, select, update

from app.core.db import SessionLocal
from app.models import EmailLog, EmailToken, NotificationPreference, Role, Session, User, UserRole
from app.models.base import utcnow
from app.services import email as mail
from app.services.notifications import CHANNELS, Outgoing, notify, send_outgoing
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


async def send_email(ctx, *, to: str, subject: str, text: str, locale: str, log_id: str | None = None) -> None:
    try:
        await mail.deliver(to, subject, text, locale)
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
    email: bool = False,
) -> dict:
    """Fans an administrator's announcement out to every matching active, verified account, in batches."""
    sent = 0
    last: uuid.UUID | None = None
    async with SessionLocal() as db:
        email_on = email and bool(await get_setting(db, "notifications.email_enabled"))
    while True:
        async with SessionLocal() as db:
            stmt = audience(roles, locales).order_by(User.id).limit(500)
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
                prefs = {("announcements", ch): stored.get(u.id, {}).get(("announcements", ch), True) for ch in CHANNELS}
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


def audience(roles: list[str] | None, locales: list[str] | None):
    stmt = select(User).where(User.status == "active", User.email_verified_at.is_not(None))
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


FUNCTIONS = [send_email, send_announcement, cleanup_expired, expire_offers, reindex_search, refresh_geoip]
CRON = [("cleanup_expired", "17 3 * * *"), ("expire_offers", "4 * * * *"), ("refresh_geoip", "41 4 * * 2")]
