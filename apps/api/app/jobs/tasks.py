import logging
from datetime import timedelta

from sqlalchemy import delete, or_

from app.core.db import SessionLocal
from app.models import EmailToken, Session
from app.models.base import utcnow
from app.services import email as mail

log = logging.getLogger("hamkhuneh.jobs")


async def send_email(ctx, *, to: str, subject: str, text: str, locale: str) -> None:
    await mail.deliver(to, subject, text, locale)


async def cleanup_expired(ctx) -> dict:
    """Removes sessions and email links that can no longer be used (kept a week for the account's session list)."""
    cutoff = utcnow() - timedelta(days=7)
    async with SessionLocal() as db:
        s = await db.execute(delete(Session).where(or_(Session.expires_at < cutoff, Session.revoked_at < cutoff)))
        t = await db.execute(delete(EmailToken).where(or_(EmailToken.expires_at < cutoff, EmailToken.used_at < cutoff)))
        await db.commit()
    return {"sessions": s.rowcount, "tokens": t.rowcount}


FUNCTIONS = [send_email, cleanup_expired]
CRON = [("cleanup_expired", "17 3 * * *")]
