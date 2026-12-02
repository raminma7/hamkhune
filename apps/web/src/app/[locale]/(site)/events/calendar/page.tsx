import type { Metadata } from "next";
import { cookies } from "next/headers";

import { EventCalendar } from "@/components/event-calendar";
import { Breadcrumbs } from "@/components/place-sections";
import { GirihPattern } from "@/components/ui";
import { isLocale, type Locale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";
import { type EventCategory, type PublicCity } from "@/lib/api";
import { localName } from "@/lib/names";
import { parsePlace, PLACE_COOKIE } from "@/lib/place";
import { resolvePlace, serverGet, serverTry } from "@/lib/server-api";
import { pageMeta } from "@/lib/seo";

export const dynamic = "force-dynamic";
type Search = Promise<Record<string, string | string[] | undefined>>;

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale: l } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  return pageMeta(locale, "/events/calendar", t("events.calendarTitle"), t("events.metaDescription"));
}

const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? "";

/* The events calendar: a month of public upcoming events in the chosen place, each on its own local day. The place is
   the address's country and city, or else the visitor's saved place. */
export default async function CalendarPage({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Search }) {
  const { locale: l } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const sp = await searchParams;
  const jar = await cookies();
  let country = one(sp.country).toUpperCase();
  let cityId = one(sp.city);
  let where: string | null = null;
  if (country) {
    if (cityId && /^[0-9a-f-]{36}$/.test(cityId)) {
      const cities = await serverTry<{ items: PublicCity[] } | PublicCity[]>(`/geo/countries/${country.toLowerCase()}/cities`, 0);
      const list = Array.isArray(cities.data) ? cities.data : (cities.data?.items ?? []);
      const c = list.find((x) => x.id === cityId);
      where = c ? localName(c, locale) : null;
      if (!c) cityId = "";
    }
    if (!where) {
      const co = await serverGet<{ name_en: string; name_fa: string }>(`/geo/countries/${country.toLowerCase()}`, 0).catch(() => null);
      where = co ? localName(co, locale) : null;
      if (!co) country = "";
    }
  } else {
    const place = await resolvePlace(parsePlace(jar.get(PLACE_COOKIE)?.value));
    if (place) {
      country = place.country.code;
      cityId = place.city?.id ?? "";
      where = localName(place.city ?? place.country, locale);
    }
  }
  const cats = await serverTry<{ items: EventCategory[] }>("/events/categories", 0);
  return (
    <>
      <section className="hk-place-hero">
        <GirihPattern opacity={0.1} />
        <div className="hk-wrap">
          <Breadcrumbs label={t("place.breadcrumbs")} items={[{ href: `/${locale}`, label: t("chrome.home") }, { href: `/${locale}/events`, label: t("events.title") }, { label: t("events.calendar") }]} />
          <span className="hk-place-eyebrow">{where ? t("home.in", { place: where }) : t("home.everywhere")}</span>
          <h1 className="hk-display">{t("events.calendarTitle")}</h1>
        </div>
      </section>
      <section className="hk-wrap hk-home-section">
        <EventCalendar country={country || null} cityId={cityId || null} categories={cats.data?.items ?? []} initialCategory={one(sp.category)} initialMonth={one(sp.month)} />
      </section>
    </>
  );
}
