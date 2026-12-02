/* The Solar Hijri (Persian) calendar, with the same arithmetic as ICU's Persian calendar (what browsers use for
   `fa-IR-u-ca-persian`), so the date picker and every formatted date agree: a 33-year cycle where year y is leap when
   (25y + 11) mod 33 < 8. The API has the same functions in `app/services/jalali.py`. Dates here are plain calendar
   days ({ y, m, d }), independent of any timezone. */

export type Ymd = { y: number; m: number; d: number };

const EPOCH = 1948320; // Julian day number of 1 Farvardin 1
const CUM_DAYS = [0, 31, 62, 93, 124, 155, 186, 216, 246, 276, 306, 336];
const floorDiv = (a: number, b: number) => Math.floor(a / b);

export function isLeap(jy: number): boolean {
  return ((((25 * jy + 11) % 33) + 33) % 33) < 8;
}

export function monthLength(jy: number, jm: number): number {
  if (jm <= 6) return 31;
  if (jm <= 11) return 30;
  return isLeap(jy) ? 30 : 29;
}

/** Julian day number of a Gregorian date. */
function gregorianToJdn({ y, m, d }: Ymd): number {
  const a = floorDiv(14 - m, 12);
  const yy = y + 4800 - a;
  const mm = m + 12 * a - 3;
  return d + floorDiv(153 * mm + 2, 5) + 365 * yy + floorDiv(yy, 4) - floorDiv(yy, 100) + floorDiv(yy, 400) - 32045;
}

function jdnToGregorian(jdn: number): Ymd {
  const a = jdn + 32044;
  const b = floorDiv(4 * a + 3, 146097);
  const c = a - floorDiv(146097 * b, 4);
  const dd = floorDiv(4 * c + 3, 1461);
  const e = c - floorDiv(1461 * dd, 4);
  const m = floorDiv(5 * e + 2, 153);
  return { d: e - floorDiv(153 * m + 2, 5) + 1, m: m + 3 - 12 * floorDiv(m, 10), y: 100 * b + dd - 4800 + floorDiv(m, 10) };
}

export function toJalali(g: Ymd): Ymd {
  const days = gregorianToJdn(g) - EPOCH;
  const y = 1 + floorDiv(33 * days + 3, 12053);
  const farvardin1 = 365 * (y - 1) + floorDiv(8 * y + 21, 33);
  const doy = days - farvardin1;
  const m = doy < 216 ? floorDiv(doy, 31) : floorDiv(doy - 6, 30);
  return { y, m: m + 1, d: doy - CUM_DAYS[m] + 1 };
}

export function toGregorian(j: Ymd): Ymd {
  const jdn = EPOCH - 1 + 365 * (j.y - 1) + floorDiv(8 * j.y + 21, 33) + CUM_DAYS[j.m - 1] + j.d;
  return jdnToGregorian(jdn);
}

export function gregorianMonthLength(y: number, m: number): number {
  return new Date(Date.UTC(y, m, 0)).getUTCDate();
}

/** "2026-12-21" ⇄ { y, m, d } (Gregorian). */
export function parseIso(s: string | null | undefined): Ymd | null {
  const x = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s ?? "");
  if (!x) return null;
  const v = { y: Number(x[1]), m: Number(x[2]), d: Number(x[3]) };
  return v.m >= 1 && v.m <= 12 && v.d >= 1 && v.d <= gregorianMonthLength(v.y, v.m) ? v : null;
}

export function isoOf({ y, m, d }: Ymd): string {
  return `${String(y).padStart(4, "0")}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

/** Weekday of a Gregorian date, Monday = 0 (as in the API). */
export function weekdayOf(g: Ymd): number {
  return (gregorianToJdn(g) % 7 + 7) % 7;
}

export function addDays(g: Ymd, n: number): Ymd {
  return jdnToGregorian(gregorianToJdn(g) + n);
}

export const faDigits = (s: string | number) => String(s).replace(/\d/g, (x) => "۰۱۲۳۴۵۶۷۸۹"[Number(x)]);
