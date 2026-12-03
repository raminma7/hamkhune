"""Notifications: in-app rows and email, by category, respecting each person's preferences.

The registry below lists every kind. The web app renders in-app text from `notification.<kind>.title` and `.body`
(both languages) with the stored params; email goes through the existing templates (services/email/templates.py).
Mandatory categories (account security) can't be switched off.

Usage: `out = await notify(db, user, "content.approved", item=...)` inside the transaction, then after the commit
`await send_outgoing(out)`.
"""

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Notification, NotificationPreference, User
from app.services import email as mail
from app.services.registry import get_setting

CHANNELS: tuple[str, ...] = ("in_app", "email")


@dataclass(frozen=True)
class Category:
    key: str
    mandatory: bool = False
    defaults: tuple[tuple[str, bool], ...] = (("in_app", True), ("email", True))


CATEGORIES: tuple[Category, ...] = (
    Category("account", mandatory=True),
    Category("moderation"),
    Category("reports"),
    Category("business"),
    Category("events"),
    Category("announcements"),
    # Payments, renewals and refunds (Phase 6): always sent, like account security.
    Category("billing", mandatory=True),
    # Tickets (Phase 7): confirmations, refunds and changes to events people hold tickets for. Always sent.
    Category("tickets", mandatory=True),
)
CATEGORY_BY_KEY = {c.key: c for c in CATEGORIES}


@dataclass(frozen=True)
class NotificationKind:
    key: str
    category: str
    email_template: str | None = None  # None: in-app only (the email, if any, is sent by its own flow)


KINDS: tuple[NotificationKind, ...] = (
    NotificationKind("account.password_changed", "account"),
    NotificationKind("content.approved", "moderation", "content_approved"),
    NotificationKind("content.rejected", "moderation", "content_rejected"),
    NotificationKind("content.suspended", "moderation", "content_suspended"),
    NotificationKind("content.reinstated", "moderation", "content_reinstated"),
    NotificationKind("content.held", "moderation"),
    NotificationKind("appeal.decided", "moderation", "appeal_decided"),
    NotificationKind("report.resolved", "reports", "report_resolved"),
    NotificationKind("admin.announcement", "announcements", "announcement"),
    NotificationKind("business.claim_approved", "business", "claim_approved"),
    NotificationKind("business.claim_rejected", "business", "claim_rejected"),
    NotificationKind("business.verified", "business", "business_verified"),
    NotificationKind("business.invited", "business", "business_invite"),
    NotificationKind("business.transfer_offered", "business", "transfer_offered"),
    NotificationKind("business.transfer_accepted", "business"),
    NotificationKind("business.info_reported", "business"),
    NotificationKind("review.published", "business"),
    NotificationKind("review.replied", "business"),
    NotificationKind("event.followed_published", "events", "followed_event"),
    NotificationKind("event.saved_changed", "events", "saved_event_changed"),
    NotificationKind("event.info_reported", "events"),
    NotificationKind("organizer.verified", "events", "organizer_verified"),
    NotificationKind("organizer.verification_rejected", "events", "organizer_verification_rejected"),
    NotificationKind("organizer.invited", "events", "organizer_invite"),
    NotificationKind("organizer.transfer_offered", "events", "organizer_transfer_offered"),
    NotificationKind("organizer.transfer_accepted", "events"),
    NotificationKind("collection.tag_decided", "events"),
    NotificationKind("billing.payment_succeeded", "billing", "payment_succeeded"),
    NotificationKind("billing.payment_failed", "billing", "payment_failed"),
    NotificationKind("billing.renewal_upcoming", "billing", "renewal_upcoming"),
    NotificationKind("billing.trial_ending", "billing", "trial_ending"),
    NotificationKind("billing.subscription_started", "billing"),
    NotificationKind("billing.subscription_changed", "billing"),
    NotificationKind("billing.subscription_expired", "billing", "subscription_expired"),
    NotificationKind("billing.refund_issued", "billing", "refund_issued"),
    NotificationKind("billing.payment_disputed", "billing"),
    NotificationKind("campaign.started", "billing"),
    NotificationKind("campaign.ended", "billing"),
    NotificationKind("ticket.order_confirmed", "tickets", "ticket_order"),
    NotificationKind("ticket.refunded", "tickets", "refund_issued"),
    NotificationKind("ticket.canceled", "tickets"),
    NotificationKind("ticket.event_changed", "tickets", "ticket_event_changed"),
    NotificationKind("ticket.event_cancelled", "tickets", "ticket_event_cancelled"),
    NotificationKind("ticket.request_declined", "tickets"),
    NotificationKind("ticket.request_opened", "tickets"),
    NotificationKind("ticket.payout_paid", "tickets", "payout_paid"),
    NotificationKind("ticket.payout_failed", "tickets"),
    NotificationKind("ticket.payout_account_verified", "tickets"),
    NotificationKind("ticket.payout_account_restricted", "tickets"),
)
KIND_BY_KEY = {k.key: k for k in KINDS}


@dataclass
class Outgoing:
    to: str
    template: str
    locale: str
    params: dict = field(default_factory=dict)


@dataclass
class AfterCommit:
    """A background job to start once the transaction is saved (e.g. telling every follower about a new event). It
    travels in the same list as the emails, so every route that calls `send_outgoing()` after its commit starts it."""

    job: str
    params: dict = field(default_factory=dict)


def default_for(category: Category, channel: str) -> bool:
    return dict(category.defaults).get(channel, False)


async def preferences(db: AsyncSession, user_id: uuid.UUID) -> dict[tuple[str, str], bool]:
    """Every (category, channel) with the person's choice, or the default."""
    stored = {
        (p.category, p.channel): p.enabled
        for p in (await db.execute(select(NotificationPreference).where(NotificationPreference.user_id == user_id))).scalars()
    }
    out = {}
    for c in CATEGORIES:
        for ch in CHANNELS:
            out[(c.key, ch)] = True if c.mandatory else stored.get((c.key, ch), default_for(c, ch))
    return out


def allowed(prefs: dict[tuple[str, str], bool], category: Category, channel: str) -> bool:
    return True if category.mandatory else prefs.get((category.key, channel), default_for(category, channel))


async def notify(
    db: AsyncSession,
    user: User,
    kind: str,
    *,
    link: str | None = None,
    prefs: dict[tuple[str, str], bool] | None = None,
    email_params: dict | None = None,
    email_on: bool | None = None,
    **params,
) -> list[Outgoing]:
    """Adds the in-app notification (when the person wants it) and returns the email to send after the commit."""
    k = KIND_BY_KEY[kind]
    cat = CATEGORY_BY_KEY[k.category]
    if prefs is None:
        prefs = await preferences(db, user.id)
    if allowed(prefs, cat, "in_app"):
        db.add(Notification(user_id=user.id, kind=kind, params=params, link=link))
    out: list[Outgoing] = []
    if k.email_template and user.status == "active" and allowed(prefs, cat, "email"):
        if email_on is None:
            email_on = bool(await get_setting(db, "notifications.email_enabled"))
        if email_on or cat.mandatory:
            ep = dict(email_params if email_params is not None else params)
            ep.setdefault("name", user.display_name)
            if link:
                ep.setdefault("link", mail.link(link, user.locale))
            out.append(Outgoing(user.email, k.email_template, user.locale, ep))
    return out


async def send_outgoing(items: list) -> None:
    for o in items:
        if isinstance(o, AfterCommit):
            from app.jobs import enqueue

            await enqueue(o.job, **o.params)
        else:
            await mail.send(o.to, o.template, o.locale, **o.params)
