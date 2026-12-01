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
        ("media.upload",),
        default=True,
    ),
    # Business owners and event organizers get their permissions with the directory (Phase 3) and events (Phase 4);
    # managing one particular business or event is resource-level access, kept in its own membership tables.
    SystemRole(
        "business_owner",
        "Business owner",
        "صاحب کسب‌وکار",
        "Creates and manages business listings.",
        "کسب‌وکارها را ثبت و مدیریت می‌کند.",
        (),
    ),
    SystemRole(
        "event_organizer",
        "Event organizer",
        "برگزارکننده",
        "Creates and manages events.",
        "رویدادها را ثبت و مدیریت می‌کند.",
        (),
    ),
    SystemRole(
        "moderator",
        "Moderator",
        "ناظر محتوا",
        "Reviews accounts, content and reports.",
        "حساب‌ها، محتوا و گزارش‌ها را بررسی می‌کند.",
        ("admin.access", "users.read", "users.suspend", "media.manage", "moderation.review", "reports.manage"),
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
