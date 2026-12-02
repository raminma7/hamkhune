import type { Metadata } from "next";
import { cookies } from "next/headers";
import Link from "next/link";
import { notFound } from "next/navigation";

import { SearchBox } from "@/components/discovery";
import { EventTile } from "@/components/events";
import { Breadcrumbs } from "@/components/place-sections";
import { Badge, ButtonLink, GirihPattern, Icon, SectionHead } from "@/components/ui";
import { isLocale, SESSION_COOKIE, type Locale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";
import { type EventCategory, type EventCollection, type SearchResponse } from "@/lib/api";
import { categoryIcon } from "@/lib/biz";
import { localName } from "@/lib/names";
import { parsePlace, PLACE_COOKIE } from "@/lib/place";
import { resolvePlace, serverTry } from "@/lib/server-api";
import { pageMeta } from "@/lib/seo";

export const dynamic = "force-dynamic";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale: l } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  return pageMeta(locale, "/events", t("events.metaTitle"), t("events.metaDescription"));
}

/* The events front door: the seasonal collections administrators run now, categories, upcoming events in the
   visitor's place (each in its own city's time), the calendar, and "Publish an event". Only real published events. */
export default async function Events({ params }: { params: Promise<{ locale: string }> }) {
  const { locale: l } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const jar = await cookies();
  const signedIn = jar.has(SESSION_COOKIE);
  const cats = await serverTry<{ items: EventCategory[] }>("/events/categories", 0);
  if (!cats.data && !cats.failed) notFound(); // events are switched off
  const cols = await serverTry<{ items: EventCollection[] }>("/events/collections", 0);
  const place = await resolvePlace(parsePlace(jar.get(PLACE_COOKIE)?.value));
  const q = new URLSearchParams({ kind: "event", size: "12", sort: "date", locale });
  if (place) q.set("country", place.country.code);
  if (place?.city) q.set("city", place.city.id);
  const upcoming = await serverTry<SearchResponse>(`/search?${q}`, 0);
  const where = place ? localName(place.city ?? place.country, locale) : null;
  const more = new URLSearchParams({ kind: "event", sort: "date" });
  if (place) more.set("country", place.country.code);
  if (place?.city) more.set("city", place.city.id);
  const calendar = new URLSearchParams();
  if (place) calendar.set("country", place.country.code);
  if (place?.city) calendar.set("city", place.city.id);
  const publish = `/${locale}/account/organizers`;

  return (
    <>
      <section className="hk-place-hero">
        <GirihPattern opacity={0.1} />
        <div className="hk-wrap">
          <Breadcrumbs label={t("place.breadcrumbs")} items={[{ href: `/${locale}`, label: t("chrome.home") }, { label: t("events.title") }]} />
          <span className="hk-place-eyebrow">{where ? t("home.in", { place: where }) : t("home.everywhere")}</span>
          <h1 className="hk-display">{t("events.title")}</h1>
          <p>{t("events.lede")}</p>
          <div className="hk-place-search">
            <SearchBox scope={{ country: place?.country.code ?? null, cityId: place?.city?.id ?? null, label: where }} />
          </div>
          <div className="hk-row">
            <ButtonLink href={`/${locale}/events/calendar${calendar.size ? `?${calendar}` : ""}`} variant="light" icon="calendar">
              {t("events.calendar")}
            </ButtonLink>
          </div>
        </div>
      </section>

      {cols.data?.items.length ? (
        <section className="hk-wrap hk-home-section" aria-labelledby="ev-cols">
          <SectionHead title={<span id="ev-cols">{t("events.collections")}</span>} display />
          <div className="hk-event-grid">
            {cols.data.items.map((c) => (
              <Link key={c.id} href={`/${locale}/events/collections/${c.slug}`} className="hk-collection-band">
                <GirihPattern opacity={0.14} />
                <span className="hk-kicker hk-kicker-zafaran">{t("events.collection")}</span>
                <h3 className="hk-display" style={{ margin: 0 }}>
                  {localName(c, locale)}
                </h3>
                <span className="hk-meta">{t("events.collectionCount", { count: c.events ?? 0, n: new Intl.NumberFormat(locale === "fa" ? "fa-IR" : "en").format(c.events ?? 0) })}</span>
              </Link>
            ))}
          </div>
        </section>
      ) : null}

      <section className="hk-wrap hk-home-section" aria-labelledby="ev-cats">
        <SectionHead title={<span id="ev-cats">{t("events.categories")}</span>} display />
        {cats.data?.items.length ? (
          <ul className="hk-cat-grid">
            {cats.data.items.map((c) => (
              <li key={c.id}>
                <Link className="hk-card hk-cat-card" href={`/${locale}/events/category/${c.key}`}>
                  <span className="hk-arch hk-tone-brand" aria-hidden="true">
                    <Icon name={categoryIcon(c.icon)} size={24} />
                  </span>
                  <span className="hk-cat-main">
                    <span className="hk-card-title">{localName(c, locale)}</span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <div className="hk-section-empty">
            <span className="hk-arch hk-tone-brand" aria-hidden="true">
              <Icon name="sparkle" size={26} />
            </span>
            <div>
              <strong>{t("events.noCategories")}</strong>
              <Badge tone="neutral" dot>
                {t("home.nothingYet")}
              </Badge>
            </div>
          </div>
        )}
      </section>

      <section className="hk-wrap hk-home-section" aria-labelledby="ev-upcoming">
        <SectionHead
          title={<span id="ev-upcoming">{t("home.section.upcoming_events")}</span>}
          eyebrow={where ? t("home.in", { place: where }) : t("home.everywhere")}
          action={upcoming.data && upcoming.data.total > upcoming.data.results.length ? t("place.seeAll") : undefined}
          href={`/${locale}/search?${more}`}
          display
        />
        {upcoming.data?.results.length ? (
          <div className="hk-event-grid">
            {upcoming.data.results.map((it) => (
              <EventTile key={it.id} item={it} />
            ))}
          </div>
        ) : (
          <div className="hk-section-empty">
            <span className="hk-arch hk-tone-brand" aria-hidden="true">
              <Icon name="calendar" size={26} />
            </span>
            <div>
              <strong>{t("home.section.upcoming_events.empty")}</strong>
              <Badge tone="neutral" dot>
                {t("home.nothingYet")}
              </Badge>
            </div>
          </div>
        )}
      </section>

      <section className="hk-wrap hk-home-section" aria-labelledby="ev-publish">
        <div className="hk-band hk-audience hk-audience-brand">
          <span className="hk-arch hk-tone-brand hk-audience-icon" aria-hidden="true">
            <Icon name="ticket" size={28} />
          </span>
          <div className="hk-audience-copy">
            <span className="hk-audience-eyebrow">{t("home.section.publish_event.eyebrow")}</span>
            <h2 id="ev-publish" className="hk-display">
              {t("home.section.publish_event")}
            </h2>
            <p>{t("home.section.publish_event.body")}</p>
          </div>
          <div className="hk-audience-action">
            <ButtonLink href={signedIn ? publish : `/${locale}/sign-up?next=${encodeURIComponent(publish)}`} variant="primary" iconEnd="arrow">
              {t("home.section.publish_event.cta")}
            </ButtonLink>
          </div>
        </div>
      </section>
    </>
  );
}
