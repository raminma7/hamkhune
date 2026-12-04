"""Events and cultural activities (Phase 4): categories, organizers and their teams, events (with series for recurring
events), what an event shows (performers, the organizer's own ticket prices, external ticket links, gallery), saves,
follows, daily counters and seasonal collections.

Nothing is seeded: administrators create categories and collections, members create organizers and events. Access to
one organizer (and its events) is resource-level and lives in `organizer_members`, like `business_members`.

Times are stored as UTC instants (`starts_at`, `ends_at`) with the IANA timezone of the event's city (`timezone`), so
pages show the local wall-clock time of the venue. Prices are what the organizer typed, for display only: the platform
sets no prices, fees or commissions (Phase 7 adds native ticketing behind its own configuration).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Index, Numeric, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow, uuid_pk
from app.models.moderation import ModeratedMixin


def _fk(table: str, ondelete: str = "CASCADE", nullable: bool = False, index: bool = True):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable, index=index)


class EventCategory(Base):
    """A kind of event (concerts, Nowruz celebrations, workshops…), named in both languages and ordered by
    administrators. One level."""

    __tablename__ = "event_categories"

    id: Mapped[uuid.UUID] = uuid_pk()
    key: Mapped[str] = mapped_column(String(64), unique=True)
    name_en: Mapped[str] = mapped_column(String(120))
    name_fa: Mapped[str] = mapped_column(String(120))
    description_en: Mapped[str] = mapped_column(String(500), default="")
    description_fa: Mapped[str] = mapped_column(String(500), default="")
    icon: Mapped[str] = mapped_column(String(32), default="calendar")
    sort_order: Mapped[int] = mapped_column(default=0)
    enabled: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Organizer(ModeratedMixin, Base):
    """An organizer profile: a person, collective or company that runs events. `owner_id` is the current owner (also
    a row in organizer_members)."""

    __tablename__ = "organizers"

    id: Mapped[uuid.UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    name: Mapped[str] = mapped_column(String(150))  # as written; never translated
    name_alt: Mapped[str] = mapped_column(String(150), default="")  # the same name in the other script
    norm_name: Mapped[str] = mapped_column(String(300), default="")
    description_en: Mapped[str] = mapped_column(Text, default="")
    description_fa: Mapped[str] = mapped_column(Text, default="")
    owner_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    logo_id: Mapped[uuid.UUID | None] = _fk("media", "SET NULL", nullable=True, index=False)
    cover_id: Mapped[uuid.UUID | None] = _fk("media", "SET NULL", nullable=True, index=False)
    email: Mapped[str] = mapped_column(String(320), default="")
    phone: Mapped[str] = mapped_column(String(32), default="")
    website: Mapped[str] = mapped_column(String(500), default="")
    social: Mapped[dict] = mapped_column(JSONB, default=dict)
    languages: Mapped[list[str]] = mapped_column(ARRAY(String(8)), default=list)
    # A business the same person manages (a venue or company page), shown on the profile.
    business_id: Mapped[uuid.UUID | None] = _fk("businesses", "SET NULL", nullable=True)
    # Verification is about who runs the organizer and never depends on a paid plan.
    verification: Mapped[str] = mapped_column(String(16), default="unverified")  # unverified | verified
    verified_at: Mapped[datetime | None]
    verified_method: Mapped[str | None] = mapped_column(String(16))  # documents | admin
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class OrganizerMember(Base):
    """Who may manage an organizer and its events: one owner and any number of managers."""

    __tablename__ = "organizer_members"
    __table_args__ = (UniqueConstraint("organizer_id", "user_id", name="uq_organizer_members_organizer_user"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    organizer_id: Mapped[uuid.UUID] = _fk("organizers")
    user_id: Mapped[uuid.UUID] = _fk("users")
    role: Mapped[str] = mapped_column(String(16))  # owner | manager
    added_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class OrganizerInvite(Base):
    __tablename__ = "organizer_invites"

    id: Mapped[uuid.UUID] = uuid_pk()
    organizer_id: Mapped[uuid.UUID] = _fk("organizers")
    email: Mapped[str] = mapped_column(String(320))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | accepted | cancelled
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]


class OrganizerTransfer(Base):
    __tablename__ = "organizer_transfers"

    id: Mapped[uuid.UUID] = uuid_pk()
    organizer_id: Mapped[uuid.UUID] = _fk("organizers")
    from_user_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    to_user_id: Mapped[uuid.UUID] = _fk("users")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    keep_as_manager: Mapped[bool] = mapped_column(default=True)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | accepted | declined | cancelled
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    decided_at: Mapped[datetime | None]


class OrganizerVerification(Base):
    """A request for the Verified badge: documents a reviewer checks, plus (when text messages are configured) a code
    sent to the organizer's phone, which proves the phone, not the identity."""

    __tablename__ = "organizer_verifications"

    id: Mapped[uuid.UUID] = uuid_pk()
    organizer_id: Mapped[uuid.UUID] = _fk("organizers")
    user_id: Mapped[uuid.UUID] = _fk("users")
    # draft (collecting documents and the phone code) | pending (with a reviewer) | approved | rejected | cancelled
    status: Mapped[str] = mapped_column(String(16), default="draft")
    document_ids: Mapped[list[str]] = mapped_column(ARRAY(String(36)), default=list)
    message: Mapped[str] = mapped_column(String(1000), default="")
    phone: Mapped[str] = mapped_column(String(32), default="")
    code_hash: Mapped[str | None] = mapped_column(String(64))
    code_expires_at: Mapped[datetime | None]
    attempts: Mapped[int] = mapped_column(default=0)
    phone_checked_at: Mapped[datetime | None]
    reviewed_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    reason: Mapped[str | None] = mapped_column(String(32))
    note: Mapped[str] = mapped_column(String(1000), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    submitted_at: Mapped[datetime | None]
    decided_at: Mapped[datetime | None]


class OrganizerFollow(Base):
    __tablename__ = "organizer_follows"

    organizer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizers.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class OrganizerStatDay(Base):
    """Counters for the organizer's statistics. No personal data."""

    __tablename__ = "organizer_stats_daily"

    organizer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizers.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    views: Mapped[int] = mapped_column(default=0)
    follows: Mapped[int] = mapped_column(default=0)


class EventSeries(Base):
    """Events created together from one recurrence pattern. Each occurrence is its own event (so one date can be
    rescheduled or cancelled alone); the series lets detail edits apply to the upcoming ones."""

    __tablename__ = "event_series"

    id: Mapped[uuid.UUID] = uuid_pk()
    organizer_id: Mapped[uuid.UUID] = _fk("organizers")
    pattern: Mapped[dict] = mapped_column(JSONB, default=dict)  # {"kind": "weekly" | "monthly" | "dates", ...}
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Event(ModeratedMixin, Base):
    """An event. `owner_id` is the organizer's owner (the moderation adapter's owner, kept in sync on transfers).

    `schedule_status` is what visitors are told about the date (scheduled, rescheduled, postponed, cancelled) and
    `phase` becomes "past" when the event has ended (the archive job); neither replaces the moderation status."""

    __tablename__ = "events"
    __table_args__ = (Index("ix_events_status_phase_starts", "status", "phase", "starts_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(String(110), unique=True)
    organizer_id: Mapped[uuid.UUID] = _fk("organizers")
    owner_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    series_id: Mapped[uuid.UUID | None] = _fk("event_series", "SET NULL", nullable=True)
    category_id: Mapped[uuid.UUID | None] = _fk("event_categories", "RESTRICT", nullable=True)
    # The event's own title, as written; never translated. `title_alt` is the same title in the other script.
    title: Mapped[str] = mapped_column(String(200))
    title_alt: Mapped[str] = mapped_column(String(200), default="")
    norm_title: Mapped[str] = mapped_column(String(400), default="")
    description_en: Mapped[str] = mapped_column(Text, default="")
    description_fa: Mapped[str] = mapped_column(Text, default="")
    cover_id: Mapped[uuid.UUID | None] = _fk("media", "SET NULL", nullable=True, index=False)
    starts_at: Mapped[datetime | None]
    ends_at: Mapped[datetime | None]
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")  # the city's IANA zone when the time was set
    city_id: Mapped[uuid.UUID | None] = _fk("cities", "RESTRICT", nullable=True)
    venue_name: Mapped[str] = mapped_column(String(200), default="")
    address: Mapped[str] = mapped_column(String(300), default="")
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    # A business location the venue is (its page is linked from the event).
    venue_location_id: Mapped[uuid.UUID | None] = _fk("business_locations", "SET NULL", nullable=True)
    capacity: Mapped[int | None]
    is_free: Mapped[bool] = mapped_column(default=False)
    age_min: Mapped[int | None] = mapped_column(SmallInteger)
    age_note_en: Mapped[str] = mapped_column(String(300), default="")
    age_note_fa: Mapped[str] = mapped_column(String(300), default="")
    accessibility_en: Mapped[str] = mapped_column(String(2000), default="")
    accessibility_fa: Mapped[str] = mapped_column(String(2000), default="")
    contact_email: Mapped[str] = mapped_column(String(320), default="")
    contact_phone: Mapped[str] = mapped_column(String(32), default="")
    contact_website: Mapped[str] = mapped_column(String(500), default="")
    cancellation_policy_en: Mapped[str] = mapped_column(String(3000), default="")
    cancellation_policy_fa: Mapped[str] = mapped_column(String(3000), default="")
    languages: Mapped[list[str]] = mapped_column(ARRAY(String(8)), default=list)
    schedule_status: Mapped[str] = mapped_column(String(16), default="scheduled")  # scheduled | rescheduled | postponed | cancelled
    status_note_en: Mapped[str] = mapped_column(String(1000), default="")
    status_note_fa: Mapped[str] = mapped_column(String(1000), default="")
    previous_starts_at: Mapped[datetime | None]
    phase: Mapped[str] = mapped_column(String(16), default="upcoming")  # upcoming | past
    past_at: Mapped[datetime | None]
    # Was it ever public? Followers are told about an event once, the first time it is published.
    first_published_at: Mapped[datetime | None]
    # Phase 6 (paid promotion) and Phase 7 (native ticketing) hooks: nothing can switch these on before then.
    promotion: Mapped[str] = mapped_column(String(16), default="none")
    native_ticketing: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class EventPerformer(Base):
    __tablename__ = "event_performers"

    id: Mapped[uuid.UUID] = uuid_pk()
    event_id: Mapped[uuid.UUID] = _fk("events")
    name: Mapped[str] = mapped_column(String(150))  # as written
    role_en: Mapped[str] = mapped_column(String(120), default="")
    role_fa: Mapped[str] = mapped_column(String(120), default="")
    sort_order: Mapped[int] = mapped_column(default=0)


class EventPrice(Base):
    """A ticket price the organizer entered, in a currency they chose, for display. Not a product: nothing is sold."""

    __tablename__ = "event_prices"

    id: Mapped[uuid.UUID] = uuid_pk()
    event_id: Mapped[uuid.UUID] = _fk("events")
    label_en: Mapped[str] = mapped_column(String(120), default="")
    label_fa: Mapped[str] = mapped_column(String(120), default="")
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency_id: Mapped[uuid.UUID] = _fk("currencies", "RESTRICT")
    note_en: Mapped[str] = mapped_column(String(300), default="")
    note_fa: Mapped[str] = mapped_column(String(300), default="")
    sort_order: Mapped[int] = mapped_column(default=0)


class EventTicketLink(Base):
    """Where to buy tickets elsewhere (the organizer's own shop or a ticketing site)."""

    __tablename__ = "event_ticket_links"

    id: Mapped[uuid.UUID] = uuid_pk()
    event_id: Mapped[uuid.UUID] = _fk("events")
    label_en: Mapped[str] = mapped_column(String(120), default="")
    label_fa: Mapped[str] = mapped_column(String(120), default="")
    url: Mapped[str] = mapped_column(String(500))
    sort_order: Mapped[int] = mapped_column(default=0)


class EventMedia(Base):
    __tablename__ = "event_media"

    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"), primary_key=True)
    media_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("media.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    sort_order: Mapped[int] = mapped_column(default=0)


class EventSave(Base):
    """A member saved this event (their list; they hear about date changes)."""

    __tablename__ = "event_saves"

    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class EventStatDay(Base):
    """Counters for the organizer's event statistics. No personal data."""

    __tablename__ = "event_stats_daily"

    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    views: Mapped[int] = mapped_column(default=0)
    saves: Mapped[int] = mapped_column(default=0)
    shares: Mapped[int] = mapped_column(default=0)
    ticket_clicks: Mapped[int] = mapped_column(default=0)
    # Phase 9: times the event was listed in search results, and clicks on it from there.
    search_impressions: Mapped[int] = mapped_column(default=0, server_default="0")
    search_clicks: Mapped[int] = mapped_column(default=0, server_default="0")


class EventCollection(Base):
    """A seasonal collection (Nowruz, Yalda, Mehregan…) defined by administrators. It is shown between `display_from`
    and `display_to`; its events are published upcoming events starting between `events_from` and `events_to` that
    match its categories (if any), plus events administrators add or approve from organizers, minus exclusions."""

    __tablename__ = "event_collections"

    id: Mapped[uuid.UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    name_en: Mapped[str] = mapped_column(String(120))
    name_fa: Mapped[str] = mapped_column(String(120))
    description_en: Mapped[str] = mapped_column(String(1000), default="")
    description_fa: Mapped[str] = mapped_column(String(1000), default="")
    cover_id: Mapped[uuid.UUID | None] = _fk("media", "SET NULL", nullable=True, index=False)
    display_from: Mapped[date | None] = mapped_column(Date)
    display_to: Mapped[date | None] = mapped_column(Date)
    events_from: Mapped[date | None] = mapped_column(Date)
    events_to: Mapped[date | None] = mapped_column(Date)
    # Automatic rule: events in these categories (and the event dates) join by themselves. Empty: no automatic rule.
    category_ids: Mapped[list[str]] = mapped_column(ARRAY(String(36)), default=list)
    accept_tags: Mapped[bool] = mapped_column(default=True)  # organizers may tag their events with it
    tags_need_approval: Mapped[bool] = mapped_column(default=True)
    enabled: Mapped[bool] = mapped_column(default=True)
    sort_order: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class CollectionEvent(Base):
    """An event's explicit place in a collection: tagged by its organizer or added by an administrator; approved,
    pinned (shown first), excluded, or waiting (pending) for an administrator."""

    __tablename__ = "collection_events"

    collection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("event_collections.id", ondelete="CASCADE"), primary_key=True
    )
    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    source: Mapped[str] = mapped_column(String(16))  # organizer | admin
    state: Mapped[str] = mapped_column(String(16))  # pending | approved | pinned | excluded
    decided_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
