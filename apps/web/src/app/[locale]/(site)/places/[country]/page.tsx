import type { Metadata } from "next";
import { cookies } from "next/headers";
import Link from "next/link";
import { notFound } from "next/navigation";

import { MakeMyPlace, SearchBox } from "@/components/discovery";
import { MapView } from "@/components/map-view";
import { Breadcrumbs, PlaceListings } from "@/components/place-sections";
import { Empty } from "@/components/states";
import { GirihPattern, SectionHead } from "@/components/ui";
import { isLocale, type Locale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";
import { type PublicCityRow, type PublicCountryPage } from "@/lib/api";
import { localName } from "@/lib/names";
import { parsePlace, PLACE_COOKIE } from "@/lib/place";
import { serverGet } from "@/lib/server-api";
import { pageMeta } from "@/lib/seo";

type Params = Promise<{ locale: string; country: string }>;

async function load(code: string) {
  if (!/^[a-zA-Z]{2}$/.test(code)) return null;
  return serverGet<PublicCountryPage>(`/geo/countries/${code.toLowerCase()}`, 0);
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { locale: l, country } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const c = await load(country).catch(() => null);
  if (!c) return { title: t("places.notFound"), robots: { index: false } };
  const name = localName(c, locale);
  return pageMeta(locale, `/places/${c.code.toLowerCase()}`, t("place.country.metaTitle", { country: name }), t("place.country.metaDescription", { country: name }));
}

/* A country's page: its cities, and businesses and events across it. Visiting it never changes the saved place. */
export default async function CountryPage({ params }: { params: Params }) {
  const { locale: l, country } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const c = await load(country);
  if (!c) notFound();
  const code = c.code.toLowerCase();
  const cities = (await serverGet<PublicCityRow[]>(`/geo/countries/${code}/cities`, 0)) ?? [];
  const saved = parsePlace((await cookies()).get(PLACE_COOKIE)?.value);
  const name = localName(c, locale);
  const regions = new Map(c.regions.map((r) => [r.id, localName(r, locale)]));
  return (
    <>
      <section className="hk-place-hero">
        <GirihPattern opacity={0.1} />
        <div className="hk-wrap">
          <Breadcrumbs
            label={t("place.breadcrumbs")}
            items={[{ href: `/${locale}`, label: t("chrome.home") }, { href: `/${locale}/places`, label: t("places.title") }, { label: name }]}
          />
          <span className="hk-place-eyebrow">{t("place.country.eyebrow")}</span>
          <h1 className="hk-display">{name}</h1>
          <p>{t("place.country.lede", { country: name, count: c.cities })}</p>
          <div className="hk-row">
            <MakeMyPlace country={code} city={null} cityId={null} current={saved?.country === code && !saved.city} />
          </div>
          <div className="hk-place-search">
            <SearchBox scope={{ country: c.code, cityId: null, label: name }} canChangePlace={false} />
          </div>
        </div>
      </section>
      <div className="hk-wrap">
        <section className="hk-home-section" aria-labelledby="country-cities">
          <SectionHead title={<span id="country-cities">{t("place.country.cities")}</span>} eyebrow={name} />
          {cities.length ? (
            <ul className="hk-city-chips">
              {cities.map((x) => (
                <li key={x.id}>
                  <Link className="hk-chip hk-city-chip" href={`/${locale}/places/${code}/${x.slug}`}>
                    <b>{localName(x, locale)}</b>
                    {x.region_id && regions.get(x.region_id) ? <span>{regions.get(x.region_id)}</span> : null}
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <Empty title={t("place.country.noCities")} tone="lajvard" />
          )}
        </section>
        <PlaceListings locale={locale} t={t} query={new URLSearchParams({ country: c.code })} where={name} eventsHref={`/${locale}/places/${c.code.toLowerCase()}/events`} />
        <section className="hk-home-section" aria-labelledby="country-map">
          <SectionHead title={<span id="country-map">{t("map.title")}</span>} eyebrow={name} />
          <MapView query={`country=${c.code}`} height={380} list={false} />
        </section>
      </div>
    </>
  );
}
