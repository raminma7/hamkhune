import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { PlaceEvents } from "@/components/place-events";
import { isLocale, type Locale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";
import { type PublicCountryPage } from "@/lib/api";
import { localName } from "@/lib/names";
import { serverGet } from "@/lib/server-api";
import { pageMeta } from "@/lib/seo";

export const dynamic = "force-dynamic";
type Params = Promise<{ locale: string; country: string }>;

async function load(country: string) {
  if (!/^[a-zA-Z]{2}$/.test(country)) return null;
  return serverGet<PublicCountryPage>(`/geo/countries/${country.toLowerCase()}`, 0).catch(() => null);
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { locale: l, country } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const c = await load(country);
  if (!c) return { title: t("places.notFound"), robots: { index: false } };
  const place = localName(c, locale);
  return pageMeta(locale, `/places/${c.code.toLowerCase()}/events`, t("events.inPlace", { place }), t("events.placeDescription", { place }));
}

/* Upcoming events in one country. */
export default async function CountryEvents({ params, searchParams }: { params: Params; searchParams: Promise<{ page?: string }> }) {
  const { locale: l, country } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const c = await load(country);
  if (!c) notFound();
  const page = Math.max(1, Math.min(500, Number((await searchParams).page) || 1));
  return (
    <PlaceEvents
      locale={locale}
      t={t}
      where={localName(c, locale)}
      country={c.code}
      page={page}
      crumbs={[
        { href: `/${locale}`, label: t("chrome.home") },
        { href: `/${locale}/places/${c.code.toLowerCase()}`, label: localName(c, locale) },
        { label: t("events.title") },
      ]}
    />
  );
}
