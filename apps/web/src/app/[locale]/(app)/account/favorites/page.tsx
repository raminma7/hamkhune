"use client";

import Link from "next/link";

import { BusinessRow } from "@/components/business";
import { Alert, Empty, Loading } from "@/components/states";
import { Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type SearchItem } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

/** Favorite businesses: a private list, no notices (their offers appear in the feed). Saved events have their own page. */
export default function Favorites() {
  const { t, locale, number } = useI18n();
  const list = useData<{ businesses: SearchItem[]; saved_events: number }>("/me/favorites");
  return (
    <>
      <SectionHead as="h1" eyebrow={t("account.title")} title={t("favorites.title")} />
      <p className="hk-muted">{t("favorites.desc")}</p>
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !list.data.businesses.length ? <Empty title={t("favorites.none")} tone="brand" /> : null}
      <div className="hk-result-list">
        {(list.data?.businesses ?? []).map((b) => (
          <div key={b.id} className="hk-stack">
            <BusinessRow item={b} />
            <Button size="sm" variant="ghost" onClick={async () => (await api.del(`/businesses/${b.id}/favorite`), await list.reload())}>
              {t("engage.unfavorite")}
            </Button>
          </div>
        ))}
      </div>
      {list.data?.saved_events ? (
        <p>
          <Link className="hk-textlink" href={`/${locale}/account/saved-events`}>
            {t("favorites.savedEvents", { count: list.data.saved_events, n: number(list.data.saved_events) })}
          </Link>
        </p>
      ) : null}
    </>
  );
}
