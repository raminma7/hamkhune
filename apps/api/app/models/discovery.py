"""Search and the public home page.

`search_documents` is a derived copy of every public, searchable item (places now; businesses, categories, events and
organizers when their phases register them in app/services/search.py). It holds only what search needs and is rebuilt
from the source rows at any time, so it is never the source of truth.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Computed, ForeignKey, Index, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow, uuid_pk


class SearchDocument(Base):
    __tablename__ = "search_documents"
    __table_args__ = (
        UniqueConstraint("kind", "item_id", name="uq_search_documents_kind_item"),
        Index("ix_search_documents_title_trgm", "norm_title", postgresql_using="gin", postgresql_ops={"norm_title": "gin_trgm_ops"}),
        Index("ix_search_documents_text_trgm", "norm_text", postgresql_using="gin", postgresql_ops={"norm_text": "gin_trgm_ops"}),
        Index("ix_search_documents_tsv", "tsv", postgresql_using="gin"),
        Index("ix_search_documents_kind_city", "kind", "city_id"),
        Index("ix_search_documents_kind_country", "kind", "country_id"),
        Index("ix_search_documents_attributes", "attributes", postgresql_using="gin"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    kind: Mapped[str] = mapped_column(String(32))  # a key of SEARCHABLE
    item_id: Mapped[str] = mapped_column(String(64))
    title_en: Mapped[str] = mapped_column(String(300), default="")
    title_fa: Mapped[str] = mapped_column(String(300), default="")
    subtitle_en: Mapped[str] = mapped_column(String(300), default="")
    subtitle_fa: Mapped[str] = mapped_column(String(300), default="")
    path: Mapped[str] = mapped_column(String(300))  # the public page, without the language prefix
    norm_title: Mapped[str] = mapped_column(String(1200), default="")
    norm_text: Mapped[str] = mapped_column(String(8000), default="")
    tsv: Mapped[str] = mapped_column(TSVECTOR, Computed("to_tsvector('simple'::regconfig, (norm_text)::text)", persisted=True))
    country_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("countries.id", ondelete="CASCADE"))
    region_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("regions.id", ondelete="CASCADE"))
    city_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("cities.id", ondelete="CASCADE"))
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    starts_at: Mapped[datetime | None]
    ends_at: Mapped[datetime | None]
    languages: Mapped[list[str]] = mapped_column(ARRAY(String(8)), default=list)
    category_keys: Mapped[list[str]] = mapped_column(ARRAY(String(64)), default=list)
    # Kind-specific facts to filter by, as "name:value" (businesses: "mode:online", "status:temporarily_closed").
    attributes: Mapped[list[str]] = mapped_column(ARRAY(String(64)), default=list)
    verified: Mapped[bool] = mapped_column(default=False)
    rank_boost: Mapped[float] = mapped_column(default=0.0)  # editorial weight, never paid placement
    data: Mapped[dict] = mapped_column(JSONB, default=dict)  # kind-specific display fields (image, rating, …)
    published_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class HomepageSection(Base):
    """Whether a home page section (registry in app/services/homepage.py) is shown, and where."""

    __tablename__ = "homepage_sections"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    enabled: Mapped[bool] = mapped_column(default=True)
    sort_order: Mapped[int] = mapped_column(default=0)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class HomepageCity(Base):
    """A city administrators chose for "Popular cities", in order."""

    __tablename__ = "homepage_cities"

    city_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("cities.id", ondelete="CASCADE"), primary_key=True)
    sort_order: Mapped[int] = mapped_column(default=0)
