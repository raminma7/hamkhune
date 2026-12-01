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


FUNCTIONS = [send_email, send_announcement, cleanup_expired]
CRON = [("cleanup_expired", "17 3 * * *")]
