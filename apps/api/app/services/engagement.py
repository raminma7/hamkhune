"""Engagement (Phase 8): favorites and follows, the member's feed and recommendations, opt-in viewing history,
reminders, "new events in your city", digests, follower notices for businesses and referrals.

Public items come from the search index (`search_documents`), which only ever holds published items in public places, so
nothing here can surface a draft, a private group or an attendee. Every background send goes through `mark()` first (a
row in `delivery_markers`), so a retried or doubled job never sends the same thing twice. Times are UTC instants; the
local day and hour of a member come from their saved city's timezone (or their country's).
"""

import secrets
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import String, and_, any_, cast, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import not_found
from app.models import (
    Announcement,
    Business,
    BusinessFavorite,
    BusinessFollow,
    BusinessMember,
    City,
    CommunityGroup,
    Country,
    DeliveryMarker,
    DigestItem,
    Event,
    EventCategory,
    EventCollection,
    EventSave,
    GroupMember,
    GroupPost,
    MemberSettings,
    Offer,
    Organizer,
    OrganizerFollow,
    PromotionCredit,
    Referral,
    ReferralCode,
    SearchDocument,
    User,
    UserRole,
    ViewHistory,
)
from app.models.base import utcnow
from app.services import search
from app.services.notifications import Outgoing, member_settings, notify
from app.services.registry import get_setting, is_enabled

# ---------- markers ----------


async def mark(db: AsyncSession, user_id: uuid.UUID, key: str) -> bool:
    """True the first time `key` is marked for this person (then send); False if it was already sent."""
    res = await db.execute(
        pg_insert(DeliveryMarker).values(user_id=user_id, key=key[:160]).on_conflict_do_nothing().returning(DeliveryMarker.key)
    )
    return res.scalar_one_or_none() is not None


# ---------- places and time ----------


async def member_tz(db: AsyncSession, user: User) -> ZoneInfo:
    """The member's local timezone: their saved city's, else their country's default, else UTC."""
    name = None
    if user.home_city_id:
        name = await db.scalar(select(City.timezone).where(City.id == user.home_city_id))
    if not name and user.home_country_id:
        name = await db.scalar(select(Country.default_timezone).where(Country.id == user.home_country_id))
    try:
        return ZoneInfo(name) if name else ZoneInfo("UTC")
    except (KeyError, ValueError):
        return ZoneInfo("UTC")


async def member_places(db: AsyncSession, user: User, st: MemberSettings) -> tuple[set[uuid.UUID], set[uuid.UUID]]:
    """(city ids, country ids) the member cares about: their saved place and the ones they chose."""
    cities = {c for c in (st.city_ids or [])}
    countries = {c for c in (st.country_ids or [])}
    if user.home_city_id:
        cities.add(user.home_city_id)
    if user.home_country_id:
        countries.add(user.home_country_id)
    if cities:
        countries |= set((await db.execute(select(City.country_id).where(City.id.in_(cities)))).scalars())
    return cities, countries


# ---------- favorites and follows ----------


async def public_business(db: AsyncSession, business_id: uuid.UUID) -> Business:
    """A business visitors can see (published, in a public place), or 404."""
    b = await db.get(Business, business_id)
    if b is None or not await db.scalar(
        select(SearchDocument.id).where(SearchDocument.kind == "business", SearchDocument.item_id == str(business_id))
    ):
        raise not_found("Business")
    return b


async def business_cards(db: AsyncSession, ids: list[uuid.UUID]) -> list[dict]:
    if not ids:
        return []
    docs = {
        d.item_id: d
        for d in (
            await db.execute(
                select(SearchDocument).where(
                    SearchDocument.kind == "business", SearchDocument.item_id.in_([str(i) for i in ids]), search.visible_documents()
                )
            )
        ).scalars()
    }
    return [search.doc_out(docs[str(i)]) for i in ids if str(i) in docs]


# ---------- viewing history (opt-in) ----------


async def record_view(db: AsyncSession, user: User, kind: str, item_id: uuid.UUID) -> bool:
    st = await db.get(MemberSettings, user.id)
    if st is None or st.history_enabled_at is None:
        return False
    if not await db.scalar(select(SearchDocument.id).where(SearchDocument.kind == kind, SearchDocument.item_id == str(item_id))):
        return False
    day = utcnow().date()
    stmt = pg_insert(ViewHistory).values(user_id=user.id, kind=kind, item_id=item_id, day=day, views=1)
    await db.execute(
        stmt.on_conflict_do_update(index_elements=["user_id", "kind", "item_id", "day"], set_={"views": ViewHistory.views + 1})
    )
    return True


MARKER_DAYS = 400  # longer than anything a marker guards (an event, an offer, a weekly edition)


async def purge_history(db: AsyncSession) -> int:
    """Viewing history past `engagement.history_days`, digest items sent a month ago and old delivery markers."""
    from sqlalchemy import delete  # noqa: PLC0415

    days = int(await get_setting(db, "engagement.history_days"))
    now = utcnow()
    n = (await db.execute(delete(ViewHistory).where(ViewHistory.day < now.date() - timedelta(days=days)))).rowcount or 0
    await db.execute(delete(DigestItem).where(DigestItem.sent_at < now - timedelta(days=30)))
    await db.execute(delete(DeliveryMarker).where(DeliveryMarker.created_at < now - timedelta(days=MARKER_DAYS)))
    return n


# ---------- recommendations ----------


async def _category_keys(db: AsyncSession, model, ids: list[uuid.UUID]) -> set[str]:
    if not ids:
        return set()
    return set((await db.execute(select(model.key).where(model.id.in_(ids), model.enabled))).scalars())


async def recommendations(db: AsyncSession, user: User, limit: int = 12) -> dict:
    """Events and businesses for this member, each with the reasons it was chosen. Only the member's own choices (saved
    place, chosen places and categories, follows, favorites) and, if they switched it on, what they viewed. Nothing is
    invented: with no signals, the list is empty and says why."""
    from app.models import BusinessCategory  # noqa: PLC0415

    st = await member_settings(db, user.id)
    cities, countries = await member_places(db, user, st)
    cats = await _category_keys(db, EventCategory, st.event_category_ids or []) | await _category_keys(
        db, BusinessCategory, st.business_category_ids or []
    )
    fav_ids = [
        str(i) for i in (await db.execute(select(BusinessFavorite.business_id).where(BusinessFavorite.user_id == user.id))).scalars()
    ]
    fol_ids = [str(i) for i in (await db.execute(select(BusinessFollow.business_id).where(BusinessFollow.user_id == user.id))).scalars()]
    liked_cats: set[str] = set()
    if fav_ids or fol_ids:
        for keys in (
            await db.execute(
                select(SearchDocument.category_keys).where(SearchDocument.kind == "business", SearchDocument.item_id.in_(fav_ids + fol_ids))
            )
        ).scalars():
            liked_cats |= set(keys or [])
    org_slugs = list(
        (
            await db.execute(
                select(Organizer.slug)
                .join(OrganizerFollow, OrganizerFollow.organizer_id == Organizer.id)
                .where(OrganizerFollow.user_id == user.id)
            )
        ).scalars()
    )
    saved = [str(i) for i in (await db.execute(select(EventSave.event_id).where(EventSave.user_id == user.id))).scalars()]
    viewed_cats: set[str] = set()
    viewed_ids: set[str] = set()
    history_on = st.history_enabled_at is not None
    if history_on:
        rows = (
            await db.execute(
                select(SearchDocument.category_keys, SearchDocument.item_id)
                .join(
                    ViewHistory, and_(ViewHistory.kind == SearchDocument.kind, cast(ViewHistory.item_id, String) == SearchDocument.item_id)
                )
                .where(ViewHistory.user_id == user.id)
            )
        ).all()
        for keys, iid in rows:
            viewed_cats |= set(keys or [])
            viewed_ids.add(iid)
    kinds = [k for k in ("event", "business") if k in await search.active_kinds(db)]
    signals = bool(cities or countries or cats or liked_cats or org_slugs or viewed_cats)
    if not kinds or not signals:
        return {"items": [], "signals": signals, "history": history_on}
    d = SearchDocument
    place = []
    if cities:
        place.append(d.city_id.in_(cities))
    if countries:
        place.append(d.country_id.in_(countries))
    conds = [d.kind.in_(kinds), search.visible_documents(), d.item_id.not_in(saved + fav_ids + fol_ids + list(viewed_ids) or [""])]
    by_org = d.data["organizer_slug"].astext.in_(org_slugs or [""])
    if place:
        conds.append(or_(or_(*place), and_(d.kind == "event", by_org)))
    interest = cats | liked_cats | viewed_cats
    rows = list(
        (
            await db.execute(
                select(d)
                .where(*conds, or_(d.kind == "business", d.starts_at > utcnow()))
                .order_by(d.starts_at.asc().nulls_last(), d.published_at.desc())
                .limit(400)
            )
        ).scalars()
    )
    scored = []
    for doc in rows:
        reasons = []
        keys = set(doc.category_keys or [])
        score = 0.0
        if doc.kind == "event" and (doc.data or {}).get("organizer_slug") in org_slugs:
            reasons.append("followed_organizer")
            score += 3
        if keys & cats:
            reasons.append("category")
            score += 2
        if keys & liked_cats:
            reasons.append("similar_favorite")
            score += 1.5
        if keys & viewed_cats:
            reasons.append("viewed")
            score += 1
        if doc.city_id in cities:
            reasons.append("city")
            score += 1
        elif doc.country_id in countries:
            reasons.append("country")
            score += 0.5
        if interest and not (keys & interest) and "followed_organizer" not in reasons:
            continue  # with interests chosen, only matching items (or followed organizers)
        if score:
            scored.append((score, doc, reasons))
    scored.sort(key=lambda x: -x[0])
    items = [search.doc_out(doc) | {"reasons": reasons} for _, doc, reasons in scored[:limit]]
    return {"items": items, "signals": True, "history": history_on}


# ---------- feed ----------


def _visible_announcement(a: Announcement, user: User, cities: set, countries: set, roles: set[str]) -> bool:
    if a.city_id and a.city_id not in cities:
        return False
    if a.country_id and a.country_id not in countries:
        return False
    if a.locales and user.locale not in a.locales:
        return False
    return not (a.roles and not (set(a.roles) & roles))


async def feed(db: AsyncSession, user: User) -> list[dict]:
    """The member's feed, newest first: offers from businesses they follow or favorited (and in their city), new events
    from organizers they follow, community announcements for them, recent posts in their groups, collections in season."""
    from app.models import Role  # noqa: PLC0415

    now = utcnow()
    st = await member_settings(db, user.id)
    cities, countries = await member_places(db, user, st)
    out: list[dict] = []

    if await is_enabled(db, "directory"):
        mine = (
            select(BusinessFollow.business_id)
            .where(BusinessFollow.user_id == user.id)
            .union(select(BusinessFavorite.business_id).where(BusinessFavorite.user_id == user.id))
        )
        local = (
            select(SearchDocument.item_id)
            .where(SearchDocument.kind == "business", SearchDocument.city_id.in_(cities or [uuid.uuid4()]))
            .scalar_subquery()
        )
        offers = list(
            (
                await db.execute(
                    select(Offer)
                    .where(
                        Offer.status == "published",
                        Offer.starts_at <= now,
                        Offer.ends_at > now,
                        or_(Offer.business_id.in_(mine), cast(Offer.business_id, String).in_(local)),
                    )
                    .order_by(Offer.starts_at.desc())
                    .limit(30)
                )
            ).scalars()
        )
        mine_ids = set((await db.execute(mine)).scalars())
        cards = {c["id"]: c for c in await business_cards(db, list({o.business_id for o in offers}))}
        for o in offers:
            card = cards.get(str(o.business_id))
            if card is None:
                continue
            out.append(
                {
                    "type": "offer",
                    "at": o.starts_at,
                    "id": str(o.id),
                    "business": card,
                    "following": o.business_id in mine_ids,
                    "offer": {
                        "title_en": o.title_en,
                        "title_fa": o.title_fa,
                        "description_en": o.description_en,
                        "description_fa": o.description_fa,
                        "code": o.code,
                        "ends_at": o.ends_at,
                    },
                }
            )

    if await is_enabled(db, "events"):
        org_slugs = list(
            (
                await db.execute(
                    select(Organizer.slug)
                    .join(OrganizerFollow, OrganizerFollow.organizer_id == Organizer.id)
                    .where(OrganizerFollow.user_id == user.id)
                )
            ).scalars()
        )
        if org_slugs:
            docs = (
                await db.execute(
                    select(SearchDocument)
                    .where(
                        SearchDocument.kind == "event",
                        search.visible_documents(),
                        SearchDocument.data["organizer_slug"].astext.in_(org_slugs),
                        SearchDocument.published_at > now - timedelta(days=30),
                    )
                    .order_by(SearchDocument.published_at.desc())
                    .limit(20)
                )
            ).scalars()
            for doc in docs:
                out.append({"type": "event", "at": doc.published_at, "id": doc.item_id, "event": search.doc_out(doc)})
        for c in (await db.execute(select(EventCollection).where(EventCollection.enabled))).scalars():
            from app.services.events import collection_visible  # noqa: PLC0415

            if collection_visible(c):
                out.append(
                    {
                        "type": "collection",
                        "at": datetime.combine(c.display_from, datetime.min.time(), now.tzinfo) if c.display_from else now,
                        "id": str(c.id),
                        "collection": {"slug": c.slug, "name_en": c.name_en, "name_fa": c.name_fa},
                    }
                )

    roles = set(
        (await db.execute(select(Role.key).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user.id))).scalars()
    )
    for a in (
        await db.execute(
            select(Announcement)
            .where(Announcement.created_at > now - timedelta(days=60))
            .order_by(Announcement.created_at.desc())
            .limit(30)
        )
    ).scalars():
        if _visible_announcement(a, user, cities, countries, roles):
            out.append(
                {
                    "type": "announcement",
                    "at": a.created_at,
                    "id": str(a.id),
                    "announcement": {"title_en": a.title_en, "title_fa": a.title_fa, "body_en": a.body_en, "body_fa": a.body_fa},
                }
            )

    if await is_enabled(db, "community"):
        rows = (
            await db.execute(
                select(GroupPost, CommunityGroup)
                .join(CommunityGroup, CommunityGroup.id == GroupPost.group_id)
                .join(GroupMember, and_(GroupMember.group_id == GroupPost.group_id, GroupMember.user_id == user.id))
                .where(
                    GroupMember.status == "active",
                    CommunityGroup.status == "published",
                    GroupPost.status == "published",
                    GroupPost.hidden_at.is_(None),
                    GroupPost.created_at > now - timedelta(days=30),
                )
                .order_by(GroupPost.created_at.desc())
                .limit(20)
            )
        ).all()
        for post, g in rows:
            out.append(
                {
                    "type": "group_post",
                    "at": post.created_at,
                    "id": str(post.id),
                    "group": {"slug": g.slug, "name": g.name},
                    "post": {"title": post.title, "kind": post.kind, "comments": post.comment_count},
                }
            )
    out.sort(key=lambda x: x["at"], reverse=True)
    return out[:60]


# ---------- follower notices ----------


async def fan_out(audience, kind: str, *, link: str, batch: int = 500, marker: str | None = None, **params) -> int:
    """Tells every active, verified account in `audience` (a select of user ids), in batches, respecting preferences.
    With `marker`, each person is told at most once (retries are safe)."""
    from app.core.db import SessionLocal  # noqa: PLC0415
    from app.services.notifications import send_outgoing  # noqa: PLC0415

    sent = 0
    last: uuid.UUID | None = None
    while True:
        async with SessionLocal() as db:
            stmt = (
                select(User)
                .where(User.id.in_(audience), User.status == "active", User.email_verified_at.is_not(None))
                .order_by(User.id)
                .limit(batch)
            )
            if last is not None:
                stmt = stmt.where(User.id > last)
            users = list((await db.execute(stmt)).scalars())
            if not users:
                break
            last = users[-1].id
            email_on = bool(await get_setting(db, "notifications.email_enabled"))
            out: list = []
            for u in users:
                if marker and not await mark(db, u.id, marker):
                    continue
                out += await notify(db, u, kind, link=link, email_on=email_on, **params)
                sent += 1
            await db.commit()
        await send_outgoing(out)
    return sent


async def business_followers_notice(business_id: str, kind: str, *, change: str | None = None, offer_id: str | None = None) -> int:
    from app.core.db import SessionLocal  # noqa: PLC0415

    async with SessionLocal() as db:
        b = await db.get(Business, uuid.UUID(business_id))
        public = await db.scalar(select(SearchDocument.id).where(SearchDocument.kind == "business", SearchDocument.item_id == business_id))
        # A business that closed for good has left search; its followers still hear about it.
        closing = b is not None and kind == "update" and change == "permanently_closed" and b.status == "published"
        if b is None or not (public or closing):
            return 0
        name, slug = b.name, b.slug
        offer = await db.get(Offer, uuid.UUID(offer_id)) if offer_id else None
    audience = select(BusinessFollow.user_id).where(BusinessFollow.business_id == b.id)
    link = f"/businesses/{slug}"
    if kind == "offer":
        if offer is None or offer.status != "published":
            return 0
        return await fan_out(
            audience,
            "business.offer",
            link=link,
            marker=f"offer:{offer.id}",
            business=name,
            title_en=offer.title_en,
            title_fa=offer.title_fa,
            email_params={"business": name, "title": offer.title_en or offer.title_fa, "ends": offer.ends_at.isoformat()},
        )
    return await fan_out(audience, "business.followed_update", link=link, business=name, change=change)


# ---------- reminders ----------


async def send_reminders(db: AsyncSession, now: datetime | None = None) -> list:
    """Reminders before events: a day before for ticket holders (always, "tickets") and savers (if they kept it on),
    and optionally a week before for savers who asked. Once per person, event and start time (a rescheduled event
    gets a new reminder)."""
    from app.services import ticketing  # noqa: PLC0415
    from app.services.events import event_public, when_text  # noqa: PLC0415

    now = now or utcnow()
    day_h = int(await get_setting(db, "engagement.reminder_day_hours"))
    week_h = int(await get_setting(db, "engagement.reminder_week_hours"))
    email_on = bool(await get_setting(db, "notifications.email_enabled"))
    out: list = []
    for soon, lo, hi in (
        ("day", now + timedelta(hours=1), now + timedelta(hours=day_h)),
        # Only in the last day before the week mark: an event published three days ahead gets no "in a week" notice.
        ("week", now + timedelta(hours=max(day_h, week_h - 24)), now + timedelta(hours=week_h)),
    ):
        events = (
            await db.execute(
                select(Event).where(
                    Event.status == "published",
                    Event.phase == "upcoming",
                    Event.schedule_status.in_(("scheduled", "rescheduled")),
                    Event.starts_at > lo,
                    Event.starts_at <= hi,
                )
            )
        ).scalars()
        for e in list(events):
            if not await event_public(db, e):
                continue
            ts = int(e.starts_at.timestamp())
            holders = await ticketing.holders(db, e.id) if soon == "day" else []
            holder_ids = {u.id for u in holders}
            for u in holders:
                if u.status != "active" or not await mark(db, u.id, f"rem:ticket:{e.id}:{ts}"):
                    continue
                out += await notify(
                    db,
                    u,
                    "ticket.reminder",
                    link="/account/tickets",
                    email_on=email_on,
                    event=e.title,
                    starts_at=e.starts_at.isoformat(),
                    tz=e.timezone,
                    email_params={"event": e.title, "when": when_text(e, u.locale), "soon": "day", "ticket": True},
                )
            savers = (
                await db.execute(
                    select(User, MemberSettings)
                    .join(EventSave, EventSave.user_id == User.id)
                    .outerjoin(MemberSettings, MemberSettings.user_id == User.id)
                    .where(EventSave.event_id == e.id, User.status == "active", User.email_verified_at.is_not(None))
                )
            ).all()
            for u, st in savers:
                if u.id in holder_ids:
                    continue
                wants = (st.reminder_day if st else True) if soon == "day" else (st.reminder_week if st else False)
                if not wants or not await mark(db, u.id, f"rem:{soon}:{e.id}:{ts}"):
                    continue
                out += await notify(
                    db,
                    u,
                    "event.reminder",
                    link=f"/events/{e.slug}",
                    email_on=email_on,
                    settings=st,
                    event=e.title,
                    soon=soon,
                    starts_at=e.starts_at.isoformat(),
                    tz=e.timezone,
                    email_params={"event": e.title, "when": when_text(e, u.locale), "soon": soon},
                )
    return out


# ---------- new events in your city ----------


def _local_now(tz: str | None, now: datetime) -> datetime | None:
    try:
        return now.astimezone(ZoneInfo(tz)) if tz else None
    except (KeyError, ValueError):
        return None


async def local_notices(db: AsyncSession, now: datetime | None = None) -> list:
    """Once a day, at the digest hour in each city's own time, members of that city (saved or chosen) hear about events
    published there in the last day. Nothing is sent on a day without new events."""
    now = now or utcnow()
    if not await is_enabled(db, "events"):
        return []
    hour = int(await get_setting(db, "engagement.digest_hour"))
    email_on = bool(await get_setting(db, "notifications.email_enabled"))
    out: list = []
    rows = (await db.execute(select(City, Country).join(Country, Country.id == City.country_id).where(City.enabled, Country.enabled))).all()
    for city, country in rows:
        local = _local_now(city.timezone or country.default_timezone, now)
        if local is None or local.hour != hour:
            continue
        docs = list(
            (
                await db.execute(
                    select(SearchDocument)
                    .where(
                        SearchDocument.kind == "event",
                        SearchDocument.city_id == city.id,
                        SearchDocument.published_at > now - timedelta(days=1),
                        search.visible_documents(),
                    )
                    .order_by(SearchDocument.starts_at)
                )
            ).scalars()
        )
        if not docs:
            continue
        titles = [d.title_en for d in docs]
        audience = select(User).where(
            User.status == "active",
            User.email_verified_at.is_not(None),
            or_(User.home_city_id == city.id, User.id.in_(select(MemberSettings.user_id).where(city.id == any_(MemberSettings.city_ids)))),
        )
        for u in (await db.execute(audience)).scalars():
            if not await mark(db, u.id, f"local:{city.id}:{local.date().isoformat()}"):
                continue
            out += await notify(
                db,
                u,
                "local.new_events",
                link=f"/places/{country.code.lower()}/{city.slug}/events",
                email_on=email_on,
                count=len(docs),
                city_en=city.name_en,
                city_fa=city.name_fa,
                email_params={"city": {"en": city.name_en, "fa": city.name_fa}, "count": len(docs), "titles": titles},
            )
    return out


# ---------- digests ----------


async def send_digests(db: AsyncSession, now: datetime | None = None) -> list[Outgoing]:
    """Members with a daily or weekly digest get one email at the digest hour in their own time (weekly: on the digest
    weekday) listing what waited since the last one. Once per period."""
    from app.services import consent, push  # noqa: PLC0415
    from app.services import email as mail  # noqa: PLC0415

    now = now or utcnow()
    hour = int(await get_setting(db, "engagement.digest_hour"))
    weekday = int(await get_setting(db, "engagement.digest_weekday"))
    users = (
        await db.execute(
            select(User, MemberSettings)
            .join(MemberSettings, MemberSettings.user_id == User.id)
            .where(
                MemberSettings.frequency.in_(("daily", "weekly")),
                User.status == "active",
                User.id.in_(select(DigestItem.user_id).where(DigestItem.sent_at.is_(None))),
            )
        )
    ).all()
    out: list[Outgoing] = []
    for u, st in users:
        local = now.astimezone(await member_tz(db, u))
        if local.hour != hour or (st.frequency == "weekly" and local.isoweekday() != weekday):
            continue
        key = f"digest:{st.frequency}:{local.date().isoformat()}"
        if not await mark(db, u.id, key):
            continue
        items = list(
            (
                await db.execute(
                    select(DigestItem).where(DigestItem.user_id == u.id, DigestItem.sent_at.is_(None)).order_by(DigestItem.created_at)
                )
            ).scalars()
        )
        rendered = []
        for it in items[:50]:
            title, body = push.render(it.kind, it.params or {}, u.locale)
            rendered.append({"title": title, "body": body, "link": mail.link(it.link, u.locale) if it.link else ""})
            it.sent_at = now
        for it in items[50:]:
            it.sent_at = now
        if rendered:
            out.append(
                Outgoing(
                    u.email,
                    "digest",
                    u.locale,
                    {
                        "name": u.display_name,
                        "period": st.frequency,
                        "items": rendered,
                        "link": mail.link("/account/notifications", u.locale),
                    },
                    unsubscribe=consent.unsubscribe_url(u.id, "all"),
                )
            )
    return out


# ---------- referrals ----------

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


async def referral_code(db: AsyncSession, user: User) -> str:
    row = await db.get(ReferralCode, user.id)
    if row is None:
        for _ in range(10):
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
            if not await db.scalar(select(ReferralCode.code).where(ReferralCode.code == code)):
                row = ReferralCode(user_id=user.id, code=code)
                db.add(row)
                await db.flush()
                break
    return row.code


async def attach_referral(db: AsyncSession, new_user: User, code: str | None) -> None:
    """At sign-up through a member's link (only while referrals are on)."""
    if not code or not await get_setting(db, "referrals.enabled"):
        return
    row = (await db.execute(select(ReferralCode).where(ReferralCode.code == code.strip().upper()[:16]))).scalar_one_or_none()
    if row is None or row.user_id == new_user.id:
        return
    db.add(Referral(referrer_id=row.user_id, referred_id=new_user.id))


async def reward_config(db: AsyncSession) -> tuple[int, str] | None:
    from app.services.promotions import PLACEMENTS_BY_KEY  # noqa: PLC0415

    days = int(await get_setting(db, "referrals.reward_days"))
    placement = str(await get_setting(db, "referrals.reward_placement") or "")
    if days <= 0 or not placement or placement not in PLACEMENTS_BY_KEY or not PLACEMENTS_BY_KEY[placement].available:
        return None
    return days, placement


async def confirm_referral(db: AsyncSession, user: User) -> list:
    """The referred person confirmed their email: count it, give the configured reward (if any) and tell the referrer."""
    ref = (await db.execute(select(Referral).where(Referral.referred_id == user.id, Referral.confirmed_at.is_(None)))).scalar_one_or_none()
    if ref is None:
        return []
    ref.confirmed_at = utcnow()
    referrer = await db.get(User, ref.referrer_id)
    if referrer is None or referrer.status != "active":
        return []
    cfg = await reward_config(db)
    if cfg is not None:
        days, placement = cfg
        if referrer.risk_flagged_at is not None or trust_same_person(referrer, user):
            ref.reward = "refused"
        else:
            biz = await db.scalar(
                select(Business.id)
                .join(BusinessMember, BusinessMember.business_id == Business.id)
                .where(BusinessMember.user_id == referrer.id, BusinessMember.role == "owner", Business.status == "published")
                .order_by(Business.created_at)
                .limit(1)
            )
            if biz is None:
                ref.reward = "no_business"
            else:
                ref.reward, ref.reward_business_id, ref.reward_days = "granted", biz, days
                db.add(PromotionCredit(business_id=biz, placement=placement, days=days, reason="referral"))
    return await notify(db, referrer, "referral.confirmed", link="/account/referrals", reward=ref.reward, days=ref.reward_days)


def trust_same_person(a: User, b: User) -> bool:
    """A cheap guard against rewarding oneself: the same address with dots or a +tag."""

    def base(email: str) -> str:
        local, _, domain = email.partition("@")
        return local.split("+", 1)[0].replace(".", "") + "@" + domain

    return base(a.email) == base(b.email)
