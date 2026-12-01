import type { Metadata } from "next";
import { cookies } from "next/headers";
import Link from "next/link";

import { MapView } from "@/components/map-view";
import { SectionHead } from "@/components/ui";
import { isLocale, type Locale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";
import { localName } from "@/lib/names";
import { parsePlace, PLACE_COOKIE } from "@/lib/place";
import { resolvePlace } from "@/lib/server-api";
import { pageMeta } from "@/lib/seo";

// Depends on the visitor's saved place (a cookie) and on administrators' latest changes.
export const dynamic = "force-dynamic";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale: l } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  return pageMeta(locale, "/map", t("map.title"), t("map.metaDescription"));
}

/* Map discovery around the visitor's chosen place (or everywhere with ?all=1). ?country=&city= explores another place
   without changing the saved one. */
export default async function MapPage({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Promise<Record<string, string | undefined>> }) {
  const { locale: l } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const sp = await searchParams;
  const saved = await resolvePlace(parsePlace((await cookies()).get(PLACE_COOKIE)?.value));
  const exploring = sp.country && /^[A-Za-z]{2}$/.test(sp.country);
  const qs = new URLSearchParams();
  if (exploring) {
    qs.set("country", sp.country!.toUpperCase());
    if (sp.city && /^[0-9a-f-]{36}$/.test(sp.city)) qs.set("city", sp.city);
  } else if (saved && sp.all !== "1") {
    qs.set("country", saved.country.code);
    if (saved.city) qs.set("city", saved.city.id);
  }
  const label = !exploring && saved && sp.all !== "1" ? localName(saved.city ?? saved.country, locale) : null;
  return (
    <div className="hk-wrap hk-home-section">
      <SectionHead as="h1" title={t("map.title")} eyebrow={label ? t("home.in", { place: label }) : t("home.everywhere")} display />
      <p className="hk-muted" style={{ marginBlock: "8px 20px" }}>
        {t("map.lede")}{" "}
        {qs.size ? (
          <Link className="hk-textlink" href={`/${locale}/map?all=1`}>
            {t("map.everywhere")}
          </Link>
        ) : null}
      </p>
      <MapView query={qs.toString()} height={520} />
    </div>
  );
}
