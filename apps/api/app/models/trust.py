"""Phase 5: administrator sign-in codes, configurable moderation, appeals, abuse signals and interface-text overrides."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow, uuid_pk


class LoginCode(Base):
    """A six-digit code emailed to an administrator: to finish signing in, or to confirm a sensitive action (step-up).
    Only its hash is kept; it is tied to one session, expires, and allows a few tries."""

    __tablename__ = "login_codes"
    __table_args__ = (Index("ix_login_codes_session", "session_id", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("sessions.id", ondelete="CASCADE"))
    purpose: Mapped[str] = mapped_column(String(16))  # sign_in | step_up
    code_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    consumed_at: Mapped[datetime | None]


class ModerationReason(Base):
    """A reason administrators define for rejecting, suspending or reporting content. While a content type and action
    has none enabled, the built-in reasons in app/services/moderation.py apply. Nothing is seeded."""

    __tablename__ = "moderation_reasons"

    id: Mapped[uuid.UUID] = uuid_pk()
    key: Mapped[str] = mapped_column(String(32), unique=True)  # c_<slug>, stored on history rows and reports
    label_en: Mapped[str] = mapped_column(String(120))
    label_fa: Mapped[str] = mapped_column(String(120))
    help_en: Mapped[str] = mapped_column(String(500), default="")
    help_fa: Mapped[str] = mapped_column(String(500), default="")
    # Empty: every content type.
    content_types: Mapped[list[str]] = mapped_column(ARRAY(String(32)), default=list)
    actions: Mapped[list[str]] = mapped_column(ARRAY(String(16)), default=list)  # reject | suspend | report | appeal
    note_required: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class ModerationRule(Base):
    """Requirements for one content type, beyond the pre-approval switch kept in the settings registry."""

    __tablename__ = "moderation_rules"

    content_type: Mapped[str] = mapped_column(String(32), primary_key=True)
    # Accounts younger than this (hours) have their new items reviewed first. 0: no minimum.
    min_account_hours: Mapped[int] = mapped_column(Integer, default=0)
    # Open reports from different people that move a published item back to review. 0: never.
    auto_hold_reports: Mapped[int] = mapped_column(Integer, default=0)
    # Items from an account flagged for suspicious activity wait for review.
    hold_flagged: Mapped[bool] = mapped_column(Boolean, default=True)
    # Reviewers must write a note with every rejection or suspension.
    note_required: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Appeal(Base):
    """A request by the owner or author to look again at a decision: a rejected or suspended item, a rejected claim or
    verification, or a suspended account. One per decision."""

    __tablename__ = "appeals"
    __table_args__ = (Index("ix_appeals_status", "status", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    subject_type: Mapped[str] = mapped_column(String(32))  # a moderated type | claim | verification | account
    subject_id: Mapped[str] = mapped_column(String(64))
    decision_ref: Mapped[str] = mapped_column(String(128), unique=True)
    decision: Mapped[str] = mapped_column(String(16))  # rejected | suspended
    decision_reason: Mapped[str | None] = mapped_column(String(32))
    appellant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    message: Mapped[str] = mapped_column(String(2000))
    media_ids: Mapped[list[str]] = mapped_column(ARRAY(String(64)), default=list)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | upheld | denied | withdrawn
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    reason: Mapped[str | None] = mapped_column(String(32))
    note: Mapped[str] = mapped_column(String(1000), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    decided_at: Mapped[datetime | None]


class RiskSignal(Base):
    """Something that looks like spam, abuse or fraud, for administrators to look at. Signals never suspend anyone."""

    __tablename__ = "risk_signals"
    __table_args__ = (
        Index("ix_risk_signals_status", "status", "created_at"),
        Index("ix_risk_signals_subject", "subject_type", "subject_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    kind: Mapped[str] = mapped_column(String(32))
    subject_type: Mapped[str] = mapped_column(String(16))  # user | network | content
    subject_id: Mapped[str] = mapped_column(String(64))
    target_type: Mapped[str | None] = mapped_column(String(32))
    target_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | cleared | actioned
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    resolved_at: Mapped[datetime | None]


class ContentFingerprint(Base):
    """A hash of normalized text an account published, to notice the same text posted again and again."""

    __tablename__ = "content_fingerprints"
    __table_args__ = (Index("ix_content_fingerprints_hash", "hash", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    hash: Mapped[str] = mapped_column(String(64))
    target_type: Mapped[str] = mapped_column(String(32))
    target_id: Mapped[str] = mapped_column(String(64))
    author_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class NetworkEvent(Base):
    """Sign-ups and other events per network, keyed by a keyed hash of the address (never the address itself).
    Deleted after `trust.retention_days`."""

    __tablename__ = "network_events"
    __table_args__ = (Index("ix_network_events_hash", "ip_hash", "kind", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    ip_hash: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(32))
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class TranslationOverride(Base):
    """An administrator's replacement for one interface message in one language. A plural message stores an object
    with its forms; others a string."""

    __tablename__ = "translation_overrides"
    __table_args__ = (Index("uq_translation_overrides_key", "key", "locale", unique=True),)

    id: Mapped[uuid.UUID] = uuid_pk()
    key: Mapped[str] = mapped_column(String(128))
    locale: Mapped[str] = mapped_column(String(8))
    value: Mapped[object] = mapped_column(JSONB)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
