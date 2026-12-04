"use client";

import { useState } from "react";

import { GroupRow, LoadProblem, PlacePicker, type Group } from "@/components/groups";
import { Empty, Loading, Pager } from "@/components/states";
import { Button, ButtonLink, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { useData } from "@/lib/use-data";

/** Published country and city groups (private ones only for their members). */
export default function GroupsPage() {
  const { t, locale } = useI18n();
  const [q, setQ] = useState("");
  const [draft, setDraft] = useState("");
  const [country, setCountry] = useState("");
  const [city, setCity] = useState("");
  const [page, setPage] = useState(1);
  const qs = new URLSearchParams({ page: String(page), size: "20" });
  if (q.trim()) qs.set("q", q.trim());
  if (country) qs.set("country_id", country);
  if (city) qs.set("city_id", city);
  const list = useData<{ items: Group[]; total: number; page: number; size: number }>(`/groups?${qs}`);
  return (
    <div className="hk-wrap hk-home-section hk-stack">
      <SectionHead as="h1" eyebrow={t("groups.eyebrow")} title={t("groups.title")} />
      <p className="hk-muted">{t("groups.desc")}</p>
      <div className="hk-row">
        <ButtonLink href={`/${locale}/groups/new`} size="sm" icon="plus">
          {t("groups.propose")}
        </ButtonLink>
        <ButtonLink href={`/${locale}/account/groups`} size="sm" variant="secondary">
          {t("groups.mine")}
        </ButtonLink>
      </div>
      <div className="hk-panel">
        <form className="hk-row" role="search" onSubmit={(e) => (e.preventDefault(), setQ(draft), setPage(1))}>
          <Field label={t("groups.search")} type="search" icon="search" value={draft} onChange={(e) => setDraft(e.target.value)} className="hk-grow" />
          <Button type="submit" variant="secondary">
            {t("common.search")}
          </Button>
        </form>
        <PlacePicker countryId={country} cityId={city} anyLabel={t("groups.anyCountry")} onChange={(c, ci) => (setCountry(c), setCity(ci), setPage(1))} />
      </div>
      {list.error ? <LoadProblem error={list.error} /> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? (
        <Empty title={t("groups.none")} tone="lajvard">
          {t("groups.noneHint")}
        </Empty>
      ) : null}
      <div className="hk-result-list">
        {(list.data?.items ?? []).map((g) => (
          <GroupRow key={g.id} g={g} />
        ))}
      </div>
      {list.data ? <Pager page={list.data.page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}
    </div>
  );
}
