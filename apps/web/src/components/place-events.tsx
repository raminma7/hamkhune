import { EventTile } from "./events";
import { Breadcrumbs } from "./place-sections";
import { Badge, ButtonLink, GirihPattern, Icon } from "./ui";
import { type Locale } from "@/i18n/config";
import { type T } from "@/i18n/translate";
import { type SearchResponse } from "@/lib/api";
import { serverTry } from "@/lib/server-api";

/* Every upcoming public event in one country or city, by date, with pages and a link to the calendar. */
export async function PlaceEvents({
  locale,
  t,
  where,
  country,
  cityId,
  crumbs,
  page,
}: {
  locale: Locale;
  t: T;
  where: string;
  country: string;
  cityId?: string;
  crumbs: { href?: string; label: string }[];
  page: number;
}) {
  const size = 24;
  const q = new URLSearchParams({ kind: "event", country, sort: "date", size: String(size), page: String(page), locale });
  if (cityId) q.set("city", cityId);
  const res = await serverTry<SearchResponse>(`/search?${q}`, 0);
  const cal = new URLSearchParams({ country });
  if (cityId) cal.set("city", cityId);
  const total = res.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / size));
  return (
    <>
      <section className="hk-place-hero">
        <GirihPattern opacity={0.1} />
        <div className="hk-wrap">
          <Breadcrumbs label={t("place.breadcrumbs")} items={crumbs} />
          <span className="hk-place-eyebrow">{t("home.in", { place: where })}</span>
          <h1 className="hk-display">{t("events.inPlace", { place: where })}</h1>
          <div className="hk-row">
            <ButtonLink href={`/${locale}/events/calendar?${cal}`} variant="light" icon="calendar">
              {t("events.calendar")}
            </ButtonLink>
          </div>
        </div>
      </section>
      <section className="hk-wrap hk-home-section">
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
              <strong>{res.data && !res.data.kinds.includes("event") ? t("place.events.soon") : t("place.events.empty", { place: where })}</strong>
              <Badge tone="neutral" dot>
                {res.data && !res.data.kinds.includes("event") ? t("home.soon") : t("home.nothingYet")}
              </Badge>
            </div>
          </div>
        )}
        {pages > 1 ? (
          <nav className="hk-row" aria-label={t("common.pages")} style={{ justifyContent: "center", marginTop: 24 }}>
            {page > 1 ? (
              <ButtonLink href={`?page=${page - 1}`} variant="secondary" icon="back">
                {t("common.previous")}
              </ButtonLink>
            ) : null}
            {page < pages ? (
              <ButtonLink href={`?page=${page + 1}`} variant="secondary" iconEnd="chevron">
                {t("common.next")}
              </ButtonLink>
            ) : null}
          </nav>
        ) : null}
      </section>
    </>
  );
}
