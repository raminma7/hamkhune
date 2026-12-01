import { type Locale } from "./config";
import { intlTag } from "./translate";

/* Dates, times and numbers for the interface language. Persian shows Persian digits and the Solar Hijri date with
   the Gregorian one beside it ("۳۰ آذر ۱۴۰۵ · 21 Dec 2026"); English shows the Gregorian date. */

function d(v: string | Date): Date {
  return typeof v === "string" ? new Date(v) : v;
}

export function formatNumber(n: number, locale: Locale): string {
  return new Intl.NumberFormat(intlTag(locale)).format(n);
}

export function formatDate(v: string | Date, locale: Locale): string {
  const date = d(v);
  const greg = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" }).format(date);
  if (locale === "fa") {
    const jalali = new Intl.DateTimeFormat("fa-IR-u-ca-persian", { day: "numeric", month: "long", year: "numeric" }).format(date);
    // The Gregorian part is isolated left to right, so it keeps its order inside Persian text.
    return `${jalali} · \u2066${greg}\u2069`;
  }
  return greg;
}

export function formatDateTime(v: string | Date, locale: Locale): string {
  const date = d(v);
  const time = new Intl.DateTimeFormat(intlTag(locale), { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(date);
  return `${formatDate(date, locale)} · ${time}`;
}

/** "3 minutes ago" style, for session lists. */
export function formatRelative(v: string | Date, locale: Locale, now = Date.now()): string {
  const secs = Math.round((d(v).getTime() - now) / 1000);
  const rtf = new Intl.RelativeTimeFormat(intlTag(locale), { numeric: "auto" });
  const abs = Math.abs(secs);
  if (abs < 60) return rtf.format(secs, "second");
  if (abs < 3600) return rtf.format(Math.round(secs / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(secs / 3600), "hour");
  if (abs < 86400 * 30) return rtf.format(Math.round(secs / 86400), "day");
  return formatDate(v, locale);
}
