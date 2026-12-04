"""System email in English and Persian. Each template returns (subject, text) for one language; the recipient's
language decides which. Persian copy uses the friendly register of the Hamkhuneh voice and Persian digits."""

from collections.abc import Callable

from app.core.config import LOCALES

FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def fa_num(n: int | str) -> str:
    return str(n).translate(FA_DIGITS)


def _verify(lang: str, *, name: str, link: str, hours: int) -> tuple[str, str]:
    if lang == "fa":
        return (
            "ایمیلت رو تأیید کن",
            f"سلام {name}،\n\nبه هم‌خونه خوش اومدی! برای تأیید ایمیلت روی این لینک بزن:\n\n{link}\n\n"
            f"این لینک تا {fa_num(hours)} ساعت و فقط یک بار کار می‌کنه. اگه تو ثبت‌نام نکردی، این ایمیل رو نادیده بگیر.",
        )
    return (
        "Confirm your email",
        f"Hi {name},\n\nWelcome to Hamkhuneh. Confirm your email address with this link:\n\n{link}\n\n"
        f"It works once, for {hours} hours. If you didn't sign up, you can ignore this email.",
    )


def _reset(lang: str, *, name: str, link: str, minutes: int) -> tuple[str, str]:
    if lang == "fa":
        return (
            "رمز عبور تازه بساز",
            f"سلام {name}،\n\nیکی درخواست داده رمز عبور حساب هم‌خونه‌ت عوض بشه. برای ساختن رمز تازه روی این لینک بزن:\n\n{link}\n\n"
            f"این لینک تا {fa_num(minutes)} دقیقه و فقط یک بار کار می‌کنه. اگه درخواست از طرف تو نبوده، کاری لازم نیست؛ رمزت عوض نمی‌شه.",
        )
    return (
        "Reset your password",
        f"Hi {name},\n\nSomeone asked to reset the password of your Hamkhuneh account. Choose a new one here:\n\n{link}\n\n"
        f"The link works once, for {minutes} minutes. If it wasn't you, do nothing: your password stays the same.",
    )


def _email_change(lang: str, *, name: str, link: str, hours: int) -> tuple[str, str]:
    if lang == "fa":
        return (
            "ایمیل تازه‌ت رو تأیید کن",
            f"سلام {name}،\n\nبرای اینکه این آدرس ایمیل حساب هم‌خونه‌ت بشه، روی این لینک بزن:\n\n{link}\n\n"
            f"این لینک تا {fa_num(hours)} ساعت کار می‌کنه. تا تأییدش نکنی، ایمیل قبلی سر جاشه.",
        )
    return (
        "Confirm your new email",
        f"Hi {name},\n\nTo make this address the email of your Hamkhuneh account, open this link:\n\n{link}\n\n"
        f"It works for {hours} hours. Until you confirm it, your current address stays in place.",
    )


def _email_changed(lang: str, *, name: str, new_email: str) -> tuple[str, str]:
    if lang == "fa":
        return (
            "ایمیل حسابت عوض شد",
            f"سلام {name}،\n\nایمیل حساب هم‌خونه‌ت به {new_email} تغییر کرد. اگه این کار رو تو نکردی، همین الان با پشتیبانی تماس بگیر.",
        )
    return (
        "Your account email changed",
        f"Hi {name},\n\nThe email of your Hamkhuneh account is now {new_email}. If you didn't do this, contact support right away.",
    )


def _password_changed(lang: str, *, name: str) -> tuple[str, str]:
    if lang == "fa":
        return (
            "رمز عبورت عوض شد",
            f"سلام {name}،\n\nرمز عبور حساب هم‌خونه‌ت همین الان عوض شد و بقیه‌ی دستگاه‌ها از حساب خارج شدن. "
            "اگه این کار رو تو نکردی، از صفحه‌ی ورود «رمز رو فراموش کردم» رو بزن.",
        )
    return (
        "Your password changed",
        f"Hi {name},\n\nThe password of your Hamkhuneh account was just changed, and other devices were signed out. "
        "If this wasn't you, use “Forgot password” on the sign-in page.",
    )


# Labels for moderation reasons in email (the web app has its own copies under moderation.reason.<code>).
REASONS = {
    "spam": ("Spam or advertising", "اسپم یا تبلیغ"),
    "offensive": ("Offensive or hateful", "توهین‌آمیز یا نفرت‌پراکن"),
    "wrong_info": ("Wrong or misleading information", "اطلاعات غلط یا گمراه‌کننده"),
    "fraud": ("Fraud or scam", "کلاهبرداری"),
    "copyright": ("Someone else's work used without permission", "استفاده از کار دیگران بدون اجازه"),
    "low_quality": ("Doesn't meet the content guidelines", "با قواعد محتوا جور نیست"),
    "other": ("Other", "دلیل دیگه"),
}


def reason_label(code: str | None, lang: str, labels: dict | None = None) -> str:
    """A built-in reason's label, or an administrator-defined one passed in `labels` ({"en": …, "fa": …})."""
    if labels and labels.get(lang):
        return labels[lang]
    en, fa = REASONS.get(code or "other", REASONS["other"])
    return fa if lang == "fa" else en


def _note(lang: str, note: str | None) -> str:
    if not note:
        return ""
    return f"\n\nتوضیح تیم هم‌خونه: {note}" if lang == "fa" else f"\n\nNote from the Hamkhuneh team: {note}"


def _content_approved(lang: str, *, name: str, item: str, link: str = "", **_) -> tuple[str, str]:
    if lang == "fa":
        return ("محتوات منتشر شد", f"سلام {name}،\n\n«{item}» بررسی و منتشر شد.\n\n{link}".rstrip())
    return ("Your content is published", f"Hi {name},\n\n“{item}” was reviewed and is now published.\n\n{link}".rstrip())


def _content_rejected(
    lang: str, *, name: str, item: str, reason: str | None = None, note: str = "", link: str = "", reason_labels: dict | None = None, **_
) -> tuple[str, str]:
    r = reason_label(reason, lang, reason_labels)
    if lang == "fa":
        return (
            "محتوات منتشر نشد",
            f"سلام {name}،\n\n«{item}» منتشر نشد. دلیل: {r}.{_note(lang, note)}\n\nمی‌تونی درستش کنی و دوباره بفرستی:\n\n{link}".rstrip(),
        )
    return (
        "Your content wasn't published",
        f"Hi {name},\n\n“{item}” wasn't published. Reason: {r}.{_note(lang, note)}\n\n"
        f"You can correct it and send it again:\n\n{link}".rstrip(),
    )


def _content_suspended(
    lang: str, *, name: str, item: str, reason: str | None = None, note: str = "", link: str = "", reason_labels: dict | None = None, **_
) -> tuple[str, str]:
    r = reason_label(reason, lang, reason_labels)
    if lang == "fa":
        return (
            "محتوات موقتاً پنهان شد",
            f"سلام {name}،\n\n«{item}» موقتاً از دید بقیه پنهان شد. دلیل: {r}.{_note(lang, note)}\n\n{link}".rstrip(),
        )
    return (
        "Your content was suspended",
        f"Hi {name},\n\n“{item}” is hidden from others for now. Reason: {r}.{_note(lang, note)}\n\n{link}".rstrip(),
    )


def _content_reinstated(lang: str, *, name: str, item: str, link: str = "", **_) -> tuple[str, str]:
    if lang == "fa":
        return ("محتوات دوباره منتشر شد", f"سلام {name}،\n\n«{item}» دوباره برای همه نمایش داده می‌شه.\n\n{link}".rstrip())
    return ("Your content is back", f"Hi {name},\n\n“{item}” is visible to everyone again.\n\n{link}".rstrip())


def _report_resolved(lang: str, *, name: str, item: str, **_) -> tuple[str, str]:
    if lang == "fa":
        return ("گزارشت بررسی شد", f"سلام {name}،\n\nممنون که «{item}» رو گزارش دادی. تیم هم‌خونه بررسیش کرد و اقدام لازم انجام شد.")
    return ("Your report was reviewed", f"Hi {name},\n\nThanks for reporting “{item}”. The Hamkhuneh team reviewed it and took action.")


def _announcement(lang: str, *, name: str, title: str, body: str, **_) -> tuple[str, str]:
    if lang == "fa":
        return (title, f"سلام {name}،\n\n{body}\n\nاین پیام رو چون عضو هم‌خونه‌ای گرفتی. از تنظیمات اعلان‌ها می‌تونی خاموشش کنی.")
    return (
        title,
        f"Hi {name},\n\n{body}\n\nYou're receiving this as a Hamkhuneh member. You can turn these off in your notification settings.",
    )


def _claim_approved(lang: str, *, name: str, business: str, link: str = "", **_) -> tuple[str, str]:
    if lang == "fa":
        return (
            "درخواستت تأیید شد",
            f"سلام {name}،\n\nدرخواستت برای «{business}» تأیید شد و حالا از پیشخوان کسب‌وکارت مدیریتش می‌کنی.\n\n{link}".rstrip(),
        )
    return (
        "Your request was approved",
        f"Hi {name},\n\nYour request for “{business}” was approved. You can manage it from your business dashboard.\n\n{link}".rstrip(),
    )


def _claim_rejected(
    lang: str,
    *,
    name: str,
    business: str,
    reason: str | None = None,
    note: str = "",
    link: str = "",
    reason_labels: dict | None = None,
    **_,
) -> tuple[str, str]:
    r = reason_label(reason, lang, reason_labels)
    if lang == "fa":
        return (
            "درخواستت تأیید نشد",
            f"سلام {name}،\n\nدرخواستت برای «{business}» تأیید نشد. دلیل: {r}.{_note(lang, note)}\n\n"
            f"می‌تونی با مدارک دیگه دوباره درخواست بدی.\n\n{link}".rstrip(),
        )
    return (
        "Your request wasn't approved",
        f"Hi {name},\n\nYour request for “{business}” wasn't approved. Reason: {r}.{_note(lang, note)}\n\n"
        f"You can send it again with other documents.\n\n{link}".rstrip(),
    )


def _business_verified(lang: str, *, name: str, business: str, link: str = "", **_) -> tuple[str, str]:
    if lang == "fa":
        return ("کسب‌وکارت تأیید شد", f"سلام {name}،\n\n«{business}» حالا نشان «تأیید شده» داره.\n\n{link}".rstrip())
    return ("Your business is verified", f"Hi {name},\n\n“{business}” now shows the Verified badge.\n\n{link}".rstrip())


def _business_invite(lang: str, *, name: str, business: str, inviter: str, link: str = "", days: int = 7, **_) -> tuple[str, str]:
    if lang == "fa":
        return (
            "دعوت به مدیریت یک کسب‌وکار",
            f"سلام {name}،\n\n{inviter} دعوتت کرده که در مدیریت «{business}» در هم‌خونه کمک کنی. "
            f"برای قبول کردن روی این لینک بزن:\n\n{link}\n\n"
            f"این دعوت تا {fa_num(days)} روز معتبره. اگه انتظارش رو نداشتی، نادیده‌ش بگیر.",
        )
    return (
        "You're invited to manage a business",
        f"Hi {name},\n\n{inviter} invited you to help manage “{business}” on Hamkhuneh. Accept here:\n\n{link}\n\n"
        f"The invitation is valid for {days} days. If you didn't expect it, you can ignore it.",
    )


def _transfer_offered(lang: str, *, name: str, business: str, link: str = "", days: int = 7, **_) -> tuple[str, str]:
    if lang == "fa":
        return (
            "مالکیت یک کسب‌وکار به تو پیشنهاد شد",
            f"سلام {name}،\n\nصاحب «{business}» می‌خواد مالکیتش رو به تو بسپاره. برای دیدن و قبول کردن روی این لینک بزن:\n\n{link}\n\n"
            f"این پیشنهاد تا {fa_num(days)} روز معتبره.",
        )
    return (
        "A business is being transferred to you",
        f"Hi {name},\n\nThe owner of “{business}” wants to hand it over to you. Review and accept here:\n\n{link}\n\n"
        f"The offer is valid for {days} days.",
    )


def _followed_event(lang: str, *, name: str, organizer: str, event: str, when: str = "", link: str = "", **_) -> tuple[str, str]:
    if lang == "fa":
        return (
            f"رویداد تازه از «{organizer}»",
            f"سلام {name}،\n\n«{organizer}» که دنبالش می‌کنی یه رویداد تازه گذاشته: «{event}»"
            f"{('، ' + when) if when else ''}.\n\n{link}\n\n"
            "این ایمیل رو چون این برگزارکننده رو دنبال می‌کنی گرفتی. از تنظیمات اعلان‌ها می‌تونی خاموشش کنی.",
        )
    return (
        f"New event from “{organizer}”",
        f"Hi {name},\n\n“{organizer}”, whom you follow, published a new event: “{event}”"
        f"{(', ' + when) if when else ''}.\n\n{link}\n\n"
        "You're receiving this because you follow this organizer. You can turn these off in your notification settings.",
    )


_CHANGE = {
    "rescheduled": ("The date of an event you saved changed", "تاریخ رویدادی که ذخیره کردی عوض شد"),
    "postponed": ("An event you saved was postponed", "رویدادی که ذخیره کردی عقب افتاد"),
    "cancelled": ("An event you saved was cancelled", "رویدادی که ذخیره کردی لغو شد"),
    "restored": ("An event you saved is back on", "رویدادی که ذخیره کردی دوباره برقراره"),
}


def _saved_event_changed(
    lang: str, *, name: str, event: str, change: str, when: str = "", note: str = "", link: str = "", **_
) -> tuple[str, str]:
    en, fa = _CHANGE.get(change, _CHANGE["rescheduled"])
    if lang == "fa":
        body = {
            "rescheduled": f"«{event}» به تاریخ تازه منتقل شد: {when}.",
            "postponed": f"«{event}» عقب افتاد. برگزارکننده تاریخ تازه رو بعداً اعلام می‌کنه.",
            "cancelled": f"«{event}» لغو شد.",
            "restored": f"«{event}» دوباره برقراره: {when}.",
        }.get(change, f"«{event}» تغییر کرد.")
        return (fa, f"سلام {name}،\n\n{body}{_note(lang, note)}\n\n{link}".rstrip())
    body = {
        "rescheduled": f"“{event}” moved to a new date: {when}.",
        "postponed": f"“{event}” was postponed. The organizer will announce the new date.",
        "cancelled": f"“{event}” was cancelled.",
        "restored": f"“{event}” is back on: {when}.",
    }.get(change, f"“{event}” changed.")
    return (en, f"Hi {name},\n\n{body}{_note(lang, note)}\n\n{link}".rstrip())


def _organizer_verified(lang: str, *, name: str, organizer: str, link: str = "", **_) -> tuple[str, str]:
    if lang == "fa":
        return ("برگزارکننده‌ت تأیید شد", f"سلام {name}،\n\n«{organizer}» حالا نشان «تأیید شده» داره.\n\n{link}".rstrip())
    return ("Your organizer profile is verified", f"Hi {name},\n\n“{organizer}” now shows the Verified badge.\n\n{link}".rstrip())


def _organizer_verification_rejected(
    lang: str,
    *,
    name: str,
    organizer: str,
    reason: str | None = None,
    note: str = "",
    link: str = "",
    reason_labels: dict | None = None,
    **_,
) -> tuple[str, str]:
    r = reason_label(reason, lang, reason_labels)
    if lang == "fa":
        return (
            "درخواست تأییدت قبول نشد",
            f"سلام {name}،\n\nدرخواست تأیید «{organizer}» قبول نشد. دلیل: {r}.{_note(lang, note)}\n\n"
            f"می‌تونی با مدارک دیگه دوباره درخواست بدی.\n\n{link}".rstrip(),
        )
    return (
        "Your verification request wasn't approved",
        f"Hi {name},\n\nThe verification request for “{organizer}” wasn't approved. Reason: {r}.{_note(lang, note)}\n\n"
        f"You can send it again with other documents.\n\n{link}".rstrip(),
    )


def _organizer_invite(lang: str, *, name: str, organizer: str, inviter: str, link: str = "", days: int = 7, **_) -> tuple[str, str]:
    if lang == "fa":
        return (
            "دعوت به تیم یک برگزارکننده",
            f"سلام {name}،\n\n{inviter} دعوتت کرده که در مدیریت «{organizer}» و رویدادهاش در هم‌خونه کمک کنی. "
            f"برای قبول کردن روی این لینک بزن:\n\n{link}\n\n"
            f"این دعوت تا {fa_num(days)} روز معتبره. اگه انتظارش رو نداشتی، نادیده‌ش بگیر.",
        )
    return (
        "You're invited to an organizer's team",
        f"Hi {name},\n\n{inviter} invited you to help manage “{organizer}” and its events on Hamkhuneh. Accept here:\n\n{link}\n\n"
        f"The invitation is valid for {days} days. If you didn't expect it, you can ignore it.",
    )


def _organizer_transfer_offered(lang: str, *, name: str, organizer: str, link: str = "", days: int = 7, **_) -> tuple[str, str]:
    if lang == "fa":
        return (
            "مالکیت یک برگزارکننده به تو پیشنهاد شد",
            f"سلام {name}،\n\nصاحب «{organizer}» می‌خواد مالکیتش رو به تو بسپاره. برای دیدن و قبول کردن روی این لینک بزن:\n\n{link}\n\n"
            f"این پیشنهاد تا {fa_num(days)} روز معتبره.",
        )
    return (
        "An organizer profile is being transferred to you",
        f"Hi {name},\n\nThe owner of “{organizer}” wants to hand it over to you. Review and accept here:\n\n{link}\n\n"
        f"The offer is valid for {days} days.",
    )


def _admin_code(lang: str, *, name: str, code: str, minutes: int, purpose: str = "sign_in", **_) -> tuple[str, str]:
    if lang == "fa":
        why = "ورود به بخش مدیریت" if purpose == "sign_in" else "تأیید یک کار حساس (مثل کار با پول یا بخش مدیریت)"
        return (
            f"کد ورود هم‌خونه: {fa_num(code)}",
            f"سلام {name}،\n\nکد {why}:\n\n{fa_num(code)}\n\nاین کد تا {fa_num(minutes)} دقیقه کار می‌کنه. "
            "به هیچ‌کس نگو، حتی اگه خودش رو از تیم هم‌خونه معرفی کرد. اگه تو درخواستش ندادی، رمز عبورت رو عوض کن.",
        )
    why = (
        "to sign in to the administration"
        if purpose == "sign_in"
        else "to confirm a sensitive action (such as moving money or an administration change)"
    )
    return (
        f"Your Hamkhuneh code: {code}",
        f"Hi {name},\n\nYour code {why}:\n\n{code}\n\nIt works for {minutes} minutes. Never share it, even with someone who "
        "says they are from Hamkhuneh. If you didn't ask for it, change your password.",
    )


APPEAL_TYPES = {
    "account": ("your account", "حسابت"),
    "claim": ("your business request", "درخواستت برای کسب‌وکار"),
    "verification": ("your organizer verification", "درخواست تأیید برگزارکننده‌ت"),
}


def _appeal_decided(
    lang: str,
    *,
    name: str,
    outcome: str,
    type: str = "",
    reason: str | None = None,
    note: str = "",
    link: str = "",
    reason_labels: dict | None = None,
    **_,
) -> tuple[str, str]:
    en_what, fa_what = APPEAL_TYPES.get(type, ("your content", "محتوات"))
    if lang == "fa":
        if outcome == "upheld":
            return (
                "درخواست تجدیدنظرت پذیرفته شد",
                f"سلام {name}،\n\nدوباره بررسی کردیم و حق با تو بود: تصمیم قبلی درباره‌ی {fa_what} برگشت."
                f"{_note(lang, note)}\n\n{link}".rstrip(),
            )
        r = reason_label(reason, lang, reason_labels)
        return (
            "نتیجه‌ی درخواست تجدیدنظرت",
            f"سلام {name}،\n\nدرخواستت رو دوباره بررسی کردیم، ولی تصمیم قبلی درباره‌ی {fa_what} سر جاش می‌مونه. دلیل: {r}."
            f"{_note(lang, note)}\n\n{link}".rstrip(),
        )
    if outcome == "upheld":
        return (
            "Your appeal was accepted",
            f"Hi {name},\n\nWe looked again and agree with you: the earlier decision about {en_what} is reversed.{_note(lang, note)}"
            f"\n\n{link}".rstrip(),
        )
    r = reason_label(reason, lang, reason_labels)
    return (
        "The answer to your appeal",
        f"Hi {name},\n\nWe looked at your appeal again, but the earlier decision about {en_what} stays. Reason: {r}."
        f"{_note(lang, note)}\n\n{link}".rstrip(),
    )


# ---------- billing (Phase 6) ----------
# Amounts arrive formatted for each language ({"en": "45.00 CAD", "fa": "۴۵٫۰۰ CAD"}) and dates as ISO strings.


def _money(amount, lang: str) -> str:
    return amount.get(lang, amount.get("en", "")) if isinstance(amount, dict) else str(amount or "")


def _day(iso: str | None, lang: str) -> str:
    if not iso:
        return ""
    from datetime import datetime  # noqa: PLC0415

    from app.services import jalali  # noqa: PLC0415

    d = datetime.fromisoformat(iso)
    return jalali.format_fa(d, with_time=False) if lang == "fa" else jalali.format_en(d, with_time=False)


def _payment_succeeded(lang: str, *, name: str, item: str, amount=None, link: str = "", **_) -> tuple[str, str]:
    if lang == "fa":
        return (
            "پرداختت انجام شد",
            f"سلام {name}،\n\nپرداخت «{item}» به مبلغ {_money(amount, lang)} انجام شد. "
            f"صورتحساب و تاریخچه‌ی پرداخت‌ها اینجاست:\n\n{link}".rstrip(),
        )
    return (
        "Payment received",
        f"Hi {name},\n\nWe received your payment of {_money(amount, lang)} for “{item}”. "
        f"Your invoice and payment history are here:\n\n{link}".rstrip(),
    )


def _payment_failed(
    lang: str, *, name: str, item: str, amount=None, grace_until: str | None = None, link: str = "", **_
) -> tuple[str, str]:
    if lang == "fa":
        until = f" امکانات اشتراکت تا {_day(grace_until, lang)} سر جاشه." if grace_until else ""
        return (
            "پرداخت تمدید انجام نشد",
            f"سلام {name}،\n\nپرداخت {_money(amount, lang)} برای تمدید «{item}» انجام نشد.{until} "
            f"لطفاً روش پرداختت رو به‌روز کن:\n\n{link}".rstrip(),
        )
    until = f" Your plan's benefits continue until {_day(grace_until, lang)}." if grace_until else ""
    return (
        "Your renewal payment didn't go through",
        f"Hi {name},\n\nThe payment of {_money(amount, lang)} to renew “{item}” didn't go through.{until} "
        f"Please update your payment method:\n\n{link}".rstrip(),
    )


def _renewal_upcoming(lang: str, *, name: str, item: str, date: str | None = None, amount=None, link: str = "", **_) -> tuple[str, str]:
    if lang == "fa":
        return (
            "اشتراکت به‌زودی تمدید می‌شه",
            f"سلام {name}،\n\n«{item}» در {_day(date, lang)} به مبلغ {_money(amount, lang)} تمدید می‌شه. "
            f"اگه می‌خوای تغییرش بدی یا لغوش کنی، از اینجا:\n\n{link}".rstrip(),
        )
    return (
        "Your plan renews soon",
        f"Hi {name},\n\n“{item}” renews on {_day(date, lang)} for {_money(amount, lang)}. To change or cancel it:\n\n{link}".rstrip(),
    )


def _trial_ending(lang: str, *, name: str, item: str, date: str | None = None, link: str = "", **_) -> tuple[str, str]:
    if lang == "fa":
        return (
            "دوره‌ی آزمایشی‌ت تموم می‌شه",
            f"سلام {name}،\n\nدوره‌ی آزمایشی «{item}» در {_day(date, lang)} تموم می‌شه و بعدش پرداخت شروع می‌شه. "
            f"اگه نمی‌خوای ادامه بدی، قبلش لغوش کن:\n\n{link}".rstrip(),
        )
    return (
        "Your trial ends soon",
        f"Hi {name},\n\nThe trial of “{item}” ends on {_day(date, lang)}; payments start after that. "
        f"If you don't want to continue, cancel before then:\n\n{link}".rstrip(),
    )


def _subscription_expired(lang: str, *, name: str, item: str, link: str = "", **_) -> tuple[str, str]:
    if lang == "fa":
        return (
            "اشتراکت تموم شد",
            f"سلام {name}،\n\n«{item}» تموم شد و کسب‌وکارت به پلن رایگان برگشت. صفحه‌ی کسب‌وکارت سر جاشه و چیزی پاک نشده.\n\n{link}".rstrip(),
        )
    return (
        "Your plan has ended",
        f"Hi {name},\n\n“{item}” has ended and your business is back on the free plan. Your listing stays as it was; "
        f"nothing was deleted.\n\n{link}".rstrip(),
    )


def _refund_issued(lang: str, *, name: str, item: str, amount=None, link: str = "", **_) -> tuple[str, str]:
    if lang == "fa":
        return (
            "پولت برگشت داده شد",
            f"سلام {name}،\n\n{_money(amount, lang)} بابت «{item}» بهت برگشت داده شد. "
            f"بسته به بانکت، چند روز طول می‌کشه تا به حسابت برسه.\n\n{link}".rstrip(),
        )
    return (
        "Your refund is on its way",
        f"Hi {name},\n\nWe refunded {_money(amount, lang)} for “{item}”. Depending on your bank it can take a few days to arrive."
        f"\n\n{link}".rstrip(),
    )


# ---------- tickets (Phase 7) ----------

LRI, PDI = "\u2066", "\u2069"  # keep Latin codes whole inside Persian text


def _ticket_order(
    lang: str, *, name: str, event: str, order: str, codes=(), when: str = "", venue: str = "", amount=None, link: str = "", **_
) -> tuple[str, str]:
    codes = list(codes or [])
    if lang == "fa":
        lines = "\n".join(f"  • {LRI}{c}{PDI}" for c in codes)
        paid = f"\nمبلغ پرداختی: {_money(amount, lang)}" if amount else ""
        where = f"\nمکان: {venue}" if venue else ""
        return (
            f"بلیت‌هات برای «{event}»",
            f"سلام {name}،\n\nسفارش {LRI}{order}{PDI} ثبت شد و {fa_num(len(codes))} بلیت داری.{paid}\n"
            f"زمان: {when}{where}\n\nکد بلیت‌ها (دم در اسکن یا خونده می‌شه):\n{lines}\n\n"
            f"بلیت‌ها با QR، نسخه‌ی قابل چاپ و رسید اینجاست:\n\n{link}".rstrip(),
        )
    lines = "\n".join(f"  • {c}" for c in codes)
    paid = f"\nAmount paid: {_money(amount, lang)}" if amount else ""
    where = f"\nVenue: {venue}" if venue else ""
    return (
        f"Your tickets for “{event}”",
        f"Hi {name},\n\nOrder {order} is confirmed: {len(codes)} ticket{'s' if len(codes) != 1 else ''}.{paid}\n"
        f"When: {when}{where}\n\nTicket codes (scanned or typed at the door):\n{lines}\n\n"
        f"Your tickets with their QR codes, a printable copy and the receipt:\n\n{link}".rstrip(),
    )


def _ticket_event_changed(lang: str, *, name: str, event: str, change: str, when: str = "", link: str = "", **_) -> tuple[str, str]:
    if lang == "fa":
        body = {
            "rescheduled": f"تاریخ «{event}» عوض شد: {when}. بلیتت برای تاریخ تازه هم معتبره.",
            "postponed": f"«{event}» عقب افتاد. بلیتت معتبر می‌مونه و برگزارکننده تاریخ تازه رو اعلام می‌کنه.",
            "restored": f"«{event}» دوباره برقراره: {when}.",
        }.get(change, f"«{event}» تغییر کرد.")
        return (f"تغییر در «{event}»", f"سلام {name}،\n\n{body}\n\n{link}".rstrip())
    body = {
        "rescheduled": f"“{event}” moved to a new date: {when}. Your ticket is valid for the new date.",
        "postponed": f"“{event}” was postponed. Your ticket stays valid; the organizer will announce the new date.",
        "restored": f"“{event}” is back on: {when}.",
    }.get(change, f"“{event}” changed.")
    return (f"A change to “{event}”", f"Hi {name},\n\n{body}\n\n{link}".rstrip())


def _ticket_event_cancelled(lang: str, *, name: str, event: str, link: str = "", **_) -> tuple[str, str]:
    if lang == "fa":
        return (
            f"«{event}» لغو شد",
            f"سلام {name}،\n\nمتأسفانه «{event}» لغو شد. کل پولت (با کارمزد) خودکار برگشت داده می‌شه "
            f"و جداگانه خبرت می‌کنیم. بلیت‌های رایگان هم باطل شدن.\n\n{link}".rstrip(),
        )
    return (
        f"“{event}” was cancelled",
        f"Hi {name},\n\nWe're sorry: “{event}” was cancelled. Everything you paid (fees included) is refunded "
        f"automatically; we'll confirm it separately. Free tickets are cancelled.\n\n{link}".rstrip(),
    )


def _payout_paid(lang: str, *, name: str, event: str, amount=None, link: str = "", **_) -> tuple[str, str]:
    if lang == "fa":
        return (
            "تسویه انجام شد",
            f"سلام {name}،\n\nسهمت از فروش بلیت «{event}» به مبلغ {_money(amount, lang)} پرداخت شد.\n\n{link}".rstrip(),
        )
    return (
        "Your payout was sent",
        f"Hi {name},\n\nYour share of the ticket sales for “{event}”, {_money(amount, lang)}, was paid out.\n\n{link}".rstrip(),
    )


# ---------- community and engagement (Phase 8) ----------


def footer(lang: str, *, unsubscribe: str, manage: str, sender: str = "", address: str = "") -> str:
    """The end of every optional email: why it came, how to stop it with one click, and (marketing) who sends it."""
    who = ""
    if sender or address:
        who = f"\n{sender}\n{address}".rstrip() if lang != "fa" else f"\nفرستنده: {sender}\n{address}".rstrip()
    if lang == "fa":
        return f"\n\n—\nلغو این ایمیل‌ها با یه کلیک:\n{unsubscribe}\nتنظیمات اعلان‌ها:\n{manage}{who}"
    return f"\n\n—\nUnsubscribe from these emails with one click:\n{unsubscribe}\nNotification settings:\n{manage}{who}"


_PURPOSE = {
    "newsletter": ("the weekly newsletter", "خبرنامه‌ی هفتگی"),
    "marketing": ("offers from businesses you follow", "تخفیف‌های کسب‌وکارهایی که دنبال می‌کنی"),
}


def _consent_confirm(lang: str, *, name: str, link: str, purposes: list[str] | None = None, **_) -> tuple[str, str]:
    items = [(_PURPOSE.get(p, (p, p))[1 if lang == "fa" else 0]) for p in (purposes or [])]
    if lang == "fa":
        return (
            "اشتراکت رو تأیید کن",
            f"سلام {name}،\n\nگفتی می‌خوای این‌ها رو بگیری: {' و '.join(items)}. برای تأیید روی این لینک بزن:\n\n{link}\n\n"
            f"این لینک تا {fa_num(7)} روز کار می‌کنه. اگه تو درخواست ندادی، کاری لازم نیست؛ چیزی برات فرستاده نمی‌شه.",
        )
    return (
        "Confirm your subscription",
        f"Hi {name},\n\nYou asked to receive {' and '.join(items)}. Confirm with this link:\n\n{link}\n\n"
        "It works for 7 days. If you didn't ask for this, do nothing: we won't send you anything.",
    )


def _event_reminder(
    lang: str, *, name: str, event: str, when: str = "", soon: str = "day", link: str = "", ticket: bool = False, **_
) -> tuple[str, str]:
    if lang == "fa":
        lead = "نزدیکه" if soon == "day" else "یه هفته‌ی دیگه‌ست"
        extra = "\n\nبلیت‌هات با کد QR توی «بلیت‌های من» هست." if ticket else ""
        return (f"یادآوری: «{event}» {lead}", f"سلام {name}،\n\n«{event}» {lead}: {when}.{extra}\n\n{link}".rstrip())
    lead = "coming up" if soon == "day" else "in a week"
    extra = "\n\nYour tickets and QR codes are in My tickets." if ticket else ""
    return (f"Reminder: “{event}” is {lead}", f"Hi {name},\n\n“{event}” is {lead}: {when}.{extra}\n\n{link}".rstrip())


_BIZ_CHANGE = {
    "temporarily_closed": ("is temporarily closed", "موقتاً بسته‌ست"),
    "open": ("is open again", "دوباره بازه"),
    "permanently_closed": ("has closed permanently", "برای همیشه بسته شد"),
}


def _followed_business_update(lang: str, *, name: str, business: str, change: str, link: str = "", **_) -> tuple[str, str]:
    what = _BIZ_CHANGE.get(change, ("changed", "تغییر کرد"))
    if lang == "fa":
        return (f"خبر تازه از «{business}»", f"سلام {name}،\n\n«{business}» که دنبالش می‌کنی {what[1]}.\n\n{link}".rstrip())
    return (f"News from “{business}”", f"Hi {name},\n\n“{business}”, which you follow, {what[0]}.\n\n{link}".rstrip())


def _business_offer(
    lang: str, *, name: str, business: str, title: str = "", ends: str | None = None, link: str = "", **_
) -> tuple[str, str]:
    until = _day(ends, lang)
    if lang == "fa":
        return (
            f"تخفیف تازه از «{business}»",
            f"سلام {name}،\n\n«{business}» یه پیشنهاد تازه گذاشته: «{title}»{('، تا ' + until) if until else ''}.\n\n{link}".rstrip(),
        )
    return (
        f"New offer from “{business}”",
        f"Hi {name},\n\n“{business}” has a new offer: “{title}”{(', until ' + until) if until else ''}.\n\n{link}".rstrip(),
    )


def _local_new_events(
    lang: str, *, name: str, city: dict | str = "", count: int = 0, titles: list[str] | None = None, link: str = "", **_
) -> tuple[str, str]:
    c = city.get(lang, city.get("en", "")) if isinstance(city, dict) else city
    lines = "\n".join(f"• {t}" for t in (titles or [])[:5])
    if lang == "fa":
        return (
            f"رویدادهای تازه در {c}",
            f"سلام {name}،\n\n{fa_num(count)} رویداد تازه در {c} اضافه شده:\n{lines}\n\n{link}".rstrip(),
        )
    return (
        f"New events in {c}",
        f"Hi {name},\n\n{count} new event{'s' if count != 1 else ''} in {c}:\n{lines}\n\n{link}".rstrip(),
    )


def _group_invite(lang: str, *, name: str, group: str, inviter: str, link: str = "", days: int = 7, **_) -> tuple[str, str]:
    if lang == "fa":
        return (
            f"دعوت به گروه «{group}»",
            f"سلام {name}،\n\n{inviter} دعوتت کرده عضو گروه «{group}» در هم‌خونه بشی. برای قبول کردن روی این لینک بزن:\n\n{link}\n\n"
            f"این دعوت تا {fa_num(days)} روز معتبره. اگه انتظارش رو نداشتی، نادیده‌ش بگیر.",
        )
    return (
        f"You're invited to “{group}”",
        f"Hi {name},\n\n{inviter} invited you to join the group “{group}” on Hamkhuneh. Accept here:\n\n{link}\n\n"
        f"The invitation is valid for {days} days. If you didn't expect it, you can ignore it.",
    )


def _group_announcement(lang: str, *, name: str, group: str, post: str, link: str = "", **_) -> tuple[str, str]:
    if lang == "fa":
        return (f"اطلاعیه‌ی «{group}»", f"سلام {name}،\n\nمدیرای «{group}» یه اطلاعیه گذاشتن: «{post}»\n\n{link}".rstrip())
    return (f"Announcement in “{group}”", f"Hi {name},\n\nThe admins of “{group}” posted an announcement: “{post}”\n\n{link}".rstrip())


def _digest(lang: str, *, name: str, period: str = "daily", items: list[dict] | None = None, link: str = "", **_) -> tuple[str, str]:
    """Items arrive rendered in the reader's language: [{"title": …, "body": …, "link": …}]."""
    rows = "\n\n".join(f"• {i['title']}\n  {i.get('body', '')}\n  {i.get('link', '')}".rstrip() for i in (items or []))
    n = len(items or [])
    if lang == "fa":
        head = "خلاصه‌ی روزانه" if period == "daily" else "خلاصه‌ی هفتگی"
        return (f"{head} هم‌خونه: {fa_num(n)} خبر", f"سلام {name}،\n\nاین‌ها از آخرین خلاصه تا حالا اومده:\n\n{rows}\n\n{link}".rstrip())
    head = "Your daily summary" if period == "daily" else "Your weekly summary"
    return (
        f"{head}: {n} update{'s' if n != 1 else ''}",
        f"Hi {name},\n\nHere's what came in since your last summary:\n\n{rows}\n\n{link}".rstrip(),
    )


def _newsletter(
    lang: str, *, name: str, place: str, sections: dict | None = None, note: dict | None = None, link: str = "", **_
) -> tuple[str, str]:
    """`sections` arrive in the reader's language: {"events": [(title, when, url)], "businesses": [...], "offers": [...],
    "collections": [...], "sponsored": [...]}."""
    sec = sections or {}
    labels = {
        "events": ("Coming up", "رویدادهای پیش رو"),
        "collections": ("In season", "مناسبت‌ها"),
        "offers": ("Offers", "تخفیف‌ها"),
        "businesses": ("New businesses", "کسب‌وکارهای تازه"),
        "sponsored": ("Sponsored", "حمایت‌شده"),
    }
    parts = []
    if note:
        parts.append(f"{note.get('title', '')}\n{note.get('body', '')}".strip())
    for key in ("events", "collections", "offers", "businesses", "sponsored"):
        rows = sec.get(key) or []
        if not rows:
            continue
        head = labels[key][1 if lang == "fa" else 0]
        lines = "\n".join(f"• {' · '.join(x for x in r[:-1] if x)}\n  {r[-1]}" for r in rows)
        parts.append(f"{head}\n{lines}")
    body = "\n\n".join(parts)
    if lang == "fa":
        return (f"این هفته در {place}", f"سلام {name}،\n\nخبرنامه‌ی هفتگی هم‌خونه برای {place}:\n\n{body}\n\n{link}".rstrip())
    return (f"This week in {place}", f"Hi {name},\n\nHamkhuneh's weekly newsletter for {place}:\n\n{body}\n\n{link}".rstrip())


def _referral_invite(lang: str, *, inviter: str, link: str, **_) -> tuple[str, str]:
    if lang == "fa":
        return (
            f"{inviter} دعوتت کرده به هم‌خونه",
            f"سلام،\n\n{inviter} دعوتت کرده به هم‌خونه بیای: جایی برای پیدا کردن کسب‌وکارها، رویدادها و همشهری‌های ایرانی در شهر خودت.\n\n"
            f"{link}\n\nاین ایمیل رو فقط چون {inviter} آدرست رو وارد کرده گرفتی. ما آدرست رو نگه نمی‌داریم و دوباره برات نمی‌فرستیم.",
        )
    return (
        f"{inviter} invited you to Hamkhuneh",
        f"Hi,\n\n{inviter} invited you to Hamkhuneh: Iranian businesses, events and community in your own city.\n\n{link}\n\n"
        f"You got this only because {inviter} entered your address. We don't keep it and won't email you again.",
    )


TEMPLATES: dict[str, Callable[..., tuple[str, str]]] = {
    "consent_confirm": _consent_confirm,
    "event_reminder": _event_reminder,
    "followed_business_update": _followed_business_update,
    "business_offer": _business_offer,
    "local_new_events": _local_new_events,
    "group_invite": _group_invite,
    "group_announcement": _group_announcement,
    "digest": _digest,
    "newsletter": _newsletter,
    "referral_invite": _referral_invite,
    "payment_succeeded": _payment_succeeded,
    "payment_failed": _payment_failed,
    "renewal_upcoming": _renewal_upcoming,
    "trial_ending": _trial_ending,
    "subscription_expired": _subscription_expired,
    "refund_issued": _refund_issued,
    "ticket_order": _ticket_order,
    "ticket_event_changed": _ticket_event_changed,
    "ticket_event_cancelled": _ticket_event_cancelled,
    "payout_paid": _payout_paid,
    "appeal_decided": _appeal_decided,
    "admin_code": _admin_code,
    "verify": _verify,
    "reset": _reset,
    "email_change": _email_change,
    "email_changed": _email_changed,
    "password_changed": _password_changed,
    "content_approved": _content_approved,
    "content_rejected": _content_rejected,
    "content_suspended": _content_suspended,
    "content_reinstated": _content_reinstated,
    "report_resolved": _report_resolved,
    "announcement": _announcement,
    "claim_approved": _claim_approved,
    "followed_event": _followed_event,
    "saved_event_changed": _saved_event_changed,
    "organizer_verified": _organizer_verified,
    "organizer_verification_rejected": _organizer_verification_rejected,
    "organizer_invite": _organizer_invite,
    "organizer_transfer_offered": _organizer_transfer_offered,
    "claim_rejected": _claim_rejected,
    "business_verified": _business_verified,
    "business_invite": _business_invite,
    "transfer_offered": _transfer_offered,
}


def render(template: str, locale: str, **params) -> tuple[str, str]:
    lang = locale if locale in LOCALES else "en"
    return TEMPLATES[template](lang, **params)
