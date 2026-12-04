import ipaddress
from dataclasses import dataclass
from datetime import timedelta
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import ApiError, forbidden
from app.core.security import hash_token
from app.models import Session, User
from app.models.base import utcnow
from app.services.permissions import ADMIN_PERMISSIONS
from app.services.rbac import effective_permissions

Db = Annotated[AsyncSession, Depends(get_db)]


@lru_cache(maxsize=8)
def _networks(cidrs: tuple[str, ...]):
    return tuple(ipaddress.ip_network(c.strip(), strict=False) for c in cidrs if c.strip())


def _address(value: str):
    v = value.strip().strip('"')
    if v.startswith("["):
        v = v[1 : v.find("]")] if "]" in v else ""
    elif v.count(":") == 1:
        v = v.split(":", 1)[0]
    try:
        addr = ipaddress.ip_address(v)
    except ValueError:
        return None
    return (addr.ipv4_mapped or addr) if isinstance(addr, ipaddress.IPv6Address) else addr


def client_ip(request: Request) -> str | None:
    """The caller's address for rate limits and the audit log. X-Forwarded-For is believed only from a trusted proxy,
    and then the right-most hop that isn't one is the client (anything to its left can be forged)."""
    peer = request.client.host if request.client else None
    if peer is None:
        return None
    nets = _networks(tuple(get_settings().trusted_proxies))
    peer_addr = _address(peer)
    if peer_addr is None or not any(peer_addr in n for n in nets):
        return peer
    fwd = ",".join(request.headers.getlist("x-forwarded-for"))
    ip = str(peer_addr)
    for hop in reversed([h for h in fwd.split(",") if h.strip()]):
        addr = _address(hop)
        if addr is None:
            break
        ip = str(addr)
        if not any(addr in n for n in nets):
            return ip
    return ip


async def load_session(request: Request, db: AsyncSession) -> tuple[Session, User] | None:
    token = request.cookies.get(get_settings().session_cookie)
    if not token:
        return None
    sess = (await db.execute(select(Session).where(Session.token_hash == hash_token(token)))).scalar_one_or_none()
    now = utcnow()
    if sess is None or sess.revoked_at is not None or sess.expires_at <= now:
        return None
    user = await db.get(User, sess.user_id)
    if user is None:
        return None
    if now - sess.last_seen_at > timedelta(minutes=5):
        sess.last_seen_at = now
        await db.commit()
    if user.status == "active" and user.is_verified:
        from app.services.analytics import note_activity  # noqa: PLC0415 - analytics imports modules that import this

        await note_activity(request, user, sess)
    return sess, user


async def session_user(request: Request, db: Db) -> tuple[Session, User]:
    loaded = await load_session(request, db)
    if loaded is None:
        raise ApiError(401, "unauthenticated", "Sign in to continue.")
    sess, user = loaded
    if user.status != "active":
        raise ApiError(403, "account_suspended", "This account is suspended.")
    return sess, user


async def current_user(pair: Annotated[tuple[Session, User], Depends(session_user)]) -> User:
    return pair[1]


async def verified_user(user: Annotated[User, Depends(current_user)]) -> User:
    if not user.is_verified:
        raise ApiError(403, "email_not_verified", "Confirm your email address to continue.")
    return user


CurrentSession = Annotated[tuple[Session, User], Depends(session_user)]
CurrentUser = Annotated[User, Depends(current_user)]
VerifiedUser = Annotated[User, Depends(verified_user)]


@dataclass
class Principal:
    user: User
    permissions: set[str]
    role_keys: set[str]
    session: Session | None = None
    # The account is an administrator but this session hasn't confirmed an emailed code yet: its administrative
    # permissions are held back until it does (app/services/mfa.py).
    mfa_pending: bool = False

    def can(self, perm: str) -> bool:
        return perm in self.permissions


async def permissions_of(db: AsyncSession, user: User, sess: Session | None) -> tuple[set[str], set[str], bool]:
    perms, roles, pending = await effective_permissions(db, user, sess)
    return perms, {r.key for r in roles}, pending


async def principal(pair: CurrentSession, db: Db) -> Principal:
    sess, user = pair
    if not user.is_verified:
        raise ApiError(403, "email_not_verified", "Confirm your email address to continue.")
    perms, keys, pending = await permissions_of(db, user, sess)
    return Principal(user=user, permissions=perms, role_keys=keys, session=sess, mfa_pending=pending)


def require(*perms: str):
    """Route dependency: the signed-in, verified account must hold every listed permission (through any of its roles).
    An administrator whose session hasn't confirmed its emailed code gets `mfa_required` for administrative ones."""

    async def check(p: Annotated[Principal, Depends(principal)]) -> Principal:
        missing = [x for x in perms if not p.can(x)]
        if missing:
            if p.mfa_pending and any(x in ADMIN_PERMISSIONS for x in missing):
                raise ApiError(403, "mfa_required", "Enter the code we emailed you to continue.")
            raise forbidden(missing=missing)
        return p

    return Depends(check)


def require_fresh(*perms: str):
    """Like `require`, for the most sensitive actions: the session must also have confirmed an emailed code in the
    last few minutes ("step-up"), else 403 `step_up_required`."""
    from app.services.mfa import is_fresh  # noqa: PLC0415 - mfa imports services that import this module

    inner = require(*perms).dependency

    async def check(p: Annotated[Principal, Depends(inner)]) -> Principal:
        if p.session is None or not is_fresh(p.session):
            raise ApiError(403, "step_up_required", "Confirm it's you with a new code.")
        return p

    return Depends(check)


async def optional_principal(request: Request, db: Db) -> Principal | None:
    """The signed-in, active, verified account and its permissions, or None (for routes open to visitors)."""
    loaded = await load_session(request, db)
    if loaded is None:
        return None
    sess, user = loaded
    if user.status != "active" or not user.is_verified:
        return None
    perms, keys, pending = await permissions_of(db, user, sess)
    return Principal(user=user, permissions=perms, role_keys=keys, session=sess, mfa_pending=pending)


MaybePrincipal = Annotated[Principal | None, Depends(optional_principal)]
