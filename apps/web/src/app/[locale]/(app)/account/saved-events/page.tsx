"use client";

import { useState } from "react";

import { EventSummaryRow } from "@/components/events";
import { FilterTabs } from "@/components/kit";
import { Alert, Empty, Loading } from "@/components/states";
import { SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { type EventSummary } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

/** The events this member saved (they hear when one is rescheduled, postponed or cancelled). */
export default function SavedEvents() {
  const { t } = useI18n();
  const [when, setWhen] = useState<"upcoming" | "past">("upcoming");
  const list = useData<{ items: EventSummary[] }>(`/me/saved-events?when=${when}`);
  return (
    <>
      <SectionHead as="h1" eyebrow={t("account.title")} title={t("saved.title")} />
      <p className="hk-muted">{t("saved.desc")}</p>
      <FilterTabs label={t("saved.title")} value={when} options={(["upcoming", "past"] as const).map((k) => ({ key: k, label: t(`org.when.${k}`) }))} onChange={setWhen} />
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={t("saved.none")} tone="brand" /> : null}
      <div className="hk-result-list">
        {(list.data?.items ?? []).map((e) => (
          <EventSummaryRow key={e.id} e={e} />
        ))}
      </div>
    </>
  );
}
