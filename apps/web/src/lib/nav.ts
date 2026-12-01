import { isLocale, withLocale, type Locale } from "@/i18n/config";

/** A `next` parameter is only followed when it is a path on this site (never "//host" or "https://…"). */
export function safeNext(next: string | null, locale: Locale, fallback = "/account"): string {
  if (next && next.startsWith("/") && !next.startsWith("//") && !next.includes("\\")) {
    const first = next.split("/")[1];
    return isLocale(first) ? withLocale(next, locale) : `/${locale}${next}`;
  }
  return `/${locale}${fallback}`;
}
