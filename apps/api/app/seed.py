"""Brings the system roles up to date and, when HK_ADMIN_EMAIL and HK_ADMIN_PASSWORD are set, creates the first super
administrator. Safe to run on every start. Seeds no businesses, events, organizers, categories, collections, prices or other content.

    python -m app.seed
"""

import asyncio

from sqlalchemy import select

import app.services.events  # noqa: F401 - registers the events' searchable and moderated kinds
import app.services.reviews  # noqa: F401 - registers the directory's searchable and moderated kinds
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.security import hash_password, password_problem
from app.models import Role, User, UserRole
from app.models.base import utcnow
from app.services.homepage import sync_sections
from app.services.permissions import MEMBER, SUPER_ADMIN, SYSTEM_ROLES
from app.services.search import PLACE_KINDS, reindex


async def seed() -> None:
    s = get_settings()
    async with SessionLocal() as db:
        for sr in SYSTEM_ROLES:
            role = (await db.execute(select(Role).where(Role.key == sr.key))).scalar_one_or_none()
            if role is None:
                role = Role(key=sr.key)
                db.add(role)
            role.name_en, role.name_fa = sr.name_en, sr.name_fa
            role.description_en, role.description_fa = sr.description_en, sr.description_fa
            role.is_system = True
            role.permissions = list(sr.permissions)
        await sync_sections(db)
        await db.flush()
        # Places are few, so their search documents are rebuilt on every start (other kinds: the admin's
        # "Rebuild search index", or as they change).
        for kind in PLACE_KINDS:
            await reindex(db, kind)

        if s.admin_email and s.admin_password:
            problem = password_problem(s.admin_password)
            if problem:
                raise SystemExit(f"HK_ADMIN_PASSWORD is too weak ({problem}).")
            email = s.admin_email.lower()
            user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
            if user is None:
                user = User(
                    email=email,
                    password_hash=hash_password(s.admin_password),
                    display_name="Administrator",
                    locale="en",
                    email_verified_at=utcnow(),
                )
                db.add(user)
                await db.flush()
            have = set((await db.execute(select(Role.key).join(UserRole).where(UserRole.user_id == user.id))).scalars())
            for key in (MEMBER, SUPER_ADMIN):
                if key not in have:
                    rid = (await db.execute(select(Role.id).where(Role.key == key))).scalar_one()
                    db.add(UserRole(user_id=user.id, role_id=rid))
        await db.commit()


if __name__ == "__main__":
    asyncio.run(seed())
