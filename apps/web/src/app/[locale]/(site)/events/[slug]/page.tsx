import type { Metadata } from "next";
import { cookies } from "next/headers";
import Link from "next/link";
import { notFound } from "next/navigation";

import { EventActions, EventTile, EventWhen, FollowButton, ReportLink, TicketLinks, TrackEventView } from "@/components/events";
import { EventTicketBox } from "@/components/tickets";
import { Breadcrumbs } from "@/components/place-sections";
import { ArchImage, Badge, GirihPattern, Icon, SectionHead, TicketTier } from "@/components/ui";
import { isLocale, SESSION_COOKIE, type Locale } from "@/i18n/config";
import { formatEventDate, formatEventTime, formatMoney, formatNumber } from "@/i18n/format";
import { makeT } from "@/i18n/translate";
import { RecordView } from "@/components/engagement";
import { type PublicEvent, type SearchItem } from "@/lib/api";
import { categoryIcon } from "@/lib/biz";
import { languageName } from "@/lib/hours";
import { serverGet, serverTry } from "@/lib/server-api";
import { pageMeta, SITE_URL } from "@/lib/seo";

export const dynamic = "force-dynamic";
type Params = Promise<{ locale: string; slug: string }>;

async function load(slug: string) {
  if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug)) return null;
  return serverGet<PublicEvent>(`/events/${slug}`, 0).catch(() => null);
}

function pick(locale: Locale, en: string, fa: string): { text: string; lang: Locale } {
  if (locale === "fa") return fa ? { text: fa, lang: "fa" } : { text: en, lang: "en" };
  return en ? { text: en, lang: "en" } : { text: fa, lang: "fa" };
}

function cityOf(e: PublicEvent, locale: Locale): string {
  if (!e.place) return "";
  return locale === "fa" ? e.place.city_fa || e.place.city_en : e.place.city_en || e.place.city_fa;
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { locale: l, slug } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const e = await load(slug);
  if (!e) return { title: t("event.notFound"), robots: { index: false } };
  const city = cityOf(e, locale);
  const when = e.starts_at ? formatEventDate(e.starts_at, e.timezone, locale) : "";
  const desc = pick(locale, e.description_en, e.description_fa).text.slice(0, 160) || t("event.metaDescription", { title: e.title, place: city, when });
  const meta = pageMeta(locale, `/events/${e.slug}`, city ? t("event.metaTitle", { title: e.title, place: city }) : e.title, desc);
  return {
    ...meta,
    ...(e.phase === "past" ? { robots: { index: false } } : {}),
    openGraph: { ...meta.openGraph, ...(e.cover ? { images: [{ url: e.cover.url }] } : {}) },
  };
}

const LD_STATUS: Record<string, string> = {
  scheduled: "https://schema.org/EventScheduled",
  rescheduled: "https://schema.org/EventRescheduled",
  postponed: "https://schema.org/EventPostponed",
  cancelled: "https://schema.org/EventCancelled",
};

/* An event's public page (WebEvent of the design system): night hero with the arched poster, both calendars in
   Persian, the time in the venue's own timezone, the date status in words, details, performers, venue and organizer;
   the side panel holds the native ticket box when the organizer sells here (Phase 7), otherwise the organizer's own
   prices (shown as entered); external ticket links either way. */
export default async function EventPage({ params }: { params: Params }) {
  const { locale: l, slug } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const signedIn = (await cookies()).has(SESSION_COOKIE);
  const t = makeT(locale);
  const e = await load(slug);
  if (!e) notFound();
  const related = await serverTry<{ items: SearchItem[] }>(`/events/${e.slug}/related`, 0);
  const about = pick(locale, e.description_en, e.description_fa);
  const city = cityOf(e, locale);
  const cat = e.category;
  const past = e.phase === "past";
  const mapsQuery = [e.venue_name, e.address, e.place?.city_en, e.place?.country_en].filter(Boolean).join(", ");
  const status = e.schedule_status;
  const note = pick(locale, e.status_note_en, e.status_note_fa);
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "Event",
    name: e.title,
    alternateName: e.title_alt || undefined,
    description: about.text || undefined,
    url: `${SITE_URL}/${locale}/events/${e.slug}`,
    startDate: e.starts_at ?? undefined,
    endDate: e.ends_at ?? undefined,
    eventStatus: LD_STATUS[status],
    previousStartDate: status === "rescheduled" && e.previous_starts_at ? e.previous_starts_at : undefined,
    eventAttendanceMode: "https://schema.org/OfflineEventAttendanceMode",
    image: e.cover ? `${SITE_URL}${e.cover.url}` : undefined,
    isAccessibleForFree: e.is_free || undefined,
    location: {
      "@type": "Place",
      name: e.venue_name || undefined,
      address: { "@type": "PostalAddress", streetAddress: e.address || undefined, addressLocality: e.place?.city_en, addressCountry: e.place?.country_code ?? undefined },
      geo: e.latitude != null ? { "@type": "GeoCoordinates", latitude: e.latitude, longitude: e.longitude } : undefined,
    },
    organizer: { "@type": "Organization", name: e.organizer.name, url: `${SITE_URL}/${locale}/organizers/${e.organizer.slug}` },
    performer: e.performers.length ? e.performers.map((p) => ({ "@type": "PerformingGroup", name: p.name })) : undefined,
    offers: e.prices.length
      ? e.prices.map((p) => ({ "@type": "Offer", price: p.amount, priceCurrency: p.currency, url: e.ticket_links[0]?.url }))
      : undefined,
  };
  const facts: { label: string; value: string; lang?: Locale }[] = [];
  if (e.age_min != null || e.age_note_en || e.age_note_fa) {
    const n = pick(locale, e.age_note_en, e.age_note_fa).text;
    facts.push({ label: t("event.age"), value: [e.age_min != null ? t("event.ageMin", { n: formatNumber(e.age_min, locale) }) : "", n].filter(Boolean).join(" · ") });
  }
  if (e.capacity) facts.push({ label: t("event.capacity"), value: t("event.capacityValue", { n: formatNumber(e.capacity, locale) }) });
  if (e.languages.length) facts.push({ label: t("event.languages"), value: e.languages.map((x) => languageName(x, locale)).join(t("common.listSep")) });
  const access = pick(locale, e.accessibility_en, e.accessibility_fa);
  if (access.text) facts.push({ label: t("event.accessibility"), value: access.text, lang: access.lang });
  const policy = pick(locale, e.cancellation_policy_en, e.cancellation_policy_fa);

  return (
    <article className="hk-event-page">
      {!e.preview ? <TrackEventView id={e.id} /> : null}
      {signedIn && !e.preview ? <RecordView kind="event" id={e.id} /> : null}
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <section className="hk-event-hero">
        <GirihPattern opacity={0.1} size={56} />
        <div className="hk-wrap">
          <Breadcrumbs
            label={t("place.breadcrumbs")}
            items={[
              { href: `/${locale}`, label: t("chrome.home") },
              { href: `/${locale}/events`, label: t("events.title") },
              ...(cat ? [{ href: `/${locale}/events/category/${cat.key}`, label: locale === "fa" ? cat.name_fa : cat.name_en }] : []),
              { label: e.title },
            ]}
          />
          <div className="hk-event-hero-in">
            <ArchImage tone="zafaran" height={420} src={e.cover?.url} alt={e.cover ? pick(locale, e.cover.alt_en, e.cover.alt_fa).text : ""} label={<Icon name={categoryIcon(cat?.icon)} size={40} />} />
            <div className="hk-event-head">
              <div className="hk-badges">
                {cat ? <Badge tone="zafaran" icon={categoryIcon(cat.icon)}>{locale === "fa" ? cat.name_fa : cat.name_en}</Badge> : null}
                {e.collections.map((c) => (
                  <Badge key={c.id} tone="night">
                    {locale === "fa" ? c.name_fa : c.name_en}
                  </Badge>
                ))}
                {e.lifecycle === "ongoing" && status !== "cancelled" && status !== "postponed" ? (
                  <Badge tone="firuzeh" dot>
                    {t("event.lifecycle.ongoing")}
                  </Badge>
                ) : null}
                {past ? <Badge tone="neutral">{t("event.phase.past")}</Badge> : status !== "scheduled" ? <Badge tone={status === "cancelled" ? "danger" : "zafaran"} dot>{t(`event.schedule.${status}`)}</Badge> : null}
              </div>
              <h1 className="hk-display">
                <bdi>{e.title}</bdi>
              </h1>
              {e.title_alt ? (
                <p className="hk-biz-alt" style={{ margin: 0 }}>
                  <bdi>{e.title_alt}</bdi>
                </p>
              ) : null}
              <div className="hk-event-facts">
                {e.starts_at ? <EventWhen starts={e.starts_at} ends={e.ends_at} tz={e.timezone} /> : null}
                {e.venue_name || city ? (
                  <span>
                    <Icon name="pin" size={20} />
                    <b>
                      <bdi>{[e.venue_name, city].filter(Boolean).join(locale === "fa" ? "، " : ", ")}</bdi>
                    </b>
                  </span>
                ) : null}
              </div>
              {!e.preview ? <EventActions id={e.id} slug={e.slug} title={e.title} /> : null}
            </div>
          </div>
        </div>
      </section>

      <div className="hk-wrap hk-event-layout">
        <div className="hk-event-main">
          {e.preview ? (
            <div className="hk-event-banner" role="status">
              <Icon name="eye" />
              <div>
                <b>{t("event.preview")}</b>
              </div>
            </div>
          ) : null}
          {past || status !== "scheduled" ? (
            <div className={`hk-event-banner is-${past ? "past" : status}`} role="status">
              <Icon name={past ? "clock" : status === "cancelled" ? "x" : "calendar"} />
              <div>
                <b>{past ? t("event.endedBanner") : t(`event.banner.${status}`)}</b>
                {!past && status === "rescheduled" && e.previous_starts_at ? (
                  <span>{t("event.previousDate", { date: `${formatEventDate(e.previous_starts_at, e.timezone, locale)} · ${formatEventTime(e.previous_starts_at, e.timezone, locale)}` })}</span>
                ) : null}
                {note.text ? (
                  <span lang={note.lang} dir="auto">
                    {note.text}
                  </span>
                ) : null}
              </div>
            </div>
          ) : null}

          <section aria-labelledby="ev-about">
            <SectionHead title={<span id="ev-about">{t("event.about")}</span>} />
            {about.text ? (
              <p className="hk-event-text" lang={about.lang} dir="auto">
                {about.text}
              </p>
            ) : null}
            {facts.length ? (
              <dl className="hk-facts" style={{ marginTop: 16 }}>
                {facts.map((f) => (
                  <div key={f.label}>
                    <dt>{f.label}</dt>
                    <dd lang={f.lang} dir={f.lang ? "auto" : undefined}>
                      {f.value}
                    </dd>
                  </div>
                ))}
              </dl>
            ) : null}
          </section>

          {e.performers.length ? (
            <section aria-labelledby="ev-perf">
              <SectionHead title={<span id="ev-perf">{t("event.performers")}</span>} />
              <ul className="hk-performers">
                {e.performers.map((p) => (
                  <li key={p.id}>
                    <span className="hk-avatar hk-tone-brand" style={{ width: 40, height: 40, fontSize: 17 }} aria-hidden="true">
                      {Array.from(p.name)[0]}
                    </span>
                    <span>
                      <b>
                        <bdi>{p.name}</bdi>
                      </b>
                      {pick(locale, p.role_en, p.role_fa).text ? <span className="hk-small hk-muted">{pick(locale, p.role_en, p.role_fa).text}</span> : null}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}

          {e.gallery.length ? (
            <section aria-labelledby="ev-gallery">
              <SectionHead title={<span id="ev-gallery">{t("biz.gallery")}</span>} />
              <ul className="hk-gallery">
                {e.gallery.map((m) => (
                  <li key={m.id}>
                    <ArchImage tone="brand" height={180} src={m.url} alt={pick(locale, m.alt_en, m.alt_fa).text} />
                  </li>
                ))}
              </ul>
            </section>
          ) : null}

          {e.venue_name || e.address ? (
            <section aria-labelledby="ev-venue">
              <SectionHead title={<span id="ev-venue">{t("event.location")}</span>} />
              <div className="hk-event-venue">
                <b>
                  <bdi>{e.venue_name}</bdi>
                </b>
                <span className="hk-ltr">{[e.address, e.place?.city_en, e.place?.country_en].filter(Boolean).join(", ")}</span>
                <span className="hk-row">
                  {mapsQuery ? (
                    <a className="hk-btn hk-btn-secondary hk-btn-sm" href={`https://www.openstreetmap.org/search?query=${encodeURIComponent(mapsQuery)}`} target="_blank" rel="noopener noreferrer">
                      <Icon name="map" size={16} />
                      <span>{t("biz.directions")}</span>
                    </a>
                  ) : null}
                  {e.venue_business ? (
                    <Link className="hk-btn hk-btn-ghost hk-btn-sm" href={`/${locale}/businesses/${e.venue_business.slug}`}>
                      <Icon name="store" size={16} />
                      <span>
                        <bdi>{e.venue_business.name}</bdi>
                      </span>
                    </Link>
                  ) : null}
                </span>
              </div>
            </section>
          ) : null}

          <section className="hk-org-block" aria-label={t("event.organizedBy")}>
            {e.organizer.logo ? (
              <span className="hk-org-logo">
                <ArchImage tone="brand" height={64} src={e.organizer.logo.url} alt="" />
              </span>
            ) : (
              <span className="hk-avatar hk-tone-brand" style={{ width: 56, height: 56, fontSize: 24 }} aria-hidden="true">
                {Array.from(e.organizer.name)[0]}
              </span>
            )}
            <div>
              <span className="hk-small hk-muted">{t("event.organizedBy")}</span>
              <Link className="hk-textlink" href={`/${locale}/organizers/${e.organizer.slug}`}>
                <b>
                  <bdi>{e.organizer.name}</bdi>
                </b>
              </Link>
              <span className="hk-small hk-muted">
                {t("organizer.upcomingCount", { count: e.organizer.upcoming, n: formatNumber(e.organizer.upcoming, locale) })} ·{" "}
                {t("organizer.followersCount", { count: e.organizer.followers, n: formatNumber(e.organizer.followers, locale) })}
              </span>
              {e.organizer.verification === "verified" ? (
                <span>
                  <Badge tone="firuzeh" icon="check">
                    {t("search.verified")}
                  </Badge>
                </span>
              ) : null}
            </div>
            {!e.preview ? <FollowButton id={e.organizer.id} slug={e.organizer.slug} /> : null}
          </section>

          {e.contact_email || e.contact_phone || e.contact_website ? (
            <section aria-labelledby="ev-contact">
              <SectionHead title={<span id="ev-contact">{t("event.contact")}</span>} />
              <ul className="hk-quick" style={{ listStyle: "none", padding: 0 }}>
                {e.contact_phone ? (
                  <li>
                    <a className="hk-quick-a" href={`tel:${e.contact_phone.replace(/[^+\d]/g, "")}`}>
                      <Icon name="phone" size={22} />
                      <span className="hk-ltr">{e.contact_phone}</span>
                    </a>
                  </li>
                ) : null}
                {e.contact_email ? (
                  <li>
                    <a className="hk-quick-a" href={`mailto:${e.contact_email}`}>
                      <Icon name="chat" size={22} />
                      <span className="hk-ltr">{e.contact_email}</span>
                    </a>
                  </li>
                ) : null}
                {e.contact_website ? (
                  <li>
                    <a className="hk-quick-a" href={e.contact_website} target="_blank" rel="noopener noreferrer nofollow">
                      <Icon name="globe" size={22} />
                      {t("biz.website")}
                    </a>
                  </li>
                ) : null}
              </ul>
            </section>
          ) : null}

          <ReportLink type="event" id={e.id} />
        </div>

        <aside className="hk-event-side" aria-labelledby="ev-tickets">
          <div className="hk-row" style={{ justifyContent: "space-between" }}>
            <h2 id="ev-tickets">{t("event.tickets")}</h2>
            {e.prices[0] && !e.ticketing?.native ? <span className="hk-small hk-muted">{t("event.pricesIn", { currency: e.prices[0].currency })}</span> : null}
          </div>
          {e.ticketing?.native ? (
            <EventTicketBox eventId={e.id} />
          ) : (
            <>
              {e.is_free ? (
                <TicketTier name={t("event.free")} desc={t("event.freeDesc")} price={t("event.free")} />
              ) : e.prices.length ? (
                <div className="hk-tier-list">
                  {e.prices.map((p) => (
                    <TicketTier
                      key={p.id}
                      name={pick(locale, p.label_en, p.label_fa).text || t("event.ticket")}
                      desc={pick(locale, p.note_en, p.note_fa).text || undefined}
                      price={formatMoney(p.amount, p.currency, locale, p.minor_units)}
                    />
                  ))}
                  <span className="hk-small hk-muted">{t("event.pricesByOrganizer")}</span>
                </div>
              ) : (
                <span className="hk-small hk-muted">{t("event.noPrices")}</span>
              )}
            </>
          )}
          {past || status === "cancelled" ? null : e.ticket_links.length ? (
            <TicketLinks id={e.id} links={e.ticket_links} />
          ) : null}
          {policy.text ? (
            <details>
              <summary className="hk-small">{t("event.cancellationPolicy")}</summary>
              <p className="hk-small" lang={policy.lang} dir="auto" style={{ whiteSpace: "pre-line" }}>
                {policy.text}
              </p>
            </details>
          ) : null}
        </aside>
      </div>

      {related.data?.items.length ? (
        <section className="hk-wrap hk-home-section" aria-labelledby="ev-related">
          <SectionHead title={<span id="ev-related">{t("event.related")}</span>} display />
          <div className="hk-event-grid">
            {related.data.items.map((it) => (
              <EventTile key={it.id} item={it} />
            ))}
          </div>
        </section>
      ) : null}
    </article>
  );
}
