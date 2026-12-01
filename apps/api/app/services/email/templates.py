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


TEMPLATES: dict[str, Callable[..., tuple[str, str]]] = {
    "verify": _verify,
    "reset": _reset,
    "email_change": _email_change,
    "email_changed": _email_changed,
    "password_changed": _password_changed,
}


def render(template: str, locale: str, **params) -> tuple[str, str]:
    lang = locale if locale in LOCALES else "en"
    return TEMPLATES[template](lang, **params)
