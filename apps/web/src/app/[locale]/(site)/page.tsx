import type { Metadata } from "next";
import { cookies } from "next/headers";
import Link from "next/link";

import { ResultRow, SearchBox } from "@/components/discovery";
import { Alert, Empty } from "@/components/states";
import { ArchImage, Badge, ButtonLink, GirihPattern, Icon, SectionHead, type ArchTone, type IconName } from "@/components/ui";
import { isLocale, SESSION_COOKIE, type Locale } from "@/i18n/config";
import { makeT, type T } from "@/i18n/translate";
import { type HomeResponse, type HomeSection, type PopularCity, type SearchItem } from "@/lib/api";
import { localName } from "@/lib/names";
import { parsePlace, PLACE_COOKIE } from "@/lib/place";
import { resolvePlace, serverTry, type ResolvedPlace } from "@/lib/server-api";
import { pageMeta } from "@/lib/seo";

// Depends on the visitor's saved place (a cookie) and on administrators' latest changes.
export const dynamic = "force-dynamic";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale: l } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  return { ...pageMeta(locale, "/", t("meta.title"), t("meta.description")), title: { absolute: t("meta.title") } };
}

/* The public home page. Sections come from the API in the order administrators set; each shows only real content
   (published, in enabled places) for the visitor's chosen place, or an honest empty state. Nothing is invented. */
export default async function Home({ params }: { params: Promise<{ locale: string }> }) {
  const { locale: l } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const jar = await cookies();
  const signedIn = jar.has(SESSION_COOKIE);
  const place = await resolvePlace(parsePlace(jar.get(PLACE_COOKIE)?.value));
  const qs = new URLSearchParams();
  if (place) qs.set("country", place.country.code);
  if (place?.city) qs.set("city", place.city.id);
  const home = await serverTry<HomeResponse>(`/discover/home${qs.size ? `?${qs}` : ""}`, 0);
  const sections = home.data?.sections ?? [{ key: "places", feature: null, available: true, items: [] }];

  return (
    <>
      {sections.map((s) =>
        s.key === "places" ? (
          <Hero key={s.key} locale={locale} t={t} place={place} />
        ) : (
          <Section key={s.key} s={s} locale={locale} t={t} place={place} signedIn={signedIn} />
        ),
      )}
      {home.failed ? (
        <div className="hk-wrap hk-home-section">
          <Alert tone="danger">{t("errors.server")}</Alert>
        </div>
      ) : null}
      <Slogan locale={locale} />
    </>
  );
}

function Hero({ locale, t, place }: { locale: Locale; t: T; place: ResolvedPlace | null }) {
  const label = place ? localName(place.city ?? place.country, locale) : null;
  return (
    <section className="hk-home-hero">
      <GirihPattern opacity={0.12} />
      <div className="hk-wrap hk-hero-grid">
        <div className="hk-hero-copy">
          <h1 className="hk-display">
            {t("home.hero.title")
              .split(/(\{where\})/)
              .map((part, i) => (part === "{where}" ? <span key={i} className="hk-hl">{t("home.hero.where")}</span> : part))}
          </h1>
          <p>{t("home.hero.lede")}</p>
          <SearchBox size="lg" scope={{ country: place?.country.code ?? null, cityId: place?.city?.id ?? null, label }} />
          <div className="hk-hero-links">
            {place ? (
              <Link href={`/${locale}/places/${place.country.code.toLowerCase()}${place.city ? `/${place.city.slug}` : ""}`}>
                <Icon name="pin" size={16} />
                {place.city ? t("home.hero.yourPlace", { place: label ?? "" }) : t("home.hero.yourCountry", { place: label ?? "" })}
              </Link>
            ) : null}
            <Link href={`/${locale}/places`}>
              <Icon name="compass" size={16} />
              {t("home.hero.explore")}
            </Link>
            <Link href={`/${locale}/map`}>
              <Icon name="map" size={16} />
              {t("home.hero.map")}
            </Link>
          </div>
        </div>
        <div className="hk-hero-arches" aria-hidden="true">
          <ArchImage tone="brand" height={300} />
          <ArchImage tone="firuzeh" height={240} />
          <ArchImage tone="zafaran" height={180} />
        </div>
      </div>
    </section>
  );
}

const SECTION_LOOK: Record<string, { tone: ArchTone; icon: IconName }> = {
  categories: { tone: "zafaran", icon: "sparkle" },
  featured_businesses: { tone: "firuzeh", icon: "store" },
  recent_businesses: { tone: "firuzeh", icon: "store" },
  upcoming_events: { tone: "brand", icon: "calendar" },
  featured_events: { tone: "brand", icon: "calendar" },
  popular_cities: { tone: "lajvard", icon: "pin" },
  register_business: { tone: "firuzeh", icon: "store" },
  publish_event: { tone: "brand", icon: "ticket" },
};

function Section({ s, locale, t, place, signedIn }: { s: HomeSection; locale: Locale; t: T; place: ResolvedPlace | null; signedIn: boolean }) {
  const look = SECTION_LOOK[s.key] ?? { tone: "lajvard" as ArchTone, icon: "sparkle" as IconName };
  const where = place ? localName(place.city ?? place.country, locale) : null;
  const eyebrow = where ? t("home.in", { place: where }) : t("home.everywhere");

  if (s.key === "register_business" || s.key === "publish_event") {
    return (
      <section className="hk-wrap hk-home-section hk-home-cta-section" aria-labelledby={`home-${s.key}`}>
        <div className={`hk-band hk-audience hk-audience-${look.tone}`}>
          <span className={`hk-arch hk-tone-${look.tone} hk-audience-icon`} aria-hidden="true">
            <Icon name={look.icon} size={28} />
          </span>
          <div className="hk-audience-copy">
            <span className="hk-audience-eyebrow">{t(`home.section.${s.key}.eyebrow`)}</span>
            <h2 id={`home-${s.key}`} className="hk-display">
              {t(`home.section.${s.key}`)}
            </h2>
            <p>{t(`home.section.${s.key}.body`)}</p>
          </div>
          <div className="hk-audience-action">
            {s.available ? (
              <ButtonLink href={s.key === "register_business" ? (signedIn ? `/${locale}/account/businesses/new` : `/${locale}/sign-up?next=${encodeURIComponent(`/${locale}/account/businesses/new`)}`) : signedIn ? `/${locale}/account/organizers` : `/${locale}/sign-up?next=${encodeURIComponent(`/${locale}/account/organizers`)}`} variant={s.key === "publish_event" ? "primary" : "firuzeh"} iconEnd="arrow">
                {t(`home.section.${s.key}.cta`)}
              </ButtonLink>
            ) : (
              <Badge tone="neutral" dot>
                {t("home.soon")}
              </Badge>
            )}
          </div>
        </div>
      </section>
    );
  }

  if (s.key === "popular_cities") {
    const cities = s.items as PopularCity[];
    return (
      <section className="hk-wrap hk-home-section" aria-labelledby={`home-${s.key}`}>
        <SectionHead title={<span id={`home-${s.key}`}>{t("home.section.popular_cities")}</span>} eyebrow={place ? localName(place.country, locale) : t("home.everywhere")} action={t("home.allPlaces")} href={`/${locale}/places`} display />
        {cities.length ? (
          <ul className="hk-city-chips">
            {cities.map((c) => (
              <li key={c.id}>
                <Link className="hk-chip hk-city-chip" href={`/${locale}/places/${c.country_code.toLowerCase()}/${c.slug}`}>
                  <b>{localName(c, locale)}</b>
                  <span>{localName({ name_en: c.country_name_en, name_fa: c.country_name_fa }, locale)}</span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <Empty title={t("home.section.popular_cities.empty")} tone="lajvard">
            <Link className="hk-textlink" href={`/${locale}/places`}>
              {t("home.allPlaces")}
            </Link>
          </Empty>
        )}
      </section>
    );
  }

  const items = s.items as SearchItem[];
  return (
    <section className="hk-wrap hk-home-section" aria-labelledby={`home-${s.key}`}>
      <SectionHead title={<span id={`home-${s.key}`}>{t(`home.section.${s.key}`)}</span>} eyebrow={eyebrow} display />
      {items.length ? (
        <div className="hk-shelf">
          {items.map((it) => (
            <ResultRow key={`${it.kind}:${it.id}`} item={it} locale={locale} kindLabel={t(`search.kind.${it.kind}`)} sponsoredLabel={t("search.sponsored")} verifiedLabel={t("search.verified")} />
          ))}
        </div>
      ) : (
        <div className="hk-section-empty">
          <span className={`hk-arch hk-tone-${look.tone}`} aria-hidden="true">
            <Icon name={look.icon} size={26} />
          </span>
          <div>
            <strong>{s.available ? t(`home.section.${s.key}.empty`) : t(`home.section.${s.key}.soon`)}</strong>
            <Badge tone="neutral" dot>
              {s.available ? t("home.nothingYet") : t("home.soon")}
            </Badge>
          </div>
        </div>
      )}
    </section>
  );
}

function Slogan({ locale }: { locale: Locale }) {
  return (
    <section className="hk-hero" aria-labelledby="slogan">
      <GirihPattern opacity={0.1} />
      <div className="hk-wrap" style={{ position: "relative", paddingBlock: 56, textAlign: "center" }}>
        <div className="hk-row" style={{ justifyContent: "center", gap: 16, marginBottom: 24 }} aria-hidden="true">
          {(["brand", "firuzeh", "zafaran", "lajvard"] as const).map((tone) => (
            <div key={tone} style={{ width: 64 }}>
              <ArchImage tone={tone} height={84} />
            </div>
          ))}
        </div>
        <p id="slogan" className="hk-slogan" lang="fa" dir="rtl" style={{ fontSize: "clamp(26px, 4vw, 40px)" }}>
          ایران خونه‌ی ماست و ما همه <em>هم‌خونه‌ایم!</em>
        </p>
        {locale === "en" ? (
          <p className="hk-slogan-en" style={{ fontSize: 16, marginTop: 8 }}>
            Iran is our home, and we are all housemates.
          </p>
        ) : null}
      </div>
    </section>
  );
}
