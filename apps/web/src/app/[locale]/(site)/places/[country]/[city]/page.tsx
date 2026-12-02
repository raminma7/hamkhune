import type { Metadata } from "next";
import { cookies } from "next/headers";
import Link from "next/link";
import { notFound } from "next/navigation";

import { MakeMyPlace, SearchBox } from "@/components/discovery";
import { MapView } from "@/components/map-view";
import { Breadcrumbs, PlaceListings } from "@/components/place-sections";
import { GirihPattern, Icon, SectionHead } from "@/components/ui";
import { isLocale, type Locale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";
import { type PublicCity, type PublicCityRow } from "@/lib/api";
import { localName } from "@/lib/names";
import { parsePlace, PLACE_COOKIE } from "@/lib/place";
import { serverGet } from "@/lib/server-api";
import { pageMeta } from "@/lib/seo";

type Params = Promise<{ locale: string; country: string; city: string }>;

async function load(country: string, city: string) {
  if (!/^[a-zA-Z]{2}$/.test(country) || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(city)) return null;
  return serverGet<PublicCity>(`/geo/countries/${country.toLowerCase()}/cities/${city}`, 0);
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { locale: l, country, city } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const c = await load(country, city).catch(() => null);
  if (!c) return { title: t("places.notFound"), robots: { index: false } };
  const names = { city: localName(c, locale), country: localName(c.country, locale) };
  return pageMeta(locale, `/places/${c.country.code.toLowerCase()}/${c.slug}`, t("place.city.metaTitle", names), t("place.city.metaDescription", names));
}

/* A city's page: what is on and who is there, its map and nearby cities. "Make this my city" is the only thing here
   that changes the saved place; just visiting is exploring. */
export default async function CityPage({ params }: { params: Params }) {
  const { locale: l, country, city } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const c = await load(country, city);
  if (!c) notFound();
  const code = c.country.code.toLowerCase();
  const saved = parsePlace((await cookies()).get(PLACE_COOKIE)?.value);
  const isMine = saved?.country === code && saved.city === c.slug;
  const name = localName(c, locale);
  const countryName = localName(c.country, locale);
  const others = ((await serverGet<PublicCityRow[]>(`/geo/countries/${code}/cities`, 0)) ?? []).filter((x) => x.id !== c.id).slice(0, 12);
  return (
    <>
      <section className="hk-place-hero">
        <GirihPattern opacity={0.1} />
        <div className="hk-wrap">
          <Breadcrumbs
            label={t("place.breadcrumbs")}
            items={[
              { href: `/${locale}`, label: t("chrome.home") },
              { href: `/${locale}/places`, label: t("places.title") },
              { href: `/${locale}/places/${code}`, label: countryName },
              { label: name },
            ]}
          />
          <span className="hk-place-eyebrow">{isMine ? t("place.city.yours") : t("place.city.exploring")}</span>
          <h1 className="hk-display">{name}</h1>
          <p>
            {c.region ? `${localName(c.region, locale)}${t("common.listSep")}` : ""}
            {countryName}
            {c.timezone ? (
              <>
                {" · "}
                <span className="hk-ltr">{c.timezone}</span>
              </>
            ) : null}
          </p>
          <div className="hk-row">
            <MakeMyPlace country={code} city={c.slug} cityId={c.id} current={isMine} />
          </div>
          <div className="hk-place-search">
            <SearchBox scope={{ country: c.country.code, cityId: c.id, label: name }} canChangePlace={false} />
          </div>
        </div>
      </section>
      <div className="hk-wrap">
        <PlaceListings locale={locale} t={t} query={new URLSearchParams({ country: c.country.code, city: c.id })} where={name} eventsHref={`/${locale}/places/${code}/${c.slug}/events`} />
        <section className="hk-home-section" aria-labelledby="city-map">
          <SectionHead title={<span id="city-map">{t("map.title")}</span>} eyebrow={name} action={t("map.open")} href={`/${locale}/map?country=${c.country.code}&city=${c.id}`} />
          <MapView query={`country=${c.country.code}&city=${c.id}`} height={360} list={false} />
        </section>
        {others.length ? (
          <section className="hk-home-section" aria-labelledby="city-others">
            <SectionHead title={<span id="city-others">{t("place.city.others", { country: countryName })}</span>} />
            <ul className="hk-city-chips">
              {others.map((x) => (
                <li key={x.id}>
                  <Link className="hk-chip hk-city-chip" href={`/${locale}/places/${code}/${x.slug}`}>
                    <Icon name="pin" size={16} />
                    <b>{localName(x, locale)}</b>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ) : null}
      </div>
    </>
  );
}
