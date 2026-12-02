import Link from "next/link";

import { type Locale } from "@/i18n/config";
import { type T } from "@/i18n/translate";
import { type SearchResponse } from "@/lib/api";
import { serverTry } from "@/lib/server-api";

import { ResultRow } from "./discovery";
import { Badge, Icon, SectionHead, type ArchTone, type IconName } from "./ui";

const LISTINGS: { kind: string; key: string; tone: ArchTone; icon: IconName }[] = [
  { kind: "business", key: "businesses", tone: "firuzeh", icon: "store" },
  { kind: "event", key: "events", tone: "brand", icon: "calendar" },
];

/** Businesses and events in one country or city: real published items from search, or an honest empty state (the
 *  kinds arrive with Phases 3 and 4). */
export async function PlaceListings({ locale, t, query, where, eventsHref }: { locale: Locale; t: T; query: URLSearchParams; where: string; eventsHref?: string }) {
  const blocks = await Promise.all(
    LISTINGS.map(async (l) => {
      const q = new URLSearchParams(query);
      q.set("kind", l.kind);
      q.set("size", "6");
      q.set("sort", l.kind === "event" ? "date" : "newest");
      q.set("locale", locale);
      const res = await serverTry<SearchResponse>(`/search?${q}`, 0);
      return { ...l, available: !!res.data?.kinds.includes(l.kind), items: res.data?.results ?? [], total: res.data?.total ?? 0, more: q };
    }),
  );
  return (
    <>
      {blocks.map((b) => {
        const more = new URLSearchParams(b.more);
        for (const k of ["size", "sort", "locale"]) more.delete(k);
        return (
          <section key={b.kind} className="hk-home-section hk-place-section" aria-labelledby={`place-${b.key}`}>
            <SectionHead
              title={<span id={`place-${b.key}`}>{t(`place.${b.key}.title`)}</span>}
              eyebrow={t("home.in", { place: where })}
              action={b.kind === "event" && eventsHref && b.items.length ? t("place.seeAll") : b.total > b.items.length ? t("place.seeAll") : undefined}
              href={b.kind === "event" && eventsHref ? eventsHref : `/${locale}/search?${more}`}
            />
            {b.items.length ? (
              <div className="hk-shelf">
                {b.items.map((it) => (
                  <ResultRow key={it.id} item={it} locale={locale} kindLabel={t(`search.kind.${it.kind}`)} sponsoredLabel={t("search.sponsored")} verifiedLabel={t("search.verified")} />
                ))}
              </div>
            ) : (
              <div className="hk-section-empty">
                <span className={`hk-arch hk-tone-${b.tone}`} aria-hidden="true">
                  <Icon name={b.icon} size={26} />
                </span>
                <div>
                  <strong>{b.available ? t(`place.${b.key}.empty`, { place: where }) : t(`place.${b.key}.soon`)}</strong>
                  <Badge tone="neutral" dot>
                    {b.available ? t("home.nothingYet") : t("home.soon")}
                  </Badge>
                </div>
              </div>
            )}
          </section>
        );
      })}
    </>
  );
}

export function Breadcrumbs({ label, items }: { label: string; items: { href?: string; label: string }[] }) {
  return (
    <nav className="hk-crumbs" aria-label={label}>
      <ol>
        {items.map((it, i) => (
          <li key={i}>
            {it.href ? <Link href={it.href}>{it.label}</Link> : <span aria-current="page">{it.label}</span>}
          </li>
        ))}
      </ol>
    </nav>
  );
}
