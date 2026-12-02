"""Administration: users, roles and the activity log. Every route checks a catalogue permission on the server.

Anti-escalation rules:
- Nobody changes their own roles or suspends themselves.
- A role can only be granted, removed, created, edited or deleted by someone who holds every permission it grants.
- Only a super administrator grants or removes the super administrator role, or suspends someone who has it.
- The default Member role can't be removed.
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, Request
from sqlalchemy import Select, delete, func, or_, select
from sqlalchemy.orm import aliased

from app.core.deps import Db, Principal, client_ip, require, require_fresh
from app.core.errors import ApiError, forbidden, not_found
from app.models import (
    Appeal,
    AuditLog,
    BusinessClaim,
    BusinessDuplicate,
    ContentReport,
    OrganizerVerification,
    RiskSignal,
    Role,
    Session,
    User,
    UserRole,
)
from app.models.base import utcnow
from app.routers.common import like, page_bounds
from app.schemas import RoleIn, RolePatch, SuspendIn, UserOut, UserRolesIn
from app.services import moderation as mod
from app.services.audit import audit
from app.services.auth import revoke_sessions
from app.services.permissions import CATALOGUE, KEYS, MEMBER, SUPER_ADMIN, SYSTEM_BY_KEY, role_permissions
from app.services.privacy import mask_email, mask_ip
from app.services.rbac import user_permissions, user_roles
from app.services.users import user_out

router = APIRouter(prefix="/admin", tags=["admin"])


_like = like
_page = page_bounds


async def _target(db, user_id: uuid.UUID) -> User:
    u = await db.get(User, user_id)
    if u is None:
        raise not_found("User")
    return u


def _can_manage_role(p: Principal, role: Role) -> bool:
    if role.key == SUPER_ADMIN:
        return SUPER_ADMIN in p.role_keys
    return role_permissions(role.key, role.permissions) <= p.permissions


# ---------- overview ----------


@router.get("/overview")
async def overview(db: Db, p: Principal = require("admin.access")):
    total = await db.scalar(select(func.count(User.id)))
    verified = await db.scalar(select(func.count(User.id)).where(User.email_verified_at.is_not(None)))
    suspended = await db.scalar(select(func.count(User.id)).where(User.status == "suspended"))
    week = await db.scalar(select(func.count(User.id)).where(User.created_at > func.now() - func.make_interval(0, 0, 0, 7)))
    reports = await db.scalar(select(func.count(ContentReport.id)).where(ContentReport.status == "open"))
    by_type = {}
    for t, a in mod.MODERATABLE.items():
        by_type[t] = await db.scalar(select(func.count()).select_from(a.model).where(a.model.status == "pending"))
    claims = await db.scalar(select(func.count(BusinessClaim.id)).where(BusinessClaim.status == "pending"))
    verifications = await db.scalar(select(func.count(OrganizerVerification.id)).where(OrganizerVerification.status == "pending"))
    duplicates = await db.scalar(select(func.count(BusinessDuplicate.id)).where(BusinessDuplicate.status == "open"))
    appeals = await db.scalar(select(func.count(Appeal.id)).where(Appeal.status == "open"))
    signals = await db.scalar(select(func.count(RiskSignal.id)).where(RiskSignal.status == "open"))
    flagged = await db.scalar(select(func.count(User.id)).where(User.risk_flagged_at.is_not(None)))
    return {
        "users": total,
        "verified": verified,
        "suspended": suspended,
        "new_7d": week,
        "pending_moderation": sum(by_type.values()),
        "pending_by_type": by_type,
        "open_reports": reports,
        "pending_claims": claims,
        "pending_verifications": verifications,
        "open_duplicates": duplicates,
        "open_appeals": appeals,
        "open_signals": signals,
        "flagged_accounts": flagged,
    }


# ---------- users ----------


@router.get("/users")
async def list_users(
    db: Db,
    p: Principal = require("users.read"),
    q: Annotated[str | None, Query(max_length=200)] = None,
    status: Annotated[str | None, Query(pattern="^(active|suspended)$")] = None,
    role: Annotated[str | None, Query(max_length=64)] = None,
    verified: bool | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    stmt: Select = select(User)
    if q and q.strip():
        pat = _like(q.strip())
        stmt = stmt.where(or_(User.email.ilike(pat, escape="\\"), User.display_name.ilike(pat, escape="\\")))
    if status:
        stmt = stmt.where(User.status == status)
    if verified is not None:
        stmt = stmt.where(User.email_verified_at.is_not(None) if verified else User.email_verified_at.is_(None))
    if role:
        stmt = stmt.where(User.id.in_(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id).where(Role.key == role)))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = _page(page, size)
    users = (await db.execute(stmt.order_by(User.created_at.desc(), User.id).offset(off).limit(lim))).scalars().all()
    items = []
    for u in users:
        out = await user_out(db, u)
        items.append(
            out.model_dump(exclude={"permissions"})
            | {"email": mask_email(u.email), "last_login_at": u.last_login_at, "risk_flagged_at": u.risk_flagged_at}
        )
    return {"items": items, "total": total, "page": page, "size": size}


@router.get("/users/{user_id}")
async def get_user(user_id: uuid.UUID, db: Db, p: Principal = require("users.read")):
    u = await _target(db, user_id)
    out = await user_out(db, u)
    sessions = await db.scalar(
        select(func.count(Session.id)).where(Session.user_id == u.id, Session.revoked_at.is_(None), Session.expires_at > utcnow())
    )
    return masked(out).model_dump() | {
        "last_login_at": u.last_login_at,
        "suspended_reason": u.suspended_reason,
        "active_sessions": sessions,
        "risk_flagged_at": u.risk_flagged_at,
    }


def masked(out):
    """Administrators see addresses masked; holders of pii.reveal reveal one at a time (POST /admin/pii/reveal)."""
    out.email = mask_email(out.email)
    return out


async def _check_can_act_on(db, p: Principal, target: User) -> None:
    if target.id == p.user.id:
        raise forbidden("You can't do this to your own account.", code="self_action")
    target_keys = {r.key for r in await user_roles(db, target.id)}
    if SUPER_ADMIN in target_keys and SUPER_ADMIN not in p.role_keys:
        raise forbidden("Only a super administrator can do this.", code="higher_privileges")
    if not (await user_permissions(db, target.id)) <= p.permissions:
        raise forbidden("This account has permissions you don't have.", code="higher_privileges")


@router.post("/users/{user_id}/suspend", response_model=UserOut)
async def suspend_user(user_id: uuid.UUID, body: SuspendIn, request: Request, db: Db, p: Principal = require_fresh("users.suspend")):
    u = await _target(db, user_id)
    await _check_can_act_on(db, p, u)
    if u.status != "suspended":
        u.status = "suspended"
        u.suspended_reason = body.reason.strip()
        n = await revoke_sessions(db, u.id)
        audit(
            db,
            "admin.user_suspended",
            actor_id=p.user.id,
            target_type="user",
            target_id=u.id,
            ip=client_ip(request),
            reason=u.suspended_reason,
            signed_out=n,
        )
        await db.commit()
    return masked(await user_out(db, u))


@router.post("/users/{user_id}/reactivate", response_model=UserOut)
async def reactivate_user(user_id: uuid.UUID, request: Request, db: Db, p: Principal = require_fresh("users.suspend")):
    u = await _target(db, user_id)
    await _check_can_act_on(db, p, u)
    if u.status != "active":
        u.status = "active"
        u.suspended_reason = None
        audit(db, "admin.user_reactivated", actor_id=p.user.id, target_type="user", target_id=u.id, ip=client_ip(request))
        await db.commit()
    return masked(await user_out(db, u))


@router.put("/users/{user_id}/roles", response_model=UserOut)
async def set_user_roles(user_id: uuid.UUID, body: UserRolesIn, request: Request, db: Db, p: Principal = require_fresh("users.roles")):
    u = await _target(db, user_id)
    if u.id == p.user.id:
        raise forbidden("You can't change your own roles.", code="self_action")
    wanted_ids = set(body.role_ids)
    wanted = list((await db.execute(select(Role).where(Role.id.in_(wanted_ids)))).scalars()) if wanted_ids else []
    if len(wanted) != len(wanted_ids):
        raise ApiError(422, "unknown_role", "One of the roles doesn't exist.", field="role_ids")
    current = await user_roles(db, u.id)
    cur_ids = {r.id for r in current}
    added = [r for r in wanted if r.id not in cur_ids]
    removed = [r for r in current if r.id not in wanted_ids]
    if any(r.key == MEMBER for r in removed):
        raise ApiError(422, "member_required", "Every account keeps the Member role.", field="role_ids")
    for r in added + removed:
        if not _can_manage_role(p, r):
            raise forbidden("You can only grant or remove roles whose permissions you hold.", code="higher_privileges", role=r.key)
    if removed:
        await db.execute(delete(UserRole).where(UserRole.user_id == u.id, UserRole.role_id.in_([r.id for r in removed])))
    for r in added:
        db.add(UserRole(user_id=u.id, role_id=r.id, granted_by=p.user.id))
    if added or removed:
        audit(
            db,
            "admin.user_roles_changed",
            actor_id=p.user.id,
            target_type="user",
            target_id=u.id,
            ip=client_ip(request),
            added=[r.key for r in added],
            removed=[r.key for r in removed],
        )
    await db.commit()
    return masked(await user_out(db, u))


# ---------- roles and permissions ----------


@router.get("/permissions")
async def permissions(p: Principal = require("admin.access")):
    return [{"key": x.key, "group": x.group, "sensitive": x.sensitive} for x in CATALOGUE]


def _role_dict(r: Role, users: int) -> dict:
    return {
        "id": r.id,
        "key": r.key,
        "name_en": r.name_en,
        "name_fa": r.name_fa,
        "description_en": r.description_en,
        "description_fa": r.description_fa,
        "is_system": r.is_system,
        "all_permissions": bool(SYSTEM_BY_KEY.get(r.key) and SYSTEM_BY_KEY[r.key].all_permissions),
        "is_default": bool(SYSTEM_BY_KEY.get(r.key) and SYSTEM_BY_KEY[r.key].default),
        "permissions": sorted(role_permissions(r.key, r.permissions)),
        "users": users,
    }


@router.get("/roles")
async def list_roles(db: Db, p: Principal = require("admin.access")):
    counts = dict((await db.execute(select(UserRole.role_id, func.count()).group_by(UserRole.role_id))).all())
    roles = (await db.execute(select(Role).order_by(Role.is_system.desc(), Role.created_at, Role.key))).scalars()
    return [_role_dict(r, counts.get(r.id, 0)) for r in roles]


def _check_perms(p: Principal, perms: list[str]) -> list[str]:
    unknown = [x for x in perms if x not in KEYS]
    if unknown:
        raise ApiError(422, "unknown_permission", "Unknown permission.", field="permissions", permissions=unknown)
    missing = [x for x in perms if x not in p.permissions]
    if missing:
        raise forbidden("You can only give permissions you hold.", code="higher_privileges", missing=missing)
    return sorted(set(perms))


@router.post("/roles", status_code=201)
async def create_role(body: RoleIn, request: Request, db: Db, p: Principal = require_fresh("roles.manage")):
    perms = _check_perms(p, body.permissions)
    if body.key in SYSTEM_BY_KEY or await db.scalar(select(Role.id).where(Role.key == body.key)):
        raise ApiError(409, "role_exists", "A role with this key already exists.", field="key")
    r = Role(
        key=body.key,
        name_en=body.name_en.strip(),
        name_fa=body.name_fa.strip(),
        description_en=body.description_en.strip(),
        description_fa=body.description_fa.strip(),
        is_system=False,
        permissions=perms,
    )
    db.add(r)
    await db.flush()
    audit(
        db,
        "admin.role_created",
        actor_id=p.user.id,
        target_type="role",
        target_id=r.id,
        ip=client_ip(request),
        key=r.key,
        permissions=perms,
    )
    await db.commit()
    return _role_dict(r, 0)


async def _custom_role(db, role_id: uuid.UUID, p: Principal) -> Role:
    r = await db.get(Role, role_id)
    if r is None:
        raise not_found("Role")
    if r.is_system:
        raise ApiError(409, "system_role", "System roles can't be changed.")
    if not role_permissions(r.key, r.permissions) <= p.permissions:
        raise forbidden("This role has permissions you don't have.", code="higher_privileges")
    return r


@router.patch("/roles/{role_id}")
async def update_role(role_id: uuid.UUID, body: RolePatch, request: Request, db: Db, p: Principal = require_fresh("roles.manage")):
    r = await _custom_role(db, role_id, p)
    changes = body.model_dump(exclude_none=True)
    if "permissions" in changes:
        changes["permissions"] = _check_perms(p, changes["permissions"])
    before = {k: getattr(r, k) for k in changes}
    for k, v in changes.items():
        setattr(r, k, v.strip() if isinstance(v, str) else v)
    if changes:
        audit(
            db,
            "admin.role_updated",
            actor_id=p.user.id,
            target_type="role",
            target_id=r.id,
            ip=client_ip(request),
            key=r.key,
            before=before,
            after=changes,
        )
        await db.commit()
    users = await db.scalar(select(func.count()).where(UserRole.role_id == r.id))
    return _role_dict(r, users)


@router.delete("/roles/{role_id}", status_code=204)
async def delete_role(role_id: uuid.UUID, request: Request, db: Db, p: Principal = require_fresh("roles.manage")):
    r = await _custom_role(db, role_id, p)
    users = await db.scalar(select(func.count()).where(UserRole.role_id == r.id))
    audit(db, "admin.role_deleted", actor_id=p.user.id, target_type="role", target_id=r.id, ip=client_ip(request), key=r.key, users=users)
    await db.delete(r)
    await db.commit()


# ---------- activity log ----------


@router.get("/audit")
async def audit_log(
    db: Db,
    p: Principal = require("audit.read"),
    action: Annotated[str | None, Query(max_length=64, pattern=r"^[a-z_.]+$")] = None,
    actor: Annotated[str | None, Query(max_length=200)] = None,
    target_id: Annotated[str | None, Query(max_length=64)] = None,
    since: datetime | None = None,
    until: datetime | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 50,
):
    Actor = aliased(User)
    stmt = select(AuditLog, Actor.email, Actor.display_name).outerjoin(Actor, Actor.id == AuditLog.actor_id)
    if action:
        stmt = stmt.where(AuditLog.action.startswith(action, autoescape=True))
    if actor and actor.strip():
        stmt = stmt.where(Actor.email.ilike(_like(actor.strip()), escape="\\"))
    if target_id:
        stmt = stmt.where(AuditLog.target_id == target_id)
    if since:
        stmt = stmt.where(AuditLog.created_at >= since)
    if until:
        stmt = stmt.where(AuditLog.created_at < until)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = _page(page, size)
    rows = (await db.execute(stmt.order_by(AuditLog.created_at.desc(), AuditLog.id).offset(off).limit(lim))).all()
    items = [
        {
            "id": a.id,
            "action": a.action,
            "actor_id": a.actor_id,
            "actor_email": mask_email(email),
            "actor_name": name,
            "target_type": a.target_type,
            "target_id": a.target_id,
            "data": a.data,
            "ip": mask_ip(a.ip),
            "created_at": a.created_at,
        }
        for a, email, name in rows
    ]
    return {"items": items, "total": total, "page": page, "size": size}
