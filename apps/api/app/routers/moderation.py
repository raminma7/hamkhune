"""Moderation queue, status changes by reviewers, history, and content reports."""

import uuid
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import Db, Principal, client_ip, require
from app.core.errors import ApiError, forbidden
from app.models import ContentReport, ModerationEvent, User
from app.models.base import utcnow
from app.routers.common import page_bounds, paged
from app.services import moderation as mod
from app.services.audit import audit
from app.services.notifications import Outgoing, notify, send_outgoing
from app.services.registry import get_setting

router = APIRouter(tags=["moderation"])


def _summary(target_type: str, item) -> dict:
    a = mod.adapter(target_type)
    out = {"type": target_type, "id": item.id, "label": a.label(item), "status": item.status, "status_changed_at": item.status_changed_at}
    if target_type == "media":
        out |= {"kind": item.kind, "mime": item.mime, "url": f"/api/media/{item.id}/file"}
    if a.summary is not None:
        out |= a.summary(item)
    return out


@router.get("/admin/moderation/queue")
async def queue(
    db: Db,
    p: Principal = require("moderation.review"),
    type: Annotated[str, Query(max_length=32)] = "media",
    status: Annotated[str, Query(pattern="^(pending|published|rejected|suspended)$")] = "pending",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    a = mod.adapter(type)
    # Unclaimed business listings have no owner, so the owner is optional.
    stmt = select(a.model, User).outerjoin(User, User.id == a.model.owner_id).where(a.model.status == status)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(a.model.status_changed_at, a.model.id).offset(off).limit(lim))).all()
    items = [
        _summary(type, item) | {"owner_email": u.email if u else None, "owner_name": u.display_name if u else None} for item, u in rows
    ]
    counts = {}
    for t, ad in mod.MODERATABLE.items():
        counts[t] = await db.scalar(select(func.count()).select_from(ad.model).where(ad.model.status == "pending"))
    return paged(items, total, page, size) | {"pending": counts, "types": list(mod.MODERATABLE)}


class TransitionIn(BaseModel):
    status: Literal["published", "rejected", "suspended"]
    reason: str | None = Field(default=None, max_length=32)
    note: str = Field(default="", max_length=1000)


@router.post("/admin/moderation/{target_type}/{target_id}/transition")
async def review(
    target_type: str, target_id: str, body: TransitionIn, request: Request, db: Db, p: Principal = require("moderation.review")
):
    _, item = await mod.load(db, target_type, target_id)
    out = await mod.transition(
        db, target_type, item, body.status, actor_id=p.user.id, role=mod.REVIEWER, reason=body.reason, note=body.note, ip=client_ip(request)
    )
    await db.commit()
    await send_outgoing(out)
    return _summary(target_type, item)


@router.get("/admin/moderation/{target_type}/{target_id}/history")
async def history(target_type: str, target_id: str, db: Db, p: Principal = require("admin.access")):
    if not (p.can("moderation.review") or p.can("reports.manage")):
        raise forbidden(missing=["moderation.review"])
    mod.adapter(target_type)
    Actor = aliased(User)
    rows = (
        await db.execute(
            select(ModerationEvent, Actor.email, Actor.display_name)
            .outerjoin(Actor, Actor.id == ModerationEvent.actor_id)
            .where(ModerationEvent.target_type == target_type, ModerationEvent.target_id == target_id)
            .order_by(ModerationEvent.created_at.desc())
            .limit(200)
        )
    ).all()
    return [
        {
            "id": e.id,
            "from_status": e.from_status,
            "to_status": e.to_status,
            "reason": e.reason,
            "note": e.note,
            "actor_email": email,
            "actor_name": name,
            "created_at": e.created_at,
        }
        for e, email, name in rows
    ]


# ---------- reports ----------


class ReportIn(BaseModel):
    target_type: str = Field(max_length=32)
    target_id: str = Field(max_length=64)
    reason: str = Field(max_length=32)
    details: str = Field(default="", max_length=1000)


@router.post("/reports", status_code=201)
async def report(body: ReportIn, request: Request, db: Db, p: Principal = require()):
    if body.reason not in mod.REPORT_REASONS:
        raise ApiError(422, "reason_required", "Choose a reason.", field="reason")
    a, item = await mod.load(db, body.target_type, body.target_id)
    if item.status != "published" or getattr(item, "visibility", "public") != "public":
        raise ApiError(404, "not_found", "Item not found.")
    if a.owner_id(item) == p.user.id:
        raise ApiError(422, "own_content", "You can't report your own content.")
    await ratelimit.hit(f"report:{p.user.id}", get_settings().rl_report)
    today = await db.scalar(
        select(func.count(ContentReport.id)).where(
            ContentReport.reporter_id == p.user.id, ContentReport.created_at > utcnow() - timedelta(days=1)
        )
    )
    if (today or 0) >= int(await get_setting(db, "reports.max_per_day")):
        raise ApiError(429, "report_limit", "You've sent many reports today. Try again tomorrow.")
    r = ContentReport(
        target_type=body.target_type, target_id=str(item.id), reporter_id=p.user.id, reason=body.reason, details=body.details.strip()
    )
    db.add(r)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise ApiError(409, "already_reported", "You've already reported this; we're looking at it.") from None
    out = await a.on_report(db, item, body.reason) if a.on_report is not None else []
    await db.commit()
    await send_outgoing(out)
    return {"id": r.id, "status": r.status}


def _report_out(r: ContentReport, reporter: User | None, target: dict | None, open_count: int, resolver: str | None) -> dict:
    return {
        "id": r.id,
        "target_type": r.target_type,
        "target_id": r.target_id,
        "target": target,
        "reason": r.reason,
        "details": r.details,
        "status": r.status,
        "reporter_email": reporter.email if reporter else None,
        "reporter_name": reporter.display_name if reporter else None,
        "resolution_note": r.resolution_note,
        "resolved_by_email": resolver,
        "open_reports": open_count,
        "created_at": r.created_at,
        "resolved_at": r.resolved_at,
    }


async def _target_summary(db, r: ContentReport) -> dict | None:
    try:
        _, item = await mod.load(db, r.target_type, r.target_id)
    except ApiError:
        return None  # removed since
    return _summary(r.target_type, item)


@router.get("/admin/reports")
async def list_reports(
    db: Db,
    p: Principal = require("reports.manage"),
    status: Annotated[str, Query(pattern="^(open|resolved|dismissed)$")] = "open",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    Reporter = aliased(User)
    Resolver = aliased(User)
    stmt = (
        select(ContentReport, Reporter, Resolver.email)
        .outerjoin(Reporter, Reporter.id == ContentReport.reporter_id)
        .outerjoin(Resolver, Resolver.id == ContentReport.resolved_by)
        .where(ContentReport.status == status)
    )
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    order = ContentReport.created_at if status == "open" else ContentReport.resolved_at.desc()
    rows = (await db.execute(stmt.order_by(order, ContentReport.id).offset(off).limit(lim))).all()
    opens = dict(
        (
            await db.execute(
                select(ContentReport.target_id, func.count()).where(ContentReport.status == "open").group_by(ContentReport.target_id)
            )
        ).all()
    )
    items = [_report_out(r, rep, await _target_summary(db, r), opens.get(r.target_id, 0), res) for r, rep, res in rows]
    return paged(items, total, page, size)


class ResolveIn(BaseModel):
    note: str = Field(default="", max_length=1000)
    suspend: bool = False
    reason: str | None = Field(default=None, max_length=32)


async def _open_report(db, report_id: uuid.UUID) -> ContentReport:
    r = await db.get(ContentReport, report_id)
    if r is None:
        raise ApiError(404, "not_found", "Report not found.")
    if r.status != "open":
        raise ApiError(409, "report_closed", "This report is already closed.")
    return r


@router.post("/admin/reports/{report_id}/resolve")
async def resolve_report(report_id: uuid.UUID, body: ResolveIn, request: Request, db: Db, p: Principal = require("reports.manage")):
    r = await _open_report(db, report_id)
    out: list[Outgoing] = []
    now = utcnow()
    label = r.target_id[:8]
    closing = [r]
    try:
        _, item = await mod.load(db, r.target_type, r.target_id)
        label = mod.adapter(r.target_type).label(item)
    except ApiError:
        item = None
    if body.suspend:
        if not p.can("moderation.review"):
            raise forbidden(missing=["moderation.review"])
        if item is None:
            raise ApiError(404, "not_found", "Item not found.")
        if item.status == "published":
            out += await mod.transition(
                db,
                r.target_type,
                item,
                "suspended",
                actor_id=p.user.id,
                role=mod.REVIEWER,
                reason=body.reason,
                note=body.note,
                ip=client_ip(request),
            )
        # Suspending answers every open report about the item.
        closing = list(
            (
                await db.execute(
                    select(ContentReport).where(
                        ContentReport.target_type == r.target_type, ContentReport.target_id == r.target_id, ContentReport.status == "open"
                    )
                )
            ).scalars()
        )
    for c in closing:
        c.status, c.resolved_by, c.resolution_note, c.resolved_at = "resolved", p.user.id, body.note.strip(), now
        reporter = await db.get(User, c.reporter_id)
        if reporter is not None:
            out += await notify(db, reporter, "report.resolved", item=label, type=c.target_type)
    audit(
        db,
        "report.resolved",
        actor_id=p.user.id,
        target_type="report",
        target_id=r.id,
        ip=client_ip(request),
        item_type=r.target_type,
        item_id=r.target_id,
        suspended=body.suspend,
        reports=len(closing),
    )
    await db.commit()
    await send_outgoing(out)
    return {"resolved": len(closing)}


class DismissIn(BaseModel):
    note: str = Field(default="", max_length=1000)


@router.post("/admin/reports/{report_id}/dismiss")
async def dismiss_report(report_id: uuid.UUID, body: DismissIn, request: Request, db: Db, p: Principal = require("reports.manage")):
    r = await _open_report(db, report_id)
    await db.execute(
        update(ContentReport)
        .where(ContentReport.id == r.id)
        .values(status="dismissed", resolved_by=p.user.id, resolution_note=body.note.strip(), resolved_at=utcnow())
    )
    audit(
        db,
        "report.dismissed",
        actor_id=p.user.id,
        target_type="report",
        target_id=r.id,
        ip=client_ip(request),
        item_type=r.target_type,
        item_id=r.target_id,
    )
    await db.commit()
    return {"dismissed": 1}
