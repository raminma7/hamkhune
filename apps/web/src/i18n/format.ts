import { minorToMajor } from "@/lib/money";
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
    const parts = new Intl.DateTimeFormat("fa-IR-u-ca-persian", { day: "numeric", month: "long", year: "numeric" }).formatToParts(date);
    const part = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
    const jalali = [part("day"), part("month"), part("year")].join(" ");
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

/* Event dates are shown in the event's own timezone (its city's), whatever the visitor's: "Mon 21 Dec 2026 · 19:30" in
   English, «دوشنبه ۳۰ آذر ۱۴۰۵ · \u206621 Dec 2026\u2069 · ۱۹:۳۰» in Persian. */

function safeZone(tz: string | null | undefined): string {
  if (!tz) return "UTC";
  try {
    new Intl.DateTimeFormat("en", { timeZone: tz });
    return tz;
  } catch {
    return "UTC";
  }
}

export function formatEventDate(v: string | Date, tz: string | null | undefined, locale: Locale, opts: { weekday?: boolean; year?: boolean } = {}): string {
  const date = d(v);
  const timeZone = safeZone(tz);
  const weekday = opts.weekday === false ? undefined : ("long" as const);
  const year = opts.year === false ? undefined : ("numeric" as const);
  const greg = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year, timeZone }).format(date);
  if (locale === "fa") {
    // Built from its parts in the Persian order («دوشنبه ۲۱ دی ۱۴۰۵»): ICU builds differ (Node's puts the year first).
    const parts = new Intl.DateTimeFormat("fa-IR-u-ca-persian", { weekday, day: "numeric", month: "long", year, timeZone }).formatToParts(date);
    const part = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
    const jalali = [part("weekday"), part("day"), part("month"), part("year")].filter(Boolean).join(" ");
    return `${jalali} · \u2066${greg}\u2069`;
  }
  return new Intl.DateTimeFormat("en-GB", { weekday: weekday ? "short" : undefined, day: "numeric", month: "short", year, timeZone }).format(date);
}

export function formatEventTime(v: string | Date, tz: string | null | undefined, locale: Locale): string {
  return new Intl.DateTimeFormat(intlTag(locale), { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: safeZone(tz) }).format(d(v));
}

function localDay(v: Date, timeZone: string): string {
  return new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone }).format(v);
}

/** "Mon 21 Dec 2026 · 19:30–23:00", or "Fri 20 Mar – Sun 22 Mar 2026" for an event over several days. */
export function formatEventRange(starts: string | Date, ends: string | Date | null | undefined, tz: string | null | undefined, locale: Locale): string {
  const s = d(starts);
  const timeZone = safeZone(tz);
  const time = formatEventTime(s, timeZone, locale);
  if (!ends) return `${formatEventDate(s, timeZone, locale)} · ${time}`;
  const e = d(ends);
  if (localDay(s, timeZone) === localDay(e, timeZone)) return `${formatEventDate(s, timeZone, locale)} · ${time}–${formatEventTime(e, timeZone, locale)}`;
  return `${formatEventDate(s, timeZone, locale, { year: false })} – ${formatEventDate(e, timeZone, locale)}`;
}

/** The parts of a DateTile: Solar Hijri month and day with the Gregorian date under it in Persian; Gregorian month,
    day and weekday in English. */
export function dateTileParts(v: string | Date, tz: string | null | undefined, locale: Locale): { month: string; day: string; sub: string } {
  const date = d(v);
  const timeZone = safeZone(tz);
  if (locale === "fa") {
    const f = new Intl.DateTimeFormat("fa-IR-u-ca-persian", { month: "long", day: "numeric", timeZone }).formatToParts(date);
    return {
      month: f.find((p) => p.type === "month")?.value ?? "",
      day: f.find((p) => p.type === "day")?.value ?? "",
      sub: new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone }).format(date),
    };
  }
  const f = new Intl.DateTimeFormat("en-GB", { month: "short", day: "2-digit", weekday: "short", timeZone }).formatToParts(date);
  return {
    month: (f.find((p) => p.type === "month")?.value ?? "").toUpperCase(),
    day: f.find((p) => p.type === "day")?.value ?? "",
    sub: f.find((p) => p.type === "weekday")?.value ?? "",
  };
}

/** An amount the organizer entered, in its own currency, formatted for the interface language ("45 CAD" / «۴۵ دلار کانادا»
    comes from the browser's currency names). */
export function formatMoney(amount: string, currency: string, locale: Locale, minorUnits = 2): string {
  const n = Number(amount);
  try {
    return new Intl.NumberFormat(intlTag(locale), {
      style: "currency",
      currency,
      currencyDisplay: locale === "fa" ? "name" : "code",
      minimumFractionDigits: Number.isInteger(n) ? 0 : minorUnits,
      maximumFractionDigits: minorUnits,
    }).format(n);
  } catch {
    return `${formatNumber(n, locale)} ${currency}`;
  }
}

/** An amount stored in minor units (cents…), exact, in the interface language. */
export function formatMinor(minor: number, currency: string, locale: Locale, minorUnits = 2): string {
  return formatMoney(minorToMajor(minor, minorUnits), currency, locale, minorUnits);
}
