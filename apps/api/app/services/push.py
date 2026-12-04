"""Browser push notifications (Web Push, Phase 8).

A browser that the member allowed gives us a subscription (endpoint, p256dh key, auth secret). To send, we encrypt the
payload for that browser (RFC 8291, aes128gcm) and sign a VAPID token (RFC 8292, ES256) with the operator's key pair
from the environment (HK_VAPID_PUBLIC_KEY, HK_VAPID_PRIVATE_KEY, HK_VAPID_SUBJECT). Until those are set, push is
"not available" and nothing is sent. The text is rendered in the member's language from the same labels the web app
uses (app/data/notification_texts.json, written by `npm run i18n`).
"""

import base64
import hashlib
import hmac
import json
import logging
import os
import struct
import time
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings

log = logging.getLogger("hamkhuneh.push")
TEXTS = Path(__file__).resolve().parent.parent / "data" / "notification_texts.json"
FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def configured() -> bool:
    s = get_settings()
    return bool(s.vapid_public_key and s.vapid_private_key and s.vapid_subject)


def public_key() -> str | None:
    return get_settings().vapid_public_key or None if configured() else None


# ---------- text ----------


@lru_cache(maxsize=1)
def _texts() -> dict:
    try:
        return json.loads(TEXTS.read_text("utf8"))
    except (OSError, ValueError):
        return {}


# Values stored as keys, labelled in the reader's language (the same families the web app uses).
LABELLED = {"change": "notification.change", "soon": "notification.soon", "reward": "notification.reward", "role": "group.role"}


def _when(starts_at: str, tz: str | None, locale: str) -> str:
    from datetime import datetime  # noqa: PLC0415
    from zoneinfo import ZoneInfo  # noqa: PLC0415

    try:
        t = datetime.fromisoformat(starts_at)
        if tz:
            t = t.astimezone(ZoneInfo(tz))
    except (ValueError, KeyError):
        return ""
    if locale == "fa":
        return t.strftime("%Y/%m/%d %H:%M").translate(FA_DIGITS)
    return t.strftime("%a %d %b %Y, %H:%M")


def render(kind: str, params: dict, locale: str) -> tuple[str, str]:
    """The notification's title and body in `locale`, with its values filled in (the web app's own labels, exported
    to app/data/notification_texts.json by `npm run i18n`)."""
    lang = _texts().get(locale) or _texts().get("en") or {}
    if kind == "admin.announcement":
        return (str(params.get(f"title_{locale}") or params.get("title_en") or ""), str(params.get(f"body_{locale}") or ""))
    values: dict = {k: v for k, v in params.items() if isinstance(v, str | int | float) and not isinstance(v, bool)}
    for k, family in LABELLED.items():
        if isinstance(params.get(k), str):
            values[k] = lang.get(f"{family}.{params[k]}") or params[k]
    for k in ("city", "title", "collection", "plan"):
        own = params.get(f"{k}_{locale}") or params.get(f"{k}_en") or params.get(f"{k}_fa")
        if own:
            values[k] = own
    if params.get("starts_at"):
        values["when"] = _when(str(params["starts_at"]), params.get("tz"), locale)

    def fill(key: str) -> str:
        t = lang.get(key) or ""
        if isinstance(t, dict):
            n = values.get("count")
            t = (t.get("one") if n == 1 else None) or t.get("other") or next(iter(t.values()), "")
        for k, v in values.items():
            val = str(v)
            if locale == "fa" and isinstance(v, int | float):
                val = val.translate(FA_DIGITS)
            t = t.replace("{" + k + "}", val)
        return t

    return fill(f"notification.{kind}.title"), fill(f"notification.{kind}.body")


# ---------- RFC 8291 encryption ----------


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:length]


def encrypt(
    payload: bytes, p256dh: str, auth: str, *, salt: bytes | None = None, private: ec.EllipticCurvePrivateKey | None = None
) -> bytes:
    """The aes128gcm body for one browser: header (salt, record size, our ephemeral public key) + one record."""
    ua_public = unb64u(p256dh)
    auth_secret = unb64u(auth)
    private = private or ec.generate_private_key(ec.SECP256R1())
    as_public = private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    shared = private.exchange(ec.ECDH(), peer)
    ikm = _hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    record = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack("!IB", 4096, len(as_public)) + as_public + record


def decrypt(body: bytes, ua_private: ec.EllipticCurvePrivateKey, auth: str) -> bytes:
    """The browser's side, for tests."""
    salt, rs, idlen = body[:16], struct.unpack("!I", body[16:20])[0], body[20]
    as_public = body[21 : 21 + idlen]
    record = body[21 + idlen :]
    assert rs == 4096
    ua_public = ua_private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = ua_private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    ikm = _hkdf(unb64u(auth), shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    plain = AESGCM(cek).decrypt(nonce, record, None)
    return plain.rstrip(b"\x00")[:-1]


# ---------- RFC 8292 VAPID ----------


def _signing_key() -> ec.EllipticCurvePrivateKey:
    raw = unb64u(get_settings().vapid_private_key)
    return ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1())


def vapid_header(endpoint: str) -> str:
    parts = urlsplit(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": get_settings().vapid_subject}
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = b64u(json.dumps(claims, separators=(",", ":")).encode())
    der = _signing_key().sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    sig = b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={head}.{body}.{sig}, k={get_settings().vapid_public_key}"


# A test hook: when set, called instead of the network with (endpoint, headers, body) and returns a status code.
TRANSPORT = None


async def deliver(endpoint: str, p256dh: str, auth: str, payload: dict) -> int:
    """Sends one push. Returns the push service's status code (201 sent; 404/410: the subscription is gone)."""
    body = encrypt(json.dumps(payload, ensure_ascii=False).encode(), p256dh, auth)
    headers = {
        "Authorization": vapid_header(endpoint),
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": "86400",
        "Urgency": "normal",
    }
    if TRANSPORT is not None:
        return await TRANSPORT(endpoint, headers, body)
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(endpoint, content=body, headers=headers)
    return r.status_code
