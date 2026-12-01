import type { Metadata } from "next";
import { cookies } from "next/headers";
import Link from "next/link";
import { notFound } from "next/navigation";

import { categoryIcon } from "@/components/business";
import { ResultRow, SearchBox } from "@/components/discovery";
import { Breadcrumbs } from "@/components/place-sections";
import { Badge, ButtonLink, GirihPattern, Icon, SectionHead } from "@/components/ui";
import { isLocale, SESSION_COOKIE, type Locale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";
import { type CategoryNode, type SearchResponse } from "@/lib/api";
import { localName } from "@/lib/names";
import { parsePlace, PLACE_COOKIE } from "@/lib/place";
import { resolvePlace, serverTry } from "@/lib/server-api";
import { pageMeta } from "@/lib/seo";

export const dynamic = "force-dynamic";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale: l } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  return pageMeta(locale, "/businesses", t("dir.metaTitle"), t("dir.metaDescription"));
}

/* The directory's front door: categories (administrators' order), the newest businesses in the visitor's place, and
   "List your business". Everything is real published content; nothing is invented. */
export default async function Directory({ params }: { params: Promise<{ locale: string }> }) {
  const { locale: l } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const jar = await cookies();
  const signedIn = jar.has(SESSION_COOKIE);
  const cats = await serverTry<{ items: CategoryNode[] }>("/directory/categories", 0);
  if (!cats.data && !cats.failed) notFound(); // the directory is switched off
  const place = await resolvePlace(parsePlace(jar.get(PLACE_COOKIE)?.value));
  const q = new URLSearchParams({ kind: "business", size: "8", sort: "newest", locale });
  if (place) q.set("country", place.country.code);
  if (place?.city) q.set("city", place.city.id);
  const recent = await serverTry<SearchResponse>(`/search?${q}`, 0);
  const where = place ? localName(place.city ?? place.country, locale) : null;
  const more = new URLSearchParams({ kind: "business" });
  if (place) more.set("country", place.country.code);
  if (place?.city) more.set("city", place.city.id);

  return (
    <>
      <section className="hk-place-hero">
        <GirihPattern opacity={0.1} />
        <div className="hk-wrap">
          <Breadcrumbs label={t("place.breadcrumbs")} items={[{ href: `/${locale}`, label: t("chrome.home") }, { label: t("dir.title") }]} />
          <span className="hk-place-eyebrow">{where ? t("home.in", { place: where }) : t("home.everywhere")}</span>
          <h1 className="hk-display">{t("dir.title")}</h1>
          <p>{t("dir.lede")}</p>
          <div className="hk-place-search">
            <SearchBox scope={{ country: place?.country.code ?? null, cityId: place?.city?.id ?? null, label: where }} />
          </div>
        </div>
      </section>

      <section className="hk-wrap hk-home-section" aria-labelledby="dir-cats">
        <SectionHead title={<span id="dir-cats">{t("dir.categories")}</span>} display />
        {cats.data?.items.length ? (
          <ul className="hk-cat-grid">
            {cats.data.items.map((c) => (
              <li key={c.id}>
                <Link className="hk-card hk-cat-card" href={`/${locale}/businesses/category/${c.key}`}>
                  <span className="hk-arch hk-tone-zafaran" aria-hidden="true">
                    <Icon name={categoryIcon(c.icon)} size={24} />
                  </span>
                  <span className="hk-cat-main">
                    <span className="hk-card-title">{localName(c, locale)}</span>
                    {c.children.length ? <span className="hk-meta">{c.children.slice(0, 3).map((x) => localName(x, locale)).join(t("common.listSep"))}</span> : null}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <div className="hk-section-empty">
            <span className="hk-arch hk-tone-zafaran" aria-hidden="true">
              <Icon name="sparkle" size={26} />
            </span>
            <div>
              <strong>{t("dir.noCategories")}</strong>
              <Badge tone="neutral" dot>
                {t("home.nothingYet")}
              </Badge>
            </div>
          </div>
        )}
      </section>

      <section className="hk-wrap hk-home-section" aria-labelledby="dir-recent">
        <SectionHead
          title={<span id="dir-recent">{t("home.section.recent_businesses")}</span>}
          eyebrow={where ? t("home.in", { place: where }) : t("home.everywhere")}
          action={recent.data && recent.data.total > recent.data.results.length ? t("place.seeAll") : undefined}
          href={`/${locale}/search?${more}`}
          display
        />
        {recent.data?.results.length ? (
          <div className="hk-shelf">
            {recent.data.results.map((it) => (
              <ResultRow key={it.id} item={it} locale={locale} kindLabel={t("search.kind.business")} sponsoredLabel={t("search.sponsored")} verifiedLabel={t("search.verified")} />
            ))}
          </div>
        ) : (
          <div className="hk-section-empty">
            <span className="hk-arch hk-tone-firuzeh" aria-hidden="true">
              <Icon name="store" size={26} />
            </span>
            <div>
              <strong>{t("home.section.recent_businesses.empty")}</strong>
              <Badge tone="neutral" dot>
                {t("home.nothingYet")}
              </Badge>
            </div>
          </div>
        )}
      </section>

      <section className="hk-wrap hk-home-section" aria-labelledby="dir-list">
        <div className="hk-band hk-audience hk-audience-firuzeh">
          <span className="hk-arch hk-tone-firuzeh hk-audience-icon" aria-hidden="true">
            <Icon name="store" size={28} />
          </span>
          <div className="hk-audience-copy">
            <span className="hk-audience-eyebrow">{t("home.section.register_business.eyebrow")}</span>
            <h2 id="dir-list" className="hk-display">
              {t("home.section.register_business")}
            </h2>
            <p>{t("home.section.register_business.body")}</p>
          </div>
          <div className="hk-audience-action">
            <ButtonLink href={signedIn ? `/${locale}/account/businesses/new` : `/${locale}/sign-up?next=${encodeURIComponent(`/${locale}/account/businesses/new`)}`} variant="firuzeh" iconEnd="arrow">
              {t("home.section.register_business.cta")}
            </ButtonLink>
          </div>
        </div>
      </section>
    </>
  );
}
