import type { Metadata } from "next";
import { cookies } from "next/headers";
import { notFound } from "next/navigation";

import { EventTile } from "@/components/events";
import { Breadcrumbs } from "@/components/place-sections";
import { Badge, ButtonLink, GirihPattern, Icon, SectionHead } from "@/components/ui";
import { isLocale, type Locale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";
import { type EventCategory, type SearchResponse } from "@/lib/api";
import { localName } from "@/lib/names";
import { parsePlace, PLACE_COOKIE } from "@/lib/place";
import { resolvePlace, serverGet, serverTry } from "@/lib/server-api";
import { pageMeta } from "@/lib/seo";

export const dynamic = "force-dynamic";
type Params = Promise<{ locale: string; key: string }>;

async function load(key: string) {
  if (!/^[a-z0-9-]{1,64}$/.test(key)) return null;
  return serverGet<EventCategory>(`/events/categories/${key}`, 0).catch(() => null);
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { locale: l, key } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const c = await load(key);
  if (!c) return { title: t("event.notFound"), robots: { index: false } };
  return pageMeta(locale, `/events/category/${c.key}`, t("events.categoryTitle", { name: localName(c, locale) }), (locale === "fa" ? c.description_fa : c.description_en) || t("events.metaDescription"));
}

/* Upcoming events of one category, in the visitor's place (or everywhere). */
export default async function EventCategoryPage({ params }: { params: Params }) {
  const { locale: l, key } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const c = await load(key);
  if (!c) notFound();
  const jar = await cookies();
  const place = await resolvePlace(parsePlace(jar.get(PLACE_COOKIE)?.value));
  const q = new URLSearchParams({ kind: "event", category: c.key, size: "24", sort: "date", locale });
  if (place) q.set("country", place.country.code);
  if (place?.city) q.set("city", place.city.id);
  const res = await serverTry<SearchResponse>(`/search?${q}`, 0);
  const where = place ? localName(place.city ?? place.country, locale) : null;
  const more = new URLSearchParams(q);
  for (const k of ["size", "locale"]) more.delete(k);
  return (
    <>
      <section className="hk-place-hero">
        <GirihPattern opacity={0.1} />
        <div className="hk-wrap">
          <Breadcrumbs
            label={t("place.breadcrumbs")}
            items={[{ href: `/${locale}`, label: t("chrome.home") }, { href: `/${locale}/events`, label: t("events.title") }, { label: localName(c, locale) }]}
          />
          <span className="hk-place-eyebrow">{where ? t("home.in", { place: where }) : t("home.everywhere")}</span>
          <h1 className="hk-display">{localName(c, locale)}</h1>
          {(locale === "fa" ? c.description_fa : c.description_en) ? <p>{locale === "fa" ? c.description_fa : c.description_en}</p> : null}
          <div className="hk-row">
            <ButtonLink href={`/${locale}/events/calendar?category=${c.key}`} variant="light" icon="calendar">
              {t("events.calendar")}
            </ButtonLink>
          </div>
        </div>
      </section>
      <section className="hk-wrap hk-home-section" aria-labelledby="cat-events">
        <SectionHead
          title={<span id="cat-events">{t("home.section.upcoming_events")}</span>}
          action={res.data && res.data.total > res.data.results.length ? t("place.seeAll") : undefined}
          href={`/${locale}/search?${more}`}
        />
        {res.data?.results.length ? (
          <div className="hk-event-grid">
            {res.data.results.map((it) => (
              <EventTile key={it.id} item={it} />
            ))}
          </div>
        ) : (
          <div className="hk-section-empty">
            <span className="hk-arch hk-tone-brand" aria-hidden="true">
              <Icon name="calendar" size={26} />
            </span>
            <div>
              <strong>{t("events.categoryEmpty")}</strong>
              <Badge tone="neutral" dot>
                {t("home.nothingYet")}
              </Badge>
            </div>
          </div>
        )}
      </section>
    </>
  );
}
