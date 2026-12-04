"""Analytics (Phase 9): aggregate counters only. No table here holds a person, an address or a visit: rows are counts
per day (or month), per place, per item. Who followed, saved, joined, bought or opened what is never stored here."""

import uuid
from datetime import date

from sqlalchemy import BigInteger, Date, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class OfferStatDay(Base):
    """Engagement with a special offer per day (in the business's city zone): views on the business page and code
    reveals. No personal data."""

    __tablename__ = "offer_stats_daily"

    offer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("offers.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    views: Mapped[int] = mapped_column(default=0)
    code_reveals: Mapped[int] = mapped_column(default=0)


class AnalyticsCounter(Base):
    """Live platform counters that can't be recomputed from other tables (there is no visit log): active members per
    day, monthly active and returning members (day = the month's first day), searches. `dim` narrows a counter (for
    searches: '' all, or `city:<id>`). Days are in the platform zone (setting analytics.timezone)."""

    __tablename__ = "analytics_counters"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    metric: Mapped[str] = mapped_column(String(48), primary_key=True)
    dim: Mapped[str] = mapped_column(String(64), primary_key=True, default="")
    value: Mapped[int] = mapped_column(BigInteger, default=0)


class AnalyticsCohort(Base):
    """Monthly retention: members who signed up in `cohort_month` and were active in `active_month` (first days of
    months, platform zone). Counted once per member and month, from users.last_active_on."""

    __tablename__ = "analytics_cohorts"

    cohort_month: Mapped[date] = mapped_column(Date, primary_key=True)
    active_month: Mapped[date] = mapped_column(Date, primary_key=True)
    members: Mapped[int] = mapped_column(BigInteger, default=0)


class AnalyticsDay(Base):
    """Rolled-up platform facts per day, recomputed from the source tables by the `analytics_rollup` job (delete then
    insert per day, so a run can be repeated). City rows (city_id set) use the city's own zone; rows with only a
    country use the platform zone, as do platform rows (both null). Money rows carry their currency and are never
    added across currencies."""

    __tablename__ = "analytics_daily"
    __table_args__ = (
        UniqueConstraint(
            "day", "metric", "country_id", "city_id", "dim", "currency", name="uq_analytics_daily", postgresql_nulls_not_distinct=True
        ),
        Index("ix_analytics_daily_metric_day", "metric", "day"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    day: Mapped[date] = mapped_column(Date)
    metric: Mapped[str] = mapped_column(String(48))
    country_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    city_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    dim: Mapped[str] = mapped_column(String(64), default="")
    currency: Mapped[str] = mapped_column(String(3), default="")
    value: Mapped[int] = mapped_column(BigInteger, default=0)


class AnalyticsMonth(Base):
    """Daily rows older than analytics.daily_retention_days, folded into monthly totals (kept indefinitely). `source`
    is the daily table they came from; `item_id` the business, event, organizer, offer or campaign (null for platform
    facts, whose place is in country_id/city_id)."""

    __tablename__ = "analytics_monthly"
    __table_args__ = (
        UniqueConstraint(
            "month",
            "source",
            "item_id",
            "metric",
            "country_id",
            "city_id",
            "dim",
            "currency",
            name="uq_analytics_monthly",
            postgresql_nulls_not_distinct=True,
        ),
        Index("ix_analytics_monthly_source_item", "source", "item_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    month: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(24))
    item_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    metric: Mapped[str] = mapped_column(String(48))
    country_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    city_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    dim: Mapped[str] = mapped_column(String(64), default="")
    currency: Mapped[str] = mapped_column(String(3), default="")
    value: Mapped[int] = mapped_column(BigInteger, default=0)


class SearchTermDay(Base):
    """Normalized search text per day with counts only (never linked to anyone). Terms that look like a phone number
    or an email address are not kept; terms are shown only at or above analytics.min_count, and deleted after
    analytics.search_terms_days."""

    __tablename__ = "analytics_search_terms"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    term: Mapped[str] = mapped_column(String(80), primary_key=True)
    searches: Mapped[int] = mapped_column(Integer, default=0)
    zero: Mapped[int] = mapped_column(Integer, default=0)
    clicks: Mapped[int] = mapped_column(Integer, default=0)
