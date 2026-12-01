import type { MetadataRoute } from "next";

import { LOCALES } from "@/i18n/config";
import { serverTry } from "@/lib/server-api";
import { SITE_URL } from "@/lib/seo";

type SitemapData = { pages?: { kind: string; path: string; updated_at: string }[]; countries: { code: string; updated_at: string }[]; cities: { country_code: string; slug: string; updated_at: string }[] };

// Built when asked (crawlers ask rarely), so new and disabled places show at once.
export const dynamic = "force-dynamic";

/** Public pages in both languages, each with its other-language version (hreflang), and every public country and
 *  city. Disabled places are left out by the API. */
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const { data } = await serverTry<SitemapData>("/discover/sitemap", 0);
  const entry = (path: string, lastModified?: string, priority = 0.6): MetadataRoute.Sitemap => {
    const languages = Object.fromEntries(LOCALES.map((l) => [l, `${SITE_URL}/${l}${path}`]));
    return LOCALES.map((l) => ({ url: `${SITE_URL}/${l}${path}`, lastModified, priority, alternates: { languages } }));
  };
  return [
    ...entry("", undefined, 1),
    ...entry("/search", undefined, 0.5),
    ...entry("/places", undefined, 0.8),
    ...entry("/map", undefined, 0.4),
    ...(data?.countries ?? []).flatMap((c) => entry(`/places/${c.code.toLowerCase()}`, c.updated_at, 0.8)),
    ...(data?.cities ?? []).flatMap((c) => entry(`/places/${c.country_code.toLowerCase()}/${c.slug}`, c.updated_at, 0.7)),
    ...(data?.pages?.length ? entry("/businesses", undefined, 0.8) : []),
    // Published businesses and categories in public places (the API leaves out everything else).
    ...(data?.pages ?? []).flatMap((x) => entry(x.path, x.updated_at, x.kind === "category" ? 0.7 : 0.6)),
  ];
}
