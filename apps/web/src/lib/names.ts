import { type Locale } from "@/i18n/config";

/** A name stored as data in both languages, in the interface language (or the other one when it's missing). */
export function localName(row: { name_en: string; name_fa: string } | null | undefined, locale: Locale): string {
  if (!row) return "";
  return locale === "fa" ? row.name_fa || row.name_en : row.name_en || row.name_fa;
}

/** "UTC+03:30" for an offset in minutes; always Latin and left to right (wrap it in hk-ltr). */
export function utcOffset(minutes: number): string {
  const sign = minutes < 0 ? "−" : "+";
  const m = Math.abs(minutes);
  return `UTC${sign}${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
}

/** File sizes in the interface language's digits. */
export function fileSize(bytes: number, number: (n: number) => string, t: (k: string, p?: Record<string, string | number>) => string): string {
  if (bytes >= 1024 * 1024) return t("common.sizeMb", { n: number(Math.round((bytes / (1024 * 1024)) * 10) / 10) });
  return t("common.sizeKb", { n: number(Math.max(1, Math.round(bytes / 1024))) });
}
