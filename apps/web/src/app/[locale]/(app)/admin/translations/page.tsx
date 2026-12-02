"use client";

import { useMemo, useState } from "react";

import { FilterTabs, FormDialog, TextArea, useAction } from "@/components/kit";
import { Alert, ConfirmDialog, Empty, Loading, Pager } from "@/components/states";
import { Badge, Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { DICTS, type Plural } from "@/i18n/translate";
import { api, type ContentTranslation, type Page, type TranslationOverrideRow } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Tab = "interface" | "content";

/** Translation management (owner's choice): administrators change single interface texts (stored as overrides and
 *  merged over the bundled dictionaries within a minute) and fill in content names in both languages. */
export default function TranslationsPage() {
  const { t } = useI18n();
  const [tab, setTab] = useState<Tab>("interface");
  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.group.platform")} title={t("tr.title")} />
      <p className="hk-muted">{t("tr.desc")}</p>
      <FilterTabs label={t("tr.tabs")} value={tab} onChange={setTab} options={(["interface", "content"] as Tab[]).map((k) => ({ key: k, label: t(`tr.tab.${k}`) }))} />
      {tab === "interface" ? <InterfaceTexts /> : <ContentTexts />}
    </>
  );
}

const PAGE = 25;
const show = (v: string | Plural | undefined) => (v === undefined ? "" : typeof v === "string" ? v : Object.entries(v).map(([k, x]) => `${k}: ${x}`).join(" · "));
const holes = (v: string | Plural | undefined) => [...new Set((typeof v === "string" ? [v] : Object.values(v ?? {})).flatMap((s) => [...(s ?? "").matchAll(/\{(\w+)\}/g)].map((m) => m[1])))];

type Edit = { key: string; values: Record<"en" | "fa", string | Plural> };

function InterfaceTexts() {
  const { t } = useI18n();
  const list = useData<{ items: TranslationOverrideRow[] }>("/admin/translations/overrides");
  const [q, setQ] = useState("");
  const [onlyChanged, setOnlyChanged] = useState(false);
  const [page, setPage] = useState(1);
  const [edit, setEdit] = useState<Edit | null>(null);
  const [reset, setReset] = useState<TranslationOverrideRow | null>(null);
  const act = useAction();
  const dialog = useAction();
  const overrides = useMemo(() => {
    const m = new Map<string, TranslationOverrideRow>();
    for (const o of list.data?.items ?? []) m.set(`${o.locale}:${o.key}`, o);
    return m;
  }, [list.data]);
  const keys = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return Object.keys(DICTS.en)
      .filter((k) => !onlyChanged || overrides.has(`en:${k}`) || overrides.has(`fa:${k}`))
      .filter((k) => !needle || k.toLowerCase().includes(needle) || show(DICTS.en[k]).toLowerCase().includes(needle) || show(DICTS.fa[k]).includes(q.trim()))
      .sort();
  }, [q, onlyChanged, overrides]);
  const shown = keys.slice((page - 1) * PAGE, page * PAGE);
  const current = (k: string, l: "en" | "fa") => (overrides.get(`${l}:${k}`)?.value as string | Plural | undefined) ?? DICTS[l][k];

  const save = async () => {
    if (!edit) return;
    const ok = await dialog.run(async () => {
      for (const l of ["en", "fa"] as const) {
        const before = current(edit.key, l);
        if (JSON.stringify(before) !== JSON.stringify(edit.values[l])) await api.put("/admin/translations/overrides", { key: edit.key, locale: l, value: edit.values[l] });
      }
    });
    if (ok) {
      setEdit(null);
      act.setNotice(t("tr.saved"));
      await list.reload();
    }
  };

  return (
    <>
      <div className="hk-row">
        <Field label={t("tr.search")} value={q} onChange={(e) => (setQ(e.target.value), setPage(1))} icon="search" />
        <FilterTabs
          label={t("tr.show")}
          value={onlyChanged ? "changed" : "all"}
          onChange={(k) => (setOnlyChanged(k === "changed"), setPage(1))}
          options={[
            { key: "all", label: t("tr.all") },
            { key: "changed", label: t("tr.changed"), count: list.data?.items.length },
          ]}
        />
      </div>
      <p className="hk-help">{t("tr.interfaceHelp")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {!list.data && !list.error ? <Loading rows={3} /> : null}
      {list.data && !shown.length ? <Empty title={t("common.noResults")} tone="firuzeh" /> : null}
      {list.data && shown.length ? (
        <ul className="hk-notes">
          {shown.map((k) => (
            <li key={k} className="hk-note">
              <div className="hk-note-body">
                <div className="hk-row">
                  <span className="hk-msg-key" dir="ltr">
                    {k}
                  </span>
                  {overrides.has(`en:${k}`) || overrides.has(`fa:${k}`) ? (
                    <Badge tone="zafaran" dot>
                      {t("tr.changedBadge")}
                    </Badge>
                  ) : null}
                </div>
                <p className="hk-msg-text" lang="en" dir="ltr">
                  {show(current(k, "en"))}
                </p>
                <p className="hk-msg-text" lang="fa" dir="rtl">
                  {show(current(k, "fa"))}
                </p>
                <div className="hk-media-actions">
                  <Button size="sm" variant="secondary" icon="edit" onClick={() => (dialog.setError(null), setEdit({ key: k, values: { en: current(k, "en"), fa: current(k, "fa") } }))}>
                    {t("common.edit")}
                  </Button>
                  {(["en", "fa"] as const).map((l) => {
                    const o = overrides.get(`${l}:${k}`);
                    return o ? (
                      <Button key={l} size="sm" variant="ghost" onClick={() => setReset(o)}>
                        {t(`tr.reset.${l}`)}
                      </Button>
                    ) : null;
                  })}
                </div>
              </div>
            </li>
          ))}
        </ul>
      ) : null}
      {list.data ? <Pager page={page} size={PAGE} total={keys.length} onPage={setPage} /> : null}

      <FormDialog open={!!edit} title={t("tr.editTitle")} submit={t("common.save")} busy={dialog.busy} onClose={() => setEdit(null)} onSubmit={() => void save()}>
        {dialog.error ? <Alert tone="danger">{dialog.error && fieldError(dialog.error, "value", t) ? fieldError(dialog.error, "value", t) : errorText(dialog.error, t)}</Alert> : null}
        {edit ? (
          <>
            <p className="hk-msg-key" dir="ltr">
              {edit.key}
            </p>
            {holes(DICTS.en[edit.key]).length ? (
              <p className="hk-help">
                {t("tr.placeholders")} <span dir="ltr">{holes(DICTS.en[edit.key]).map((h) => `{${h}}`).join(" ")}</span>
              </p>
            ) : null}
            {(["en", "fa"] as const).map((l) => {
              const v = edit.values[l];
              const original = DICTS[l][edit.key];
              return (
                <fieldset key={l} className="hk-fieldset">
                  <legend className="hk-field-label">{t(`tr.lang.${l}`)}</legend>
                  <p className="hk-help">
                    {t("tr.original")} <bdi lang={l}>{show(original)}</bdi>
                  </p>
                  {typeof v === "string" ? (
                    <TextArea label={t("tr.text")} lang={l} dir={l === "fa" ? "rtl" : "ltr"} value={v} maxLength={2000} onChange={(x) => setEdit({ ...edit, values: { ...edit.values, [l]: x } })} />
                  ) : (
                    Object.keys(original as Plural).map((form) => (
                      <TextArea
                        key={form}
                        label={t(`tr.form.${form}`)}
                        lang={l}
                        dir={l === "fa" ? "rtl" : "ltr"}
                        value={(v as Plural)[form as Intl.LDMLPluralRule] ?? ""}
                        maxLength={2000}
                        onChange={(x) => setEdit({ ...edit, values: { ...edit.values, [l]: { ...(v as Plural), [form]: x } } })}
                      />
                    ))
                  )}
                </fieldset>
              );
            })}
          </>
        ) : null}
      </FormDialog>

      <ConfirmDialog
        open={!!reset}
        title={t("tr.resetTitle")}
        confirm={t("tr.resetConfirm")}
        busy={act.busy}
        onCancel={() => setReset(null)}
        onConfirm={async () => {
          if (!reset) return;
          const ok = await act.run(() => api.del(`/admin/translations/overrides/${reset.id}`), t("tr.resetDone"));
          setReset(null);
          if (ok) await list.reload();
        }}
      >
        <p>{t("tr.resetBody")}</p>
      </ConfirmDialog>
    </>
  );
}

type ContentPage = Page<ContentTranslation> & { missing_by_type: Record<string, number>; types: string[] };

function ContentTexts() {
  const { t } = useI18n();
  const [type, setType] = useState("");
  const [missing, setMissing] = useState<"any" | "fa" | "en" | "none">("any");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ missing, page: String(page), ...(type ? { type } : {}), ...(q.trim() ? { q: q.trim() } : {}) });
  const list = useData<ContentPage>(`/admin/translations/content?${params}`);
  const [edit, setEdit] = useState<ContentTranslation | null>(null);
  const act = useAction();
  const dialog = useAction();
  const save = async () => {
    if (!edit) return;
    const ok = await dialog.run(() => api.patch(`/admin/translations/content/${edit.type}/${encodeURIComponent(edit.id)}`, { fields: edit.fields }));
    if (ok) {
      setEdit(null);
      act.setNotice(t("tr.saved"));
      await list.reload();
    }
  };
  return (
    <>
      <FilterTabs
        label={t("tr.type")}
        value={type}
        onChange={(k) => (setType(k), setPage(1))}
        options={[{ key: "", label: t("tr.allTypes") }, ...(list.data?.types ?? []).map((k) => ({ key: k, label: t(`tr.content.${k}`), count: list.data?.missing_by_type[k] || undefined }))]}
      />
      <div className="hk-row">
        <FilterTabs
          label={t("tr.missing")}
          value={missing}
          onChange={(k) => (setMissing(k), setPage(1))}
          options={(["any", "fa", "en", "none"] as const).map((k) => ({ key: k, label: t(`tr.missing.${k}`) }))}
        />
        <Field label={t("tr.search")} value={q} onChange={(e) => (setQ(e.target.value), setPage(1))} icon="search" />
      </div>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={missing === "none" ? t("common.noResults") : t("tr.nothingMissing")} tone="firuzeh" /> : null}
      {list.data && list.data.items.length ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th>{t("tr.item")}</th>
                <th>{t("tr.lang.en")}</th>
                <th>{t("tr.lang.fa")}</th>
                <th>
                  <span className="hk-sr">{t("common.actions")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((r) => (
                <tr key={`${r.type}:${r.id}`}>
                  <td>
                    <span className="hk-msg-key" dir="ltr">
                      {r.label}
                    </span>
                    <span className="hk-cell-sub">{t(`tr.content.${r.type}`)}</span>
                  </td>
                  {(["en", "fa"] as const).map((l) => (
                    <td key={l} lang={l} dir={l === "fa" ? "rtl" : "ltr"}>
                      {Object.entries(r.fields).map(([f, v]) => (
                        <span key={f} className="hk-cell-sub">
                          {v[l] ? <bdi>{v[l]}</bdi> : <Badge tone="zafaran">{t("tr.missingBadge", { field: t(`tr.field.${f}`) })}</Badge>}
                        </span>
                      ))}
                    </td>
                  ))}
                  <td>
                    <Button size="sm" variant="secondary" icon="edit" onClick={() => (dialog.setError(null), setEdit(r))}>
                      {t("common.edit")}
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {list.data ? <Pager page={page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}

      <FormDialog open={!!edit} title={edit ? t("tr.editContent", { item: edit.label }) : ""} submit={t("common.save")} busy={dialog.busy} onClose={() => setEdit(null)} onSubmit={() => void save()}>
        {dialog.error ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        {edit
          ? Object.entries(edit.fields).map(([f, v]) => (
              <div key={f} className="hk-row">
                {(["en", "fa"] as const).map((l) => (
                  <Field
                    key={l}
                    label={`${t(`tr.field.${f}`)} · ${t(`tr.lang.${l}`)}`}
                    lang={l}
                    dir={l === "fa" ? "rtl" : "ltr"}
                    value={v[l]}
                    required={edit.required.includes(f)}
                    onChange={(e) => setEdit({ ...edit, fields: { ...edit.fields, [f]: { ...v, [l]: e.target.value } } })}
                    error={fieldError(dialog.error, `${f}_${l}`, t)}
                  />
                ))}
              </div>
            ))
          : null}
      </FormDialog>
    </>
  );
}
