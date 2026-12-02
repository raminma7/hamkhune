import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { EventTile } from "@/components/events";
import { Breadcrumbs } from "@/components/place-sections";
import { Badge, GirihPattern, Icon } from "@/components/ui";
import { isLocale, type Locale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";
import { type EventCollection } from "@/lib/api";
import { localName } from "@/lib/names";
import { serverGet } from "@/lib/server-api";
import { pageMeta } from "@/lib/seo";

export const dynamic = "force-dynamic";
type Params = Promise<{ locale: string; slug: string }>;

async function load(slug: string) {
  if (!/^[a-z0-9-]{1,80}$/.test(slug)) return null;
  return serverGet<EventCollection>(`/events/collections/${slug}`, 0).catch(() => null);
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { locale: l, slug } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const c = await load(slug);
  if (!c) return { title: t("event.notFound"), robots: { index: false } };
  return pageMeta(locale, `/events/collections/${c.slug}`, t("events.collectionTitle", { name: localName(c, locale) }), (locale === "fa" ? c.description_fa : c.description_en) || t("events.metaDescription"));
}

/* A seasonal collection (Nowruz, Yalda…) as administrators defined it: pinned events first, then by date. */
export default async function CollectionPage({ params }: { params: Params }) {
  const { locale: l, slug } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const c = await load(slug);
  if (!c) notFound();
  const desc = locale === "fa" ? c.description_fa || c.description_en : c.description_en || c.description_fa;
  const pinned = new Set(c.pinned ?? []);
  return (
    <div className="hk-wrap hk-home-section" style={{ display: "flex", flexDirection: "column", gap: 24 }}>
      <Breadcrumbs label={t("place.breadcrumbs")} items={[{ href: `/${locale}`, label: t("chrome.home") }, { href: `/${locale}/events`, label: t("events.title") }, { label: localName(c, locale) }]} />
      <section className="hk-collection-band">
        <GirihPattern opacity={0.14} />
        <span className="hk-kicker hk-kicker-zafaran">{t("events.collection")}</span>
        <h1 className="hk-display">{localName(c, locale)}</h1>
        {desc ? <p style={{ margin: 0 }}>{desc}</p> : null}
      </section>
      {c.items?.length ? (
        <div className="hk-event-grid">
          {c.items.map((it) => (
            <div key={it.id} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              {pinned.has(it.id) ? (
                <span>
                  <Badge tone="neutral" icon="star">
                    {t("events.pinned")}
                  </Badge>
                </span>
              ) : null}
              <EventTile item={it} />
            </div>
          ))}
        </div>
      ) : (
        <div className="hk-section-empty">
          <span className="hk-arch hk-tone-zafaran" aria-hidden="true">
            <Icon name="sparkle" size={26} />
          </span>
          <div>
            <strong>{t("events.collectionEmpty")}</strong>
            <Badge tone="neutral" dot>
              {t("home.nothingYet")}
            </Badge>
          </div>
        </div>
      )}
    </div>
  );
}
