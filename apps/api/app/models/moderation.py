import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from app.models.base import Base, utcnow, uuid_pk


class ModeratedMixin:
    """The publishing status every moderated content type carries (see app/services/moderation.py)."""

    @declared_attr
    def status(cls) -> Mapped[str]:
        return mapped_column(String(16), default="draft", index=True)

    @declared_attr
    def status_changed_at(cls) -> Mapped[datetime]:
        return mapped_column(default=utcnow)


class ModerationEvent(Base):
    """History: one row per status change of any moderated item."""

    __tablename__ = "moderation_events"
    __table_args__ = (Index("ix_moderation_events_target", "target_type", "target_id", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    target_type: Mapped[str] = mapped_column(String(32))
    target_id: Mapped[str] = mapped_column(String(64))
    from_status: Mapped[str] = mapped_column(String(16))
    to_status: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    reason: Mapped[str | None] = mapped_column(String(32))
    note: Mapped[str] = mapped_column(String(1000), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ContentReport(Base):
    """A member's report about an item. One open report per person per item."""

    __tablename__ = "content_reports"
    __table_args__ = (
        Index("ix_content_reports_target", "target_type", "target_id"),
        Index("ix_content_reports_status", "status", "created_at"),
        Index(
            "uq_content_reports_open",
            "target_type",
            "target_id",
            "reporter_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    target_type: Mapped[str] = mapped_column(String(32))
    target_id: Mapped[str] = mapped_column(String(64))
    reporter_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    reason: Mapped[str] = mapped_column(String(32))
    details: Mapped[str] = mapped_column(String(1000), default="")
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | resolved | dismissed
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    resolution_note: Mapped[str] = mapped_column(String(1000), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    resolved_at: Mapped[datetime | None]
