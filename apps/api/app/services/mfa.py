"""Two-step sign-in for administrators (owner's choice: an emailed six-digit code).

An account that holds `admin.access` signs in with its password as before, but the new session carries no
administrative permission until the code emailed to the account's address is entered (`sessions.mfa_at`). The most
sensitive actions ask for a fresh code when the last one is older than STEP_UP_MINUTES ("step-up"). Codes are stored
as hashes, belong to one session, expire after CODE_MINUTES and allow MAX_ATTEMPTS tries.
"""

import hmac
import secrets
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit
from app.core.errors import ApiError
from app.core.security import hash_token
from app.models import LoginCode, Session, User
from app.models.base import utcnow
from app.services import email as mail
from app.services import trust
from app.services.audit import audit

CODE_MINUTES = 10
MAX_ATTEMPTS = 5
STEP_UP_MINUTES = 15
SEND_RULE = "5/900"  # codes per account per 15 minutes
PURPOSES = ("sign_in", "step_up")


def _hash(session_id, code: str) -> str:
    return hash_token(f"{session_id}:{code}")


def is_fresh(sess: Session, minutes: int = STEP_UP_MINUTES) -> bool:
    return sess.mfa_at is not None and utcnow() - sess.mfa_at <= timedelta(minutes=minutes)


async def issue(db: AsyncSession, user: User, sess: Session, purpose: str, ip: str | None = None) -> str:
    """Creates a code for this session (older open ones stop working) and records it. Email it after the commit."""
    if purpose not in PURPOSES:
        raise ApiError(422, "invalid_input", "Unknown purpose.", field="purpose")
    await ratelimit.hit(f"mfa:send:{user.id}", SEND_RULE)
    now = utcnow()
    await db.execute(update(LoginCode).where(LoginCode.session_id == sess.id, LoginCode.consumed_at.is_(None)).values(consumed_at=now))
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.add(
        LoginCode(
            user_id=user.id,
            session_id=sess.id,
            purpose=purpose,
            code_hash=_hash(sess.id, code),
            expires_at=now + timedelta(minutes=CODE_MINUTES),
        )
    )
    audit(db, "auth.mfa_sent", actor_id=user.id, target_type="user", target_id=user.id, ip=ip, purpose=purpose)
    return code


async def send(user: User, code: str, purpose: str) -> None:
    await mail.send(user.email, "admin_code", user.locale, name=user.display_name, code=code, minutes=CODE_MINUTES, purpose=purpose)


async def verify(db: AsyncSession, user: User, sess: Session, code: str, purpose: str, ip: str | None = None) -> None:
    """Checks the newest open code of this session. On success the session is marked as confirmed now."""
    row = (
        await db.execute(
            select(LoginCode)
            .where(LoginCode.session_id == sess.id, LoginCode.purpose == purpose, LoginCode.consumed_at.is_(None))
            .order_by(LoginCode.created_at.desc())
            .limit(1)
            .with_for_update()
        )
    ).scalar_one_or_none()
    now = utcnow()
    if row is None:
        raise ApiError(400, "code_not_found", "Ask for a new code.")
    if row.expires_at <= now:
        row.consumed_at = now
        await db.commit()
        raise ApiError(400, "code_expired", "This code has expired. Ask for a new one.")
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    if not hmac.compare_digest(row.code_hash, _hash(sess.id, code)):
        row.attempts += 1
        if row.attempts >= MAX_ATTEMPTS:
            row.consumed_at = now
        audit(db, "auth.mfa_failed", actor_id=user.id, target_type="user", target_id=user.id, ip=ip, purpose=purpose)
        await trust.record_failure(db, user, "mfa_failed")
        await db.commit()
        raise ApiError(400, "invalid_code", "That code isn't right.", attempts_left=max(MAX_ATTEMPTS - row.attempts, 0))
    row.consumed_at = now
    sess.mfa_at = now
    audit(db, "auth.mfa_verified", actor_id=user.id, target_type="user", target_id=user.id, ip=ip, purpose=purpose)
