"use client";

import { useState } from "react";

import { FormDialog, OnOffBadge, useAction } from "@/components/kit";
import { Alert, ConfirmDialog, Empty, Loading } from "@/components/states";
import { Button, Field, SearchBar, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type Timezone } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { utcOffset } from "@/lib/names";
import { useData } from "@/lib/use-data";

type Available = { name: string; offset: number };
type LabelDraft = { name: string; label_en: string; label_fa: string };

export default function TimezonesPage() {
  const { t, locale, number } = useI18n();
  const list = useData<Timezone[]>("/admin/timezones");
  const [q, setQ] = useState("");
  const available = useData<Available[]>(q ? `/admin/timezones/available?q=${encodeURIComponent(q)}` : null);
  const [labels, setLabels] = useState<LabelDraft | null>(null);
  const [removing, setRemoving] = useState<Timezone | null>(null);
  const act = useAction();

  const add = async (name: string) => {
    const ok = await act.run(() => api.post("/admin/timezones", { name }), t("tz.added", { name }));
    if (ok) await Promise.all([list.reload(), available.reload()]);
  };
  const toggle = async (z: Timezone) => {
    const ok = await act.run(() => api.patch(`/admin/timezones/${z.name}`, { enabled: !z.enabled }), z.enabled ? t("tz.disabled") : t("tz.enabled"));
    if (ok) await list.reload();
  };
  const saveLabels = async () => {
    if (!labels) return;
    const ok = await act.run(() => api.patch(`/admin/timezones/${labels.name}`, { label_en: labels.label_en, label_fa: labels.label_fa }), t("tz.saved"));
    if (ok) {
      setLabels(null);
      await list.reload();
    }
  };
  const remove = async () => {
    if (!removing) return;
    await act.run(() => api.del(`/admin/timezones/${removing.name}`), t("tz.removed"));
    setRemoving(null);
    await list.reload();
  };

  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("tz.title")} />
      <p className="hk-muted">{t("tz.desc")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}

      <section className="hk-panel" aria-labelledby="tz-add">
        <h2 id="tz-add">{t("tz.add")}</h2>
        <p className="hk-panel-desc">{t("tz.addDesc")}</p>
        <SearchBar placeholder={t("tz.searchPlaceholder")} button={t("common.search")} onSubmit={(v) => setQ(v.trim())} />
        {available.loading ? <Loading rows={2} /> : null}
        {q && available.data && available.data.length === 0 ? <p className="hk-muted">{t("common.noResults")}</p> : null}
        {available.data && available.data.length > 0 ? (
          <ul className="hk-notes">
            {available.data.map((z) => (
              <li key={z.name} className="hk-note">
                <div className="hk-note-body">
                  <strong className="hk-mono">{z.name}</strong>
                  <span className="hk-cell-sub hk-ltr">{utcOffset(z.offset)}</span>
                </div>
                <Button size="sm" variant="secondary" icon="plus" busy={act.busy} onClick={() => void add(z.name)}>
                  {t("tz.addOne")}
                </Button>
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {!list.data && !list.error ? <Loading rows={3} /> : null}
      {list.data && list.data.length === 0 ? <Empty title={t("tz.empty")} tone="lajvard" /> : null}
      {list.data && list.data.length > 0 ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("tz.zone")}</th>
                <th scope="col">{t("tz.offset")}</th>
                <th scope="col">{t("tz.used")}</th>
                <th scope="col">{t("common.status")}</th>
                <th scope="col">
                  <span className="hk-sr">{t("common.actions")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((z) => (
                <tr key={z.name}>
                  <td>
                    <span className="hk-mono">{z.name}</span>
                    {(locale === "fa" ? z.label_fa : z.label_en) ? <span className="hk-cell-sub">{locale === "fa" ? z.label_fa : z.label_en}</span> : null}
                  </td>
                  <td className="hk-ltr">{utcOffset(z.offset)}</td>
                  <td>{number(z.used ?? 0)}</td>
                  <td>
                    <OnOffBadge on={z.enabled} />
                  </td>
                  <td style={{ textAlign: "end", whiteSpace: "nowrap" }}>
                    <Button variant="ghost" size="sm" onClick={() => void toggle(z)}>
                      {z.enabled ? t("common.disable") : t("common.enable")}
                    </Button>
                    <Button variant="ghost" size="sm" icon="edit" onClick={() => setLabels({ name: z.name, label_en: z.label_en, label_fa: z.label_fa })}>
                      {t("tz.labels")}
                    </Button>
                    <Button variant="ghost" size="sm" icon="x" onClick={() => setRemoving(z)}>
                      {t("common.remove")}
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      <FormDialog open={!!labels} title={t("tz.labels")} submit={t("common.save")} busy={act.busy} onSubmit={() => void saveLabels()} onClose={() => setLabels(null)}>
        {labels ? (
          <>
            <p className="hk-mono">{labels.name}</p>
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <Field label={t("tz.labelFa")} help={t("common.optional")} lang="fa" dir="rtl" value={labels.label_fa} maxLength={120} onChange={(e) => setLabels({ ...labels, label_fa: e.target.value })} />
              <Field label={t("tz.labelEn")} help={t("common.optional")} lang="en" dir="ltr" value={labels.label_en} maxLength={120} onChange={(e) => setLabels({ ...labels, label_en: e.target.value })} />
            </div>
          </>
        ) : null}
      </FormDialog>

      <ConfirmDialog open={!!removing} title={t("tz.removeTitle")} confirm={t("common.remove")} busy={act.busy} onConfirm={() => void remove()} onCancel={() => setRemoving(null)}>
        <p>{removing ? t("tz.removeBody", { name: removing.name }) : null}</p>
      </ConfirmDialog>
    </>
  );
}
