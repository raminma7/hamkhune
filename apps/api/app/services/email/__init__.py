"""Transactional email. `send()` renders a template in the recipient's language and queues delivery; the
`send_email` job sends it through the configured backend and is retried with backoff on failure."""

import asyncio
import html
import json
import logging
import re
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage

from app.core.config import get_settings
from app.services.email.templates import render

log = logging.getLogger("hamkhuneh.email")

DEV_OUTBOX_KEY = "hk:dev:outbox"
LINK = re.compile(r"https?://\S+")


@dataclass
class Sent:
    to: str
    subject: str
    text: str
    locale: str
    links: list[str] = field(default_factory=list)


# The "memory" backend keeps messages here (tests); in development they are mirrored to Redis for /api/dev/outbox.
OUTBOX: list[Sent] = []


def link(path: str, locale: str) -> str:
    return f"{get_settings().app_url.rstrip('/')}/{locale}{path}"


def html_body(text: str, locale: str) -> str:
    """A simple branded version: warm paper ground, night header with the wordmark, Anar links."""
    rtl = locale == "fa"
    body = html.escape(text)
    for url in LINK.findall(text):
        esc = html.escape(url)
        body = body.replace(esc, f'<a href="{esc}" style="color:#b3123f;font-weight:600;word-break:break-all" dir="ltr">{esc}</a>')
    font = "Vazirmatn,Tahoma,sans-serif" if rtl else "Inter,system-ui,sans-serif"
    return (
        f'<div style="background:#fff7ec;padding:32px 16px;font-family:{font};color:#1b1530">'
        '<div style="max-width:520px;margin:0 auto;background:#ffffff;border:1px solid #eadbc6;border-radius:20px;overflow:hidden">'
        '<div style="background:#1b1530;color:#fff7ec;padding:18px 24px;font-size:22px;font-weight:800">'
        '<span lang="fa" style="font-family:Lalezar,Vazirmatn,Tahoma,sans-serif;font-weight:400">هم‌خونه</span>'
        ' <span style="color:#c9c1d9;font-size:14px">Hamkhuneh</span></div>'
        f'<div style="padding:24px;font-size:15px;line-height:{"28px" if rtl else "24px"};white-space:pre-line" '
        f'dir="{"rtl" if rtl else "ltr"}" lang="{locale}">{body}</div></div></div>'
    )


def _send_smtp(msg: EmailMessage) -> None:
    s = get_settings()
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
        if s.smtp_tls:
            smtp.starttls()
        if s.smtp_user:
            smtp.login(s.smtp_user, s.smtp_password or "")
        smtp.send_message(msg)


async def _mirror(m: Sent) -> None:
    if not get_settings().is_dev:
        return
    try:
        from app.core.ratelimit import get_redis

        r = get_redis()
        await r.rpush(DEV_OUTBOX_KEY, json.dumps(m.__dict__, ensure_ascii=False))
        await r.ltrim(DEV_OUTBOX_KEY, -500, -1)
    except Exception:  # noqa: BLE001 - a development convenience only
        log.debug("dev outbox unavailable", exc_info=True)


async def deliver(to: str, subject: str, text: str, locale: str) -> None:
    """Sends one message now. Raises OSError on SMTP failure so the job is retried."""
    s = get_settings()
    links = LINK.findall(text)
    if s.email_backend == "memory":
        m = Sent(to, subject, text, locale, links)
        OUTBOX.append(m)
        await _mirror(m)
        return
    if s.email_backend == "console":
        log.warning("EMAIL to=%s subject=%s\n%s", to, subject, text)
        return
    msg = EmailMessage()
    msg["From"] = s.email_from
    msg["To"] = to
    msg["Subject"] = subject
    msg["Content-Language"] = locale
    msg.set_content(text)
    msg.add_alternative(html_body(text, locale), subtype="html")
    await asyncio.to_thread(_send_smtp, msg)


async def send(to: str, template: str, locale: str, **params) -> None:
    """Renders `template` in `locale`, records it in the email log and queues it. Call after the database commit that
    the email is about."""
    from app.core.db import SessionLocal
    from app.jobs import enqueue
    from app.models import EmailLog

    subject, text = render(template, locale, **params)
    async with SessionLocal() as db:
        row = EmailLog(to=to, template=template, locale=locale, subject=subject[:300])
        db.add(row)
        await db.commit()
        log_id = str(row.id)
    await enqueue("send_email", retries=5, to=to, subject=subject, text=text, locale=locale, log_id=log_id)
