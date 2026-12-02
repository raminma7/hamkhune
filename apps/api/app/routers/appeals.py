"""Appeals: filed by owners and authors (and by suspended accounts, without a session), decided by reviewers."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import Db, Principal, client_ip, require
from app.core.errors import ApiError, forbidden
from app.core.security import verify_password
from app.models import Appeal, Media, User
from app.models.base import utcnow
from app.routers.common import page_bounds, paged
from app.services import appeals as ap
from app.services import moderation as mod
from app.services.audit import audit
from app.services.notifications import Outgoing, notify, send_outgoing
from app.services.privacy import mask_email

router = APIRouter(tags=["appeals"])


def appeal_out(a: Appeal, *, labels: dict | None = None) -> dict:
    return {
        "id": a.id,
        "subject_type": a.subject_type,
        "subject_id": a.subject_id,
        "decision": a.decision,
        "decision_reason": a.decision_reason,
        "message": a.message,
        "media_ids": a.media_ids,
        "status": a.status,
        "reason": a.reason,
        "reason_labels": (labels or {}).get(a.reason or ""),
        "decision_reason_labels": (labels or {}).get(a.decision_reason or ""),
        "note": a.note,
        "created_at": a.created_at,
        "decided_at": a.decided_at,
    }


async def _labels(db, rows: list[Appeal]) -> dict:
    return await mod.reason_labels(db, {r.reason for r in rows if r.reason} | {r.decision_reason for r in rows if r.decision_reason})


async def _check_media(db, user_id: uuid.UUID, ids: list[uuid.UUID]) -> list[str]:
    out = []
    for i in ids:
        m = await db.get(Media, i)
        if m is None or m.owner_id != user_id:
            raise ApiError(404, "not_found", "File not found.", field="media_ids")
        out.append(str(m.id))
    return out


async def _file(db, user: User, d: ap.Decision, message: str, media: list[str], ip: str | None) -> Appeal:
    if utcnow() > await ap.deadline(db, d):
        raise ApiError(409, "appeal_window_closed", "The time to appeal this decision has passed.")
    a = Appeal(
        subject_type=d.subject_type,
        subject_id=d.subject_id,
        decision_ref=d.ref,
        decision=d.decision,
        decision_reason=d.reason,
        appellant_id=user.id,
        message=message.strip(),
        media_ids=media,
    )
    db.add(a)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise ApiError(409, "already_appealed", "You've already appealed this decision.") from None
    audit(db, "appeal.filed", actor_id=user.id, target_type=d.subject_type, target_id=d.subject_id, ip=ip, appeal=a.id)
    return a


# ---------- owners and authors ----------


@router.get("/appeals/check")
async def check(
    db: Db,
    subject_type: Annotated[str, Query(max_length=32)],
    subject_id: Annotated[str, Query(max_length=64)],
    p: Principal = require(),
):
    """Whether the signed-in person may appeal the decision standing on this subject, until when, and any appeal."""
    d = ap.check_owner(await ap.current_decision(db, subject_type, subject_id), p.user.id)
    existing = (await db.execute(select(Appeal).where(Appeal.decision_ref == d.ref))).scalar_one_or_none()
    until = await ap.deadline(db, d)
    labels = await _labels(db, [existing] if existing else [])
    return {
        "decision": d.decision,
        "reason": d.reason,
        "reason_labels": (await mod.reason_labels(db, {d.reason or ""})).get(d.reason or ""),
        "note": d.note,
        "decided_at": d.decided_at,
        "deadline": until,
        "can_appeal": existing is None and utcnow() <= until,
        "appeal": appeal_out(existing, labels=labels) if existing else None,
    }


class AppealIn(BaseModel):
    subject_type: str = Field(max_length=32)
    subject_id: str = Field(max_length=64)
    message: str = Field(min_length=10, max_length=2000)
    media_ids: list[uuid.UUID] = Field(default_factory=list, max_length=5)


@router.post("/appeals", status_code=201)
async def file_appeal(body: AppealIn, request: Request, db: Db, p: Principal = require()):
    await ratelimit.hit(f"appeal:{p.user.id}", "10/86400")
    d = ap.check_owner(await ap.current_decision(db, body.subject_type, body.subject_id), p.user.id)
    media = await _check_media(db, p.user.id, body.media_ids)
    a = await _file(db, p.user, d, body.message, media, client_ip(request))
    await db.commit()
    return appeal_out(a)


@router.get("/me/appeals")
async def my_appeals(db: Db, p: Principal = require()):
    rows = list((await db.execute(select(Appeal).where(Appeal.appellant_id == p.user.id).order_by(Appeal.created_at.desc()))).scalars())
    labels = await _labels(db, rows)
    return [appeal_out(a, labels=labels) for a in rows]


@router.post("/appeals/{appeal_id}/withdraw")
async def withdraw(appeal_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    a = await db.get(Appeal, appeal_id)
    if a is None or a.appellant_id != p.user.id:
        raise ApiError(404, "not_found", "Appeal not found.")
    if a.status != "open":
        raise ApiError(409, "appeal_closed", "This appeal is already decided.")
    a.status, a.decided_at = "withdrawn", utcnow()
    audit(
        db, "appeal.withdrawn", actor_id=p.user.id, target_type=a.subject_type, target_id=a.subject_id, ip=client_ip(request), appeal=a.id
    )
    await db.commit()
    return appeal_out(a)


class AccountAppealIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=256)
    message: str = Field(min_length=10, max_length=2000)


@router.post("/auth/appeal", status_code=201)
async def account_appeal(body: AccountAppealIn, request: Request, db: Db):
    """A suspended account can't sign in, so it appeals with its email and password instead of a session."""
    s = get_settings()
    email = body.email.lower()
    await ratelimit.hit(f"login:ip:{client_ip(request)}", s.rl_login)
    locked = await ratelimit.login_locked(email)
    if locked:
        raise ApiError(429, "account_locked", "Too many failed attempts. Try again later.", retry_after=locked)
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if not verify_password(body.password, user.password_hash if user else None):
        await ratelimit.record_login_failure(email)
        raise ApiError(401, "invalid_credentials", "The email or password is wrong.")
    d = await ap.current_decision(db, "account", str(user.id))
    if d is None:
        raise ApiError(409, "not_suspended", "This account isn't suspended.")
    a = await _file(db, user, d, body.message, [], client_ip(request))
    await db.commit()
    return {"id": a.id, "status": a.status, "created_at": a.created_at}


# ---------- reviewers ----------


async def _subject_summary(db, a: Appeal) -> dict | None:
    try:
        if a.subject_type in mod.MODERATABLE:
            ad, item = await mod.load(db, a.subject_type, a.subject_id)
            return {"label": ad.label(item), "status": item.status}
        d = await ap.current_decision(db, a.subject_type, a.subject_id)
    except ApiError:
        return None
    if a.subject_type == "account":
        u = await db.get(User, uuid.UUID(a.subject_id))
        return {"label": u.display_name, "status": u.status, "email": mask_email(u.email)} if u else None
    return {"label": d.label if d else "", "status": d.decision if d else "changed"}


@router.get("/admin/appeals")
async def list_appeals(
    db: Db,
    p: Principal = require("appeals.review"),
    status: Annotated[str, Query(pattern="^(open|upheld|denied|withdrawn)$")] = "open",
    subject_type: Annotated[str | None, Query(max_length=32)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    Appellant = aliased(User)
    Decider = aliased(User)
    stmt = (
        select(Appeal, Appellant, Decider.display_name)
        .join(Appellant, Appellant.id == Appeal.appellant_id)
        .outerjoin(Decider, Decider.id == Appeal.decided_by)
        .where(Appeal.status == status)
    )
    if subject_type:
        stmt = stmt.where(Appeal.subject_type == subject_type)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    order = Appeal.created_at if status == "open" else Appeal.decided_at.desc()
    rows = (await db.execute(stmt.order_by(order, Appeal.id).offset(off).limit(lim))).all()
    labels = await _labels(db, [a for a, _, _ in rows])
    items = [
        appeal_out(a, labels=labels)
        | {
            "appellant_name": u.display_name,
            "appellant_email": mask_email(u.email),
            "decided_by_name": decider,
            "subject": await _subject_summary(db, a),
        }
        for a, u, decider in rows
    ]
    counts = dict(
        (await db.execute(select(Appeal.subject_type, func.count()).where(Appeal.status == "open").group_by(Appeal.subject_type))).all()
    )
    return paged(items, total, page, size) | {"open": counts, "subject_types": ap.subject_types()}


class DecideIn(BaseModel):
    outcome: Literal["upheld", "denied"]
    reason: str | None = Field(default=None, max_length=32)
    note: str = Field(default="", max_length=1000)


async def _uphold(db, a: Appeal, p: Principal, ip: str | None) -> list[Outgoing]:
    """Undoes the decision, if it still stands."""
    d = await ap.current_decision(db, a.subject_type, a.subject_id)
    if d is None or d.ref != a.decision_ref:
        raise ApiError(409, "decision_changed", "This decision has changed since the appeal; nothing to undo.")
    if a.subject_type in mod.MODERATABLE:
        return await mod.transition(db, a.subject_type, d.item, "published", actor_id=p.user.id, role=mod.REVIEWER, note="appeal", ip=ip)
    if a.subject_type in ("claim", "verification"):
        # The request goes back to its queue for a fresh decision.
        d.item.status, d.item.decided_at, d.item.reason, d.item.note = "pending", None, None, ""
        return []
    u = d.item
    u.status, u.suspended_reason = "active", None
    audit(db, "admin.user_reactivated", actor_id=p.user.id, target_type="user", target_id=u.id, ip=ip, appeal=a.id)
    return []


@router.post("/admin/appeals/{appeal_id}/decide")
async def decide(appeal_id: uuid.UUID, body: DecideIn, request: Request, db: Db, p: Principal = require("appeals.review")):
    a = await db.get(Appeal, appeal_id, with_for_update=True)
    if a is None:
        raise ApiError(404, "not_found", "Appeal not found.")
    need = ap.decider_permission(a.subject_type)
    if not p.can(need):
        raise forbidden(missing=[need])
    if a.status != "open":
        raise ApiError(409, "appeal_closed", "This appeal is already decided.")
    ip = client_ip(request)
    note = body.note.strip()
    labels = None
    out: list[Outgoing] = []
    if body.outcome == "denied":
        labels = await mod.check_reason(db, a.subject_type, "appeal", body.reason, note)
        a.reason = body.reason
    else:
        out += await _uphold(db, a, p, ip)
    a.status, a.decided_by, a.decided_at, a.note = body.outcome, p.user.id, utcnow(), note
    audit(
        db,
        "appeal.decided",
        actor_id=p.user.id,
        target_type=a.subject_type,
        target_id=a.subject_id,
        ip=ip,
        appeal=a.id,
        outcome=body.outcome,
        reason=a.reason,
    )
    u = await db.get(User, a.appellant_id)
    if u is not None:
        extra = {"reason_labels": labels} if labels else {}
        params = {"outcome": body.outcome, "type": a.subject_type, "reason": a.reason, "note": note, **extra}
        if u.status == "active":
            out += await notify(db, u, "appeal.decided", link="/account/appeals", **params)
        else:  # a suspended account (appeal denied) still hears the answer by email
            await db.flush()
            out.append(Outgoing(u.email, "appeal_decided", u.locale, {"name": u.display_name, **params}))
    await db.commit()
    await send_outgoing(out)
    labels_all = await _labels(db, [a])
    return appeal_out(a, labels=labels_all)
