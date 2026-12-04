import type { Metadata } from "next";
import { cookies } from "next/headers";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Fragment } from "react";

import { ClaimPanel, ClosureBadge, HoursTable, OfferCard, OpenBadge, QuickActions, Rating, ReportInfo, ReviewsSection, TrackView } from "@/components/business";
import { Breadcrumbs } from "@/components/place-sections";
import { ArchImage, Badge, GirihPattern, Icon } from "@/components/ui";
import { isLocale, SESSION_COOKIE, type Locale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";
import { BusinessEngagement, RecordView } from "@/components/engagement";
import { type Business, type PublicConfig } from "@/lib/api";
import { ratingText } from "@/lib/biz";
import { languageName } from "@/lib/hours";
import { localName } from "@/lib/names";
import { serverGet, serverTry } from "@/lib/server-api";
import { pageMeta, SITE_URL } from "@/lib/seo";

export const dynamic = "force-dynamic";
type Params = Promise<{ locale: string; slug: string }>;

async function load(slug: string) {
  if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug)) return null;
  return serverGet<Business>(`/businesses/${slug}`, 0).catch(() => null);
}

function pick(locale: Locale, en: string, fa: string): { text: string; lang: Locale } {
  if (locale === "fa") return fa ? { text: fa, lang: "fa" } : { text: en, lang: "en" };
  return en ? { text: en, lang: "en" } : { text: fa, lang: "fa" };
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { locale: l, slug } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const b = await load(slug);
  if (!b) return { title: t("dir.notFound"), robots: { index: false } };
  const loc = b.locations[0];
  const place = loc ? localName(loc.city, locale) : "";
  const desc = pick(locale, b.description_en, b.description_fa).text.slice(0, 160) || t("biz.metaDescription", { name: b.name, place });
  const meta = pageMeta(locale, `/businesses/${b.slug}`, place ? t("biz.metaTitle", { name: b.name, place }) : b.name, desc);
  const img = b.cover ?? b.logo;
  return img ? { ...meta, openGraph: { ...meta.openGraph, images: [{ url: img.url }] } } : meta;
}

/* A business's public page (WebBusiness/MobileBusiness of the design system): arch cover, name, badges, the four
   quick actions, about, offers, services, gallery and reviews; hours, places and contact on the side. Rendered on the
   server for search engines; the parts that depend on the visitor (reviews, claim, report) load in the browser. */
export default async function BusinessPage({ params }: { params: Params }) {
  const { locale: l, slug } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const signedIn = (await cookies()).has(SESSION_COOKIE);
  const t = makeT(locale);
  const b = await load(slug);
  if (!b) notFound();
  const config = await serverTry<PublicConfig>("/config", 0); // uncached: a feature switch shows at once
  const reviewsOn = !!config.data?.features.includes("reviews");
  const primary = b.locations[0] ?? null;
  const about = pick(locale, b.description_en, b.description_fa);
  const cat = b.categories[0] ?? null;
  const fmt = new Intl.NumberFormat(locale === "fa" ? "fa-IR" : "en");
  const mapsQuery = primary && b.mode !== "online" ? [primary.address, localName(primary.city, "en"), primary.city.country_name_en].filter(Boolean).join(", ") : null;
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "LocalBusiness",
    name: b.name,
    alternateName: b.name_alt || undefined,
    description: about.text || undefined,
    url: `${SITE_URL}/${locale}/businesses/${b.slug}`,
    telephone: b.phone || undefined,
    email: b.email || undefined,
    image: b.cover?.url ? `${SITE_URL}${b.cover.url}` : b.logo?.url ? `${SITE_URL}${b.logo.url}` : undefined,
    sameAs: [b.website, ...Object.values(b.social)].filter(Boolean),
    address: primary
      ? { "@type": "PostalAddress", streetAddress: primary.address || undefined, postalCode: primary.postal_code || undefined, addressLocality: primary.city.name_en, addressCountry: primary.city.country_code }
      : undefined,
    geo: primary?.latitude != null ? { "@type": "GeoCoordinates", latitude: primary.latitude, longitude: primary.longitude } : undefined,
    aggregateRating: b.rating.average != null ? { "@type": "AggregateRating", ratingValue: b.rating.average, reviewCount: b.rating.count } : undefined,
  };

  return (
    <article className="hk-biz-page">
      <TrackView id={b.id} />
      {signedIn ? <RecordView kind="business" id={b.id} /> : null}
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <section className="hk-biz-hero">
        <GirihPattern opacity={0.1} />
        <div className="hk-wrap">
          <Breadcrumbs
            label={t("place.breadcrumbs")}
            items={[
              { href: `/${locale}`, label: t("chrome.home") },
              { href: `/${locale}/businesses`, label: t("dir.title") },
              ...(cat ? [{ href: `/${locale}/businesses/category/${cat.key}`, label: localName(cat, locale) }] : []),
              { label: b.name },
            ]}
          />
          <div className="hk-biz-head">
            <div className="hk-biz-cover">
              <ArchImage tone="firuzeh" height={260} src={b.cover?.url ?? b.logo?.url} alt={b.cover ? pick(locale, b.cover.alt_en, b.cover.alt_fa).text : ""} />
            </div>
            <div className="hk-biz-intro">
              {cat ? <span className="hk-place-eyebrow">{localName(cat, locale)}</span> : null}
              <h1 className="hk-display">
                <bdi>{b.name}</bdi>
              </h1>
              {b.name_alt ? (
                <p className="hk-biz-alt">
                  <bdi>{b.name_alt}</bdi>
                </p>
              ) : null}
              <div className="hk-badges">
                {b.verification === "verified" ? (
                  <Badge tone="firuzeh" icon="check">
                    {t("search.verified")}
                  </Badge>
                ) : null}
                {b.operating_status !== "open" ? (
                  <ClosureBadge status={b.operating_status} reopensOn={b.reopens_on} />
                ) : primary ? (
                  <OpenBadge tz={primary.timezone} weekly={primary.hours} special={primary.special_hours} />
                ) : null}
                {b.languages.includes("fa") ? <Badge tone="neutral">{t("biz.persianSpeaking")}</Badge> : null}
                <Badge tone="neutral">{t(`biz.mode.${b.mode}`)}</Badge>
              </div>
              {b.rating.average != null ? (
                <Rating value={ratingText(b.rating.average, locale)} count={fmt.format(b.rating.count)} />
              ) : b.rating.count ? (
                <span className="hk-biz-muted">{t("reviews.notEnough", { min: fmt.format(b.rating.minimum) })}</span>
              ) : null}
            </div>
          </div>
        </div>
      </section>

      <div className="hk-wrap hk-biz-layout">
        <div className="hk-biz-main">
          <div className="hk-panel">
            <QuickActions business={{ id: b.id, name: b.name, phone: b.phone, website: b.website }} mapsQuery={mapsQuery} />
            <BusinessEngagement id={b.id} />
          </div>
          {b.operating_status === "permanently_closed" ? (
            <div className="hk-alert hk-alert-danger" role="status">
              <Icon name="x" size={16} />
              <div>{t("biz.permanentlyClosedNote")}</div>
            </div>
          ) : null}

          {about.text ? (
            <section className="hk-biz-section" aria-labelledby="about-title">
              <h2 id="about-title">{t("biz.about")}</h2>
              <p className="hk-ugc hk-biz-text" lang={about.lang}>
                {about.text}
              </p>
            </section>
          ) : null}

          {b.offers.length ? (
            <section className="hk-biz-section" aria-labelledby="offers-title">
              <h2 id="offers-title">{t("biz.offers")}</h2>
              <div className="hk-offers">
                {b.offers.map((o) => (
                  <OfferCard key={o.id} offer={o} locale={locale} />
                ))}
              </div>
            </section>
          ) : null}

          {b.services.length ? (
            <section className="hk-biz-section" aria-labelledby="services-title">
              <h2 id="services-title">{t("biz.services")}</h2>
              <ul className="hk-services">
                {b.services.map((s) => {
                  const d = pick(locale, s.description_en, s.description_fa);
                  return (
                    <li key={s.id}>
                      <b>{localName(s, locale)}</b>
                      {d.text ? (
                        <span className="hk-ugc" lang={d.lang}>
                          {d.text}
                        </span>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            </section>
          ) : null}

          {b.gallery.length ? (
            <section className="hk-biz-section" aria-labelledby="gallery-title">
              <h2 id="gallery-title">{t("biz.gallery")}</h2>
              <div className="hk-gallery">
                {b.gallery.map((m) => (
                  <a key={m.id} href={m.url} target="_blank" rel="noopener">
                    <ArchImage tone="firuzeh" height={180} src={m.url} alt={pick(locale, m.alt_en, m.alt_fa).text} />
                  </a>
                ))}
              </div>
            </section>
          ) : null}

          <ReviewsSection businessId={b.id} slug={b.slug} enabled={reviewsOn} />
        </div>

        <aside className="hk-biz-side" aria-label={t("biz.details")}>
          {b.locations.map((loc) => (
            <section key={loc.id} className="hk-panel">
              <h2>{loc.is_primary && b.locations.length === 1 ? t("biz.hoursAndPlace") : pick(locale, loc.label_en, loc.label_fa).text || localName(loc.city, locale)}</h2>
              {b.mode !== "online" && (loc.address || loc.postal_code) ? (
                <p className="hk-biz-address">
                  <Icon name="pin" size={16} />
                  <bdi>{[loc.address, loc.postal_code].filter(Boolean).join(", ")}</bdi>
                </p>
              ) : null}
              <p className="hk-biz-muted">
                <Link className="hk-textlink" href={`/${locale}/places/${loc.city.country_code.toLowerCase()}/${loc.city.slug}`}>
                  {localName(loc.city, locale)}
                </Link>
                {t("common.listSep")}
                {localName({ name_en: loc.city.country_name_en, name_fa: loc.city.country_name_fa }, locale)}
              </p>
              {loc.phone ? (
                <a className="hk-ltr hk-textlink" href={`tel:${loc.phone.replace(/[^+\d]/g, "")}`}>
                  {loc.phone}
                </a>
              ) : null}
              {loc.hours.length || loc.special_hours.length ? (
                <HoursTable tz={loc.timezone} weekly={loc.hours} special={loc.special_hours} locale={locale} />
              ) : (
                <p className="hk-biz-muted">{t("biz.noHours")}</p>
              )}
              {loc.hours.length ? <small className="hk-biz-muted">{t("biz.hoursZone", { zone: loc.timezone })}</small> : null}
            </section>
          ))}

          <section className="hk-panel">
            <h2>{t("biz.contact")}</h2>
            <dl className="hk-dl">
              {b.phone ? (
                <>
                  <dt>{t("biz.phone")}</dt>
                  <dd>
                    <a className="hk-ltr hk-textlink" href={`tel:${b.phone.replace(/[^+\d]/g, "")}`}>
                      {b.phone}
                    </a>
                  </dd>
                </>
              ) : null}
              {b.email ? (
                <>
                  <dt>{t("biz.email")}</dt>
                  <dd>
                    <a className="hk-ltr hk-textlink" href={`mailto:${b.email}`}>
                      {b.email}
                    </a>
                  </dd>
                </>
              ) : null}
              {b.website ? (
                <>
                  <dt>{t("biz.website")}</dt>
                  <dd>
                    <a className="hk-ltr hk-textlink" href={b.website} target="_blank" rel="noopener noreferrer nofollow">
                      {b.website.replace(/^https:\/\/(www\.)?/, "").replace(/\/$/, "")}
                    </a>
                  </dd>
                </>
              ) : null}
              {Object.entries(b.social).map(([k, url]) => (
                <Fragment key={k}>
                  <dt>{t(`biz.social.${k}`)}</dt>
                  <dd>
                    <a className="hk-ltr hk-textlink" href={url} target="_blank" rel="noopener noreferrer nofollow">
                      {url.replace(/^https:\/\/(www\.)?/, "").replace(/\/$/, "")}
                    </a>
                  </dd>
                </Fragment>
              ))}
              {b.languages.length ? (
                <>
                  <dt>{t("biz.languages")}</dt>
                  <dd>{b.languages.map((x) => languageName(x, locale)).join(t("common.listSep"))}</dd>
                </>
              ) : null}
              {b.service_areas.length ? (
                <>
                  <dt>{t("biz.serviceAreas")}</dt>
                  <dd>{b.service_areas.map((x) => localName(x, locale)).join(t("common.listSep"))}</dd>
                </>
              ) : null}
            </dl>
          </section>

          {!b.claimed ? <ClaimPanel slug={b.slug} businessId={b.id} name={b.name} /> : null}
          <ReportInfo id={b.id} />
        </aside>
      </div>
    </article>
  );
}
