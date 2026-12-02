"""Uploads. Anyone with `media.upload` (every member) uploads files and manages their own; `media.manage` sees and
removes everyone's. Another person's file looks exactly like a missing one (404), unless it's public and published.
"""

import asyncio
import hashlib
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import Select, func, or_, select
from starlette.datastructures import UploadFile

from app.core.config import get_settings
from app.core.deps import Db, MaybePrincipal, Principal, client_ip, require
from app.core.errors import ApiError, not_found
from app.models import Media, ModerationEvent, User
from app.routers.common import like, page_bounds, paged
from app.services import moderation as mod
from app.services import trust
from app.services.audit import audit
from app.services.media import check, clean_name
from app.services.privacy import mask_email
from app.services.registry import get_setting
from app.services.storage import get_storage

router = APIRouter(tags=["media"])
MB = 1024 * 1024
EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "application/pdf": "pdf"}


def media_out(m: Media, reason: tuple[str | None, str] | None = None, owner: User | None = None) -> dict:
    out = {
        "id": m.id,
        "kind": m.kind,
        "mime": m.mime,
        "size": m.size,
        "width": m.width,
        "height": m.height,
        "original_name": m.original_name,
        "visibility": m.visibility,
        "status": m.status,
        "status_changed_at": m.status_changed_at,
        "status_reason": reason[0] if reason and m.status in mod.NEEDS_REASON else None,
        "status_note": reason[1] if reason and m.status in mod.NEEDS_REASON else "",
        "alt_en": m.alt_en,
        "alt_fa": m.alt_fa,
        "created_at": m.created_at,
        "url": f"/api/media/{m.id}/file",
    }
    if owner is not None:
        out |= {"owner_id": owner.id, "owner_email": mask_email(owner.email), "owner_name": owner.display_name}
    return out


def can_see(m: Media, p: Principal | None) -> bool:
    if m.status == "published" and m.visibility == "public":
        return True
    return p is not None and (m.owner_id == p.user.id or p.can("media.manage"))


async def _visible(db, media_id: uuid.UUID, p: Principal | None) -> Media:
    m = await db.get(Media, media_id)
    if m is None or not can_see(m, p):
        raise not_found("File")
    return m


async def _own(db, media_id: uuid.UUID, p: Principal) -> Media:
    m = await db.get(Media, media_id)
    if m is None or m.owner_id != p.user.id:
        raise not_found("File")
    return m


async def _read_limited(upload: UploadFile, limit: int) -> bytes:
    chunks, total = [], 0
    while chunk := await upload.read(256 * 1024):
        total += len(chunk)
        if total > limit:
            raise ApiError(413, "file_too_large", "The file is too large.", field="file", max_mb=limit // MB)
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/media", status_code=201)
async def upload(request: Request, db: Db, p: Principal = require("media.upload")):
    await trust.limit(db, f"upload:{p.user.id}", get_settings().rl_upload, user=p.user, ip=client_ip(request))
    limit = int(await get_setting(db, "media.max_upload_mb")) * MB
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit + 64 * 1024:
        raise ApiError(413, "file_too_large", "The file is too large.", field="file", max_mb=limit // MB)
    try:
        form = await request.form(max_files=1, max_fields=4)
    except Exception:  # noqa: BLE001 - malformed multipart
        raise ApiError(422, "invalid_input", "Send the file as multipart form data.", field="file") from None
    upload_file = form.get("file")
    if not isinstance(upload_file, UploadFile):
        raise ApiError(422, "invalid_input", "Choose a file.", field="file")
    try:
        data = await _read_limited(upload_file, limit)
    finally:
        await form.close()
    if not data:
        raise ApiError(422, "invalid_input", "The file is empty.", field="file")
    used = await db.scalar(select(func.coalesce(func.sum(Media.size), 0)).where(Media.owner_id == p.user.id))
    quota = int(await get_setting(db, "media.user_quota_mb")) * MB
    checked = await asyncio.to_thread(check, data)
    if (used or 0) + len(checked.data) > quota:
        raise ApiError(413, "quota_exceeded", "You've used all your upload space.", field="file")
    pre = await mod.must_review(db, "media", p.user)
    storage = get_storage()
    key = storage.new_key()
    await asyncio.to_thread(storage.put, key, checked.data)
    vis = form.get("visibility")
    m = Media(
        owner_id=p.user.id,
        kind=checked.kind,
        mime=checked.mime,
        size=len(checked.data),
        width=checked.width,
        height=checked.height,
        sha256=hashlib.sha256(checked.data).hexdigest(),
        storage_key=key,
        original_name=clean_name(upload_file.filename),
        visibility="private" if checked.kind == "document" or vis == "private" else "public",
        status="pending" if pre else "published",
    )
    db.add(m)
    try:
        await db.flush()
        db.add(ModerationEvent(target_type="media", target_id=str(m.id), from_status="draft", to_status=m.status, actor_id=p.user.id))
        await db.commit()
    except Exception:
        await asyncio.to_thread(storage.delete, key)
        raise
    return media_out(m)


@router.get("/me/media")
async def my_media(
    db: Db,
    p: Principal = require("media.upload"),
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 24,
):
    stmt = select(Media).where(Media.owner_id == p.user.id)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    used = await db.scalar(select(func.coalesce(func.sum(Media.size), 0)).where(Media.owner_id == p.user.id))
    off, lim = page_bounds(page, size)
    rows = list((await db.execute(stmt.order_by(Media.created_at.desc(), Media.id).offset(off).limit(lim))).scalars())
    reasons = await mod.latest_reasons(db, "media", [str(m.id) for m in rows])
    out = paged([media_out(m, reasons.get(str(m.id))) for m in rows], total, page, size)
    out["used_bytes"] = used
    out["quota_bytes"] = int(await get_setting(db, "media.user_quota_mb")) * MB
    out["pre_approval"] = await mod.needs_approval(db, mod.MODERATABLE["media"])
    return out


@router.get("/media/{media_id}")
async def get_media(media_id: uuid.UUID, db: Db, p: MaybePrincipal):
    m = await _visible(db, media_id, p)
    return media_out(m)


@router.get("/media/{media_id}/file")
async def media_file(media_id: uuid.UUID, db: Db, p: MaybePrincipal):
    m = await _visible(db, media_id, p)
    storage = get_storage()
    if not storage.exists(m.storage_key):
        raise not_found("File")
    inline = m.kind == "image"
    stem = (m.original_name.rsplit(".", 1)[0] if m.original_name else "") or "file"
    return FileResponse(
        storage.path(m.storage_key),
        media_type=m.mime,
        filename=f"{stem}.{EXT[m.mime]}",
        content_disposition_type="inline" if inline else "attachment",
        headers={"Content-Security-Policy": "default-src 'none'; sandbox", "Cross-Origin-Resource-Policy": "same-origin"},
    )


class MediaPatch(BaseModel):
    alt_en: str | None = Field(default=None, max_length=300)
    alt_fa: str | None = Field(default=None, max_length=300)
    visibility: Literal["public", "private"] | None = None


@router.patch("/media/{media_id}")
async def update_media(media_id: uuid.UUID, body: MediaPatch, db: Db, p: Principal = require("media.upload")):
    m = await _own(db, media_id, p)
    changes = body.model_dump(exclude_none=True)
    if changes.get("visibility") == "public" and m.kind == "document":
        raise ApiError(422, "document_private", "Documents stay private.", field="visibility")
    for k, v in changes.items():
        setattr(m, k, v.strip() if isinstance(v, str) and k.startswith("alt") else v)
    await db.commit()
    reasons = await mod.latest_reasons(db, "media", [str(m.id)])
    return media_out(m, reasons.get(str(m.id)))


class OwnerStatusIn(BaseModel):
    status: Literal["draft", "pending", "published", "archived"]


@router.post("/media/{media_id}/status")
async def media_status(media_id: uuid.UUID, body: OwnerStatusIn, request: Request, db: Db, p: Principal = require("media.upload")):
    m = await _own(db, media_id, p)
    await mod.transition(db, "media", m, body.status, actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    await db.commit()
    reasons = await mod.latest_reasons(db, "media", [str(m.id)])
    return media_out(m, reasons.get(str(m.id)))


async def _delete(db, m: Media, p: Principal, request: Request, *, by_admin: bool) -> None:
    audit(
        db,
        "media.deleted",
        actor_id=p.user.id,
        target_type="media",
        target_id=m.id,
        ip=client_ip(request),
        owner_id=m.owner_id,
        name=m.original_name,
        by_admin=by_admin,
    )
    key = m.storage_key
    await db.delete(m)
    await db.commit()
    await asyncio.to_thread(get_storage().delete, key)


@router.delete("/media/{media_id}", status_code=204)
async def delete_media(media_id: uuid.UUID, request: Request, db: Db, p: Principal = require("media.upload")):
    await _delete(db, await _own(db, media_id, p), p, request, by_admin=False)


# ---------- administration ----------


@router.get("/admin/media")
async def admin_media(
    db: Db,
    p: Principal = require("media.manage"),
    q: Annotated[str | None, Query(max_length=200)] = None,
    kind: Annotated[str | None, Query(pattern="^(image|document)$")] = None,
    status: Annotated[str | None, Query(pattern="^(draft|pending|published|rejected|suspended|archived)$")] = None,
    owner: uuid.UUID | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 24,
):
    stmt: Select = select(Media, User).join(User, User.id == Media.owner_id)
    if q and q.strip():
        pat = like(q.strip())
        stmt = stmt.where(
            or_(User.email.ilike(pat, escape="\\"), User.display_name.ilike(pat, escape="\\"), Media.original_name.ilike(pat, escape="\\"))
        )
    if kind:
        stmt = stmt.where(Media.kind == kind)
    if status:
        stmt = stmt.where(Media.status == status)
    if owner:
        stmt = stmt.where(Media.owner_id == owner)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(Media.created_at.desc(), Media.id).offset(off).limit(lim))).all()
    reasons = await mod.latest_reasons(db, "media", [str(m.id) for m, _ in rows])
    return paged([media_out(m, reasons.get(str(m.id)), u) for m, u in rows], total, page, size)


@router.delete("/admin/media/{media_id}", status_code=204)
async def admin_delete_media(media_id: uuid.UUID, request: Request, db: Db, p: Principal = require("media.manage")):
    m = await db.get(Media, media_id)
    if m is None:
        raise not_found("File")
    await _delete(db, m, p, request, by_admin=True)
