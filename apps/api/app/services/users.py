from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.schemas import RoleRef, UserOut
from app.services.permissions import role_permissions
from app.services.rbac import user_roles


async def user_out(db: AsyncSession, user: User) -> UserOut:
    roles = await user_roles(db, user.id)
    perms: set[str] = set()
    for r in roles:
        perms |= role_permissions(r.key, r.permissions)
    return UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        locale=user.locale if user.locale in ("fa", "en") else "en",
        status=user.status,
        is_verified=user.is_verified,
        created_at=user.created_at,
        roles=[RoleRef(id=r.id, key=r.key, name_en=r.name_en, name_fa=r.name_fa, is_system=r.is_system) for r in roles],
        permissions=sorted(perms),
    )
