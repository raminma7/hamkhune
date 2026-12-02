import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Role, Session, User, UserRole
from app.services.permissions import ADMIN_PERMISSIONS, MEMBER, role_permissions


async def user_roles(db: AsyncSession, user_id: uuid.UUID) -> list[Role]:
    q = (
        select(Role)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id)
        .order_by(Role.is_system.desc(), Role.key)
    )
    return list((await db.execute(q)).scalars())


async def effective_permissions(
    db: AsyncSession, user: User, sess: Session | None, *, confirmed: bool = False
) -> tuple[set[str], list[Role], bool]:
    """(permissions in effect for this session, roles, whether a sign-in code is still owed). An administrator's
    session holds no administrative permission until it has confirmed an emailed code (app/services/mfa.py)."""
    roles = await user_roles(db, user.id)
    perms: set[str] = set()
    for r in roles:
        perms |= role_permissions(r.key, r.permissions)
    pending = not confirmed and "admin.access" in perms and (sess is None or sess.mfa_at is None)
    if pending:
        perms -= ADMIN_PERMISSIONS
    return perms, roles, pending


async def user_permissions(db: AsyncSession, user_id: uuid.UUID) -> set[str]:
    perms: set[str] = set()
    for r in await user_roles(db, user_id):
        perms |= role_permissions(r.key, r.permissions)
    return perms


async def role_by_key(db: AsyncSession, key: str) -> Role | None:
    return (await db.execute(select(Role).where(Role.key == key))).scalar_one_or_none()


async def grant_default_roles(db: AsyncSession, user_id: uuid.UUID) -> None:
    member = await role_by_key(db, MEMBER)
    if member is not None:
        db.add(UserRole(user_id=user_id, role_id=member.id))
