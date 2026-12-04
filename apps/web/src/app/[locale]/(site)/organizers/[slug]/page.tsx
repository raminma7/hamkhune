import type { Metadata } from "next";
import { cookies } from "next/headers";
import Link from "next/link";
import { notFound } from "next/navigation";

import { EventSummaryRow, FollowButton, ReportLink, TrackEventView } from "@/components/events";
import { Breadcrumbs } from "@/components/place-sections";
import { ArchImage, Badge, GirihPattern, Icon, SectionHead } from "@/components/ui";
import { isLocale, SESSION_COOKIE, type Locale } from "@/i18n/config";
import { formatNumber } from "@/i18n/format";
import { makeT } from "@/i18n/translate";
import { RecordView } from "@/components/engagement";
import { type PublicOrganizer } from "@/lib/api";
import { languageName } from "@/lib/hours";
import { serverGet } from "@/lib/server-api";
import { pageMeta, SITE_URL } from "@/lib/seo";

export const dynamic = "force-dynamic";
type Params = Promise<{ locale: string; slug: string }>;

async function load(slug: string) {
  if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug)) return null;
  return serverGet<PublicOrganizer>(`/organizers/${slug}`, 0).catch(() => null);
}

function pick(locale: Locale, en: string, fa: string): { text: string; lang: Locale } {
  if (locale === "fa") return fa ? { text: fa, lang: "fa" } : { text: en, lang: "en" };
  return en ? { text: en, lang: "en" } : { text: fa, lang: "fa" };
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { locale: l, slug } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const o = await load(slug);
  if (!o) return { title: t("organizer.notFound"), robots: { index: false } };
  const desc = pick(locale, o.description_en, o.description_fa).text.slice(0, 160) || t("organizer.metaDescription", { name: o.name });
  return pageMeta(locale, `/organizers/${o.slug}`, t("organizer.metaTitle", { name: o.name }), desc);
}

/* An organizer's public profile: name, verification, followers and Follow, about, contact and links, then upcoming
   and previous events (past events stay here, archived, never deleted). */
export default async function OrganizerPage({ params }: { params: Params }) {
  const { locale: l, slug } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const signedIn = (await cookies()).has(SESSION_COOKIE);
  const t = makeT(locale);
  const o = await load(slug);
  if (!o) notFound();
  const about = pick(locale, o.description_en, o.description_fa);
  const links = [o.website, ...Object.values(o.social)].filter(Boolean);
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "Organization",
    name: o.name,
    alternateName: o.name_alt || undefined,
    description: about.text || undefined,
    url: `${SITE_URL}/${locale}/organizers/${o.slug}`,
    logo: o.logo ? `${SITE_URL}${o.logo.url}` : undefined,
    email: o.email || undefined,
    telephone: o.phone || undefined,
    sameAs: links.length ? links : undefined,
  };
  return (
    <article>
      <TrackEventView id={o.id} kind="organizer" />
      {signedIn ? <RecordView kind="organizer" id={o.id} /> : null}
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <section className="hk-org-hero">
        <GirihPattern opacity={0.1} />
        <div className="hk-wrap">
          <Breadcrumbs label={t("place.breadcrumbs")} items={[{ href: `/${locale}`, label: t("chrome.home") }, { href: `/${locale}/events`, label: t("events.title") }, { label: o.name }]} />
          <div className="hk-org-hero-in">
            <span className="hk-org-logo">
              <ArchImage tone="zafaran" height={112} src={o.logo?.url} alt="" label={<Icon name="user" size={32} />} />
            </span>
            <div>
              <span className="hk-place-eyebrow">{t("search.kind.organizer")}</span>
              <h1 className="hk-display">
                <bdi>{o.name}</bdi>
              </h1>
              {o.name_alt ? (
                <p className="hk-biz-alt" style={{ margin: 0 }}>
                  <bdi>{o.name_alt}</bdi>
                </p>
              ) : null}
              <div className="hk-badges">
                {o.verification === "verified" ? (
                  <Badge tone="firuzeh" icon="check">
                    {t("search.verified")}
                  </Badge>
                ) : null}
                <Badge tone="night">{t("organizer.followersCount", { count: o.followers, n: formatNumber(o.followers, locale) })}</Badge>
                <Badge tone="night">{t("organizer.upcomingCount", { count: o.upcoming, n: formatNumber(o.upcoming, locale) })}</Badge>
              </div>
            </div>
            <FollowButton id={o.id} slug={o.slug} />
          </div>
        </div>
      </section>

      <div className="hk-wrap hk-biz-layout">
        <div className="hk-biz-main">
          {about.text ? (
            <section className="hk-biz-section" aria-labelledby="org-about">
              <SectionHead title={<span id="org-about">{t("organizer.about")}</span>} />
              <p className="hk-event-text" lang={about.lang} dir="auto">
                {about.text}
              </p>
            </section>
          ) : null}
          <section className="hk-biz-section" aria-labelledby="org-upcoming">
            <SectionHead title={<span id="org-upcoming">{t("organizer.upcoming")}</span>} />
            {o.upcoming_events?.items.length ? (
              <div className="hk-shelf">
                {o.upcoming_events.items.map((e) => (
                  <EventSummaryRow key={e.id} e={e} />
                ))}
              </div>
            ) : (
              <p className="hk-muted">{t("organizer.noUpcoming")}</p>
            )}
          </section>
          <section className="hk-biz-section" aria-labelledby="org-past">
            <SectionHead title={<span id="org-past">{t("organizer.previous")}</span>} />
            {o.past_events?.items.length ? (
              <div className="hk-shelf">
                {o.past_events.items.map((e) => (
                  <EventSummaryRow key={e.id} e={e} />
                ))}
              </div>
            ) : (
              <p className="hk-muted">{t("organizer.noPrevious")}</p>
            )}
          </section>
          <ReportLink type="organizer" id={o.id} />
        </div>
        <aside className="hk-biz-side">
          <section className="hk-biz-section" aria-labelledby="org-contact">
            <h2 id="org-contact" className="hk-shead-title">
              {t("event.contact")}
            </h2>
            <ul className="hk-biz-contact" style={{ listStyle: "none", padding: 0, margin: 0, display: "flex", flexDirection: "column", gap: 8 }}>
              {o.phone ? (
                <li>
                  <a className="hk-textlink hk-ltr" href={`tel:${o.phone.replace(/[^+\d]/g, "")}`}>
                    {o.phone}
                  </a>
                </li>
              ) : null}
              {o.email ? (
                <li>
                  <a className="hk-textlink hk-ltr" href={`mailto:${o.email}`}>
                    {o.email}
                  </a>
                </li>
              ) : null}
              {o.website ? (
                <li>
                  <a className="hk-textlink hk-ltr" href={o.website} target="_blank" rel="noopener noreferrer nofollow">
                    {o.website.replace(/^https:\/\//, "")}
                  </a>
                </li>
              ) : null}
              {Object.entries(o.social).map(([k, v]) => (
                <li key={k}>
                  <a className="hk-textlink" href={v} target="_blank" rel="noopener noreferrer nofollow">
                    {t(`biz.social.${k}`)}
                  </a>
                </li>
              ))}
            </ul>
            {o.languages.length ? <p className="hk-small hk-muted">{o.languages.map((x) => languageName(x, locale)).join(t("common.listSep"))}</p> : null}
            {o.business ? (
              <Link className="hk-btn hk-btn-ghost hk-btn-sm" href={`/${locale}/businesses/${o.business.slug}`}>
                <Icon name="store" size={16} />
                <span>
                  <bdi>{o.business.name}</bdi>
                </span>
              </Link>
            ) : null}
          </section>
        </aside>
      </div>
    </article>
  );
}
