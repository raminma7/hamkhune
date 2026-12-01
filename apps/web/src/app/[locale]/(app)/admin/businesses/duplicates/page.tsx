"use client";

import Link from "next/link";
import { useState } from "react";

import { FilterTabs, StatusBadge, useAction } from "@/components/kit";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Badge, Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type BusinessSummary, type Duplicate, type Page } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Tab = "open" | "confirmed" | "dismissed";

/** Pairs of listings that look like the same business (similar name in the same city, same phone or website). Confirm
 *  one as a duplicate (it is archived) or dismiss the pair. */
export default function Duplicates() {
  const { t, locale, dateTime } = useI18n();
  const [tab, setTab] = useState<Tab>("open");
  const [page, setPage] = useState(1);
  const list = useData<Page<Duplicate>>(`/admin/directory/duplicates?status=${tab}&page=${page}`);
  const act = useAction();
  const side = (b: BusinessSummary) => (
    <div className="hk-dup-side">
      <Link className="hk-textlink" href={`/${locale}/account/businesses/${b.id}`}>
        <bdi>{b.name}</bdi>
      </Link>
      <span className="hk-cell-sub">
        {(locale === "fa" ? b.city_fa || b.city_en : b.city_en || b.city_fa) ?? ""} · {dateTime(b.created_at)}
      </span>
      <span className="hk-badges">
        <StatusBadge status={b.status} />
        <Badge tone={b.claimed ? "neutral" : "zafaran"}>{b.claimed ? t("dir.admin.claimedYes") : t("dir.admin.unclaimed")}</Badge>
      </span>
    </div>
  );
  return (
    <>
      <SectionHead as="h1" eyebrow={t("dir.admin.businesses")} title={t("dir.admin.duplicates")} />
      <p className="hk-muted">{t("dir.admin.duplicatesDesc")}</p>
      <FilterTabs label={t("moderation.filter")} value={tab} onChange={(k) => (setTab(k), setPage(1))} options={(["open", "confirmed", "dismissed"] as Tab[]).map((k) => ({ key: k, label: t(`dir.admin.dup.${k}`) }))} />
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={t("dir.admin.noDuplicates")} tone="firuzeh" /> : null}
      {(list.data?.items ?? []).map((x) => (
        <section key={x.id} className="hk-panel">
          <div className="hk-row">
            {x.reasons.map((r) => (
              <Badge key={r} tone="lajvard">
                {t(`dir.admin.dupReason.${r}`)}
              </Badge>
            ))}
          </div>
          <div className="hk-grid-2">
            {side(x.a)}
            {side(x.b)}
          </div>
          {tab === "open" ? (
            <div className="hk-row">
              {[x.a, x.b].map((b) => (
                <Button key={b.id} size="sm" variant="secondary" busy={act.busy} onClick={() => void act.run(async () => (await api.post(`/admin/directory/duplicates/${x.id}/confirm`, { archive_id: b.id }), await list.reload()), t("dir.admin.dupConfirmed"))}>
                  {t("dir.admin.archiveThis", { name: b.name })}
                </Button>
              ))}
              <Button size="sm" variant="ghost" onClick={() => void act.run(async () => (await api.post(`/admin/directory/duplicates/${x.id}/dismiss`, {}), await list.reload()), t("dir.admin.dupDismissed"))}>
                {t("dir.admin.notDuplicate")}
              </Button>
            </div>
          ) : null}
        </section>
      ))}
      {list.data ? <Pager page={page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}
    </>
  );
}
