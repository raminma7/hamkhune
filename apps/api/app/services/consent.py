"""Marketing consent and unsubscribing (Phase 8; owner's choice: double opt-in everywhere).

- Marketing mail (the weekly newsletter; business promotions by email or push) needs explicit consent: the member ticks
  an unticked box (recorded as "granted", with the exact text they saw, its version and language, the time, their home
  country and a keyed hash of their address), then opens the link we email them (recorded as "confirmed"). Only then is
  the setting "on". This one rule meets GDPR (EU/EEA, UK), CASL (Canada: express consent, sender identified with a postal
  address, unsubscribe honoured at once) and CAN-SPAM (US), so no country needs a weaker path.
- Withdrawing is as easy: one switch in the preferences, or one click on the link in any marketing email (the page asks
  for one press; mail programs can POST the List-Unsubscribe-Post URL without a page). Each withdrawal is recorded too.
- Unsubscribe tokens are HMAC-signed with HK_SECRET_KEY (purpose-bound, no expiry, so old emails keep working).
- Transactional mail (account, tickets, payments) never depends on consent and carries no unsubscribe link.
"""

import base64
import hashlib
import hmac
import time
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError
from app.models import City, ConsentRecord, Country, MemberSettings, NotificationPreference, User
from app.services import trust
from app.services.notifications import CATEGORY_BY_KEY, Outgoing, member_settings
from app.services.registry import get_setting

PURPOSES = ("newsletter", "marketing")
CONFIRM_DAYS = 7

# The exact words shown next to each box, in both languages. Change the version whenever the words change; the record
# keeps the words themselves.
TEXTS: dict[str, dict[str, str]] = {
    "newsletter": {
        "version": "1",
        "en": "Yes, email me Hamkhuneh's weekly newsletter for my city: upcoming events, new businesses, offers and sponsored "
        "items, always labelled. I can unsubscribe at any time with one click.",
        "fa": "آره، خبرنامه‌ی هفتگی هم‌خونه برای شهرم رو برام ایمیل کن: رویدادهای پیش رو، کسب‌وکارهای تازه، تخفیف‌ها و آگهی‌هایی "
        "که همیشه برچسب «حمایت‌شده» دارن. هر وقت بخوام با یه کلیک لغوش می‌کنم.",
    },
    "marketing": {
        "version": "1",
        "en": "Yes, send me offers and promotions from businesses I follow by email and, if I allow it, browser notifications. "
        "I can withdraw this at any time with one click.",
        "fa": "آره، تخفیف‌ها و پیشنهادهای کسب‌وکارهایی که دنبال می‌کنم رو با ایمیل و اگه اجازه بدم با اعلان مرورگر برام بفرست. "
        "هر وقت بخوام با یه کلیک پسش می‌گیرم.",
    },
    "history": {
        "version": "1",
        "en": "Use the businesses, events and organizers I open while signed in to suggest things for me. Kept for "
        "{days} days, never shown to anyone else; I can clear it or switch it off at any time.",
        "fa": "از کسب‌وکارها، رویدادها و برگزارکننده‌هایی که وقتی وارد حسابم هستم باز می‌کنم برای پیشنهاد دادن استفاده کن. "
        "تا {days} روز نگه داشته می‌شه، به هیچ‌کس نشون داده نمی‌شه و هر وقت بخوام پاکش می‌کنم یا خاموشش می‌کنم.",
    },
}

# Where a country's law differs, which framework the records were kept under (shown to administrators; the rule itself
# is the same double opt-in everywhere).
EU_EEA = frozenset(
    {
        "AT",
        "BE",
        "BG",
        "HR",
        "CY",
        "CZ",
        "DK",
        "EE",
        "FI",
        "FR",
        "DE",
        "GR",
        "HU",
        "IE",
        "IT",
        "LV",
        "LT",
        "LU",
        "MT",
        "NL",
        "PL",
        "PT",
        "RO",
        "SK",
        "SI",
        "ES",
        "SE",
        "IS",
        "LI",
        "NO",
    }
)


def framework(country_code: str | None) -> str:
    c = (country_code or "").upper()
    if c == "CA":
        return "casl"
    if c in EU_EEA:
        return "gdpr"
    if c == "GB":
        return "uk_gdpr"
    if c == "US":
        return "can_spam"
    if c == "AU":
        return "spam_act"
    return "general"


def text_for(purpose: str, locale: str, days: int = 90) -> str:
    t = TEXTS[purpose]["fa" if locale == "fa" else "en"]
    return t.replace("{days}", str(days))


# ---------- signed tokens ----------


def _key(scope: str) -> bytes:
    return hmac.new(get_settings().secret_key.encode(), f"hamkhuneh:{scope}".encode(), hashlib.sha256).digest()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign(scope: str, payload: str) -> str:
    body = _b64(payload.encode())
    mac = _b64(hmac.new(_key(scope), body.encode(), hashlib.sha256).digest()[:20])
    return f"{body}.{mac}"


def verify(scope: str, token: str) -> str | None:
    try:
        body, mac = token.split(".", 1)
        good = _b64(hmac.new(_key(scope), body.encode(), hashlib.sha256).digest()[:20])
        if not hmac.compare_digest(mac, good):
            return None
        return _unb64(body).decode()
    except (ValueError, UnicodeDecodeError):
        return None


def unsubscribe_url(user_id: uuid.UUID, purpose: str) -> str:
    """The signed token for one unsubscribe purpose: newsletter, marketing, category:<key> or all. (The mail layer turns
    it into the page link and the one-click URL.)"""
    return sign("unsubscribe", f"{user_id}|{purpose}")


def parse_unsubscribe(token: str) -> tuple[uuid.UUID, str]:
    raw = verify("unsubscribe", token or "")
    if not raw or "|" not in raw:
        raise ApiError(400, "invalid_token", "This link isn't valid.")
    uid, purpose = raw.split("|", 1)
    valid = purpose in (*PURPOSES, "all") or (purpose.startswith("category:") and purpose[9:] in CATEGORY_BY_KEY)
    if not valid:
        raise ApiError(400, "invalid_token", "This link isn't valid.")
    try:
        return uuid.UUID(uid), purpose
    except ValueError:
        raise ApiError(400, "invalid_token", "This link isn't valid.") from None


# ---------- consent ----------


async def _country(db: AsyncSession, user: User) -> str | None:
    if user.home_country_id:
        c = await db.get(Country, user.home_country_id)
        return c.code if c else None
    if user.home_city_id:
        city = await db.get(City, user.home_city_id)
        c = await db.get(Country, city.country_id) if city else None
        return c.code if c else None
    return None


async def record(db: AsyncSession, user: User, purpose: str, action: str, *, locale: str, source: str, ip: str | None) -> ConsentRecord:
    days = int(await get_setting(db, "engagement.history_days")) if purpose == "history" else 90
    r = ConsentRecord(
        user_id=user.id,
        purpose=purpose,
        action=action,
        text_key=f"consent.{purpose}",
        text_version=TEXTS[purpose]["version"],
        text=text_for(purpose, locale, days),
        locale=locale,
        source=source,
        country_code=await _country(db, user),
        ip_hash=trust.ip_hash(ip),
    )
    db.add(r)
    return r


async def _settings_row(db: AsyncSession, user_id: uuid.UUID) -> MemberSettings:
    row = await db.get(MemberSettings, user_id)
    if row is None:
        row = await member_settings(db, user_id)
        db.add(row)
    return row


async def grant(db: AsyncSession, user: User, purposes: list[str], *, locale: str, ip: str | None) -> list[Outgoing]:
    """The member ticked the box(es): record it and email one confirmation link for everything still to confirm."""
    st = await _settings_row(db, user.id)
    pending = []
    for p in purposes:
        if p not in PURPOSES:
            raise ApiError(422, "invalid_input", "Unknown purpose.", field="purpose")
        if getattr(st, p) == "on":
            continue
        setattr(st, p, "pending")
        await record(db, user, p, "granted", locale=locale, source="preferences", ip=ip)
        pending.append(p)
    if not pending:
        return []
    token = sign("consent", f"{user.id}|{','.join(pending)}|{int(time.time())}")
    from app.services import email as mail  # noqa: PLC0415

    link = mail.link(f"/consent/confirm?token={token}", user.locale)
    return [Outgoing(user.email, "consent_confirm", user.locale, {"name": user.display_name, "link": link, "purposes": pending})]


async def confirm(db: AsyncSession, token: str, *, ip: str | None) -> tuple[User, list[str]]:
    """The member opened the confirmation link: what is still pending becomes "on"."""
    raw = verify("consent", token or "")
    try:
        uid, purposes, ts = raw.split("|")  # type: ignore[union-attr]
        user = await db.get(User, uuid.UUID(uid))
        issued = int(ts)
    except (AttributeError, ValueError):
        raise ApiError(400, "invalid_token", "This link isn't valid.") from None
    if user is None:
        raise ApiError(400, "invalid_token", "This link isn't valid.")
    if time.time() - issued > CONFIRM_DAYS * 86400:
        raise ApiError(400, "expired_token", "This link has expired.")
    st = await _settings_row(db, user.id)
    done = []
    for p in purposes.split(","):
        if p not in PURPOSES:
            continue
        # A link from before a later withdrawal must not subscribe again.
        last_withdrawn = await db.scalar(
            select(ConsentRecord.created_at)
            .where(ConsentRecord.user_id == user.id, ConsentRecord.purpose == p, ConsentRecord.action == "withdrawn")
            .order_by(ConsentRecord.created_at.desc())
            .limit(1)
        )
        if last_withdrawn is not None and last_withdrawn.timestamp() > issued:
            continue
        if getattr(st, p) == "pending":
            setattr(st, p, "on")
            await record(db, user, p, "confirmed", locale=user.locale, source="email_link", ip=ip)
        if getattr(st, p) == "on":
            done.append(p)
    return user, done


async def withdraw(db: AsyncSession, user: User, purpose: str, *, source: str, ip: str | None) -> bool:
    st = await _settings_row(db, user.id)
    if getattr(st, purpose) == "none":
        return False
    setattr(st, purpose, "none")
    await record(db, user, purpose, "withdrawn", locale=user.locale, source=source, ip=ip)
    return True


async def apply_unsubscribe(db: AsyncSession, token: str, *, source: str, ip: str | None) -> tuple[User, str]:
    """What an unsubscribe link does: withdraw a marketing consent, or turn off email for one notice category, or both
    marketing consents and every optional email ("all"). Mandatory notices can't be unsubscribed from."""
    uid, purpose = parse_unsubscribe(token)
    user = await db.get(User, uid)
    if user is None:
        raise ApiError(400, "invalid_token", "This link isn't valid.")
    if purpose in PURPOSES:
        await withdraw(db, user, purpose, source=source, ip=ip)
    elif purpose == "all":
        for p in PURPOSES:
            await withdraw(db, user, p, source=source, ip=ip)
        for c in CATEGORY_BY_KEY.values():
            if not c.mandatory:
                await _email_off(db, user.id, c.key)
    else:
        cat = CATEGORY_BY_KEY[purpose[9:]]
        if not cat.mandatory:
            await _email_off(db, user.id, cat.key)
        if cat.marketing:
            await withdraw(db, user, "marketing", source=source, ip=ip)
    return user, purpose


async def _email_off(db: AsyncSession, user_id: uuid.UUID, category: str) -> None:
    row = await db.get(NotificationPreference, (user_id, category, "email"))
    if row is None:
        db.add(NotificationPreference(user_id=user_id, category=category, channel="email", enabled=False))
    else:
        row.enabled = False


async def marketing_ready(db: AsyncSession) -> bool:
    """Marketing mail must say who sends it and give a postal address (CASL, CAN-SPAM). Until both are set, nothing
    marketing is sent and the screens say so."""
    name = str(await get_setting(db, "newsletter.sender_name") or "").strip()
    address = str(await get_setting(db, "newsletter.sender_address") or "").strip()
    return bool(name and address)
