"""Suspicious activity, spam and fraud (Phase 5; owner's choice: flag, hold for review and rate-limit).

Signals are rows administrators look at (`risk_signals`). What happens on its own:
- an account a signal points at is flagged (`users.risk_flagged_at`): its new content waits for a reviewer (when the
  content type's rule says so) and its rate limits are divided by `trust.rate_factor`;
- a network with an open sign-up burst gets the same stricter limits on sign-up;
- an item with `auto_hold_reports` open reports from different people goes back to review.
Nothing suspends an account by itself. Internet addresses are kept only as keyed hashes, for `trust.retention_days`.
"""

import hashlib
import hmac
import ipaddress
import re
import uuid
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit
from app.core.config import get_settings
from app.models import ContentFingerprint, ContentReport, ModerationRule, NetworkEvent, RiskSignal, User
from app.models.base import utcnow
from app.services.audit import audit
from app.services.registry import get_setting
from app.services.textnorm import normalize

# Signal kinds (the web app holds `trust.kind.<kind>` in both languages).
KINDS: tuple[str, ...] = (
    "signup_burst",
    "repeated_text",
    "many_links",
    "many_reports",
    "many_rejections",
    "mfa_failed",
    "code_failed",
    # Billing, Phase 6: repeated failed payments of one account; a payment dispute, i.e. a chargeback.
    "payment_failed",
    "payment_dispute",
)
# Counted failures and the signal they raise when they pass `trust.failure_threshold` within the window.
FAILURES = {"mfa_failed": "mfa_failed", "code_failed": "code_failed"}
LINK = re.compile(r"(https?://|www\.)\S+", re.I)
MIN_TEXT = 40  # shorter texts are too common to compare


def ip_hash(ip: str | None) -> str | None:
    """A keyed hash of the address; None for no address or the machine itself (local tools and tests)."""
    if not ip:
        return None
    try:
        if ipaddress.ip_address(ip).is_loopback:
            return None
    except ValueError:
        return None
    return hmac.new(get_settings().secret_key.encode(), ip.encode(), hashlib.sha256).hexdigest()


async def _window(db: AsyncSession) -> timedelta:
    return timedelta(hours=int(await get_setting(db, "trust.window_hours")))


async def signal(
    db: AsyncSession,
    kind: str,
    subject_type: str,
    subject_id: object,
    *,
    target_type: str | None = None,
    target_id: object | None = None,
    **details,
) -> RiskSignal | None:
    """Adds a signal unless the same one is already open. Flags the account when the subject is a person."""
    sid = str(subject_id)
    tid = str(target_id) if target_id is not None else None
    existing = await db.scalar(
        select(RiskSignal.id).where(
            RiskSignal.kind == kind,
            RiskSignal.subject_type == subject_type,
            RiskSignal.subject_id == sid,
            RiskSignal.status == "open",
            RiskSignal.target_id.is_(None) if tid is None else RiskSignal.target_id == tid,
        )
    )
    if existing:
        return None
    row = RiskSignal(kind=kind, subject_type=subject_type, subject_id=sid, target_type=target_type, target_id=tid, details=details)
    db.add(row)
    if subject_type == "user":
        user = await db.get(User, uuid.UUID(sid))
        if user is not None and user.risk_flagged_at is None:
            user.risk_flagged_at = utcnow()
    audit(db, "signal.raised", target_type=subject_type, target_id=sid, kind=kind)
    return row


# ---------- networks ----------


async def network_flagged(db: AsyncSession, ip: str | None) -> bool:
    h = ip_hash(ip)
    if h is None:
        return False
    return bool(
        await db.scalar(
            select(RiskSignal.id)
            .where(RiskSignal.subject_type == "network", RiskSignal.subject_id == h, RiskSignal.status == "open")
            .limit(1)
        )
    )


async def record_signup(db: AsyncSession, ip: str | None, user: User) -> None:
    """Counts sign-ups per network; a burst flags the network and the accounts it created."""
    h = ip_hash(ip)
    if h is None:
        return
    db.add(NetworkEvent(ip_hash=h, kind="signup", user_id=user.id))
    await db.flush()
    since = utcnow() - await _window(db)
    rows = (
        await db.execute(
            select(NetworkEvent.user_id).where(NetworkEvent.ip_hash == h, NetworkEvent.kind == "signup", NetworkEvent.created_at > since)
        )
    ).all()
    if len(rows) >= int(await get_setting(db, "trust.signup_burst")):
        await signal(db, "signup_burst", "network", h, count=len(rows))
        user.risk_flagged_at = user.risk_flagged_at or utcnow()


# ---------- rate limits ----------


def tightened(rule: str, factor: int) -> str:
    count, seconds = ratelimit.parse_rule(rule)
    return f"{max(count // max(factor, 1), 1)}/{seconds}"


async def limit(db: AsyncSession, key: str, rule: str, *, user: User | None = None, ip: str | None = None) -> None:
    """`ratelimit.hit`, with the rule divided by `trust.rate_factor` for flagged accounts and networks."""
    flagged = (user is not None and user.risk_flagged_at is not None) or await network_flagged(db, ip)
    if flagged:
        rule = tightened(rule, int(await get_setting(db, "trust.rate_factor")))
    await ratelimit.hit(key, rule)


# ---------- content ----------


# Built-in rules for content types until administrators save their own (Phase 8: community posts from accounts younger
# than a day wait for a reviewer, and three reports from different people hold a post).
DEFAULT_RULES: dict[str, dict] = {}


async def rule_for(db: AsyncSession, content_type: str) -> ModerationRule:
    row = await db.get(ModerationRule, content_type)
    base = {"min_account_hours": 0, "auto_hold_reports": 0, "hold_flagged": True, "note_required": False}
    return row or ModerationRule(content_type=content_type, **(base | DEFAULT_RULES.get(content_type, {})))


async def should_hold(db: AsyncSession, content_type: str, user: User | None) -> bool:
    """Whether new content from `user` waits for a reviewer whatever the pre-approval switch says."""
    if user is None:
        return False
    rule = await rule_for(db, content_type)
    if rule.hold_flagged and user.risk_flagged_at is not None:
        return True
    return bool(rule.min_account_hours and utcnow() - user.created_at < timedelta(hours=rule.min_account_hours))


async def check_text(db: AsyncSession, user: User | None, target_type: str, target_id: object, *texts: str | None) -> bool:
    """Notes repeated text and many links. Returns True when the item should wait for a reviewer."""
    if user is None:
        return False
    body = "\n".join(t for t in texts if t)
    hold = False
    links = len(LINK.findall(body))
    if links > int(await get_setting(db, "trust.max_links")):
        await signal(db, "many_links", "user", user.id, target_type=target_type, target_id=target_id, links=links)
        hold = True
    norm = normalize(body)
    if len(norm) < MIN_TEXT:
        return hold
    h = hashlib.sha256(norm.encode()).hexdigest()
    since = utcnow() - await _window(db)
    seen = await db.scalar(
        select(func.count(ContentFingerprint.id)).where(
            ContentFingerprint.hash == h,
            ContentFingerprint.created_at > since,
            ContentFingerprint.target_id != str(target_id),
        )
    )
    known = await db.scalar(
        select(ContentFingerprint.id).where(ContentFingerprint.hash == h, ContentFingerprint.target_id == str(target_id)).limit(1)
    )
    if not known:
        db.add(ContentFingerprint(hash=h, target_type=target_type, target_id=str(target_id), author_id=user.id))
    if (seen or 0) + 1 >= int(await get_setting(db, "trust.repeat_threshold")):
        await signal(db, "repeated_text", "user", user.id, target_type=target_type, target_id=target_id, copies=(seen or 0) + 1)
        hold = True
    return hold


async def record_failure(db: AsyncSession, user: User | None, kind: str) -> None:
    """Counts failed codes (sign-in codes, phone codes); many in the window raise a signal."""
    if user is None or kind not in FAILURES:
        return
    window = await _window(db)
    r = ratelimit.get_redis()
    key = f"trust:fail:{kind}:{user.id}"
    n = await r.incr(key)
    if n == 1:
        await r.expire(key, int(window.total_seconds()))
    if n >= int(await get_setting(db, "trust.failure_threshold")):
        await signal(db, FAILURES[kind], "user", user.id, count=n)


async def record_rejection(db: AsyncSession, owner_id: uuid.UUID | None) -> None:
    """Counts a reviewer's rejection or suspension of someone's content; many raise a signal."""
    if owner_id is None:
        return
    window = await _window(db)
    r = ratelimit.get_redis()
    key = f"trust:rejected:{owner_id}"
    n = await r.incr(key)
    if n == 1:
        await r.expire(key, int(window.total_seconds()))
    if n >= int(await get_setting(db, "trust.rejection_threshold")):
        await signal(db, "many_rejections", "user", owner_id, count=n)


async def open_reporters(db: AsyncSession, target_type: str, target_id: str) -> int:
    return int(
        await db.scalar(
            select(func.count(func.distinct(ContentReport.reporter_id))).where(
                ContentReport.target_type == target_type, ContentReport.target_id == target_id, ContentReport.status == "open"
            )
        )
        or 0
    )


async def purge(db: AsyncSession) -> int:
    """Deletes network events and fingerprints older than the retention period (daily job)."""
    before = utcnow() - timedelta(days=int(await get_setting(db, "trust.retention_days")))
    a = await db.execute(delete(NetworkEvent).where(NetworkEvent.created_at < before))
    b = await db.execute(delete(ContentFingerprint).where(ContentFingerprint.created_at < before))
    return (a.rowcount or 0) + (b.rowcount or 0)
