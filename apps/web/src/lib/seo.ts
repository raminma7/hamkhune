import type { Metadata } from "next";

import { LOCALES, type Locale } from "@/i18n/config";

export const SITE_URL = process.env.HK_SITE_URL ?? "http://localhost:3000";

/** Canonical address and the other-language versions (hreflang) of a page; `path` has no language prefix. */
export function alternates(locale: Locale, path: string): Metadata["alternates"] {
  const p = path === "/" ? "" : path;
  const languages: Record<string, string> = {};
  for (const l of LOCALES) languages[l] = `/${l}${p}`;
  languages["x-default"] = `/en${p}`;
  return { canonical: `/${locale}${p}`, languages };
}

/** Title, description, canonical, hreflang and Open Graph for a public page. */
export function pageMeta(locale: Locale, path: string, title: string, description: string): Metadata {
  return {
    title,
    description,
    alternates: alternates(locale, path),
    openGraph: { title, description, url: `/${locale}${path === "/" ? "" : path}`, locale: locale === "fa" ? "fa_IR" : "en_GB", type: "website" },
  };
}
