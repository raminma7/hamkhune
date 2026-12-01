"""Text messages, used only to send a one-time code to a business's listed phone when someone claims it.

Backends (HK_SMS_BACKEND): "none" (default: the phone method isn't offered), "console" (logged, development),
"memory" (tests and end-to-end runs; mirrored to Redis for GET /api/dev/sms) and "twilio" (HK_TWILIO_ACCOUNT_SID,
HK_TWILIO_AUTH_TOKEN, HK_TWILIO_FROM). Numbers are sent in E.164 form; the code itself is never logged in production.
"""

import json
import logging
import re
from dataclasses import dataclass

import httpx

from app.core.config import get_settings

log = logging.getLogger("hamkhuneh.sms")

DEV_OUTBOX_KEY = "hk:dev:sms"
E164 = re.compile(r"^\+[1-9]\d{6,14}$")


@dataclass
class Sms:
    to: str
    text: str


OUTBOX: list[Sms] = []


class SmsError(Exception):
    pass


def available() -> bool:
    return get_settings().sms_backend in ("console", "memory", "twilio")


def e164(phone: str) -> str | None:
    """The number in E.164 form (+ and digits only), or None if it can't be one. Local numbers without a country code
    are refused: listing phones are stored as written, so administrators enter them with the code."""
    digits = re.sub(r"[\s\-().]", "", phone or "")
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    return digits if E164.match(digits) else None


def mask(phone: str) -> str:
    """+1 416 ••• ••42: enough for the person to recognise the number, not enough to learn it."""
    n = e164(phone) or ""
    return f"{n[:4]} ••• ••{n[-2:]}" if n else ""


def code_text(code: str, locale: str) -> str:
    if locale == "fa":
        return f"کد تأیید هم‌خونه: {code}\nاین کد رو به کسی نده. تا ۱۰ دقیقه معتبره."
    return f"Your Hamkhuneh verification code: {code}\nDon't share it. It's valid for 10 minutes."


async def _mirror(m: Sms) -> None:
    from app.core.ratelimit import get_redis

    try:
        r = get_redis()
        await r.rpush(DEV_OUTBOX_KEY, json.dumps(m.__dict__))
        await r.ltrim(DEV_OUTBOX_KEY, -50, -1)
    except Exception:  # noqa: BLE001 - development convenience only
        pass


async def send(to: str, text: str) -> None:
    s = get_settings()
    number = e164(to)
    if number is None:
        raise SmsError("invalid number")
    if s.sms_backend == "memory":
        m = Sms(number, text)
        OUTBOX.append(m)
        await _mirror(m)
        return
    if s.sms_backend == "console":
        log.info("SMS to %s: %s", number, text)
        return
    if s.sms_backend != "twilio":
        raise SmsError("SMS isn't configured")
    data = {"To": number, "Body": text}
    if s.twilio_from.startswith("MG"):
        data["MessagingServiceSid"] = s.twilio_from
    else:
        data["From"] = s.twilio_from
    url = f"https://api.twilio.com/2010-04-01/Accounts/{s.twilio_account_sid}/Messages.json"
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(url, data=data, auth=(s.twilio_account_sid, s.twilio_auth_token))
    except httpx.HTTPError as e:
        raise SmsError(type(e).__name__) from None
    if r.status_code >= 300:
        log.warning("Twilio refused a message: %s", r.status_code)
        raise SmsError(f"provider status {r.status_code}")
