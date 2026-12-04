"""The business directory (Phase 3): categories, businesses and everything a business owns, ownership (members,
invitations, claims, transfers), duplicate flags, reviews and offers.

Nothing is seeded: administrators create categories, members and administrators create businesses. Per-business access
is resource-level and lives in `business_members` (an owner, and any number of managers); the roles and permissions of
Phase 1 only say who may create businesses or run the directory.
"""

import uuid
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Index, Numeric, SmallInteger, String, Text, Time, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow, uuid_pk
from app.models.moderation import ModeratedMixin


def _fk(table: str, ondelete: str = "CASCADE", nullable: bool = False, index: bool = True):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable, index=index)


class BusinessCategory(Base):
    """A category or subcategory (two levels). Names and descriptions in both languages; ordered by administrators."""

    __tablename__ = "business_categories"

    id: Mapped[uuid.UUID] = uuid_pk()
    parent_id: Mapped[uuid.UUID | None] = _fk("business_categories", "RESTRICT", nullable=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)  # the slug in URLs and search filters
    name_en: Mapped[str] = mapped_column(String(120))
    name_fa: Mapped[str] = mapped_column(String(120))
    description_en: Mapped[str] = mapped_column(String(500), default="")
    description_fa: Mapped[str] = mapped_column(String(500), default="")
    icon: Mapped[str] = mapped_column(String(32), default="store")  # an icon of the design system
    sort_order: Mapped[int] = mapped_column(default=0)
    enabled: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Business(ModeratedMixin, Base):
    """A business or professional. `owner_id` is the current owner (also a row in business_members); NULL means an
    unclaimed listing that administrators created from public information."""

    __tablename__ = "businesses"

    id: Mapped[uuid.UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    # The business's own name, as written; never translated. `name_alt` is the same name in the other script.
    name: Mapped[str] = mapped_column(String(150))
    name_alt: Mapped[str] = mapped_column(String(150), default="")
    norm_name: Mapped[str] = mapped_column(String(300), default="")  # both names normalized, to find duplicates
    description_en: Mapped[str] = mapped_column(Text, default="")
    description_fa: Mapped[str] = mapped_column(Text, default="")
    owner_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    mode: Mapped[str] = mapped_column(String(16), default="physical")  # physical | online | hybrid
    phone: Mapped[str] = mapped_column(String(32), default="")
    # The phone came from an administrator (public information), so a code sent to it can prove a claim.
    phone_by_admin: Mapped[bool] = mapped_column(default=False)
    email: Mapped[str] = mapped_column(String(320), default="")
    website: Mapped[str] = mapped_column(String(500), default="")
    social: Mapped[dict] = mapped_column(JSONB, default=dict)  # platform -> https URL
    languages: Mapped[list[str]] = mapped_column(ARRAY(String(8)), default=list)
    logo_id: Mapped[uuid.UUID | None] = _fk("media", "SET NULL", nullable=True, index=False)
    cover_id: Mapped[uuid.UUID | None] = _fk("media", "SET NULL", nullable=True, index=False)
    operating_status: Mapped[str] = mapped_column(String(24), default="open")  # open | temporarily_closed | permanently_closed
    reopens_on: Mapped[date | None] = mapped_column(Date)
    # Verification is about who runs the business and never depends on a paid plan.
    verification: Mapped[str] = mapped_column(String(16), default="unverified")  # unverified | verified
    verified_at: Mapped[datetime | None]
    verified_method: Mapped[str | None] = mapped_column(String(16))  # phone | documents | admin
    # Membership state for Phase 6. Only "free" exists until paid plans are configured.
    plan: Mapped[str] = mapped_column(String(32), default="free")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class BusinessCategoryLink(Base):
    __tablename__ = "business_category_links"

    business_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("business_categories.id", ondelete="RESTRICT"), primary_key=True, index=True
    )
    sort_order: Mapped[int] = mapped_column(default=0)


class BusinessLocation(Base):
    """An address of the business. The primary one is the business's place in search and on the map."""

    __tablename__ = "business_locations"

    id: Mapped[uuid.UUID] = uuid_pk()
    business_id: Mapped[uuid.UUID] = _fk("businesses")
    city_id: Mapped[uuid.UUID] = _fk("cities", "RESTRICT")
    label_en: Mapped[str] = mapped_column(String(120), default="")
    label_fa: Mapped[str] = mapped_column(String(120), default="")
    address: Mapped[str] = mapped_column(String(300), default="")  # as written locally (usually Latin script)
    postal_code: Mapped[str] = mapped_column(String(20), default="")
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    phone: Mapped[str] = mapped_column(String(32), default="")
    is_primary: Mapped[bool] = mapped_column(default=False)
    sort_order: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class BusinessHours(Base):
    """A weekly opening interval of a location, in the city's timezone. Weekday 0 is Monday. A closing time at or before
    the opening time runs past midnight."""

    __tablename__ = "business_hours"

    id: Mapped[uuid.UUID] = uuid_pk()
    location_id: Mapped[uuid.UUID] = _fk("business_locations")
    weekday: Mapped[int] = mapped_column(SmallInteger)
    opens: Mapped[time] = mapped_column(Time)
    closes: Mapped[time] = mapped_column(Time)


class BusinessSpecialHours(Base):
    """Opening hours for one date (a holiday), replacing the weekly hours of that day."""

    __tablename__ = "business_special_hours"

    id: Mapped[uuid.UUID] = uuid_pk()
    location_id: Mapped[uuid.UUID] = _fk("business_locations")
    day: Mapped[date] = mapped_column(Date)
    closed: Mapped[bool] = mapped_column(default=True)
    opens: Mapped[time | None] = mapped_column(Time)
    closes: Mapped[time | None] = mapped_column(Time)
    note_en: Mapped[str] = mapped_column(String(200), default="")
    note_fa: Mapped[str] = mapped_column(String(200), default="")


class BusinessServiceArea(Base):
    __tablename__ = "business_service_areas"

    business_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    city_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cities.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class BusinessService(Base):
    """A product or service the business offers."""

    __tablename__ = "business_services"

    id: Mapped[uuid.UUID] = uuid_pk()
    business_id: Mapped[uuid.UUID] = _fk("businesses")
    name_en: Mapped[str] = mapped_column(String(150), default="")
    name_fa: Mapped[str] = mapped_column(String(150), default="")
    description_en: Mapped[str] = mapped_column(String(1000), default="")
    description_fa: Mapped[str] = mapped_column(String(1000), default="")
    sort_order: Mapped[int] = mapped_column(default=0)


class BusinessMedia(Base):
    """The gallery: images uploaded by a member of the business."""

    __tablename__ = "business_media"

    business_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    media_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("media.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    sort_order: Mapped[int] = mapped_column(default=0)


class BusinessMember(Base):
    """Who may manage a business: one owner and any number of managers."""

    __tablename__ = "business_members"
    __table_args__ = (UniqueConstraint("business_id", "user_id", name="uq_business_members_business_user"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    business_id: Mapped[uuid.UUID] = _fk("businesses")
    user_id: Mapped[uuid.UUID] = _fk("users")
    role: Mapped[str] = mapped_column(String(16))  # owner | manager
    added_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class BusinessInvite(Base):
    """An invitation to manage a business, sent to an email address; accepted by the account with that address."""

    __tablename__ = "business_invites"

    id: Mapped[uuid.UUID] = uuid_pk()
    business_id: Mapped[uuid.UUID] = _fk("businesses")
    email: Mapped[str] = mapped_column(String(320))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | accepted | cancelled
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]


class BusinessClaim(Base):
    """A request to become the owner of an unclaimed listing (kind "claim"), or to have an owned business verified
    (kind "verification"). Proven by a code sent to the listing's phone, or by documents an administrator reviews."""

    __tablename__ = "business_claims"
    __table_args__ = (
        Index(
            "uq_business_claims_open",
            "business_id",
            "user_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'code_sent')"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    business_id: Mapped[uuid.UUID] = _fk("businesses")
    user_id: Mapped[uuid.UUID] = _fk("users")
    kind: Mapped[str] = mapped_column(String(16))  # claim | verification
    method: Mapped[str] = mapped_column(String(16))  # phone | documents
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | code_sent | approved | rejected | cancelled
    document_ids: Mapped[list[str]] = mapped_column(ARRAY(String(36)), default=list)
    message: Mapped[str] = mapped_column(String(1000), default="")
    code_hash: Mapped[str | None] = mapped_column(String(64))
    code_expires_at: Mapped[datetime | None]
    attempts: Mapped[int] = mapped_column(default=0)
    reviewed_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    reason: Mapped[str | None] = mapped_column(String(32))
    note: Mapped[str] = mapped_column(String(1000), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    decided_at: Mapped[datetime | None]


class BusinessTransfer(Base):
    """The owner hands the business to another account, which must accept within the expiry."""

    __tablename__ = "business_transfers"

    id: Mapped[uuid.UUID] = uuid_pk()
    business_id: Mapped[uuid.UUID] = _fk("businesses")
    from_user_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    to_user_id: Mapped[uuid.UUID] = _fk("users")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    keep_as_manager: Mapped[bool] = mapped_column(default=True)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | accepted | declined | cancelled
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    decided_at: Mapped[datetime | None]


class BusinessDuplicate(Base):
    """A possible duplicate listing, found automatically, for administrators to confirm or dismiss."""

    __tablename__ = "business_duplicates"
    __table_args__ = (UniqueConstraint("business_id", "other_id", name="uq_business_duplicates_business_other"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    business_id: Mapped[uuid.UUID] = _fk("businesses")
    other_id: Mapped[uuid.UUID] = _fk("businesses")
    reasons: Mapped[list[str]] = mapped_column(ARRAY(String(16)), default=list)  # name | phone | website
    score: Mapped[float] = mapped_column(default=0.0)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | dismissed | confirmed
    decided_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True, index=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    decided_at: Mapped[datetime | None]


class BusinessStatDay(Base):
    """Counters for the owner's statistics: views and contact actions per day. No personal data."""

    __tablename__ = "business_stats_daily"

    business_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    views: Mapped[int] = mapped_column(default=0)
    calls: Mapped[int] = mapped_column(default=0)
    website: Mapped[int] = mapped_column(default=0)
    directions: Mapped[int] = mapped_column(default=0)
    shares: Mapped[int] = mapped_column(default=0)
    # Phase 9: times the business was listed in search results, and clicks on it from there.
    search_impressions: Mapped[int] = mapped_column(default=0, server_default="0")
    search_clicks: Mapped[int] = mapped_column(default=0, server_default="0")


class Review(ModeratedMixin, Base):
    """A member's review of a business. `owner_id` is the author (the moderation adapter's owner). One live review per
    author and business; archived reviews (deleted by their author) are kept for the history."""

    __tablename__ = "reviews"
    __table_args__ = (
        Index(
            "uq_reviews_live",
            "business_id",
            "owner_id",
            unique=True,
            postgresql_where=text("status <> 'archived'"),
        ),
        Index("ix_reviews_business_status", "business_id", "status"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    business_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"))
    owner_id: Mapped[uuid.UUID] = _fk("users")
    rating: Mapped[int] = mapped_column(SmallInteger)
    body: Mapped[str] = mapped_column(Text, default="")
    norm_body: Mapped[str] = mapped_column(Text, default="")  # normalized, to find the same text posted again
    lang: Mapped[str] = mapped_column(String(8), default="fa")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    edited_at: Mapped[datetime | None]


class ReviewRevision(Base):
    """Every earlier version of a review, kept when its author changes it."""

    __tablename__ = "review_revisions"

    id: Mapped[uuid.UUID] = uuid_pk()
    review_id: Mapped[uuid.UUID] = _fk("reviews")
    rating: Mapped[int] = mapped_column(SmallInteger)
    body: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ReviewReply(ModeratedMixin, Base):
    """The business's public answer to a review (one per review), written by an owner or manager."""

    __tablename__ = "review_replies"

    id: Mapped[uuid.UUID] = uuid_pk()
    review_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("reviews.id", ondelete="CASCADE"), unique=True)
    business_id: Mapped[uuid.UUID] = _fk("businesses")
    owner_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)  # the member who wrote it
    body: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Offer(ModeratedMixin, Base):
    """A special offer of a business, shown between its start and end dates. `owner_id` is the member who created it."""

    __tablename__ = "offers"

    id: Mapped[uuid.UUID] = uuid_pk()
    business_id: Mapped[uuid.UUID] = _fk("businesses")
    owner_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)
    title_en: Mapped[str] = mapped_column(String(150), default="")
    title_fa: Mapped[str] = mapped_column(String(150), default="")
    description_en: Mapped[str] = mapped_column(String(2000), default="")
    description_fa: Mapped[str] = mapped_column(String(2000), default="")
    terms_en: Mapped[str] = mapped_column(String(2000), default="")
    terms_fa: Mapped[str] = mapped_column(String(2000), default="")
    code: Mapped[str] = mapped_column(String(40), default="")
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
