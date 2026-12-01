"use client";

import { useEffect, useState, type FormEvent } from "react";

import { Check, useAction } from "@/components/kit";
import { Alert, Loading } from "@/components/states";
import { Badge, Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, ApiError, type SettingRow } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useData } from "@/lib/use-data";

export default function SettingsPage() {
  const { t, number, dateTime } = useI18n();
  const rows = useData<SettingRow[]>("/admin/settings");
  const [values, setValues] = useState<Record<string, string | boolean>>({});
  const act = useAction();

  useEffect(() => {
    if (!rows.data) return;
    const v: Record<string, string | boolean> = {};
    for (const r of rows.data) v[r.key] = r.type === "bool" ? Boolean(r.value) : String(r.value ?? "");
    setValues(v);
  }, [rows.data]);

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!rows.data) return;
    const changed: Record<string, unknown> = {};
    for (const r of rows.data) {
      const v = values[r.key];
      const typed = r.type === "int" ? (String(v).trim() === "" ? null : Number(v)) : v;
      if (typed !== r.value) changed[r.key] = typed;
    }
    await act.run(async () => rows.setData(await api.put<SettingRow[]>("/admin/settings", { values: changed })), t("settings.saved"));
  };

  const groups = [...new Set((rows.data ?? []).map((r) => r.group))];

  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("settings.title")} />
      <p className="hk-muted">{t("settings.desc")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error && !(act.error instanceof ApiError && act.error.field) ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {act.error instanceof ApiError && act.error.field ? <Alert tone="danger">{t("settings.fixField", { name: t(`setting.${act.error.field}`) })}</Alert> : null}
      {rows.error ? <Alert tone="danger">{errorText(rows.error, t)}</Alert> : null}
      {!rows.data && !rows.error ? <Loading rows={4} /> : null}
      {rows.data ? (
        <form className="hk-form" onSubmit={save} noValidate>
          {groups.map((g) => (
            <section key={g} className="hk-panel" aria-labelledby={`g-${g}`}>
              <h2 id={`g-${g}`}>{t(`settings.group.${g}`)}</h2>
              {rows.data!.filter((r) => r.group === g).map((r) => {
                const label = (
                  <>
                    {t(`setting.${r.key}`)} {r.public ? <Badge tone="lajvard">{t("settings.public")}</Badge> : null}
                  </>
                );
                const hint = (
                  <>
                    {t(`setting.${r.key}.help`)}
                    {r.updated_at ? ` · ${t("settings.changed", { when: dateTime(r.updated_at) })}` : ""}
                  </>
                );
                if (r.type === "bool")
                  return <Check key={r.key} label={label} hint={hint} checked={Boolean(values[r.key])} onChange={(v) => setValues({ ...values, [r.key]: v })} />;
                return (
                  <Field
                    key={r.key}
                    label={label}
                    help={
                      <>
                        {hint}
                        {r.type === "int" && r.min != null && r.max != null ? ` · ${t("settings.range", { min: number(r.min), max: number(r.max) })}` : ""}
                      </>
                    }
                    type={r.type === "int" ? "number" : r.type === "email" ? "email" : r.type === "url" ? "url" : "text"}
                    dir="ltr"
                    min={r.min ?? undefined}
                    max={r.max ?? undefined}
                    value={String(values[r.key] ?? "")}
                    onChange={(e) => setValues({ ...values, [r.key]: e.target.value })}
                    error={fieldError(act.error, r.key, t)}
                  />
                );
              })}
            </section>
          ))}
          <div>
            <Button type="submit" busy={act.busy}>
              {t("common.save")}
            </Button>
          </div>
        </form>
      ) : null}
    </>
  );
}
