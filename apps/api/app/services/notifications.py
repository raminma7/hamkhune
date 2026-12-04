"""Notifications: in-app rows and email, by category, respecting each person's preferences.

The registry below lists every kind. The web app renders in-app text from `notification.<kind>.title` and `.body`
(both languages) with the stored params; email goes through the existing templates (services/email/templates.py).
Mandatory categories (account security, payments, tickets) can't be switched off on the in-app and email channels.

Phase 8 adds:
- a third channel, browser push (opt-in per category, only once the member allowed it in a browser and the operator set
  the VAPID keys);
- marketing categories (business promotions): their email and push need the member's confirmed marketing consent;
- digests: with frequency "daily" or "weekly", email of digestible categories waits for the digest (the in-app notice is
  shown at once); reminders and mandatory categories are always sent at once;
- every non-mandatory email carries a signed one-click unsubscribe link for its category (List-Unsubscribe).

Usage: `out = await notify(db, user, "content.approved", item=...)` inside the transaction, then after the commit
`await send_outgoing(out)`.
"""

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DigestItem, MemberSettings, Notification, NotificationPreference, PushSubscription, User
from app.services import email as mail
from app.services.registry import get_setting

CHANNELS: tuple[str, ...] = ("in_app", "email", "push")
FREQUENCIES: tuple[str, ...] = ("instant", "daily", "weekly")


@dataclass(frozen=True)
class Category:
    key: str
    mandatory: bool = False  # in-app and email can't be switched off (push stays the member's choice)
    defaults: tuple[tuple[str, bool], ...] = (("in_app", True), ("email", True), ("push", False))
    marketing: bool = False  # email and push only with confirmed marketing consent
    digest: bool = True  # email may wait for the member's daily or weekly digest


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
    Category("tickets", mandatory=True, digest=False),
    # Phase 8.
    # Reminders of saved events (ticket holders' reminders are in "tickets").
    Category("reminders", digest=False),
    # Updates from businesses the member follows (closing, reopening).
    Category("following"),
    # Offers from businesses the member follows: in the app by default; by email or push only with marketing consent.
    Category("promotions", defaults=(("in_app", True), ("email", True), ("push", False)), marketing=True),
    # New events in the member's cities.
    Category("local", defaults=(("in_app", True), ("email", False), ("push", False))),
    # Community groups: invitations, join requests and decisions, group announcements, replies to the member's posts.
    Category("community"),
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
    # Phase 8.
    NotificationKind("ticket.reminder", "tickets", "event_reminder"),
    NotificationKind("event.reminder", "reminders", "event_reminder"),
    NotificationKind("business.followed_update", "following", "followed_business_update"),
    NotificationKind("business.offer", "promotions", "business_offer"),
    NotificationKind("local.new_events", "local", "local_new_events"),
    NotificationKind("group.invited", "community", "group_invite"),
    NotificationKind("group.join_requested", "community"),
    NotificationKind("group.join_approved", "community"),
    NotificationKind("group.announcement", "community", "group_announcement"),
    NotificationKind("group.post_reply", "community"),
    NotificationKind("group.role_changed", "community"),
    NotificationKind("referral.confirmed", "account"),
    # Only ever sent as a browser push, from the settings page's "Send a test".
    NotificationKind("push.test", "account"),
)
KIND_BY_KEY = {k.key: k for k in KINDS}


@dataclass
class Outgoing:
    to: str
    template: str
    locale: str
    params: dict = field(default_factory=dict)
    # transactional | marketing. Marketing mail is sent from its own address.
    stream: str = "transactional"
    # A signed one-click unsubscribe URL (non-mandatory notices and all marketing mail): shown in the footer and sent
    # as List-Unsubscribe / List-Unsubscribe-Post.
    unsubscribe: str | None = None


@dataclass
class PushOut:
    """A browser push to send after the commit (rendered and sent by the worker)."""

    user_id: str
    kind: str
    locale: str
    params: dict = field(default_factory=dict)
    link: str | None = None


@dataclass
class AfterCommit:
    """A background job to start once the transaction is saved (e.g. telling every follower about a new event). It
    travels in the same list as the emails, so every route that calls `send_outgoing()` after its commit starts it."""

    job: str
    params: dict = field(default_factory=dict)


def default_for(category: Category, channel: str) -> bool:
    return dict(category.defaults).get(channel, False)


def forced(category: Category, channel: str) -> bool:
    """Mandatory categories always reach the app and the inbox; push is never forced."""
    return category.mandatory and channel != "push"


async def preferences(db: AsyncSession, user_id: uuid.UUID) -> dict[tuple[str, str], bool]:
    """Every (category, channel) with the person's choice, or the default."""
    stored = {
        (p.category, p.channel): p.enabled
        for p in (await db.execute(select(NotificationPreference).where(NotificationPreference.user_id == user_id))).scalars()
    }
    out = {}
    for c in CATEGORIES:
        for ch in CHANNELS:
            out[(c.key, ch)] = True if forced(c, ch) else stored.get((c.key, ch), default_for(c, ch))
    return out


def allowed(prefs: dict[tuple[str, str], bool], category: Category, channel: str) -> bool:
    return True if forced(category, channel) else prefs.get((category.key, channel), default_for(category, channel))


async def member_settings(db: AsyncSession, user_id: uuid.UUID) -> MemberSettings:
    """The member's engagement settings, or an unsaved row with the defaults."""
    row = await db.get(MemberSettings, user_id)
    return row or MemberSettings(
        user_id=user_id,
        country_ids=[],
        city_ids=[],
        business_category_ids=[],
        event_category_ids=[],
        frequency="instant",
        reminder_day=True,
        reminder_week=False,
        newsletter="none",
        marketing="none",
    )


async def has_push(db: AsyncSession, user_id: uuid.UUID) -> bool:
    from app.services import push  # noqa: PLC0415

    if not push.configured():
        return False
    return bool(await db.scalar(select(PushSubscription.id).where(PushSubscription.user_id == user_id).limit(1)))


async def notify(
    db: AsyncSession,
    user: User,
    kind: str,
    *,
    link: str | None = None,
    prefs: dict[tuple[str, str], bool] | None = None,
    email_params: dict | None = None,
    email_on: bool | None = None,
    settings: MemberSettings | None = None,
    **params,
) -> list:
    """Adds the in-app notification (when the person wants it) and returns the email and push to send after the
    commit (or queues the email for the member's digest)."""
    k = KIND_BY_KEY[kind]
    cat = CATEGORY_BY_KEY[k.category]
    if prefs is None:
        prefs = await preferences(db, user.id)
    if allowed(prefs, cat, "in_app"):
        db.add(Notification(user_id=user.id, kind=kind, params=params, link=link))
    out: list = []
    if user.status != "active":
        return out
    needs_settings = cat.marketing or (cat.digest and not cat.mandatory)
    if settings is None and needs_settings:
        settings = await member_settings(db, user.id)
    consent_ok = not cat.marketing or (settings is not None and settings.marketing == "on")
    if cat.marketing and consent_ok:
        from app.services import consent  # noqa: PLC0415

        consent_ok = await consent.marketing_ready(db)
    if k.email_template and allowed(prefs, cat, "email") and consent_ok:
        if email_on is None:
            email_on = bool(await get_setting(db, "notifications.email_enabled"))
        if email_on or cat.mandatory:
            ep = dict(email_params if email_params is not None else params)
            ep.setdefault("name", user.display_name)
            if link:
                ep.setdefault("link", mail.link(link, user.locale))
            if cat.digest and not cat.mandatory and settings is not None and settings.frequency in ("daily", "weekly"):
                db.add(DigestItem(user_id=user.id, kind=kind, category=cat.key, params=params, link=link))
            else:
                unsub = None
                if not cat.mandatory:
                    from app.services import consent  # noqa: PLC0415

                    unsub = consent.unsubscribe_url(user.id, f"category:{cat.key}")
                stream = "marketing" if cat.marketing else "transactional"
                out.append(Outgoing(user.email, k.email_template, user.locale, ep, stream=stream, unsubscribe=unsub))
    if allowed(prefs, cat, "push") and consent_ok and await has_push(db, user.id):
        out.append(PushOut(str(user.id), kind, user.locale, params, link))
    return out


async def send_outgoing(items: list) -> None:
    for o in items:
        if isinstance(o, AfterCommit):
            from app.jobs import enqueue

            await enqueue(o.job, **o.params)
        elif isinstance(o, PushOut):
            from app.jobs import enqueue

            await enqueue("send_push", retries=2, user_id=o.user_id, kind=o.kind, locale=o.locale, params=o.params, link=o.link)
        else:
            await mail.send(o.to, o.template, o.locale, stream=o.stream, unsubscribe=o.unsubscribe, **o.params)
