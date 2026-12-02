"""Translation management: interface-text overrides (served to the web app) and content translations."""

import hashlib
import json
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import aliased

from app.core.deps import Db, Principal, client_ip, require
from app.core.errors import ApiError, not_found
from app.models import TranslationOverride, User
from app.routers.common import page_bounds, paged
from app.services import translations as tr
from app.services.audit import audit

router = APIRouter(tags=["translations"])
Locale = Literal["fa", "en"]


@router.get("/i18n/{locale}/overrides")
async def overrides(locale: Annotated[Locale, Path()], request: Request, response: Response, db: Db):
    """The administrators' replacements for interface texts in one language ({key: text}). Public and cacheable."""
    rows = (await db.execute(select(TranslationOverride.key, TranslationOverride.value).where(TranslationOverride.locale == locale))).all()
    known = tr.catalogue()
    data = {k: v for k, v in rows if k in known}
    body = json.dumps(data, ensure_ascii=False, sort_keys=True)
    etag = '"' + hashlib.sha256(body.encode()).hexdigest()[:32] + '"'
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = "public, max-age=60"
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "public, max-age=60"})
    return data


def _override_out(o: TranslationOverride, by: str | None = None) -> dict:
    return {"id": o.id, "key": o.key, "locale": o.locale, "value": o.value, "updated_at": o.updated_at, "updated_by_name": by}


@router.get("/admin/translations/overrides")
async def list_overrides(db: Db, p: Principal = require("translations.manage"), locale: Locale | None = None):
    By = aliased(User)
    stmt = select(TranslationOverride, By.display_name).outerjoin(By, By.id == TranslationOverride.updated_by)
    if locale:
        stmt = stmt.where(TranslationOverride.locale == locale)
    rows = (await db.execute(stmt.order_by(TranslationOverride.key, TranslationOverride.locale))).all()
    return {"items": [_override_out(o, by) for o, by in rows], "messages": len(tr.catalogue())}


class OverrideIn(BaseModel):
    key: str = Field(min_length=1, max_length=128)
    locale: Locale
    value: str | dict[str, str]


@router.put("/admin/translations/overrides")
async def set_override(body: OverrideIn, request: Request, db: Db, p: Principal = require("translations.manage")):
    value = tr.clean_override(body.key, body.locale, body.value)
    o = (
        await db.execute(select(TranslationOverride).where(TranslationOverride.key == body.key, TranslationOverride.locale == body.locale))
    ).scalar_one_or_none()
    before = o.value if o else None
    if o is None:
        o = TranslationOverride(key=body.key, locale=body.locale, value=value, updated_by=p.user.id)
        db.add(o)
    else:
        o.value, o.updated_by = value, p.user.id
    await db.flush()
    audit(
        db,
        "translation.override_set",
        actor_id=p.user.id,
        target_type="message",
        target_id=body.key,
        ip=client_ip(request),
        locale=body.locale,
        before=before,
        after=value,
    )
    await db.commit()
    return _override_out(o, p.user.display_name)


@router.delete("/admin/translations/overrides/{override_id}", status_code=204)
async def reset_override(override_id: uuid.UUID, request: Request, db: Db, p: Principal = require("translations.manage")):
    """Goes back to the bundled text."""
    o = await db.get(TranslationOverride, override_id)
    if o is None:
        raise not_found("Override")
    audit(
        db,
        "translation.override_reset",
        actor_id=p.user.id,
        target_type="message",
        target_id=o.key,
        ip=client_ip(request),
        locale=o.locale,
        before=o.value,
    )
    await db.delete(o)
    await db.commit()


# ---------- content ----------


@router.get("/admin/translations/content")
async def content(
    db: Db,
    p: Principal = require("translations.manage"),
    type: Annotated[str | None, Query(max_length=32)] = None,
    missing: Literal["any", "fa", "en", "none"] = "any",
    q: Annotated[str, Query(max_length=120)] = "",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    """Rows with texts in both languages, by default those missing one of them."""
    kinds = [type] if type else list(tr.TRANSLATABLE)
    if type and type not in tr.TRANSLATABLE:
        raise not_found("Content type")
    counts: dict[str, int] = {}
    items: list[dict] = []
    for kind in kinds:
        t = tr.TRANSLATABLE[kind]
        stmt = select(t.model)
        cols = [getattr(t.model, f"{f}_{lang}") for f in t.fields for lang in ("en", "fa")]
        if q.strip():
            stmt = stmt.where(or_(*[c.ilike(f"%{q.strip()}%") for c in cols]))
        rows = [r for r in (await db.execute(stmt)).scalars() if t.where is None or t.where(r)]
        out = [tr.row_out(kind, t, r) for r in rows]
        counts[kind] = sum(1 for o in out if o["missing"])
        if missing == "any":
            out = [o for o in out if o["missing"]]
        elif missing in ("fa", "en"):
            out = [o for o in out if missing in o["missing"]]
        items += sorted(out, key=lambda o: o["label"] or "")
    total = len(items)
    off, lim = page_bounds(page, size)
    return paged(items[off : off + lim], total, page, size) | {"missing_by_type": counts, "types": list(tr.TRANSLATABLE)}


class ContentIn(BaseModel):
    fields: dict[str, dict[Locale, str]]


@router.patch("/admin/translations/content/{kind}/{row_id}")
async def update_content(kind: str, row_id: str, body: ContentIn, request: Request, db: Db, p: Principal = require("translations.manage")):
    t = tr.TRANSLATABLE.get(kind)
    if t is None:
        raise not_found("Content type")
    pk_col = t.model.__mapper__.primary_key[0]
    key: object = row_id
    if pk_col.type.python_type is uuid.UUID:
        try:
            key = uuid.UUID(row_id)
        except ValueError:
            raise not_found("Item") from None
    row = await db.get(t.model, key)
    if row is None or (t.where is not None and not t.where(row)):
        raise not_found("Item")
    changed: list[str] = []
    for f, langs in body.fields.items():
        if f not in t.fields:
            raise ApiError(422, "invalid_input", "Unknown field.", field=f)
        for lang, text in langs.items():
            col = f"{f}_{lang}"
            text = text.strip()
            if f in t.required and not text:
                raise ApiError(422, "invalid_input", "This text is required.", field=col)
            limit = tr.max_length(t.model, col)
            if limit and len(text) > limit:
                raise ApiError(422, "invalid_input", "This text is too long.", field=col)
            if getattr(row, col) != text:
                setattr(row, col, text)
                changed.append(col)
    if changed:
        if t.after is not None:
            await db.flush()
            await t.after(db, row)
        audit(
            db,
            "translation.content_updated",
            actor_id=p.user.id,
            target_type=kind,
            target_id=tr.pk_value(row),
            ip=client_ip(request),
            fields=changed,
        )
        await db.commit()
    return tr.row_out(kind, t, row)
