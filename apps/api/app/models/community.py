"""Community and engagement (Phase 8): favorites and follows of businesses, a member's notification settings and
marketing consent, browser push subscriptions, opt-in viewing history, delivery markers that make every background send
idempotent, digests, the weekly newsletter, referrals, community announcements and community groups.

Nothing is seeded. Groups, posts and comments are user content: they carry the moderation status (ModeratedMixin) and are
registered in MODERATABLE (app/services/community.py). Consent records are append-only: who, when, which text, in which
language, from where (a keyed hash of the address), never edited.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow, uuid_pk
from app.models.moderation import ModeratedMixin


def _fk(table: str, ondelete: str = "CASCADE", nullable: bool = False, index: bool = True, primary_key: bool = False):
    return mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable, index=index, primary_key=primary_key
    )


# ---------- favorites and follows ----------


class BusinessFavorite(Base):
    """A member's private saved list of businesses (no notices; their offers appear in the member's feed)."""

    __tablename__ = "business_favorites"

    business_id: Mapped[uuid.UUID] = _fk("businesses", primary_key=True, index=False)
    user_id: Mapped[uuid.UUID] = _fk("users", primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class BusinessFollow(Base):
    """A member follows a business: they hear about its offers and changes (closing, reopening)."""

    __tablename__ = "business_follows"

    business_id: Mapped[uuid.UUID] = _fk("businesses", primary_key=True, index=False)
    user_id: Mapped[uuid.UUID] = _fk("users", primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


# ---------- notification settings, consent, push ----------


class MemberSettings(Base):
    """A member's engagement settings beyond the per-category channel grid (notification_preferences). No row: the
    defaults (instant, day-before reminders, no marketing, no history)."""

    __tablename__ = "member_settings"

    user_id: Mapped[uuid.UUID] = _fk("users", primary_key=True, index=False)
    # Places and categories the member chose (besides their saved home place), for local notices, the feed and
    # recommendations.
    country_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), default=list)
    city_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), default=list)
    business_category_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), default=list)
    event_category_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), default=list)
    # instant | daily | weekly: how email of non-urgent categories is delivered (reminders and mandatory notices are
    # always instant).
    frequency: Mapped[str] = mapped_column(String(8), default="instant")
    reminder_day: Mapped[bool] = mapped_column(Boolean, default=True)
    reminder_week: Mapped[bool] = mapped_column(Boolean, default=False)
    # Marketing email, each by double opt-in: none | pending (confirmation email sent) | on.
    newsletter: Mapped[str] = mapped_column(String(8), default="none")
    marketing: Mapped[str] = mapped_column(String(8), default="none")
    # Viewing history for recommendations: off until the member switches it on.
    history_enabled_at: Mapped[datetime | None]
    # Phase 9: whether this member's visits count in the anonymous statistics (on by default; requests that send Do
    # Not Track or Global Privacy Control are never counted).
    analytics: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class ConsentRecord(Base):
    """One consent event, kept as evidence: granted (box ticked, confirmation pending), confirmed (link opened),
    withdrawn. Never edited or deleted with the setting; removed only with the account."""

    __tablename__ = "consent_records"
    __table_args__ = (Index("ix_consent_records_user", "user_id", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = _fk("users", index=False)
    purpose: Mapped[str] = mapped_column(String(16))  # newsletter | marketing | history
    action: Mapped[str] = mapped_column(String(16))  # granted | confirmed | withdrawn
    # The exact words the member saw, their version and language.
    text_key: Mapped[str] = mapped_column(String(80))
    text_version: Mapped[str] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text, default="")
    locale: Mapped[str] = mapped_column(String(8))
    source: Mapped[str] = mapped_column(String(24))  # preferences | email_link | unsubscribe | one_click | admin
    country_code: Mapped[str | None] = mapped_column(String(2))  # the member's home country, for the rules applied
    ip_hash: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class PushSubscription(Base):
    """A browser that agreed to receive push notifications (Web Push). The endpoint is the browser vendor's URL."""

    __tablename__ = "push_subscriptions"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = _fk("users")
    endpoint: Mapped[str] = mapped_column(String(1000), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    failures: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_sent_at: Mapped[datetime | None]


class ViewHistory(Base):
    """Opt-in viewing history: which public item a signed-in member opened on which day. No address, no device; deleted
    after `engagement.history_days`, when the member clears it or switches it off."""

    __tablename__ = "view_history"
    __table_args__ = (Index("ix_view_history_day", "day"),)

    user_id: Mapped[uuid.UUID] = _fk("users", primary_key=True, index=False)
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)  # business | event | organizer
    item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    views: Mapped[int] = mapped_column(Integer, default=1)


class DeliveryMarker(Base):
    """ "This was already sent to this person": every background send (reminders, local notices, digests, newsletter
    editions) inserts a marker first and sends only if the insert was new, so retries and parallel workers never send
    twice."""

    __tablename__ = "delivery_markers"

    user_id: Mapped[uuid.UUID] = _fk("users", primary_key=True, index=False)
    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class DigestItem(Base):
    """A notice waiting for the member's daily or weekly digest email (the in-app notice was shown at once)."""

    __tablename__ = "digest_items"
    __table_args__ = (Index("ix_digest_items_open", "user_id", postgresql_where=text("sent_at IS NULL")),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = _fk("users", index=False)
    kind: Mapped[str] = mapped_column(String(64))
    category: Mapped[str] = mapped_column(String(32))
    params: Mapped[dict] = mapped_column(JSONB, default=dict)
    link: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    sent_at: Mapped[datetime | None]


# ---------- newsletter ----------


class NewsletterNote(Base):
    """An administrator's optional note for the editions of one week: everywhere, one country or one city."""

    __tablename__ = "newsletter_notes"

    id: Mapped[uuid.UUID] = uuid_pk()
    week: Mapped[date] = mapped_column(Date, index=True)  # the Monday of the week
    country_id: Mapped[uuid.UUID | None] = _fk("countries", nullable=True, index=False)
    city_id: Mapped[uuid.UUID | None] = _fk("cities", nullable=True, index=False)
    title_en: Mapped[str] = mapped_column(String(150))
    title_fa: Mapped[str] = mapped_column(String(150))
    body_en: Mapped[str] = mapped_column(String(3000))
    body_fa: Mapped[str] = mapped_column(String(3000))
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class NewsletterEdition(Base):
    """One week's newsletter for one city (or for a country's members without a city). Built from published content
    when it is due in that place's timezone; skipped when there is nothing real to say."""

    __tablename__ = "newsletter_editions"
    __table_args__ = (
        UniqueConstraint("week", "country_id", "city_id", name="uq_newsletter_editions_place_week", postgresql_nulls_not_distinct=True),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    week: Mapped[date] = mapped_column(Date)
    country_id: Mapped[uuid.UUID] = _fk("countries", index=False)
    city_id: Mapped[uuid.UUID | None] = _fk("cities", nullable=True, index=False)
    status: Mapped[str] = mapped_column(String(12), default="sending")  # sending | sent | skipped
    content: Mapped[dict] = mapped_column(JSONB, default=dict)  # item ids and counts, no personal data
    recipients: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    sent_at: Mapped[datetime | None]


# ---------- referrals ----------


class ReferralCode(Base):
    __tablename__ = "referral_codes"

    user_id: Mapped[uuid.UUID] = _fk("users", primary_key=True, index=False)
    code: Mapped[str] = mapped_column(String(16), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Referral(Base):
    """Someone signed up through a member's link. Counted once they confirm their email. A reward (promotion days for a
    business the referrer owns) is given only while the owner has configured one."""

    __tablename__ = "referrals"

    id: Mapped[uuid.UUID] = uuid_pk()
    referrer_id: Mapped[uuid.UUID] = _fk("users")
    referred_id: Mapped[uuid.UUID] = _fk("users", index=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    confirmed_at: Mapped[datetime | None]
    # none (no reward configured) | granted | no_business (nothing to credit) | refused (suspected abuse)
    reward: Mapped[str] = mapped_column(String(16), default="none")
    reward_business_id: Mapped[uuid.UUID | None] = _fk("businesses", "SET NULL", nullable=True, index=False)
    reward_days: Mapped[int] = mapped_column(Integer, default=0)

    __table_args__ = (UniqueConstraint("referred_id", name="uq_referrals_referred"),)


class ReferralInvite(Base):
    """An invitation a member emailed. Only a keyed hash of the address is kept (to stop repeats), never the address."""

    __tablename__ = "referral_invites"
    __table_args__ = (Index("ix_referral_invites_hash", "email_hash", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    referrer_id: Mapped[uuid.UUID] = _fk("users")
    email_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


# ---------- announcements ----------


class Announcement(Base):
    """A community announcement by administrators, to everyone or to members of one country or city (shown in the feed
    and sent as a notification)."""

    __tablename__ = "announcements"
    __table_args__ = (Index("ix_announcements_created", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    title_en: Mapped[str] = mapped_column(String(120))
    title_fa: Mapped[str] = mapped_column(String(120))
    body_en: Mapped[str] = mapped_column(String(2000))
    body_fa: Mapped[str] = mapped_column(String(2000))
    country_id: Mapped[uuid.UUID | None] = _fk("countries", "SET NULL", nullable=True, index=False)
    city_id: Mapped[uuid.UUID | None] = _fk("cities", "SET NULL", nullable=True, index=False)
    roles: Mapped[list[str]] = mapped_column(ARRAY(String(64)), default=list)
    locales: Mapped[list[str]] = mapped_column(ARRAY(String(8)), default=list)
    email: Mapped[bool] = mapped_column(Boolean, default=False)
    recipients: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


# ---------- community groups ----------


class CommunityGroup(ModeratedMixin, Base):
    """A country or city group, proposed by a member and published by a moderator. Privacy: public (anyone reads, any
    member joins), closed (anyone finds it, members read; joining needs a group admin's approval) or private (hidden from
    non-members, who get "not found"; joined only by invitation)."""

    __tablename__ = "community_groups"

    id: Mapped[uuid.UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(String(90), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(2000), default="")
    rules: Mapped[str] = mapped_column(String(3000), default="")
    country_id: Mapped[uuid.UUID] = _fk("countries", "RESTRICT")
    city_id: Mapped[uuid.UUID | None] = _fk("cities", "RESTRICT", nullable=True)
    privacy: Mapped[str] = mapped_column(String(8), default="public")  # public | closed | private
    # Who may start discussions: members | admins (group admins post announcements either way).
    posting: Mapped[str] = mapped_column(String(8), default="members")
    owner_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)
    member_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class GroupMember(Base):
    """Membership: owner, admin or member; active, requested (closed groups), invited or banned."""

    __tablename__ = "group_members"
    __table_args__ = (Index("ix_group_members_user", "user_id", "status"),)

    group_id: Mapped[uuid.UUID] = _fk("community_groups", primary_key=True, index=False)
    user_id: Mapped[uuid.UUID] = _fk("users", primary_key=True, index=False)
    role: Mapped[str] = mapped_column(String(8), default="member")  # owner | admin | member
    status: Mapped[str] = mapped_column(String(10), default="active")  # active | requested | banned
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    joined_at: Mapped[datetime | None]


class GroupInvite(Base):
    """An invitation by a group admin, emailed as a single-use link (hashed token, 7 days)."""

    __tablename__ = "group_invites"

    id: Mapped[uuid.UUID] = uuid_pk()
    group_id: Mapped[uuid.UUID] = _fk("community_groups")
    email: Mapped[str] = mapped_column(String(320))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class GroupPost(ModeratedMixin, Base):
    """A discussion or a group admin's announcement: a title and text with links (no images)."""

    __tablename__ = "group_posts"
    __table_args__ = (Index("ix_group_posts_group", "group_id", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    group_id: Mapped[uuid.UUID] = _fk("community_groups", index=False)
    author_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)
    kind: Mapped[str] = mapped_column(String(16), default="discussion")  # discussion | announcement
    title: Mapped[str] = mapped_column(String(150))
    body: Mapped[str] = mapped_column(String(5000))
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)  # no new comments
    # Hidden by a group admin (separate from the platform's moderation status).
    hidden_at: Mapped[datetime | None]
    hidden_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    comment_count: Mapped[int] = mapped_column(Integer, default=0)
    edited_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class GroupComment(ModeratedMixin, Base):
    """A comment under a post (one level)."""

    __tablename__ = "group_comments"
    __table_args__ = (Index("ix_group_comments_post", "post_id", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    post_id: Mapped[uuid.UUID] = _fk("group_posts", index=False)
    group_id: Mapped[uuid.UUID] = _fk("community_groups")
    author_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)
    body: Mapped[str] = mapped_column(String(2000))
    hidden_at: Mapped[datetime | None]
    hidden_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    edited_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
