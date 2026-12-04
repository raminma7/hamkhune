"""Community groups (Phase 8): browsing and proposing groups, joining, discussions and comments, group admins' controls,
invitations, and the administration's view of every group (with members' emails masked).

Everything needs the "community" feature. Private groups answer 404 to anyone who isn't a member; closed groups show
their description to everyone and their posts only to members (403 `members_only`). See app/services/community.py.
"""

import uuid
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, or_, select

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import Db, MaybePrincipal, Principal, client_ip, require
from app.core.errors import ApiError, not_found
from app.core.security import hash_token, new_token
from app.models import City, CommunityGroup, Country, GroupComment, GroupInvite, GroupMember, GroupPost, User
from app.models.base import utcnow
from app.routers.common import like, page_bounds, paged
from app.services import community as cm
from app.services import moderation as mod
from app.services import trust
from app.services.audit import audit
from app.services.events import new_slug
from app.services.notifications import notify, send_outgoing
from app.services.privacy import mask_email
from app.services.registry import get_setting, require_feature
from app.services.textnorm import normalize

router = APIRouter(tags=["community"], dependencies=[require_feature("community")])
admin = APIRouter(tags=["community-admin"])
INVITE_DAYS = 7


async def _place(db, g: CommunityGroup) -> dict:
    c = await db.get(Country, g.country_id)
    city = await db.get(City, g.city_id) if g.city_id else None
    return {
        "country": {"id": str(c.id), "code": c.code, "name_en": c.name_en, "name_fa": c.name_fa} if c else None,
        "city": {"id": str(city.id), "slug": city.slug, "name_en": city.name_en, "name_fa": city.name_fa} if city else None,
    }


def _membership(m: GroupMember | None) -> dict | None:
    if m is None:
        return None
    return {"role": m.role, "status": m.status, "joined_at": m.joined_at}


async def _group_out(db, g: CommunityGroup, m: GroupMember | None, p: Principal | None) -> dict:
    manage = bool(p and p.can("community.manage"))
    return {
        "id": str(g.id),
        "slug": g.slug,
        "name": g.name,
        "description": g.description,
        "rules": g.rules,
        "privacy": g.privacy,
        "posting": g.posting,
        "status": g.status,
        "member_count": g.member_count,
        "created_at": g.created_at,
        **await _place(db, g),
        "membership": _membership(m),
        "can": {
            "read": cm.can_read(g, m, manage),
            "post": g.status == "published" and cm.is_active(m) and (g.posting == "members" or cm.is_admin(m)),
            "announce": g.status == "published" and cm.is_admin(m),
            "admin": cm.is_admin(m),
            "join": g.status == "published" and m is None and g.privacy != "private" and p is not None,
            "report": g.status == "published" and p is not None and not (m and m.role == "owner"),
        },
    }


def _author(u: User | None) -> dict | None:
    return {"id": str(u.id), "name": u.display_name} if u else None


async def _authors(db, ids: set) -> dict:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: u for u in (await db.execute(select(User).where(User.id.in_(ids)))).scalars()}


def _post_out(post: GroupPost, authors: dict, me: uuid.UUID | None, admin_view: bool = False) -> dict:
    hidden = post.hidden_at is not None
    show = admin_view or not hidden
    return {
        "id": str(post.id),
        "kind": post.kind,
        "title": post.title if show else "",
        "body": post.body if show else "",
        "pinned": post.pinned,
        "locked": post.locked,
        "hidden": hidden,
        "status": post.status,
        "comment_count": post.comment_count,
        "author": _author(authors.get(post.author_id)),
        "mine": me is not None and post.author_id == me,
        "edited_at": post.edited_at,
        "created_at": post.created_at,
    }


def _comment_out(c: GroupComment, authors: dict, me: uuid.UUID | None, admin_view: bool = False) -> dict:
    hidden = c.hidden_at is not None
    return {
        "id": str(c.id),
        "body": c.body if (admin_view or not hidden) else "",
        "hidden": hidden,
        "status": c.status,
        "author": _author(authors.get(c.author_id)),
        "mine": me is not None and c.author_id == me,
        "edited_at": c.edited_at,
        "created_at": c.created_at,
    }


def _audit(db, request: Request, p: Principal, action: str, g: CommunityGroup, **extra) -> None:
    audit(db, action, actor_id=p.user.id, target_type="group", target_id=g.id, ip=client_ip(request), group=g.slug, **extra)


# ---------- browsing and proposing ----------


@router.get("/groups")
async def list_groups(
    db: Db,
    p: MaybePrincipal,
    country_id: uuid.UUID | None = None,
    city_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=50)] = 20,
):
    """Published groups in enabled places: public and closed ones for everyone, private ones only for their members."""
    stmt = (
        select(CommunityGroup)
        .join(Country, Country.id == CommunityGroup.country_id)
        .outerjoin(City, City.id == CommunityGroup.city_id)
        .where(CommunityGroup.status == "published", Country.enabled, or_(CommunityGroup.city_id.is_(None), City.enabled))
    )
    mine = select(GroupMember.group_id).where(GroupMember.user_id == (p.user.id if p else uuid.uuid4()), GroupMember.status == "active")
    stmt = stmt.where(or_(CommunityGroup.privacy != "private", CommunityGroup.id.in_(mine)))
    if p:
        banned = select(GroupMember.group_id).where(GroupMember.user_id == p.user.id, GroupMember.status == "banned")
        stmt = stmt.where(or_(CommunityGroup.privacy == "public", CommunityGroup.privacy == "closed", CommunityGroup.id.not_in(banned)))
    if country_id:
        stmt = stmt.where(CommunityGroup.country_id == country_id)
    if city_id:
        stmt = stmt.where(CommunityGroup.city_id == city_id)
    if q and q.strip():
        stmt = stmt.where(
            or_(CommunityGroup.name.ilike(like(q.strip()), escape="\\"), CommunityGroup.description.ilike(like(q.strip()), escape="\\"))
        )
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = list((await db.execute(stmt.order_by(CommunityGroup.member_count.desc(), CommunityGroup.name).offset(off).limit(lim))).scalars())
    items = []
    for g in rows:
        m = await cm.member(db, g.id, p.user.id if p else None)
        items.append(await _group_out(db, g, m, p))
    return paged(items, total, page, size)


class GroupIn(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=2000)
    rules: str = Field(default="", max_length=3000)
    country_id: uuid.UUID
    city_id: uuid.UUID | None = None
    privacy: Literal["public", "closed", "private"] = "public"
    posting: Literal["members", "admins"] = "members"

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 3:
            raise ValueError("too short")
        return v


@router.post("/groups", status_code=201)
async def propose(body: GroupIn, request: Request, db: Db, p: Principal = require("group.create")):
    """A member proposes a country or city group; it waits for a moderator (while that setting is on)."""
    await trust.limit(db, f"group:{p.user.id}", get_settings().rl_group, user=p.user, ip=client_ip(request))
    await cm.check_place(db, body.country_id, body.city_id)
    owned = await db.scalar(
        select(func.count())
        .select_from(CommunityGroup)
        .where(CommunityGroup.owner_id == p.user.id, CommunityGroup.status.not_in(("archived", "rejected")))
    )
    if (owned or 0) >= int(await get_setting(db, "community.max_groups_per_member")):
        raise ApiError(409, "group_limit", "You already run as many groups as allowed.")
    norm = normalize(body.name)
    same = (
        await db.execute(
            select(CommunityGroup.name).where(
                CommunityGroup.country_id == body.country_id,
                CommunityGroup.city_id.is_(None) if body.city_id is None else CommunityGroup.city_id == body.city_id,
                CommunityGroup.status.in_(("pending", "published")),
            )
        )
    ).scalars()
    if any(normalize(n) == norm for n in same):
        raise ApiError(409, "group_exists", "A group with this name already exists here.")
    g = CommunityGroup(
        slug=await new_slug(db, CommunityGroup, body.name, fallback="group"),
        name=body.name,
        description=body.description.strip(),
        rules=body.rules.strip(),
        country_id=body.country_id,
        city_id=body.city_id,
        privacy=body.privacy,
        posting=body.posting,
        owner_id=p.user.id,
        status="draft",
    )
    db.add(g)
    await db.flush()
    _audit(db, request, p, "group.proposed", g)
    hold = await trust.check_text(db, p.user, "group", g.id, g.name, g.description, g.rules)
    to = "pending" if hold or await mod.must_review(db, "group", p.user) else "published"
    out = await mod.transition(db, "group", g, to, actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    await db.commit()
    await send_outgoing(out)
    return await _group_out(db, g, await cm.member(db, g.id, p.user.id), p)


@router.get("/groups/{ref}")
async def group_detail(ref: str, db: Db, p: MaybePrincipal):
    g, m = await cm.load(db, ref, p)
    return await _group_out(db, g, m, p)


class GroupPatch(BaseModel):
    name: str | None = Field(None, min_length=3, max_length=120)
    description: str | None = Field(None, max_length=2000)
    rules: str | None = Field(None, max_length=3000)
    privacy: Literal["public", "closed", "private"] | None = None
    posting: Literal["members", "admins"] | None = None


@router.patch("/groups/{ref}")
async def update_group(ref: str, body: GroupPatch, request: Request, db: Db, p: Principal = require()):
    """Group admins change the description, rules, privacy and who may post. (The proposer can also correct a group
    that is still waiting or was rejected.)"""
    g, m = await cm.load(db, ref, p)
    if not (cm.is_admin(m) or (g.owner_id == p.user.id and g.status in ("pending", "rejected", "draft"))):
        raise ApiError(403, "group_admin_required", "Only the group's admins can do this.")
    changes = {k: v for k, v in body.model_dump(exclude_none=True).items() if getattr(g, k) != v}
    for k, v in changes.items():
        setattr(g, k, v.strip() if isinstance(v, str) else v)
    if changes:
        _audit(db, request, p, "group.updated", g, fields=sorted(changes))
        await trust.check_text(db, p.user, "group", g.id, g.name, g.description, g.rules)
    await db.commit()
    return await _group_out(db, g, m, p)


@router.post("/groups/{ref}/submit")
async def resubmit(ref: str, request: Request, db: Db, p: Principal = require()):
    """The proposer sends a rejected group for review again."""
    g, m = await cm.load(db, ref, p)
    if g.owner_id != p.user.id:
        raise not_found("Group")
    out = await mod.transition(db, "group", g, "pending", actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    await db.commit()
    await send_outgoing(out)
    return await _group_out(db, g, m, p)


# ---------- membership ----------


@router.post("/groups/{ref}/join")
async def join(ref: str, request: Request, db: Db, p: Principal = require()):
    """Public: you're in. Closed: a request for the group's admins. Private: only by invitation (404)."""
    await ratelimit.hit(f"follow:{p.user.id}", get_settings().rl_follow)
    g, m = await cm.load(db, ref, p)
    if g.status != "published" or g.privacy == "private":
        raise not_found("Group")
    if m is not None:
        if m.status == "banned":
            raise ApiError(403, "group_banned", "You can't join this group.")
        return await _group_out(db, g, m, p)
    out: list = []
    if g.privacy == "public":
        m = GroupMember(group_id=g.id, user_id=p.user.id, role="member", status="active", joined_at=utcnow())
        db.add(m)
        await cm.recount(db, g)
    else:
        m = GroupMember(group_id=g.id, user_id=p.user.id, role="member", status="requested")
        db.add(m)
        await db.flush()
        out += await cm.tell_admins(db, g, "group.join_requested", member=p.user.display_name)
    await db.commit()
    await send_outgoing(out)
    return await _group_out(db, g, m, p)


@router.post("/groups/{ref}/leave")
async def leave(ref: str, db: Db, p: Principal = require()):
    g, m = await cm.load(db, ref, p)
    if m is None or m.status == "banned":
        return await _group_out(db, g, m, p)
    if m.role == "owner" and m.status == "active":
        raise ApiError(409, "owner_must_transfer", "Hand the group to another member before leaving.")
    await db.delete(m)
    await cm.recount(db, g)
    await db.commit()
    if not cm.can_see(g, None, p.user.id):
        return {"left": True}
    return await _group_out(db, g, None, p)


@router.get("/groups/{ref}/members")
async def members(ref: str, db: Db, p: Principal = require(), page: Annotated[int, Query(ge=1)] = 1):
    """Display names and roles, for the group's own members only."""
    g, m = await cm.load(db, ref, p)
    if not cm.is_active(m):
        raise ApiError(403, "members_only", "Join the group to see this.")
    stmt = (
        select(GroupMember, User)
        .join(User, User.id == GroupMember.user_id)
        .where(GroupMember.group_id == g.id, GroupMember.status == "active")
        .order_by(GroupMember.role.desc(), GroupMember.joined_at)
    )
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, 50)
    rows = (await db.execute(stmt.offset(off).limit(lim))).all()
    return paged(
        [{"user_id": str(u.id), "name": u.display_name, "role": gm.role, "joined_at": gm.joined_at} for gm, u in rows], total, page, 50
    )


# ---------- posts and comments ----------


def _readable(g, m, p: Principal | None) -> None:
    if not cm.can_read(g, m, bool(p and p.can("community.manage"))):
        raise ApiError(403, "members_only", "Join the group to see this.")


@router.get("/groups/{ref}/posts")
async def list_posts(
    ref: str, db: Db, p: MaybePrincipal, page: Annotated[int, Query(ge=1)] = 1, size: Annotated[int, Query(ge=1, le=50)] = 20
):
    g, m = await cm.load(db, ref, p)
    _readable(g, m, p)
    me = p.user.id if p else None
    stmt = select(GroupPost).where(
        GroupPost.group_id == g.id,
        or_(GroupPost.status == "published", GroupPost.author_id == (me or uuid.uuid4())),
        GroupPost.status.not_in(("archived", "draft")),
    )
    if not cm.is_admin(m):
        stmt = stmt.where(or_(GroupPost.hidden_at.is_(None), GroupPost.author_id == (me or uuid.uuid4())))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = list((await db.execute(stmt.order_by(GroupPost.pinned.desc(), GroupPost.created_at.desc()).offset(off).limit(lim))).scalars())
    authors = await _authors(db, {r.author_id for r in rows})
    return paged([_post_out(r, authors, me, cm.is_admin(m)) for r in rows], total, page, size)


class PostIn(BaseModel):
    title: str = Field(min_length=3, max_length=150)
    body: str = Field(min_length=1, max_length=5000)
    kind: Literal["discussion", "announcement"] = "discussion"


async def _status_for(db, user: User, target_type: str, target_id, *texts: str) -> str:
    hold = await trust.check_text(db, user, target_type, target_id, *texts)
    return "pending" if hold or await mod.must_review(db, target_type, user) else "published"


@router.post("/groups/{ref}/posts", status_code=201)
async def create_post(ref: str, body: PostIn, request: Request, db: Db, p: Principal = require()):
    g, m = await cm.load(db, ref, p)
    if g.status != "published" or not cm.is_active(m):
        raise ApiError(403, "members_only", "Join the group to post.")
    if (body.kind == "announcement" or g.posting == "admins") and not cm.is_admin(m):
        raise ApiError(403, "group_admin_required", "Only the group's admins can do this.")
    await trust.limit(db, f"post:{p.user.id}", get_settings().rl_post, user=p.user, ip=client_ip(request))
    post = GroupPost(
        group_id=g.id, author_id=p.user.id, kind=body.kind, title=" ".join(body.title.split()), body=body.body.strip(), status="draft"
    )
    db.add(post)
    await db.flush()
    to = await _status_for(db, p.user, "group_post", post.id, post.body + ("\n" + post.title if len(post.body) < 40 else ""))
    out = await mod.transition(db, "group_post", post, to, actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    if body.kind == "announcement":
        _audit(db, request, p, "group.announcement_posted", g, post=post.id)
    await db.commit()
    await send_outgoing(out)
    return _post_out(post, {p.user.id: p.user}, p.user.id)


async def _post(db, g: CommunityGroup, post_id: uuid.UUID) -> GroupPost:
    post = await db.get(GroupPost, post_id)
    if post is None or post.group_id != g.id or post.status in ("archived", "draft"):
        raise not_found("Post")
    return post


@router.get("/groups/{ref}/posts/{post_id}")
async def post_detail(ref: str, post_id: uuid.UUID, db: Db, p: MaybePrincipal):
    g, m = await cm.load(db, ref, p)
    _readable(g, m, p)
    post = await _post(db, g, post_id)
    me = p.user.id if p else None
    admin_view = cm.is_admin(m)
    if (post.status != "published" or post.hidden_at) and not (admin_view or post.author_id == me):
        raise not_found("Post")
    stmt = select(GroupComment).where(GroupComment.post_id == post.id, GroupComment.status.not_in(("archived", "draft")))
    if not admin_view:
        stmt = stmt.where(
            or_(GroupComment.status == "published", GroupComment.author_id == (me or uuid.uuid4())),
            or_(GroupComment.hidden_at.is_(None), GroupComment.author_id == (me or uuid.uuid4())),
        )
    comments = list((await db.execute(stmt.order_by(GroupComment.created_at).limit(500))).scalars())
    authors = await _authors(db, {post.author_id} | {c.author_id for c in comments})
    return _post_out(post, authors, me, admin_view) | {
        "comments": [_comment_out(c, authors, me, admin_view) for c in comments],
        "group": {"slug": g.slug, "name": g.name},
        "can_comment": cm.is_active(m) and post.status == "published" and not post.locked and post.hidden_at is None,
    }


class PostPatch(BaseModel):
    title: str | None = Field(None, min_length=3, max_length=150)
    body: str | None = Field(None, min_length=1, max_length=5000)


@router.patch("/groups/{ref}/posts/{post_id}")
async def edit_post(ref: str, post_id: uuid.UUID, body: PostPatch, db: Db, p: Principal = require()):
    g, m = await cm.load(db, ref, p)
    post = await _post(db, g, post_id)
    if post.author_id != p.user.id:
        raise not_found("Post")
    if post.status == "suspended":
        raise ApiError(409, "invalid_transition", "A moderator hid this post; it can't be changed.")
    if body.title is not None:
        post.title = " ".join(body.title.split())
    if body.body is not None:
        post.body = body.body.strip()
    post.edited_at = utcnow()
    if (
        await trust.check_text(db, p.user, "group_post", post.id, post.body + ("\n" + post.title if len(post.body) < 40 else ""))
        and post.status == "published"
    ):
        out = await mod.transition(db, "group_post", post, "pending", actor_id=None, role=mod.SYSTEM)
        await db.commit()
        await send_outgoing(out)
    else:
        await db.commit()
    return _post_out(post, {p.user.id: p.user}, p.user.id)


@router.delete("/groups/{ref}/posts/{post_id}", status_code=204)
async def delete_post(ref: str, post_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    g, m = await cm.load(db, ref, p)
    post = await _post(db, g, post_id)
    if post.author_id != p.user.id:
        raise not_found("Post")
    out = await mod.transition(db, "group_post", post, "archived", actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    await db.commit()
    await send_outgoing(out)


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


@router.post("/groups/{ref}/posts/{post_id}/comments", status_code=201)
async def add_comment(ref: str, post_id: uuid.UUID, body: CommentIn, request: Request, db: Db, p: Principal = require()):
    g, m = await cm.load(db, ref, p)
    if g.status != "published" or not cm.is_active(m):
        raise ApiError(403, "members_only", "Join the group to comment.")
    post = await _post(db, g, post_id)
    if not cm.post_visible(post):
        raise not_found("Post")
    if post.locked:
        raise ApiError(409, "post_locked", "Comments are closed on this post.")
    await trust.limit(db, f"comment:{p.user.id}", get_settings().rl_comment, user=p.user, ip=client_ip(request))
    c = GroupComment(post_id=post.id, group_id=g.id, author_id=p.user.id, body=body.body.strip(), status="draft")
    db.add(c)
    await db.flush()
    to = await _status_for(db, p.user, "group_comment", c.id, c.body)
    out = await mod.transition(db, "group_comment", c, to, actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    if to == "published":
        post.comment_count += 1
        if post.author_id and post.author_id != p.user.id:
            author = await db.get(User, post.author_id)
            if author is not None and cm.is_active(await cm.member(db, g.id, author.id)):
                out += await notify(
                    db,
                    author,
                    "group.post_reply",
                    link=f"/groups/{g.slug}/posts/{post.id}",
                    group=g.name,
                    post=post.title,
                    member=p.user.display_name,
                )
    await db.commit()
    await send_outgoing(out)
    return _comment_out(c, {p.user.id: p.user}, p.user.id)


async def _comment(db, g: CommunityGroup, post_id: uuid.UUID, comment_id: uuid.UUID) -> GroupComment:
    c = await db.get(GroupComment, comment_id)
    if c is None or c.group_id != g.id or c.post_id != post_id or c.status in ("archived", "draft"):
        raise not_found("Comment")
    return c


@router.patch("/groups/{ref}/posts/{post_id}/comments/{comment_id}")
async def edit_comment(ref: str, post_id: uuid.UUID, comment_id: uuid.UUID, body: CommentIn, db: Db, p: Principal = require()):
    g, _ = await cm.load(db, ref, p)
    c = await _comment(db, g, post_id, comment_id)
    if c.author_id != p.user.id:
        raise not_found("Comment")
    if c.status == "suspended":
        raise ApiError(409, "invalid_transition", "A moderator hid this comment; it can't be changed.")
    c.body, c.edited_at = body.body.strip(), utcnow()
    out: list = []
    if await trust.check_text(db, p.user, "group_comment", c.id, c.body) and c.status == "published":
        out = await mod.transition(db, "group_comment", c, "pending", actor_id=None, role=mod.SYSTEM)
    await db.commit()
    await send_outgoing(out)
    return _comment_out(c, {p.user.id: p.user}, p.user.id)


@router.delete("/groups/{ref}/posts/{post_id}/comments/{comment_id}", status_code=204)
async def delete_comment(ref: str, post_id: uuid.UUID, comment_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    g, _ = await cm.load(db, ref, p)
    c = await _comment(db, g, post_id, comment_id)
    if c.author_id != p.user.id:
        raise not_found("Comment")
    was_published = c.status == "published"
    out = await mod.transition(db, "group_comment", c, "archived", actor_id=p.user.id, role=mod.OWNER, ip=client_ip(request))
    post = await db.get(GroupPost, post_id)
    if was_published and post is not None:
        post.comment_count = max(post.comment_count - 1, 0)
    await db.commit()
    await send_outgoing(out)


# ---------- group admins ----------


@router.get("/groups/{ref}/manage")
async def manage(ref: str, db: Db, p: Principal = require()):
    """For the group's admins: join requests, members with roles, pending invitations (addresses masked)."""
    g, m = await cm.admin_of(db, ref, p)
    rows = (
        await db.execute(
            select(GroupMember, User)
            .join(User, User.id == GroupMember.user_id)
            .where(GroupMember.group_id == g.id)
            .order_by(GroupMember.created_at)
        )
    ).all()
    invites = (
        await db.execute(
            select(GroupInvite).where(GroupInvite.group_id == g.id, GroupInvite.used_at.is_(None), GroupInvite.expires_at > utcnow())
        )
    ).scalars()
    people = [
        {"user_id": str(u.id), "name": u.display_name, "role": gm.role, "status": gm.status, "since": gm.joined_at or gm.created_at}
        for gm, u in rows
    ]
    return {
        "group": await _group_out(db, g, m, p),
        "requests": [x for x in people if x["status"] == "requested"],
        "members": [x for x in people if x["status"] == "active"],
        "banned": [x for x in people if x["status"] == "banned"],
        "invites": [{"id": str(i.id), "email": mask_email(i.email), "expires_at": i.expires_at} for i in invites],
        "my_role": m.role,
    }


async def _target(db, g: CommunityGroup, user_id: uuid.UUID) -> GroupMember:
    t = await cm.member(db, g.id, user_id)
    if t is None:
        raise not_found("Member")
    return t


@router.post("/groups/{ref}/requests/{user_id}/{decision}")
async def decide_request(
    ref: str, user_id: uuid.UUID, decision: Literal["approve", "decline"], request: Request, db: Db, p: Principal = require()
):
    g, _ = await cm.admin_of(db, ref, p)
    t = await _target(db, g, user_id)
    if t.status != "requested":
        raise ApiError(409, "invalid_transition", "There's no request to decide.")
    out: list = []
    if decision == "approve":
        t.status, t.joined_at = "active", utcnow()
        await cm.recount(db, g)
        u = await db.get(User, user_id)
        if u is not None:
            out += await notify(db, u, "group.join_approved", link=f"/groups/{g.slug}", group=g.name)
        _audit(db, request, p, "group.member_approved", g, member=str(user_id))
    else:
        await db.delete(t)
        _audit(db, request, p, "group.member_declined", g, member=str(user_id))
    await db.commit()
    await send_outgoing(out)
    return {"ok": True}


class RoleIn(BaseModel):
    role: Literal["admin", "member"]


@router.post("/groups/{ref}/members/{user_id}/role")
async def set_role(ref: str, user_id: uuid.UUID, body: RoleIn, request: Request, db: Db, p: Principal = require()):
    """Only the owner makes or unmakes admins."""
    g, m = await cm.admin_of(db, ref, p)
    if m.role != "owner":
        raise ApiError(403, "group_owner_required", "Only the group's owner can do this.")
    t = await _target(db, g, user_id)
    if t.status != "active" or t.role == "owner":
        raise ApiError(409, "invalid_transition", "This member's role can't be changed.")
    if t.role != body.role:
        t.role = body.role
        u = await db.get(User, user_id)
        out = await notify(db, u, "group.role_changed", link=f"/groups/{g.slug}", group=g.name, role=body.role) if u else []
        _audit(db, request, p, "group.role_changed", g, member=str(user_id), role=body.role)
        await db.commit()
        await send_outgoing(out)
    return {"ok": True}


@router.post("/groups/{ref}/members/{user_id}/{action}")
async def member_action(
    ref: str, user_id: uuid.UUID, action: Literal["remove", "ban", "unban"], request: Request, db: Db, p: Principal = require()
):
    g, m = await cm.admin_of(db, ref, p)
    t = await _target(db, g, user_id)
    if user_id == p.user.id or t.role == "owner" or (t.role == "admin" and m.role != "owner"):
        raise ApiError(403, "group_owner_required", "Only the group's owner can do this.")
    if action == "remove":
        await db.delete(t)
    elif action == "ban":
        t.status, t.role = "banned", "member"
    elif t.status == "banned":
        await db.delete(t)
    await cm.recount(db, g)
    _audit(db, request, p, f"group.member_{'removed' if action == 'remove' else action + 'ned'}", g, member=str(user_id))
    await db.commit()
    return {"ok": True}


class TransferIn(BaseModel):
    user_id: uuid.UUID


@router.post("/groups/{ref}/transfer")
async def transfer(ref: str, body: TransferIn, request: Request, db: Db, p: Principal = require()):
    g, m = await cm.admin_of(db, ref, p)
    if m.role != "owner":
        raise ApiError(403, "group_owner_required", "Only the group's owner can do this.")
    t = await _target(db, g, body.user_id)
    if t.status != "active" or t.user_id == p.user.id:
        raise ApiError(409, "invalid_transition", "Choose an active member.")
    t.role, m.role, g.owner_id = "owner", "admin", t.user_id
    _audit(db, request, p, "group.ownership_transferred", g, member=str(t.user_id))
    await db.commit()
    return {"ok": True}


class InviteIn(BaseModel):
    email: EmailStr


@router.post("/groups/{ref}/invites", status_code=201)
async def invite(ref: str, body: InviteIn, request: Request, db: Db, p: Principal = require()):
    """An emailed, single-use invitation (the only way into a private group)."""
    g, _ = await cm.admin_of(db, ref, p)
    if g.status != "published":
        raise ApiError(409, "invalid_transition", "The group isn't published yet.")
    await trust.limit(db, f"invite:{p.user.id}", get_settings().rl_invite, user=p.user, ip=client_ip(request))
    email = body.email.lower()
    token = new_token()
    inv = GroupInvite(
        group_id=g.id, email=email, token_hash=hash_token(token), invited_by=p.user.id, expires_at=utcnow() + timedelta(days=INVITE_DAYS)
    )
    db.add(inv)
    await db.flush()
    _audit(db, request, p, "group.invited", g, invite=str(inv.id))
    existing = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    link = f"/group-invites/{token}"
    out: list = []
    if existing is not None and existing.status == "active":
        out += await notify(
            db,
            existing,
            "group.invited",
            link=link,
            group=g.name,
            inviter=p.user.display_name,
            email_params={"group": g.name, "inviter": p.user.display_name, "days": INVITE_DAYS},
        )
    else:
        from app.services import email as mail  # noqa: PLC0415
        from app.services.notifications import Outgoing  # noqa: PLC0415

        locale = p.user.locale
        out.append(
            Outgoing(
                email,
                "group_invite",
                locale,
                {
                    "name": email.split("@")[0],
                    "group": g.name,
                    "inviter": p.user.display_name,
                    "link": mail.link(link, locale),
                    "days": INVITE_DAYS,
                },
            )
        )
    await db.commit()
    await send_outgoing(out)
    return {"id": str(inv.id), "email": mask_email(email), "expires_at": inv.expires_at}


@router.delete("/groups/{ref}/invites/{invite_id}", status_code=204)
async def cancel_invite(ref: str, invite_id: uuid.UUID, request: Request, db: Db, p: Principal = require()):
    g, _ = await cm.admin_of(db, ref, p)
    inv = await db.get(GroupInvite, invite_id)
    if inv is None or inv.group_id != g.id or inv.used_at is not None:
        raise not_found("Invitation")
    inv.used_at = utcnow()
    inv.expires_at = utcnow()
    _audit(db, request, p, "group.invite_cancelled", g, invite=str(inv.id))
    await db.commit()


async def _invite(db, token: str) -> tuple[GroupInvite, CommunityGroup]:
    inv = (await db.execute(select(GroupInvite).where(GroupInvite.token_hash == hash_token(token)))).scalar_one_or_none()
    if inv is None or inv.used_at is not None:
        raise ApiError(400, "invalid_token", "This link isn't valid.")
    if inv.expires_at <= utcnow():
        raise ApiError(400, "expired_token", "This link has expired.")
    g = await db.get(CommunityGroup, inv.group_id)
    if g is None or g.status != "published":
        raise ApiError(400, "invalid_token", "This link isn't valid.")
    return inv, g


@router.get("/group-invites/{token}")
async def invite_preview(token: str, db: Db, p: Principal = require()):
    inv, g = await _invite(db, token)
    return {"group": {"slug": g.slug, "name": g.name, "privacy": g.privacy, **await _place(db, g)}, "for_you": inv.email == p.user.email}


@router.post("/group-invites/{token}/accept")
async def accept_invite(token: str, request: Request, db: Db, p: Principal = require()):
    """Only the invited address can accept (a forwarded link doesn't let someone else in)."""
    inv, g = await _invite(db, token)
    if inv.email != p.user.email:
        raise ApiError(403, "invite_other_account", "This invitation is for another email address.")
    m = await cm.member(db, g.id, p.user.id)
    if m is not None and m.status == "banned":
        raise ApiError(403, "group_banned", "You can't join this group.")
    if m is None:
        m = GroupMember(group_id=g.id, user_id=p.user.id, role="member", status="active", joined_at=utcnow())
        db.add(m)
    elif m.status == "requested":
        m.status, m.joined_at = "active", utcnow()
    inv.used_at = utcnow()
    await cm.recount(db, g)
    audit(db, "group.invite_accepted", actor_id=p.user.id, target_type="group", target_id=g.id, ip=client_ip(request), group=g.slug)
    await db.commit()
    return {"slug": g.slug}


class FlagIn(BaseModel):
    action: Literal["hide", "unhide", "pin", "unpin", "lock", "unlock"]


@router.post("/groups/{ref}/posts/{post_id}/moderate")
async def moderate_post(ref: str, post_id: uuid.UUID, body: FlagIn, request: Request, db: Db, p: Principal = require()):
    g, _ = await cm.admin_of(db, ref, p)
    post = await _post(db, g, post_id)
    a = body.action
    if a == "hide":
        post.hidden_at, post.hidden_by = utcnow(), p.user.id
    elif a == "unhide":
        post.hidden_at = post.hidden_by = None
    else:
        setattr(post, "pinned" if a in ("pin", "unpin") else "locked", a in ("pin", "lock"))
    _audit(db, request, p, f"group.post_{a}", g, post=str(post.id))
    await db.commit()
    return _post_out(post, await _authors(db, {post.author_id}), p.user.id, True)


class CommentFlagIn(BaseModel):
    action: Literal["hide", "unhide"]


@router.post("/groups/{ref}/posts/{post_id}/comments/{comment_id}/moderate")
async def moderate_comment(
    ref: str, post_id: uuid.UUID, comment_id: uuid.UUID, body: CommentFlagIn, request: Request, db: Db, p: Principal = require()
):
    g, _ = await cm.admin_of(db, ref, p)
    c = await _comment(db, g, post_id, comment_id)
    if body.action == "hide":
        c.hidden_at, c.hidden_by = utcnow(), p.user.id
    else:
        c.hidden_at = c.hidden_by = None
    _audit(db, request, p, f"group.comment_{body.action}", g, comment=str(c.id))
    await db.commit()
    return _comment_out(c, await _authors(db, {c.author_id}), p.user.id, True)


# ---------- the member's groups ----------


@router.get("/me/groups")
async def my_groups(db: Db, p: Principal = require()):
    rows = (
        await db.execute(
            select(CommunityGroup, GroupMember)
            .join(GroupMember, GroupMember.group_id == CommunityGroup.id)
            .where(GroupMember.user_id == p.user.id, GroupMember.status.in_(("active", "requested")), CommunityGroup.status == "published")
            .order_by(CommunityGroup.name)
        )
    ).all()
    proposals = list(
        (
            await db.execute(
                select(CommunityGroup)
                .where(CommunityGroup.owner_id == p.user.id, CommunityGroup.status.in_(("pending", "rejected", "suspended")))
                .order_by(CommunityGroup.created_at.desc())
            )
        ).scalars()
    )
    reasons = await mod.latest_reasons(db, "group", [str(g.id) for g in proposals])
    items = [await _group_out(db, g, m, p) for g, m in rows]
    props = []
    for g in proposals:
        r = reasons.get(str(g.id))
        props.append(
            await _group_out(db, g, await cm.member(db, g.id, p.user.id), p) | {"reason": r[0] if r else None, "note": r[1] if r else ""}
        )
    return {"groups": items, "proposals": props}


# ---------- administration ----------


@admin.get("/admin/community/groups")
async def admin_groups(
    db: Db,
    p: Principal = require("community.manage"),
    status: Annotated[str | None, Query(pattern="^(draft|pending|published|rejected|suspended|archived)$")] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 50,
):
    stmt = select(CommunityGroup)
    if status:
        stmt = stmt.where(CommunityGroup.status == status)
    if q and q.strip():
        stmt = stmt.where(CommunityGroup.name.ilike(like(q.strip()), escape="\\"))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = list((await db.execute(stmt.order_by(CommunityGroup.created_at.desc()).offset(off).limit(lim))).scalars())
    owners = await _authors(db, {g.owner_id for g in rows})
    items = []
    for g in rows:
        o = owners.get(g.owner_id)
        posts = await db.scalar(
            select(func.count()).select_from(GroupPost).where(GroupPost.group_id == g.id, GroupPost.status != "archived")
        )
        items.append(
            {
                "id": str(g.id),
                "slug": g.slug,
                "name": g.name,
                "privacy": g.privacy,
                "status": g.status,
                "member_count": g.member_count,
                "posts": posts or 0,
                "owner": {"id": str(o.id), "name": o.display_name, "email": mask_email(o.email)} if o else None,
                "created_at": g.created_at,
                **await _place(db, g),
            }
        )
    return paged(items, total, page, size)


@admin.get("/admin/community/groups/{group_id}")
async def admin_group(group_id: uuid.UUID, db: Db, p: Principal = require("community.manage")):
    """One group for administrators: members (emails masked; reveal with pii.reveal), recent posts including hidden ones."""
    g = await db.get(CommunityGroup, group_id)
    if g is None:
        raise not_found("Group")
    rows = (
        await db.execute(select(GroupMember, User).join(User, User.id == GroupMember.user_id).where(GroupMember.group_id == g.id))
    ).all()
    posts = list(
        (await db.execute(select(GroupPost).where(GroupPost.group_id == g.id).order_by(GroupPost.created_at.desc()).limit(50))).scalars()
    )
    authors = await _authors(db, {x.author_id for x in posts})
    return {
        "group": await _group_out(db, g, None, p),
        "members": [
            {
                "user_id": str(u.id),
                "name": u.display_name,
                "email": mask_email(u.email),
                "role": gm.role,
                "status": gm.status,
                "since": gm.joined_at or gm.created_at,
            }
            for gm, u in rows
        ],
        "posts": [_post_out(x, authors, None, True) for x in posts],
    }
