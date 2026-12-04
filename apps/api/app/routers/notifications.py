"""A person's notifications and preferences; announcements and the email log for administrators."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, update

from app.core.deps import CurrentUser, Db, Principal, client_ip, require
from app.core.errors import ApiError, not_found
from app.jobs import enqueue
from app.jobs.tasks import audience
from app.models import Announcement, City, EmailLog, Notification, NotificationPreference, Role
from app.models.base import utcnow
from app.routers.common import like, page_bounds, paged
from app.services.audit import audit
from app.services.notifications import CATEGORIES, CATEGORY_BY_KEY, CHANNELS, forced, preferences
from app.services.privacy import mask_email

router = APIRouter(tags=["notifications"])


def _out(n: Notification) -> dict:
    return {"id": n.id, "kind": n.kind, "params": n.params, "link": n.link, "read_at": n.read_at, "created_at": n.created_at}


async def _unread(db, user_id: uuid.UUID) -> int:
    return await db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user_id, Notification.read_at.is_(None))) or 0


@router.get("/me/notifications")
async def my_notifications(
    user: CurrentUser,
    db: Db,
    unread_only: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(Notification.created_at.desc(), Notification.id).offset(off).limit(lim))).scalars()
    return paged([_out(n) for n in rows], total, page, size) | {"unread": await _unread(db, user.id)}


@router.get("/me/notifications/unread")
async def unread_count(user: CurrentUser, db: Db):
    return {"unread": await _unread(db, user.id)}


@router.post("/me/notifications/{notification_id}/read")
async def mark_read(notification_id: uuid.UUID, user: CurrentUser, db: Db):
    n = await db.get(Notification, notification_id)
    if n is None or n.user_id != user.id:  # someone else's looks like a missing one
        raise not_found("Notification")
    if n.read_at is None:
        n.read_at = utcnow()
        await db.commit()
    return _out(n)


@router.post("/me/notifications/read-all")
async def mark_all_read(user: CurrentUser, db: Db):
    res = await db.execute(
        update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None)).values(read_at=utcnow())
    )
    await db.commit()
    return {"marked": res.rowcount}


async def _prefs_out(db, user_id: uuid.UUID) -> list[dict]:
    prefs = await preferences(db, user_id)
    return [
        {
            "category": c.key,
            "mandatory": c.mandatory,
            "marketing": c.marketing,
            "digest": c.digest and not c.mandatory,
            "channels": {ch: prefs[(c.key, ch)] for ch in CHANNELS},
            "locked": [ch for ch in CHANNELS if forced(c, ch)],
        }
        for c in CATEGORIES
    ]


@router.get("/me/notification-preferences")
async def get_preferences(user: CurrentUser, db: Db):
    return await _prefs_out(db, user.id)


class PrefItem(BaseModel):
    category: str = Field(max_length=32)
    channel: Literal["in_app", "email", "push"]
    enabled: bool


class PrefsIn(BaseModel):
    items: list[PrefItem] = Field(max_length=50)


@router.put("/me/notification-preferences")
async def put_preferences(body: PrefsIn, user: CurrentUser, db: Db):
    for it in body.items:
        cat = CATEGORY_BY_KEY.get(it.category)
        if cat is None:
            raise ApiError(422, "invalid_input", "Unknown category.", field="category")
        if forced(cat, it.channel) and not it.enabled:
            raise ApiError(422, "mandatory_notification", "These notifications can't be turned off.", field=it.category)
    for it in body.items:
        if forced(CATEGORY_BY_KEY[it.category], it.channel):
            continue
        row = await db.get(NotificationPreference, (user.id, it.category, it.channel))
        if row is None:
            db.add(NotificationPreference(user_id=user.id, category=it.category, channel=it.channel, enabled=it.enabled))
        else:
            row.enabled = it.enabled
    await db.commit()
    return await _prefs_out(db, user.id)


# ---------- administration ----------


class AnnouncementIn(BaseModel):
    title_en: str = Field(min_length=1, max_length=120)
    title_fa: str = Field(min_length=1, max_length=120)
    body_en: str = Field(min_length=1, max_length=2000)
    body_fa: str = Field(min_length=1, max_length=2000)
    roles: list[str] = Field(default=[], max_length=50)
    locales: list[Literal["fa", "en"]] = Field(default=[], max_length=2)
    country_id: uuid.UUID | None = None  # Phase 8: only members of one country or city (their saved or chosen places)
    city_id: uuid.UUID | None = None
    email: bool = False

    @field_validator("title_en", "title_fa", "body_en", "body_fa")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


@router.post("/admin/announcements", status_code=202)
async def announce(body: AnnouncementIn, request: Request, db: Db, p: Principal = require("notifications.send")):
    if body.roles:
        known = set((await db.execute(select(Role.key).where(Role.key.in_(body.roles)))).scalars())
        if known != set(body.roles):
            raise ApiError(422, "unknown_role", "One of the roles doesn't exist.", field="roles")
    if body.city_id is not None or body.country_id is not None:
        from app.services.community import check_place  # noqa: PLC0415

        city = await db.get(City, body.city_id) if body.city_id else None
        country_id = body.country_id or (city.country_id if city else None)
        if country_id is None:
            raise ApiError(422, "invalid_place", "Choose an available city.", field="city_id")
        await check_place(db, country_id, body.city_id)
        body.country_id = country_id
    recipients = (
        await db.scalar(select(func.count()).select_from(audience(body.roles, body.locales, body.country_id, body.city_id).subquery())) or 0
    )
    row = Announcement(
        title_en=body.title_en,
        title_fa=body.title_fa,
        body_en=body.body_en,
        body_fa=body.body_fa,
        country_id=body.country_id,
        city_id=body.city_id,
        roles=body.roles,
        locales=body.locales,
        email=body.email,
        recipients=recipients,
        created_by=p.user.id,
    )
    db.add(row)
    await db.flush()
    audit(
        db,
        "notification.announcement_sent",
        actor_id=p.user.id,
        target_type="announcement",
        target_id=row.id,
        ip=client_ip(request),
        title=body.title_en,
        roles=body.roles,
        locales=body.locales,
        country_id=str(body.country_id) if body.country_id else None,
        city_id=str(body.city_id) if body.city_id else None,
        email=body.email,
        recipients=recipients,
    )
    await db.commit()
    params = body.model_dump(mode="json")
    await enqueue("send_announcement", retries=1, job_timeout=1800, **params)
    return {"id": str(row.id), "recipients": recipients}


@router.get("/admin/announcements")
async def list_announcements(db: Db, p: Principal = require("notifications.send"), page: Annotated[int, Query(ge=1)] = 1):
    stmt = select(Announcement).order_by(Announcement.created_at.desc())
    total = await db.scalar(select(func.count()).select_from(Announcement))
    off, lim = page_bounds(page, 30)
    rows = (await db.execute(stmt.offset(off).limit(lim))).scalars()
    items = [
        {
            "id": str(a.id),
            "title_en": a.title_en,
            "title_fa": a.title_fa,
            "country_id": str(a.country_id) if a.country_id else None,
            "city_id": str(a.city_id) if a.city_id else None,
            "roles": a.roles,
            "locales": a.locales,
            "email": a.email,
            "recipients": a.recipients,
            "created_at": a.created_at,
        }
        for a in rows
    ]
    return paged(items, total, page, 30)


@router.get("/admin/email-log")
async def email_log(
    db: Db,
    p: Principal = require("email_log.read"),
    status: Annotated[str | None, Query(pattern="^(queued|sent|failed)$")] = None,
    q: Annotated[str | None, Query(max_length=320)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 50,
):
    stmt = select(EmailLog)
    if status:
        stmt = stmt.where(EmailLog.status == status)
    if q and q.strip():
        stmt = stmt.where(EmailLog.to.ilike(like(q.strip().lower()), escape="\\"))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(EmailLog.created_at.desc(), EmailLog.id).offset(off).limit(lim))).scalars()
    items = [
        {
            "id": e.id,
            "to": mask_email(e.to),
            "template": e.template,
            "locale": e.locale,
            "subject": e.subject,
            "status": e.status,
            "attempts": e.attempts,
            "last_error": e.last_error,
            "created_at": e.created_at,
            "sent_at": e.sent_at,
        }
        for e in rows
    ]
    return paged(items, total, page, size)
