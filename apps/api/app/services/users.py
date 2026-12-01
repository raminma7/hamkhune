from sqlalchemy.ext.asyncio import AsyncSession

from app.models import City, Country, Region, User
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
        home_place=await home_place(db, user),
    )


async def home_place(db: AsyncSession, user: User) -> dict | None:
    """The person's saved country and city, as long as they are still public."""
    if user.home_country_id is None:
        return None
    country = await db.get(Country, user.home_country_id)
    if country is None or not country.enabled:
        return None
    out: dict = {"country": {"code": country.code, "name_en": country.name_en, "name_fa": country.name_fa}, "city": None}
    if user.home_city_id:
        city = await db.get(City, user.home_city_id)
        region = await db.get(Region, city.region_id) if city and city.region_id else None
        if city and city.enabled and city.country_id == country.id and (region is None or region.enabled):
            out["city"] = {"id": str(city.id), "slug": city.slug, "name_en": city.name_en, "name_fa": city.name_fa}
    return out
