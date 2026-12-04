"""Moderation queue, status changes by reviewers, history, and content reports."""

import uuid
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from app.core.config import get_settings
from app.core.deps import Db, Principal, client_ip, require, require_fresh
from app.core.errors import ApiError, forbidden
from app.models import ContentReport, ModerationEvent, ModerationReason, ModerationRule, User
from app.models.base import utcnow
from app.routers.common import page_bounds, paged
from app.services import moderation as mod
from app.services import trust
from app.services.audit import audit
from app.services.notifications import Outgoing, notify, send_outgoing
from app.services.privacy import mask_email
from app.services.registry import SETTINGS_BY_KEY, clean_value, get_setting, set_setting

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
    status: Annotated[str, Query(pattern="^(draft|pending|published|rejected|suspended|archived)$")] = "pending",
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
        _summary(type, item)
        | {"owner_id": u.id if u else None, "owner_email": mask_email(u.email) if u else None, "owner_name": u.display_name if u else None}
        for item, u in rows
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
    labels = await mod.reason_labels(db, {e.reason for e, _, _ in rows if e.reason})
    return [
        {
            "id": e.id,
            "from_status": e.from_status,
            "to_status": e.to_status,
            "reason": e.reason,
            "reason_labels": labels.get(e.reason or ""),
            "note": e.note,
            "actor_email": mask_email(email),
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
    a, item = await mod.load(db, body.target_type, body.target_id)
    await mod.check_reason(db, body.target_type, "report", body.reason, body.details.strip())
    if a.viewer is not None:
        if not await a.viewer(db, item, p.user):
            raise ApiError(404, "not_found", "Item not found.")
    elif item.status != "published" or getattr(item, "visibility", "public") != "public":
        raise ApiError(404, "not_found", "Item not found.")
    if a.owner_id(item) == p.user.id:
        raise ApiError(422, "own_content", "You can't report your own content.")
    await trust.limit(db, f"report:{p.user.id}", get_settings().rl_report, user=p.user, ip=client_ip(request))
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
    out += await mod.after_report(db, body.target_type, item)
    await db.commit()
    await send_outgoing(out)
    return {"id": r.id, "status": r.status}


def _report_out(r: ContentReport, reporter: User | None, target: dict | None, open_count: int, resolver: str | None, labels: dict) -> dict:
    return {
        "id": r.id,
        "target_type": r.target_type,
        "target_id": r.target_id,
        "target": target,
        "reason": r.reason,
        "reason_labels": labels.get(r.reason),
        "details": r.details,
        "status": r.status,
        "reporter_id": r.reporter_id,
        "reporter_email": mask_email(reporter.email) if reporter else None,
        "reporter_name": reporter.display_name if reporter else None,
        "resolution_note": r.resolution_note,
        "resolved_by_email": mask_email(resolver),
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
    labels = await mod.reason_labels(db, {r.reason for r, _, _ in rows})
    items = [_report_out(r, rep, await _target_summary(db, r), opens.get(r.target_id, 0), res, labels) for r, rep, res in rows]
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


# ---------- reasons and requirements (Phase 5) ----------


@router.get("/moderation/reasons")
async def reasons(
    db: Db,
    action: Annotated[str, Query(pattern="^(reject|suspend|report|appeal)$")],
    type: Annotated[str | None, Query(max_length=32)] = None,
):
    """The reasons offered for an action: the administrators' own for that content type, or the built-in list."""
    if type is not None and type not in mod.MODERATABLE and type not in APPEAL_SUBJECTS:
        raise ApiError(404, "not_found", "Content type not found.")
    return await mod.reason_choices(db, type, action)


@router.get("/moderation/reasons/labels")
async def reason_label_list(db: Db):
    """Both-language labels of every administrator-defined reason (also switched-off ones, for old decisions)."""
    rows = (await db.execute(select(ModerationReason))).scalars()
    return {r.key: {"en": r.label_en, "fa": r.label_fa, "help_en": r.help_en, "help_fa": r.help_fa} for r in rows}


APPEAL_SUBJECTS = ("claim", "verification", "account")
SLUG = r"^[a-z0-9][a-z0-9_]{0,29}$"


def _reason_out(r: ModerationReason, used: int = 0) -> dict:
    return {
        "id": r.id,
        "key": r.key,
        "label_en": r.label_en,
        "label_fa": r.label_fa,
        "help_en": r.help_en,
        "help_fa": r.help_fa,
        "content_types": r.content_types,
        "actions": r.actions,
        "note_required": r.note_required,
        "enabled": r.enabled,
        "sort_order": r.sort_order,
        "used": used,
    }


class ReasonIn(BaseModel):
    label_en: str = Field(min_length=1, max_length=120)
    label_fa: str = Field(min_length=1, max_length=120)
    help_en: str = Field(default="", max_length=500)
    help_fa: str = Field(default="", max_length=500)
    content_types: list[str] = Field(default_factory=list, max_length=20)
    actions: list[Literal["reject", "suspend", "report", "appeal"]] = Field(min_length=1, max_length=4)
    note_required: bool = False
    enabled: bool = True
    sort_order: int = Field(default=0, ge=0, le=10_000)


class ReasonCreateIn(ReasonIn):
    key: str = Field(pattern=SLUG)


def _check_types(types: list[str]) -> list[str]:
    allowed = set(mod.MODERATABLE) | set(APPEAL_SUBJECTS)
    bad = [t for t in types if t not in allowed]
    if bad:
        raise ApiError(422, "invalid_input", "Unknown content type.", field="content_types")
    return sorted(set(types))


async def _uses(db, key: str) -> int:
    a = await db.scalar(select(func.count(ModerationEvent.id)).where(ModerationEvent.reason == key))
    b = await db.scalar(select(func.count(ContentReport.id)).where(ContentReport.reason == key))
    return int(a or 0) + int(b or 0)


@router.get("/admin/moderation/reasons")
async def list_reasons(db: Db, p: Principal = require("moderation.configure")):
    rows = (await db.execute(select(ModerationReason).order_by(ModerationReason.sort_order, ModerationReason.created_at))).scalars()
    return {
        "items": [_reason_out(r, await _uses(db, r.key)) for r in rows],
        "content_types": list(mod.MODERATABLE) + list(APPEAL_SUBJECTS),
        "builtin": {a: list(mod.builtin_reasons(a)) for a in mod.REASON_ACTIONS},
    }


@router.post("/admin/moderation/reasons", status_code=201)
async def create_reason(body: ReasonCreateIn, request: Request, db: Db, p: Principal = require("moderation.configure")):
    key = f"c_{body.key}"
    if await db.scalar(select(ModerationReason.id).where(ModerationReason.key == key)):
        raise ApiError(409, "key_taken", "This key is already used.", field="key")
    data = body.model_dump(exclude={"key"})
    data["content_types"] = _check_types(body.content_types)
    data["actions"] = sorted(set(body.actions))
    r = ModerationReason(key=key, **data)
    db.add(r)
    await db.flush()
    audit(
        db, "moderation.reason_created", actor_id=p.user.id, target_type="moderation_reason", target_id=r.id, ip=client_ip(request), key=key
    )
    await db.commit()
    return _reason_out(r)


@router.patch("/admin/moderation/reasons/{reason_id}")
async def update_reason(reason_id: uuid.UUID, body: ReasonIn, request: Request, db: Db, p: Principal = require("moderation.configure")):
    r = await db.get(ModerationReason, reason_id)
    if r is None:
        raise ApiError(404, "not_found", "Reason not found.")
    data = body.model_dump()
    data["content_types"] = _check_types(body.content_types)
    data["actions"] = sorted(set(body.actions))
    changed = [k for k, v in data.items() if getattr(r, k) != v]
    for k, v in data.items():
        setattr(r, k, v)
    audit(
        db,
        "moderation.reason_updated",
        actor_id=p.user.id,
        target_type="moderation_reason",
        target_id=r.id,
        ip=client_ip(request),
        key=r.key,
        fields=changed,
    )
    await db.commit()
    return _reason_out(r, await _uses(db, r.key))


@router.delete("/admin/moderation/reasons/{reason_id}", status_code=204)
async def delete_reason(reason_id: uuid.UUID, request: Request, db: Db, p: Principal = require("moderation.configure")):
    r = await db.get(ModerationReason, reason_id)
    if r is None:
        raise ApiError(404, "not_found", "Reason not found.")
    if await _uses(db, r.key):
        raise ApiError(409, "in_use", "This reason has been used; switch it off instead.")
    audit(
        db,
        "moderation.reason_deleted",
        actor_id=p.user.id,
        target_type="moderation_reason",
        target_id=r.id,
        ip=client_ip(request),
        key=r.key,
    )
    await db.delete(r)
    await db.commit()


def _rule_out(t: str, r: ModerationRule, pre: bool | None) -> dict:
    return {
        "content_type": t,
        "pre_approval": pre,
        "pre_approval_setting": mod.MODERATABLE[t].pre_approval_setting,
        "min_account_hours": r.min_account_hours,
        "auto_hold_reports": r.auto_hold_reports,
        "hold_flagged": r.hold_flagged,
        "note_required": r.note_required,
    }


@router.get("/admin/moderation/rules")
async def list_rules(db: Db, p: Principal = require("moderation.configure")):
    out = []
    for t, a in mod.MODERATABLE.items():
        pre = bool(await get_setting(db, a.pre_approval_setting)) if a.pre_approval_setting else None
        out.append(_rule_out(t, await trust.rule_for(db, t), pre))
    return out


class RuleIn(BaseModel):
    pre_approval: bool | None = None
    min_account_hours: int = Field(ge=0, le=24 * 365)
    auto_hold_reports: int = Field(ge=0, le=1000)
    hold_flagged: bool
    note_required: bool


@router.put("/admin/moderation/rules/{content_type}")
async def update_rule(content_type: str, body: RuleIn, request: Request, db: Db, p: Principal = require_fresh("moderation.configure")):
    a = mod.adapter(content_type)
    r = await db.get(ModerationRule, content_type)
    if r is None:
        r = await trust.rule_for(db, content_type)
        db.add(r)
    for k in ("min_account_hours", "auto_hold_reports", "hold_flagged", "note_required"):
        setattr(r, k, getattr(body, k))
    pre = None
    if a.pre_approval_setting:
        if body.pre_approval is not None:
            await set_setting(
                db, a.pre_approval_setting, clean_value(SETTINGS_BY_KEY[a.pre_approval_setting], body.pre_approval), p.user.id
            )
        pre = bool(await get_setting(db, a.pre_approval_setting))
    audit(
        db,
        "moderation.rules_updated",
        actor_id=p.user.id,
        target_type="content_type",
        target_id=content_type,
        ip=client_ip(request),
        **body.model_dump(),
    )
    await db.commit()
    return _rule_out(content_type, r, pre)
