import type { Metadata } from "next";
import Link from "next/link";

import { Breadcrumbs } from "@/components/place-sections";
import { Alert, Empty } from "@/components/states";
import { Icon, SectionHead } from "@/components/ui";
import { isLocale, type Locale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";
import { type PublicCountry } from "@/lib/api";
import { localName } from "@/lib/names";
import { serverTry } from "@/lib/server-api";
import { pageMeta } from "@/lib/seo";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale: l } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  return pageMeta(locale, "/places", t("places.title"), t("places.metaDescription"));
}

/* Every country the platform is open in (administrators enable them); each leads to its cities. */
export default async function Places({ params }: { params: Promise<{ locale: string }> }) {
  const { locale: l } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const res = await serverTry<PublicCountry[]>("/geo/countries", 0);
  const countries = res.data ?? [];
  return (
    <div className="hk-wrap hk-home-section">
      <Breadcrumbs label={t("place.breadcrumbs")} items={[{ href: `/${locale}`, label: t("chrome.home") }, { label: t("places.title") }]} />
      <SectionHead as="h1" title={t("places.title")} eyebrow={t("places.eyebrow")} display />
      <p className="hk-lede hk-muted">{t("places.lede")}</p>
      {res.failed ? <Alert tone="danger">{t("errors.server")}</Alert> : null}
      {countries.length ? (
        <ul className="hk-place-grid">
          {countries.map((c) => (
            <li key={c.code}>
              <Link className="hk-card hk-place-card" href={`/${locale}/places/${c.code.toLowerCase()}`}>
                <span className="hk-arch hk-tone-lajvard" aria-hidden="true">
                  <Icon name="globe" size={24} />
                </span>
                <span className="hk-card-title">{localName(c, locale)}</span>
                <Icon name="chevron" size={18} className="hk-bizrow-go" />
              </Link>
            </li>
          ))}
        </ul>
      ) : !res.failed ? (
        <Empty title={t("places.empty")} tone="lajvard">
          <p>{t("places.emptyBody")}</p>
        </Empty>
      ) : null}
    </div>
  );
}
