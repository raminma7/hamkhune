"use client";

import Link from "next/link";

import { FeedEntry, type FeedItem } from "@/components/engagement";
import { ResultRow } from "@/components/discovery";
import { Alert, Empty, Loading } from "@/components/states";
import { SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { type SearchItem } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Reco = { items: (SearchItem & { reason: string })[]; signals: number; history: boolean };

/** The member's feed (offers, new events from organizers they follow, announcements, group posts, seasonal
 *  collections) and suggestions with the reason for each. Nothing here is invented: an empty account sees an empty
 *  page with what to do next. */
export default function ForYou() {
  const { t, locale } = useI18n();
  const feed = useData<{ items: FeedItem[] }>("/me/feed");
  const reco = useData<Reco>("/me/recommendations");
  return (
    <>
      <SectionHead as="h1" eyebrow={t("account.title")} title={t("forYou.title")} />
      <p className="hk-muted">{t("forYou.desc")}</p>
      <SectionHead title={t("forYou.feed")} />
      {feed.error ? <Alert tone="danger">{errorText(feed.error, t)}</Alert> : null}
      {feed.loading && !feed.data ? <Loading rows={3} /> : null}
      {feed.data && !feed.data.items.length ? (
        <Empty title={t("forYou.feedEmpty")} tone="brand">
          <p>{t("forYou.feedEmptyHint")}</p>
        </Empty>
      ) : null}
      <div className="hk-result-list">
        {(feed.data?.items ?? []).map((it) => (
          <FeedEntry key={`${it.type}:${it.id}`} item={it} />
        ))}
      </div>
      <SectionHead title={t("forYou.suggestions")} />
      {reco.error ? <Alert tone="danger">{errorText(reco.error, t)}</Alert> : null}
      {reco.loading && !reco.data ? <Loading rows={3} /> : null}
      {reco.data && !reco.data.items.length ? (
        <Empty title={t("forYou.recoEmpty")} tone="lajvard">
          <p>
            {t("forYou.recoEmptyHint")}{" "}
            <Link className="hk-textlink" href={`/${locale}/account/notifications/settings`}>
              {t("forYou.choose")}
            </Link>
          </p>
        </Empty>
      ) : null}
      <div className="hk-result-list">
        {(reco.data?.items ?? []).map((it) => (
          <div key={`${it.kind}:${it.id}`} className="hk-stack">
            <span className="hk-kicker hk-kicker-lajvard">{t(`reco.reason.${it.reason}`)}</span>
            <ResultRow item={it} locale={locale} kindLabel={t(`search.kind.${it.kind}`)} sponsoredLabel={t("search.sponsored")} />
          </div>
        ))}
      </div>
      {reco.data ? <p className="hk-muted hk-small">{reco.data.history ? t("forYou.historyOn") : t("forYou.historyOff")}</p> : null}
    </>
  );
}
