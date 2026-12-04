"""Community groups (Phase 8; owner's choices: members propose and moderators approve; public, closed or private;
posts are published at once and reviewed when reported; text and links with one level of comments).

Who sees what:
- a group waiting for review, rejected or suspended: its proposer and administrators with `community.manage` only;
- public: anyone reads; signed-in members join at once;
- closed: anyone finds it and reads its description; posts are for members; joining needs a group admin's approval;
- private: invisible to everyone but its members (404, as if it didn't exist); joined only by an emailed invitation.
Banned members are treated like strangers (private groups disappear; they can't post anywhere).

Groups, posts and comments are moderated content (MODERATABLE "group", "group_post", "group_comment"): reports go to the
shared moderation queue with the shared reasons, and enough reports hold an item for review. Group admins can also hide a
post or comment in their own group, pin, lock comments, approve requests, invite, remove and ban; every such action is
in the activity log. No attendee list, ticket or order data is ever read here.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import Principal
from app.core.errors import ApiError, not_found
from app.models import City, CommunityGroup, Country, GroupComment, GroupMember, GroupPost, User
from app.models.base import utcnow
from app.services import moderation as mod
from app.services import trust
from app.services.notifications import AfterCommit, Outgoing, notify

PRIVACY = ("public", "closed", "private")
POSTING = ("members", "admins")
ROLES = ("owner", "admin", "member")
ADMIN_ROLES = ("owner", "admin")


async def member(db: AsyncSession, group_id: uuid.UUID, user_id: uuid.UUID | None) -> GroupMember | None:
    if user_id is None:
        return None
    return await db.get(GroupMember, (group_id, user_id))


def is_active(m: GroupMember | None) -> bool:
    return m is not None and m.status == "active"


def is_admin(m: GroupMember | None) -> bool:
    return is_active(m) and m.role in ADMIN_ROLES


def can_see(g: CommunityGroup, m: GroupMember | None, user_id: uuid.UUID | None, manage: bool = False) -> bool:
    """Whether the group exists for this person at all (else: 404)."""
    if manage:
        return True
    if g.status != "published":
        return user_id is not None and g.owner_id == user_id and g.status in ("pending", "rejected", "suspended", "draft")
    if m is not None and m.status == "banned":
        return g.privacy != "private"
    if g.privacy == "private":
        return is_active(m)
    return True


def can_read(g: CommunityGroup, m: GroupMember | None, manage: bool = False) -> bool:
    """Whether the person may read posts and comments."""
    if manage:
        return True
    if g.status != "published":
        return False
    return g.privacy == "public" or is_active(m)


async def load(db: AsyncSession, ref: str, p: Principal | None) -> tuple[CommunityGroup, GroupMember | None]:
    """A group by slug or id, as this person may see it, or 404."""
    g = None
    try:
        g = await db.get(CommunityGroup, uuid.UUID(ref))
    except ValueError:
        g = (await db.execute(select(CommunityGroup).where(CommunityGroup.slug == ref))).scalar_one_or_none()
    if g is None:
        raise not_found("Group")
    uid = p.user.id if p else None
    m = await member(db, g.id, uid)
    if not can_see(g, m, uid, manage=bool(p and p.can("community.manage"))):
        raise not_found("Group")
    return g, m


async def admin_of(db: AsyncSession, ref: str, p: Principal) -> tuple[CommunityGroup, GroupMember]:
    """The group, for one of its admins (owner or admin). Others: 404 if they can't see it, else 403."""
    g, m = await load(db, ref, p)
    if not is_admin(m):
        if not can_see(g, m, p.user.id):
            raise not_found("Group")
        raise ApiError(403, "group_admin_required", "Only the group's admins can do this.")
    return g, m


async def check_place(db: AsyncSession, country_id: uuid.UUID, city_id: uuid.UUID | None) -> tuple[Country, City | None]:
    c = await db.get(Country, country_id)
    if c is None or not c.enabled:
        raise ApiError(422, "invalid_place", "Choose an available country.", field="country_id")
    city = None
    if city_id is not None:
        city = await db.get(City, city_id)
        if city is None or not city.enabled or city.country_id != c.id:
            raise ApiError(422, "invalid_place", "Choose an available city in this country.", field="city_id")
    return c, city


async def recount(db: AsyncSession, g: CommunityGroup) -> None:
    await db.flush()
    g.member_count = int(
        await db.scalar(select(func.count()).select_from(GroupMember).where(GroupMember.group_id == g.id, GroupMember.status == "active"))
        or 0
    )


async def admins(db: AsyncSession, group_id: uuid.UUID) -> list[User]:
    return list(
        (
            await db.execute(
                select(User)
                .join(GroupMember, GroupMember.user_id == User.id)
                .where(GroupMember.group_id == group_id, GroupMember.status == "active", GroupMember.role.in_(ADMIN_ROLES))
            )
        ).scalars()
    )


def post_visible(post: GroupPost) -> bool:
    return post.status == "published" and post.hidden_at is None


# ---------- moderation adapters ----------


async def _group_viewer(db: AsyncSession, g: CommunityGroup, user: User) -> bool:
    return g.status == "published" and can_see(g, await member(db, g.id, user.id), user.id)


async def _post_viewer(db: AsyncSession, post: GroupPost, user: User) -> bool:
    g = await db.get(CommunityGroup, post.group_id)
    return g is not None and post_visible(post) and can_read(g, await member(db, g.id, user.id))


async def _comment_viewer(db: AsyncSession, c: GroupComment, user: User) -> bool:
    post = await db.get(GroupPost, c.post_id)
    return post is not None and c.status == "published" and c.hidden_at is None and await _post_viewer(db, post, user)


async def _post_changed(db: AsyncSession, post: GroupPost, frm: str, to: str, role: str) -> list[Outgoing]:
    """An announcement that becomes visible for the first time tells the group's members (a background job)."""
    if to == "published" and post.kind == "announcement" and post.hidden_at is None:
        return [AfterCommit("group_announcement", {"post_id": str(post.id)})]  # type: ignore[list-item]
    return []


async def _group_changed(db: AsyncSession, g: CommunityGroup, frm: str, to: str, role: str) -> list[Outgoing]:
    if to == "published" and g.owner_id is not None:
        m = await member(db, g.id, g.owner_id)
        if m is None:
            db.add(GroupMember(group_id=g.id, user_id=g.owner_id, role="owner", status="active", joined_at=utcnow()))
        await recount(db, g)
    return []


def _excerpt(text: str, n: int = 80) -> str:
    t = " ".join((text or "").split())
    return t if len(t) <= n else t[: n - 1] + "…"


mod.MODERATABLE["group"] = mod.Adapter(
    CommunityGroup,
    lambda g: g.name,
    lambda g: g.owner_id,
    "/account/groups",
    "community.group_pre_approval",
    on_change=_group_changed,
    summary=lambda g: {"slug": g.slug, "url": f"/groups/{g.slug}", "privacy": g.privacy, "description": g.description},
    viewer=_group_viewer,
)
mod.MODERATABLE["group_post"] = mod.Adapter(
    GroupPost,
    lambda p: p.title,
    lambda p: p.author_id,
    "/account/groups",
    "community.post_pre_approval",
    on_change=_post_changed,
    summary=lambda p: {"title": p.title, "body": p.body, "group_id": str(p.group_id), "kind": p.kind},
    viewer=_post_viewer,
)
mod.MODERATABLE["group_comment"] = mod.Adapter(
    GroupComment,
    lambda c: _excerpt(c.body),
    lambda c: c.author_id,
    "/account/groups",
    "community.post_pre_approval",
    summary=lambda c: {"body": c.body, "group_id": str(c.group_id), "post_id": str(c.post_id)},
    viewer=_comment_viewer,
)

for _t in ("group_post", "group_comment"):
    trust.DEFAULT_RULES[_t] = {"min_account_hours": 24, "auto_hold_reports": 3}
trust.DEFAULT_RULES["group"] = {"auto_hold_reports": 3}


async def tell_admins(db: AsyncSession, g: CommunityGroup, kind: str, **params) -> list:
    out: list = []
    for u in await admins(db, g.id):
        out += await notify(db, u, kind, link=f"/groups/{g.slug}/manage", group=g.name, **params)
    return out
