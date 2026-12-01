import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Role, UserRole
from app.services.permissions import MEMBER, role_permissions


async def user_roles(db: AsyncSession, user_id: uuid.UUID) -> list[Role]:
    q = (
        select(Role)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id)
        .order_by(Role.is_system.desc(), Role.key)
    )
    return list((await db.execute(q)).scalars())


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
