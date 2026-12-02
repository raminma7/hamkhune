import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { PlaceEvents } from "@/components/place-events";
import { isLocale, type Locale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";
import { type PublicCity } from "@/lib/api";
import { localName } from "@/lib/names";
import { serverGet } from "@/lib/server-api";
import { pageMeta } from "@/lib/seo";

export const dynamic = "force-dynamic";
type Params = Promise<{ locale: string; country: string; city: string }>;

async function load(country: string, city: string) {
  if (!/^[a-zA-Z]{2}$/.test(country) || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(city)) return null;
  return serverGet<PublicCity>(`/geo/countries/${country.toLowerCase()}/cities/${city}`, 0).catch(() => null);
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { locale: l, country, city } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const c = await load(country, city);
  if (!c) return { title: t("places.notFound"), robots: { index: false } };
  const place = localName(c, locale);
  return pageMeta(locale, `/places/${c.country.code.toLowerCase()}/${c.slug}/events`, t("events.inPlace", { place }), t("events.placeDescription", { place }));
}

/* Upcoming events in one city. */
export default async function CityEvents({ params, searchParams }: { params: Params; searchParams: Promise<{ page?: string }> }) {
  const { locale: l, country, city } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const c = await load(country, city);
  if (!c) notFound();
  const code = c.country.code.toLowerCase();
  const page = Math.max(1, Math.min(500, Number((await searchParams).page) || 1));
  return (
    <PlaceEvents
      locale={locale}
      t={t}
      where={localName(c, locale)}
      country={c.country.code}
      cityId={c.id}
      page={page}
      crumbs={[
        { href: `/${locale}`, label: t("chrome.home") },
        { href: `/${locale}/places/${code}`, label: localName(c.country, locale) },
        { href: `/${locale}/places/${code}/${c.slug}`, label: localName(c, locale) },
        { label: t("events.title") },
      ]}
    />
  );
}
