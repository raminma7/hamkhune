"""Administration of the weekly newsletter (editors' notes, sent and skipped editions, a preview) and an overview of
referrals (Phase 8). Personal data stays masked; nothing here sends email by itself."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select

from app.core.deps import Db, Principal, client_ip, require
from app.core.errors import ApiError, not_found
from app.models import City, Country, MemberSettings, NewsletterEdition, NewsletterNote, Referral, User
from app.routers.common import page_bounds, paged
from app.services import consent, newsletter
from app.services.audit import audit
from app.services.community import check_place
from app.services.engagement import reward_config
from app.services.privacy import mask_email
from app.services.registry import get_setting

router = APIRouter(tags=["newsletter-admin"])


def _note_out(n: NewsletterNote) -> dict:
    return {
        "id": str(n.id),
        "week": n.week.isoformat(),
        "country_id": str(n.country_id) if n.country_id else None,
        "city_id": str(n.city_id) if n.city_id else None,
        "title_en": n.title_en,
        "title_fa": n.title_fa,
        "body_en": n.body_en,
        "body_fa": n.body_fa,
        "updated_at": n.updated_at,
    }


@router.get("/admin/newsletter/status")
async def status(db: Db, p: Principal = require("newsletter.manage")):
    """Whether editions can go out, and why not (the switch, the sender's details the law needs, email delivery)."""
    from app.services.promotions import setting  # noqa: PLC0415

    return {
        "enabled": bool(await get_setting(db, "newsletter.enabled")),
        "marketing_ready": await consent.marketing_ready(db),
        "email_enabled": bool(await get_setting(db, "notifications.email_enabled")),
        "weekday": int(await get_setting(db, "newsletter.weekday")),
        "hour": int(await get_setting(db, "newsletter.hour")),
        "sponsorship_enabled": (await setting(db, "newsletter")).enabled,
        "subscribers": await db.scalar(
            select(func.count())
            .select_from(User)
            .join(MemberSettings, MemberSettings.user_id == User.id)
            .where(MemberSettings.newsletter == "on", User.status == "active")
        )
        or 0,
    }


@router.get("/admin/newsletter/notes")
async def list_notes(db: Db, p: Principal = require("newsletter.manage"), page: Annotated[int, Query(ge=1)] = 1):
    total = await db.scalar(select(func.count()).select_from(NewsletterNote))
    off, lim = page_bounds(page, 30)
    rows = (await db.execute(select(NewsletterNote).order_by(NewsletterNote.week.desc()).offset(off).limit(lim))).scalars()
    return paged([_note_out(n) for n in rows], total, page, 30)


class NoteIn(BaseModel):
    week: date
    country_id: uuid.UUID | None = None
    city_id: uuid.UUID | None = None
    title_en: str = Field(min_length=1, max_length=150)
    title_fa: str = Field(min_length=1, max_length=150)
    body_en: str = Field(min_length=1, max_length=3000)
    body_fa: str = Field(min_length=1, max_length=3000)

    @field_validator("title_en", "title_fa", "body_en", "body_fa")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v

    @model_validator(mode="after")
    def _monday(self):
        self.week = newsletter.week_of(self.week)
        return self


async def _check(db, body: NoteIn) -> None:
    if body.city_id is not None and body.country_id is None:
        city = await db.get(City, body.city_id)
        body.country_id = city.country_id if city else None
    if body.country_id is not None:
        await check_place(db, body.country_id, body.city_id)
    elif body.city_id is not None:
        raise ApiError(422, "invalid_place", "Choose an available city.", field="city_id")
    same = await db.scalar(
        select(NewsletterNote.id).where(
            NewsletterNote.week == body.week,
            NewsletterNote.country_id.is_(None) if body.country_id is None else NewsletterNote.country_id == body.country_id,
            NewsletterNote.city_id.is_(None) if body.city_id is None else NewsletterNote.city_id == body.city_id,
        )
    )
    return same


@router.post("/admin/newsletter/notes", status_code=201)
async def create_note(body: NoteIn, request: Request, db: Db, p: Principal = require("newsletter.manage")):
    if await _check(db, body):
        raise ApiError(409, "note_exists", "There's already a note for this week and place.")
    n = NewsletterNote(**body.model_dump(), created_by=p.user.id)
    db.add(n)
    await db.flush()
    audit(
        db,
        "newsletter.note_created",
        actor_id=p.user.id,
        target_type="newsletter_note",
        target_id=n.id,
        ip=client_ip(request),
        week=n.week.isoformat(),
    )
    await db.commit()
    return _note_out(n)


@router.put("/admin/newsletter/notes/{note_id}")
async def update_note(note_id: uuid.UUID, body: NoteIn, request: Request, db: Db, p: Principal = require("newsletter.manage")):
    n = await db.get(NewsletterNote, note_id)
    if n is None:
        raise not_found("Note")
    same = await _check(db, body)
    if same and same != n.id:
        raise ApiError(409, "note_exists", "There's already a note for this week and place.")
    for k, v in body.model_dump().items():
        setattr(n, k, v)
    audit(
        db,
        "newsletter.note_updated",
        actor_id=p.user.id,
        target_type="newsletter_note",
        target_id=n.id,
        ip=client_ip(request),
        week=n.week.isoformat(),
    )
    await db.commit()
    return _note_out(n)


@router.delete("/admin/newsletter/notes/{note_id}", status_code=204)
async def delete_note(note_id: uuid.UUID, request: Request, db: Db, p: Principal = require("newsletter.manage")):
    n = await db.get(NewsletterNote, note_id)
    if n is None:
        raise not_found("Note")
    audit(
        db,
        "newsletter.note_deleted",
        actor_id=p.user.id,
        target_type="newsletter_note",
        target_id=n.id,
        ip=client_ip(request),
        week=n.week.isoformat(),
    )
    await db.delete(n)
    await db.commit()


@router.get("/admin/newsletter/editions")
async def editions(db: Db, p: Principal = require("newsletter.manage"), page: Annotated[int, Query(ge=1)] = 1):
    stmt = (
        select(NewsletterEdition, Country, City)
        .join(Country, Country.id == NewsletterEdition.country_id)
        .outerjoin(City, City.id == NewsletterEdition.city_id)
        .order_by(NewsletterEdition.created_at.desc())
    )
    total = await db.scalar(select(func.count()).select_from(NewsletterEdition))
    off, lim = page_bounds(page, 30)
    items = []
    for e, c, city in (await db.execute(stmt.offset(off).limit(lim))).all():
        content = e.content or {}
        items.append(
            {
                "id": str(e.id),
                "week": e.week.isoformat(),
                "status": e.status,
                "recipients": e.recipients,
                "sent_at": e.sent_at,
                "country": {"code": c.code, "name_en": c.name_en, "name_fa": c.name_fa},
                "city": {"slug": city.slug, "name_en": city.name_en, "name_fa": city.name_fa} if city else None,
                "counts": {k: len(content.get(k) or []) for k in ("events", "businesses", "offers", "collections", "sponsored")},
                "note": bool(content.get("note")),
            }
        )
    return paged(items, total, page, 30)


@router.get("/admin/newsletter/preview")
async def preview(
    db: Db,
    p: Principal = require("newsletter.manage"),
    country_id: uuid.UUID | None = None,
    city_id: uuid.UUID | None = None,
    lang: Annotated[str, Query(pattern="^(en|fa)$")] = "en",
):
    """What this week's edition for a place would hold now (nothing is sent or stored)."""
    if city_id is not None:
        city = await db.get(City, city_id)
        if city is None:
            raise not_found("City")
        country = await db.get(Country, city.country_id)
    elif country_id is not None:
        country, city = await db.get(Country, country_id), None
        if country is None:
            raise not_found("Country")
    else:
        raise ApiError(422, "invalid_place", "Choose a country or city.", field="country_id")
    out = await newsletter.preview(db, country, city, lang)
    return {"has_content": out["has_content"], "subscribers": out["subscribers"], "sections": out["sections"], "note": out["note"]}


# ---------- referrals ----------


@router.get("/admin/referrals")
async def referrals(db: Db, p: Principal = require("referrals.read"), page: Annotated[int, Query(ge=1)] = 1):
    """Who referred whom (emails masked), whether the person confirmed their email, and any reward."""
    total = await db.scalar(select(func.count()).select_from(Referral))
    off, lim = page_bounds(page, 50)
    rows = list((await db.execute(select(Referral).order_by(Referral.created_at.desc()).offset(off).limit(lim))).scalars())
    ids = {r.referrer_id for r in rows} | {r.referred_id for r in rows}
    users = {u.id: u for u in (await db.execute(select(User).where(User.id.in_(ids)))).scalars()} if ids else {}

    def who(uid):
        u = users.get(uid)
        return {"id": str(u.id), "name": u.display_name, "email": mask_email(u.email)} if u else None

    cfg = await reward_config(db)
    return paged(
        [
            {
                "id": str(r.id),
                "referrer": who(r.referrer_id),
                "referred": who(r.referred_id),
                "created_at": r.created_at,
                "confirmed_at": r.confirmed_at,
                "reward": r.reward,
                "reward_days": r.reward_days,
            }
            for r in rows
        ],
        total,
        page,
        50,
    ) | {
        "enabled": bool(await get_setting(db, "referrals.enabled")),
        "reward": {"days": cfg[0], "placement": cfg[1]} if cfg else None,
        "confirmed": await db.scalar(select(func.count()).select_from(Referral).where(Referral.confirmed_at.is_not(None))) or 0,
    }
