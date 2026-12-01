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
from app.services.permissions import role_permissions
from app.services.rbac import user_roles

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

    def can(self, perm: str) -> bool:
        return perm in self.permissions


async def principal(user: VerifiedUser, db: Db) -> Principal:
    roles = await user_roles(db, user.id)
    perms: set[str] = set()
    for r in roles:
        perms |= role_permissions(r.key, r.permissions)
    return Principal(user=user, permissions=perms, role_keys={r.key for r in roles})


def require(*perms: str):
    """Route dependency: the signed-in, verified account must hold every listed permission (through any of its roles)."""

    async def check(p: Annotated[Principal, Depends(principal)]) -> Principal:
        missing = [x for x in perms if not p.can(x)]
        if missing:
            raise forbidden(missing=missing)
        return p

    return Depends(check)


async def optional_principal(request: Request, db: Db) -> Principal | None:
    """The signed-in, active, verified account and its permissions, or None (for routes open to visitors)."""
    loaded = await load_session(request, db)
    if loaded is None:
        return None
    _, user = loaded
    if user.status != "active" or not user.is_verified:
        return None
    return await principal(user, db)


MaybePrincipal = Annotated[Principal | None, Depends(optional_principal)]
