"""Administration of trust: abuse signals, flagged accounts, suspensions in one place, and revealing masked data."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.core.deps import Db, Principal, client_ip, require, require_fresh
from app.core.errors import ApiError, not_found
from app.models import AuditLog, EmailLog, Invoice, OrganizerVerification, RiskSignal, Ticket, TicketOrder, User
from app.models.base import utcnow
from app.routers.common import page_bounds, paged
from app.services import moderation as mod
from app.services import trust
from app.services.audit import audit
from app.services.privacy import mask_email

router = APIRouter(prefix="/admin", tags=["trust"])


async def _subject(db, s: RiskSignal) -> dict:
    if s.subject_type == "user":
        u = await db.get(User, uuid.UUID(s.subject_id))
        if u is None:
            return {"label": None}
        return {
            "label": u.display_name,
            "email": mask_email(u.email),
            "status": u.status,
            "flagged": u.risk_flagged_at is not None,
        }
    if s.subject_type == "network":
        return {"label": s.subject_id[:10]}  # a keyed hash: no address is kept
    return {"label": s.subject_id}


async def _target(db, s: RiskSignal) -> dict | None:
    if not s.target_type or s.target_type not in mod.MODERATABLE:
        return None
    try:
        a, item = await mod.load(db, s.target_type, s.target_id)
    except ApiError:
        return None
    return {"type": s.target_type, "id": str(item.id), "label": a.label(item), "status": item.status}


def _out(s: RiskSignal) -> dict:
    return {
        "id": s.id,
        "kind": s.kind,
        "subject_type": s.subject_type,
        "subject_id": s.subject_id,
        "target_type": s.target_type,
        "target_id": s.target_id,
        "details": s.details,
        "status": s.status,
        "created_at": s.created_at,
        "resolved_at": s.resolved_at,
    }


@router.get("/signals")
async def list_signals(
    db: Db,
    p: Principal = require("signals.review"),
    status: Annotated[str, Query(pattern="^(open|cleared|actioned)$")] = "open",
    kind: Annotated[str | None, Query(max_length=32)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    stmt = select(RiskSignal).where(RiskSignal.status == status)
    if kind:
        stmt = stmt.where(RiskSignal.kind == kind)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(RiskSignal.created_at.desc(), RiskSignal.id).offset(off).limit(lim))).scalars()
    items = [_out(s) | {"subject": await _subject(db, s), "target": await _target(db, s)} for s in rows]
    counts = dict(
        (await db.execute(select(RiskSignal.kind, func.count()).where(RiskSignal.status == "open").group_by(RiskSignal.kind))).all()
    )
    flagged = await db.scalar(select(func.count(User.id)).where(User.risk_flagged_at.is_not(None)))
    return paged(items, total, page, size) | {"open": counts, "kinds": list(trust.KINDS), "flagged_accounts": flagged}


class ResolveIn(BaseModel):
    outcome: Literal["cleared", "actioned"]
    note: str = Field(default="", max_length=500)


@router.post("/signals/{signal_id}/resolve")
async def resolve_signal(signal_id: uuid.UUID, body: ResolveIn, request: Request, db: Db, p: Principal = require("signals.review")):
    s = await db.get(RiskSignal, signal_id)
    if s is None:
        raise not_found("Signal")
    if s.status != "open":
        raise ApiError(409, "signal_closed", "This signal is already closed.")
    s.status, s.resolved_by, s.resolved_at = body.outcome, p.user.id, utcnow()
    audit(
        db,
        f"signal.{body.outcome}",
        actor_id=p.user.id,
        target_type="signal",
        target_id=s.id,
        ip=client_ip(request),
        kind=s.kind,
        note=body.note.strip(),
    )
    await db.commit()
    return _out(s)


@router.post("/users/{user_id}/unflag")
async def unflag(user_id: uuid.UUID, request: Request, db: Db, p: Principal = require("signals.review")):
    """Lifts the hold and stricter limits from an account; its open signals are cleared too."""
    u = await db.get(User, user_id)
    if u is None:
        raise not_found("User")
    u.risk_flagged_at = None
    open_rows = (
        await db.execute(
            select(RiskSignal).where(RiskSignal.subject_type == "user", RiskSignal.subject_id == str(u.id), RiskSignal.status == "open")
        )
    ).scalars()
    n = 0
    for s in open_rows:
        s.status, s.resolved_by, s.resolved_at = "cleared", p.user.id, utcnow()
        n += 1
    audit(db, "user.unflagged", actor_id=p.user.id, target_type="user", target_id=u.id, ip=client_ip(request), signals=n)
    await db.commit()
    return {"id": u.id, "flagged": False, "cleared": n}


# ---------- suspensions ----------


@router.get("/suspensions")
async def suspensions(
    db: Db,
    p: Principal = require("admin.access"),
    kind: Annotated[str, Query(pattern="^(accounts|content)$")] = "accounts",
    type: Annotated[str | None, Query(max_length=32)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    """Suspended accounts (needs users.read) or suspended content of every type (needs moderation.review)."""
    off, lim = page_bounds(page, size)
    if kind == "accounts":
        if not p.can("users.read"):
            raise ApiError(403, "forbidden", "You don't have permission.", missing=["users.read"])
        stmt = select(User).where(User.status == "suspended")
        total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = (await db.execute(stmt.order_by(User.updated_at.desc(), User.id).offset(off).limit(lim))).scalars()
        items = [
            {
                "id": u.id,
                "name": u.display_name,
                "email": mask_email(u.email),
                "reason": u.suspended_reason,
                "since": await db.scalar(
                    select(func.max(AuditLog.created_at)).where(AuditLog.action == "admin.user_suspended", AuditLog.target_id == str(u.id))
                ),
            }
            for u in rows
        ]
        return paged(items, total, page, size)
    if not p.can("moderation.review"):
        raise ApiError(403, "forbidden", "You don't have permission.", missing=["moderation.review"])
    counts = {}
    for t, a in mod.MODERATABLE.items():
        counts[t] = await db.scalar(select(func.count()).select_from(a.model).where(a.model.status == "suspended"))
    t = type or next((k for k, v in counts.items() if v), "business")
    a = mod.adapter(t)
    stmt = select(a.model).where(a.model.status == "suspended")
    total = counts[t]
    rows = list((await db.execute(stmt.order_by(a.model.status_changed_at.desc(), a.model.id).offset(off).limit(lim))).scalars())
    reasons = await mod.latest_reasons(db, t, [str(r.id) for r in rows])
    labels = await mod.reason_labels(db, {v[0] for v in reasons.values() if v[0]})
    items = []
    for r in rows:
        reason, note = reasons.get(str(r.id), (None, ""))
        items.append(
            {
                "type": t,
                "id": r.id,
                "label": a.label(r),
                "since": r.status_changed_at,
                "reason": reason,
                "reason_labels": labels.get(reason or ""),
                "note": note,
            }
        )
    return paged(items, total, page, size) | {"type": t, "counts": counts}


# ---------- revealing masked personal data ----------


class RevealIn(BaseModel):
    target_type: Literal["user", "audit", "verification", "email_log", "invoice", "ticket_order", "ticket"]
    target_id: uuid.UUID
    field: Literal["email", "ip", "phone", "to", "name"]


@router.post("/pii/reveal")
async def reveal(body: RevealIn, request: Request, db: Db, p: Principal = require_fresh("pii.reveal")):
    """Shows one masked value in full and records who saw it."""
    pairs = {
        ("user", "email"): (User, "email"),
        ("audit", "ip"): (AuditLog, "ip"),
        ("verification", "phone"): (OrganizerVerification, "phone"),
        ("email_log", "to"): (EmailLog, "to"),
        # The buyer's email copied onto an invoice (Phase 6).
        ("invoice", "email"): (Invoice, "buyer"),
        # A ticket buyer's address and an attendee's name (Phase 7).
        ("ticket_order", "email"): (TicketOrder, "buyer_id"),
        ("ticket", "name"): (Ticket, "attendee_name"),
    }
    found = pairs.get((body.target_type, body.field))
    if found is None:
        raise ApiError(422, "invalid_input", "This field can't be revealed.", field="field")
    model, attr = found
    row = await db.get(model, body.target_id)
    if row is None:
        raise not_found("Item")
    audit(
        db,
        "pii.revealed",
        actor_id=p.user.id,
        target_type=body.target_type,
        target_id=body.target_id,
        ip=client_ip(request),
        field=body.field,
    )
    await db.commit()
    value = getattr(row, attr)
    if body.target_type == "invoice":
        value = (value or {}).get("email")
    if body.target_type == "ticket_order":
        buyer = await db.get(User, value) if value else None
        value = buyer.email if buyer else None
    return {"value": value}
