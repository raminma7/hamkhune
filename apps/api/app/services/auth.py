from datetime import timedelta

from fastapi import Request, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import client_ip
from app.core.errors import ApiError
from app.core.security import hash_token, new_token, password_problem
from app.models import EmailToken, Session, User
from app.models.base import utcnow

TTL = {
    "verify": lambda s: timedelta(hours=s.verify_token_ttl_hours),
    "reset": lambda s: timedelta(minutes=s.reset_token_ttl_minutes),
    "email_change": lambda s: timedelta(hours=s.email_change_ttl_hours),
}


def check_password(password: str, field: str = "password") -> None:
    problem = password_problem(password)
    if problem:
        raise ApiError(422, "weak_password", "Choose a stronger password.", field=field, reason=problem)


async def issue_email_token(db: AsyncSession, user: User, purpose: str, new_email: str | None = None) -> str:
    """A fresh single-use link; earlier open links of the same purpose stop working."""
    await db.execute(
        update(EmailToken)
        .where(EmailToken.user_id == user.id, EmailToken.purpose == purpose, EmailToken.used_at.is_(None))
        .values(used_at=utcnow())
    )
    token = new_token()
    db.add(
        EmailToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=hash_token(token),
            new_email=new_email,
            expires_at=utcnow() + TTL[purpose](get_settings()),
        )
    )
    return token


async def consume_email_token(db: AsyncSession, token: str, purpose: str) -> EmailToken:
    row = (
        await db.execute(
            select(EmailToken).where(EmailToken.token_hash == hash_token(token), EmailToken.purpose == purpose).with_for_update()
        )
    ).scalar_one_or_none()
    if row is None or row.used_at is not None:
        raise ApiError(400, "invalid_token", "This link is invalid or has already been used.")
    if row.expires_at <= utcnow():
        raise ApiError(400, "expired_token", "This link has expired. Ask for a new one.")
    row.used_at = utcnow()
    return row


def set_session_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        s.session_cookie,
        token,
        max_age=s.session_ttl_hours * 3600,
        httponly=True,
        secure=s.session_cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(s.session_cookie, path="/", httponly=True, secure=s.session_cookie_secure, samesite="lax")


async def start_session(db: AsyncSession, request: Request, response: Response, user: User) -> Session:
    token = new_token()
    sess = Session(
        user_id=user.id,
        token_hash=hash_token(token),
        ip=client_ip(request),
        user_agent=(request.headers.get("user-agent") or "")[:400],
        expires_at=utcnow() + timedelta(hours=get_settings().session_ttl_hours),
    )
    db.add(sess)
    await db.flush()
    user.last_login_at = utcnow()
    set_session_cookie(response, token)
    return sess


async def revoke_sessions(db: AsyncSession, user_id, *, keep=None) -> int:
    q = update(Session).where(Session.user_id == user_id, Session.revoked_at.is_(None))
    if keep is not None:
        q = q.where(Session.id != keep)
    res = await db.execute(q.values(revoked_at=utcnow()))
    return res.rowcount
