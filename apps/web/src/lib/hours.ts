import { type Locale } from "@/i18n/config";

import { type Hours, type SpecialHours } from "./api";

/* Opening hours, computed in the business's own timezone (each city has one), so "Open now" is right wherever the
   visitor is. Weekday 0 is Monday, as in the API. Weekday and language names come from the browser's Intl data in the
   interface language, so no list of names is kept in the code. */

type Clock = { date: string; weekday: number; minutes: number };

const WEEKDAY: Record<string, number> = { Mon: 0, Tue: 1, Wed: 2, Thu: 3, Fri: 4, Sat: 5, Sun: 6 };

export function clockIn(tz: string, at: Date = new Date()): Clock {
  let parts: Intl.DateTimeFormatPart[];
  try {
    parts = new Intl.DateTimeFormat("en-GB", { timeZone: tz, weekday: "short", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(at);
  } catch {
    parts = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", weekday: "short", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(at);
  }
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  return { date: `${get("year")}-${get("month")}-${get("day")}`, weekday: WEEKDAY[get("weekday")] ?? 0, minutes: Number(get("hour")) * 60 + Number(get("minute")) };
}

const mins = (hhmm: string) => Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3, 5));
const within = (t: number, o: number, c: number) => (o < c ? t >= o && t < c : t >= o);

export function isOpen(tz: string, weekly: Hours[], special: SpecialHours[], at: Date = new Date()): boolean {
  const now = clockIn(tz, at);
  const today = special.filter((s) => s.day === now.date);
  if (today.length) return today.some((s) => !s.closed && s.opens && s.closes && within(now.minutes, mins(s.opens), mins(s.closes)));
  const yesterday = (now.weekday + 6) % 7;
  return weekly.some(
    (h) =>
      (h.weekday === now.weekday && within(now.minutes, mins(h.opens), mins(h.closes))) ||
      (h.weekday === yesterday && mins(h.closes) <= mins(h.opens) && now.minutes < mins(h.closes)),
  );
}

/** The compact hours a search document carries (data.hours), as the same shapes. */
export function fromDoc(h: unknown): { tz: string; weekly: Hours[]; special: SpecialHours[] } | null {
  if (!h || typeof h !== "object") return null;
  const x = h as { tz?: string; weekly?: [number, string, string][]; special?: [string, boolean, string | null, string | null][] };
  if (!x.weekly?.length && !x.special?.length) return null;
  return {
    tz: x.tz ?? "UTC",
    weekly: (x.weekly ?? []).map(([weekday, opens, closes]) => ({ weekday, opens, closes })),
    special: (x.special ?? []).map(([day, closed, opens, closes]) => ({ day, closed, opens, closes, note_en: "", note_fa: "" })),
  };
}

/** Weekday names in the interface language, Monday first. */
export function weekdayNames(locale: Locale): string[] {
  const f = new Intl.DateTimeFormat(locale === "fa" ? "fa-IR" : "en-GB", { weekday: "long", timeZone: "UTC" });
  return Array.from({ length: 7 }, (_, i) => f.format(new Date(Date.UTC(2024, 0, 1 + i))));
}

/** "09:30" in the interface language's digits (Persian digits in Persian). */
export function clockText(hhmm: string | null, locale: Locale): string {
  if (!hhmm) return "";
  return locale === "fa" ? hhmm.replace(/\d/g, (d) => "۰۱۲۳۴۵۶۷۸۹"[Number(d)]) : hhmm;
}

/** A language's name (ISO code) in the interface language. */
export function languageName(code: string, locale: Locale): string {
  try {
    return new Intl.DisplayNames([locale === "fa" ? "fa-IR" : "en"], { type: "language" }).of(code) ?? code;
  } catch {
    return code;
  }
}
