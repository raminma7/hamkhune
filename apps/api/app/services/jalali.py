"""The Solar Hijri (Persian) calendar, for dates in Persian emails.

Uses the same arithmetic as ICU's Persian calendar (the one browsers use for `fa-IR-u-ca-persian`), so a date in an
email reads exactly like the same date on the website: a 33-year cycle where year y is leap when (25y + 11) mod 33 < 8.
The web app has the same functions in `apps/web/src/lib/jalali.ts`.
"""

from datetime import date, datetime

EPOCH = 1948320  # Julian day number of 1 Farvardin 1
CUM_DAYS = (0, 31, 62, 93, 124, 155, 186, 216, 246, 276, 306, 336)
MONTHS_FA = ("فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند")
WEEKDAYS_FA = ("دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه")  # Monday first, like date.weekday()
FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
JDN_OFFSET = 1721425  # date.toordinal() + this = Julian day number


def is_leap(jy: int) -> bool:
    return (25 * jy + 11) % 33 < 8


def month_length(jy: int, jm: int) -> int:
    if jm <= 6:
        return 31
    if jm <= 11:
        return 30
    return 30 if is_leap(jy) else 29


def from_gregorian(d: date) -> tuple[int, int, int]:
    """(year, month 1-12, day) in the Solar Hijri calendar."""
    days = d.toordinal() + JDN_OFFSET - EPOCH
    jy = 1 + (33 * days + 3) // 12053
    farvardin1 = 365 * (jy - 1) + (8 * jy + 21) // 33
    doy = days - farvardin1
    jm = doy // 31 if doy < 216 else (doy - 6) // 30
    return jy, jm + 1, doy - CUM_DAYS[jm] + 1


def to_gregorian(jy: int, jm: int, jd: int) -> date:
    if not (1 <= jm <= 12) or not (1 <= jd <= month_length(jy, jm)):
        raise ValueError("invalid Solar Hijri date")
    jdn = EPOCH - 1 + 365 * (jy - 1) + (8 * jy + 21) // 33 + CUM_DAYS[jm - 1] + jd
    return date.fromordinal(jdn - JDN_OFFSET)


def fa_digits(s: object) -> str:
    return str(s).translate(FA_DIGITS)


def format_fa(local: datetime, *, with_time: bool = True) -> str:
    """«دوشنبه ۳۰ آذر ۱۴۰۵، ساعت ۱۹:۳۰ (⁦21 Dec 2026⁩)»: Solar Hijri with the Gregorian date beside it."""
    jy, jm, jd = from_gregorian(local.date())
    text = f"{WEEKDAYS_FA[local.weekday()]} {fa_digits(jd)} {MONTHS_FA[jm - 1]} {fa_digits(jy)}"
    if with_time:
        text += f"، ساعت {fa_digits(local.strftime('%H:%M'))}"
    return f"{text} (⁦{local.strftime('%-d %b %Y')}⁩)"


def format_en(local: datetime, *, with_time: bool = True) -> str:
    text = local.strftime("%a %-d %b %Y")
    return f"{text}, {local.strftime('%H:%M')}" if with_time else text
