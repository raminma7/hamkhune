"""The permission catalogue and the system roles.

Permissions are defined here, in code, because the server checks them; roles are rows, so administrators can
compose new ones from this catalogue. Later phases add their permissions here (businesses, events, payments…)
and give them to the system roles in SYSTEM_ROLES; `python -m app.seed` brings the rows up to date.

The web app holds the English and Persian names of every permission (key `permission.<key>`).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Permission:
    key: str
    group: str
    sensitive: bool = False  # reveals personal data or changes who can do what


CATALOGUE: tuple[Permission, ...] = (
    Permission("admin.access", "admin"),
    Permission("users.read", "users", sensitive=True),
    Permission("users.suspend", "users", sensitive=True),
    Permission("users.roles", "users", sensitive=True),
    Permission("roles.manage", "roles", sensitive=True),
    Permission("audit.read", "audit", sensitive=True),
    Permission("geo.manage", "geo"),
    Permission("currencies.manage", "geo"),
    Permission("timezones.manage", "geo"),
    Permission("settings.manage", "settings", sensitive=True),
    Permission("features.manage", "settings", sensitive=True),
    Permission("media.upload", "media"),
    Permission("media.manage", "media", sensitive=True),
    Permission("moderation.review", "moderation"),
    Permission("reports.manage", "moderation", sensitive=True),
    Permission("notifications.send", "notifications"),
    Permission("email_log.read", "notifications", sensitive=True),
    Permission("homepage.manage", "discovery"),
    Permission("search.manage", "discovery"),
    # Directory (Phase 3). Managing one particular business is checked in business_members, not here.
    Permission("business.create", "directory"),
    Permission("business.manage", "directory"),
    Permission("review.write", "directory"),
    Permission("directory.manage", "directory"),
    Permission("businesses.verify", "directory", sensitive=True),
    # Events (Phase 4). Managing one particular organizer (and its events) is checked in organizer_members.
    Permission("organizer.create", "events"),
    Permission("event.manage", "events"),
    Permission("events.manage", "events"),
    Permission("organizers.verify", "events", sensitive=True),
    # Administration and trust (Phase 5).
    Permission("moderation.configure", "moderation", sensitive=True),
    Permission("appeals.review", "moderation"),
    Permission("signals.review", "moderation", sensitive=True),
    Permission("pii.reveal", "users", sensitive=True),
    Permission("translations.manage", "settings"),
    # Monetization (Phase 6). Every write that changes money or grants a paid feature also needs a fresh code.
    Permission("billing.read", "billing", sensitive=True),  # subscriptions, payments, invoices, disputes
    Permission("billing.configure", "billing", sensitive=True),  # plans, packages, placements, prices, discounts, tax
    Permission("billing.grant", "billing", sensitive=True),  # activating a plan or campaign without payment
    Permission("billing.refund", "billing", sensitive=True),
    # Native ticketing (Phase 7). Selling, checking in and refunding for one organizer is checked in organizer_members;
    # these are the administration's. Refunding a ticket order uses billing.refund (with a fresh code).
    Permission("ticketing.read", "ticketing", sensitive=True),  # orders, tickets, payouts and statements of every organizer
    Permission("ticketing.configure", "ticketing", sensitive=True),  # commission rules
    Permission("payouts.manage", "ticketing", sensitive=True),  # hold, release and retry organizers' payouts
    # Community and engagement (Phase 8). Running one group is checked in group_members (owner, admins); these are the
    # members' right to propose groups and the administration's.
    Permission("group.create", "community"),
    Permission("community.manage", "community"),  # every group, its members (masked) and posts; archive and restore
    Permission("newsletter.manage", "community"),  # editor's notes, editions and the newsletter preview
    Permission("referrals.read", "community", sensitive=True),  # referral counts and rewards of every member
    # Analytics (Phase 9). One business's or organizer's own analytics are checked in business_members and
    # organizer_members; these are the administration's reports. Exports also need a fresh code.
    Permission("analytics.read", "analytics"),  # platform, content, places and search reports
    Permission("analytics.financial", "analytics", sensitive=True),  # revenue, MRR, refunds, payouts, cancellations
    Permission("analytics.export", "analytics", sensitive=True),  # CSV exports of the reports
)

KEYS: frozenset[str] = frozenset(p.key for p in CATALOGUE)


@dataclass(frozen=True)
class SystemRole:
    key: str
    name_en: str
    name_fa: str
    description_en: str
    description_fa: str
    permissions: tuple[str, ...]
    all_permissions: bool = False
    # Given to every account when it is created; cannot be removed.
    default: bool = False


MEMBER = "member"
SUPER_ADMIN = "super_admin"

SYSTEM_ROLES: tuple[SystemRole, ...] = (
    SystemRole(
        MEMBER,
        "Member",
        "عضو",
        "Every registered account.",
        "هر حساب ثبت‌نام‌شده.",
        ("media.upload", "business.create", "review.write", "organizer.create", "group.create"),
        default=True,
    ),
    # Given automatically to anyone who owns or manages a business (it opens the owner dashboard). Which businesses
    # they may change is resource-level access, kept in business_members.
    SystemRole(
        "business_owner",
        "Business owner",
        "صاحب کسب‌وکار",
        "Creates and manages business listings.",
        "کسب‌وکارها را ثبت و مدیریت می‌کند.",
        ("media.upload", "business.create", "business.manage", "review.write"),
    ),
    SystemRole(
        "event_organizer",
        "Event organizer",
        "برگزارکننده",
        "Creates and manages events.",
        "رویدادها را ثبت و مدیریت می‌کند.",
        # Given automatically to anyone who owns or manages an organizer (it opens the organizer dashboard). Which
        # organizers and events they may change is resource-level access, kept in organizer_members.
        ("media.upload", "organizer.create", "event.manage"),
    ),
    SystemRole(
        "moderator",
        "Moderator",
        "ناظر محتوا",
        "Reviews accounts, content and reports.",
        "حساب‌ها، محتوا و گزارش‌ها را بررسی می‌کند.",
        (
            "admin.access",
            "users.read",
            "users.suspend",
            "media.manage",
            "moderation.review",
            "reports.manage",
            "businesses.verify",
            "organizers.verify",
            "appeals.review",
            "signals.review",
            "community.manage",
        ),
    ),
    SystemRole(
        "administrator",
        "Administrator",
        "مدیر",
        "Manages users, roles, platform configuration, content and the activity log.",
        "کاربران، نقش‌ها، تنظیمات پلتفرم، محتوا و گزارش فعالیت را مدیریت می‌کند.",
        (
            "admin.access",
            "users.read",
            "users.suspend",
            "users.roles",
            "roles.manage",
            "audit.read",
            "geo.manage",
            "currencies.manage",
            "timezones.manage",
            "settings.manage",
            "features.manage",
            "media.upload",
            "media.manage",
            "moderation.review",
            "reports.manage",
            "notifications.send",
            "email_log.read",
            "homepage.manage",
            "search.manage",
            "business.create",
            "review.write",
            "directory.manage",
            "businesses.verify",
            "organizer.create",
            "events.manage",
            "organizers.verify",
            "moderation.configure",
            "appeals.review",
            "signals.review",
            "translations.manage",
            "billing.read",
            "billing.configure",
            "billing.grant",
            "billing.refund",
            "ticketing.read",
            "ticketing.configure",
            "payouts.manage",
            "group.create",
            "community.manage",
            "newsletter.manage",
            "referrals.read",
            "analytics.read",
            "analytics.financial",
            "analytics.export",
        ),
    ),
    SystemRole(
        SUPER_ADMIN,
        "Super administrator",
        "مدیر ارشد",
        "Every permission, including those added later.",
        "همه‌ی دسترسی‌ها، از جمله دسترسی‌های آینده.",
        (),
        all_permissions=True,
    ),
)

SYSTEM_BY_KEY = {r.key: r for r in SYSTEM_ROLES}


def role_permissions(key: str, stored: list[str] | None) -> set[str]:
    """The permissions a role grants: everything for the super administrator, else the stored list (catalogue only)."""
    sr = SYSTEM_BY_KEY.get(key)
    if sr is not None and sr.all_permissions:
        return set(KEYS)
    return {p for p in (stored or []) if p in KEYS}


# Permissions members, business owners and organizers hold. Everything else is administrative: an account holding
# `admin.access` gets those only after confirming an emailed code on that session (see app/services/mfa.py).
MEMBER_PERMISSIONS: frozenset[str] = frozenset(
    p for r in SYSTEM_ROLES if r.key in (MEMBER, "business_owner", "event_organizer") for p in r.permissions
)
ADMIN_PERMISSIONS: frozenset[str] = KEYS - MEMBER_PERMISSIONS
