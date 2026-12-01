"use client";

import Link from "next/link";
import { useState } from "react";

import { CountryFields, EMPTY_COUNTRY, countryBody, type CountryDraft } from "@/components/geo";
import { FormDialog, OnOffBadge, useAction } from "@/components/kit";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Button, SearchBar, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type Country, type Page } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { localName } from "@/lib/names";
import { useData } from "@/lib/use-data";

export default function GeographyPage() {
  const { t, locale, number } = useI18n();
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ page: String(page), size: "50" });
  if (q) params.set("q", q);
  const list = useData<Page<Country>>(`/admin/geo/countries?${params}`);
  const [draft, setDraft] = useState<CountryDraft | null>(null);
  const act = useAction();

  const save = async () => {
    if (!draft) return;
    const ok = await act.run(() => api.post("/admin/geo/countries", { ...countryBody(draft), code: draft.code }), t("geo.countryCreated"));
    if (ok) {
      setDraft(null);
      await list.reload();
    }
  };

  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("geo.title")} />
      <p className="hk-muted">{t("geo.desc")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      <div className="hk-row">
        <div style={{ flex: "1 1 280px" }}>
          <SearchBar placeholder={t("geo.searchCountries")} button={t("common.search")} onSubmit={(v) => (setQ(v.trim()), setPage(1))} />
        </div>
        <Button icon="plus" onClick={() => (act.setError(null), setDraft({ ...EMPTY_COUNTRY }))}>
          {t("geo.newCountry")}
        </Button>
      </div>
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={4} /> : null}
      {list.data && list.data.items.length === 0 ? (
        <Empty title={q ? t("common.noResults") : t("geo.noCountries")} tone="firuzeh">
          {!q ? <p>{t("geo.noCountriesHint")}</p> : null}
        </Empty>
      ) : null}
      {list.data && list.data.items.length > 0 ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("geo.country")}</th>
                <th scope="col">{t("geo.code")}</th>
                <th scope="col">{t("geo.defaults")}</th>
                <th scope="col">{t("geo.regions")}</th>
                <th scope="col">{t("geo.cities")}</th>
                <th scope="col">{t("common.status")}</th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((c) => (
                <tr key={c.id}>
                  <td>
                    <Link href={`/${locale}/admin/geography/${c.id}`}>
                      <bdi>{localName(c, locale)}</bdi>
                    </Link>
                    <span className="hk-cell-sub">
                      <bdi>{locale === "fa" ? c.name_en : c.name_fa}</bdi>
                    </span>
                  </td>
                  <td className="hk-mono">{c.code}</td>
                  <td>
                    <span className="hk-mono">{[c.default_currency, c.default_timezone].filter(Boolean).join(" · ") || "—"}</span>
                  </td>
                  <td>{number(c.regions)}</td>
                  <td>{number(c.cities)}</td>
                  <td>
                    <OnOffBadge on={c.enabled} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {list.data ? <Pager page={page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}

      <FormDialog open={!!draft} title={t("geo.newCountry")} submit={t("common.save")} busy={act.busy} onSubmit={() => void save()} onClose={() => setDraft(null)}>
        {act.error && !(act.error as { field?: string }).field ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
        {draft ? <CountryFields draft={draft} setDraft={setDraft} error={act.error} isNew /> : null}
      </FormDialog>
    </>
  );
}
