import type { Metadata } from "next";
import { cookies } from "next/headers";
import Link from "next/link";
import { notFound } from "next/navigation";

import { categoryIcon } from "@/components/business";
import { ResultRow } from "@/components/discovery";
import { Breadcrumbs } from "@/components/place-sections";
import { Badge, ButtonLink, GirihPattern, Icon, SectionHead } from "@/components/ui";
import { isLocale, type Locale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";
import { type CategoryPage, type SearchResponse } from "@/lib/api";
import { localName } from "@/lib/names";
import { parsePlace, PLACE_COOKIE } from "@/lib/place";
import { resolvePlace, serverGet, serverTry } from "@/lib/server-api";
import { pageMeta } from "@/lib/seo";

export const dynamic = "force-dynamic";
type Params = Promise<{ locale: string; key: string }>;

async function load(key: string) {
  if (!/^[a-z0-9][a-z0-9-]{0,62}[a-z0-9]$/.test(key)) return null;
  return serverGet<CategoryPage>(`/directory/categories/${key}`, 0).catch(() => null);
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { locale: l, key } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const c = await load(key);
  if (!c) return { title: t("dir.notFound"), robots: { index: false } };
  const name = localName(c, locale);
  const desc = (locale === "fa" ? c.description_fa || c.description_en : c.description_en || c.description_fa) || t("dir.category.metaDescription", { category: name });
  return pageMeta(locale, `/businesses/category/${c.key}`, t("dir.category.metaTitle", { category: name }), desc);
}

/* A category (or subcategory) in the visitor's place: its subcategories and the businesses in it. The full search,
   with every filter, is one click away. */
export default async function Category({ params }: { params: Params }) {
  const { locale: l, key } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const c = await load(key);
  if (!c) notFound();
  const place = await resolvePlace(parsePlace((await cookies()).get(PLACE_COOKIE)?.value));
  const where = place ? localName(place.city ?? place.country, locale) : null;
  const q = new URLSearchParams({ kind: "business", category: c.key, size: "20", sort: "relevance", locale });
  if (place) q.set("country", place.country.code);
  if (place?.city) q.set("city", place.city.id);
  const res = await serverTry<SearchResponse>(`/search?${q}`, 0);
  const all = new URLSearchParams({ kind: "business", category: c.key });
  if (place) all.set("country", place.country.code);
  if (place?.city) all.set("city", place.city.id);
  const name = localName(c, locale);
  const desc = locale === "fa" ? c.description_fa || c.description_en : c.description_en || c.description_fa;

  return (
    <>
      <section className="hk-place-hero">
        <GirihPattern opacity={0.1} />
        <div className="hk-wrap">
          <Breadcrumbs
            label={t("place.breadcrumbs")}
            items={[
              { href: `/${locale}`, label: t("chrome.home") },
              { href: `/${locale}/businesses`, label: t("dir.title") },
              ...(c.parent ? [{ href: `/${locale}/businesses/category/${c.parent.key}`, label: localName(c.parent, locale) }] : []),
              { label: name },
            ]}
          />
          <span className="hk-place-eyebrow">{where ? t("home.in", { place: where }) : t("home.everywhere")}</span>
          <h1 className="hk-display">
            <Icon name={categoryIcon(c.icon)} size={34} /> {name}
          </h1>
          {desc ? <p>{desc}</p> : null}
          {c.children.length ? (
            <ul className="hk-city-chips" aria-label={t("dir.subcategories")}>
              {c.children.map((x) => (
                <li key={x.id}>
                  <Link className="hk-chip" href={`/${locale}/businesses/category/${x.key}`}>
                    {localName(x, locale)}
                  </Link>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      </section>
      <section className="hk-wrap hk-home-section" aria-labelledby="cat-results">
        <SectionHead
          title={<span id="cat-results">{t("dir.category.results", { category: name })}</span>}
          eyebrow={res.data ? t("search.count", { count: res.data.total }) : undefined}
          action={t("dir.allFilters")}
          href={`/${locale}/search?${all}`}
        />
        {res.data?.results.length ? (
          <div className="hk-result-list" style={{ marginTop: 20 }}>
            {res.data.results.map((it) => (
              <ResultRow key={it.id} item={it} locale={locale} kindLabel={t("search.kind.business")} sponsoredLabel={t("search.sponsored")} verifiedLabel={t("search.verified")} />
            ))}
          </div>
        ) : (
          <div className="hk-section-empty">
            <span className="hk-arch hk-tone-firuzeh" aria-hidden="true">
              <Icon name="store" size={26} />
            </span>
            <div>
              <strong>{where ? t("dir.category.emptyIn", { place: where }) : t("dir.category.empty")}</strong>
              <Badge tone="neutral" dot>
                {t("home.nothingYet")}
              </Badge>
              <ButtonLink href={`/${locale}/account/businesses/new`} variant="secondary" size="sm" icon="plus">
                {t("home.section.register_business.cta")}
              </ButtonLink>
            </div>
          </div>
        )}
      </section>
    </>
  );
}
