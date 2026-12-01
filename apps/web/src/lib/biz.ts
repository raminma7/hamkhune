import { type IconName } from "@/components/ui";
import { type Locale } from "@/i18n/config";

/* Small helpers for businesses, usable on the server and in the browser. */

const ICONS = new Set<string>(["store", "food", "health", "law", "briefcase", "home", "globe", "sparkle", "music", "chart", "user", "ticket", "compass", "map", "chat", "heart", "star", "phone", "calendar", "edit"]);

/** A category's icon from the design system's set (the API allows only these). */
export function categoryIcon(icon: string | null | undefined): IconName {
  return (icon && ICONS.has(icon) ? icon : "store") as IconName;
}

/** An average rating with one decimal, in the interface language's digits. */
export function ratingText(avg: number | null | undefined, locale: Locale): string {
  if (avg == null) return "";
  return new Intl.NumberFormat(locale === "fa" ? "fa-IR" : "en", { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(avg);
}
