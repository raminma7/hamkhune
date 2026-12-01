"use client";

import { useState } from "react";

import { FormDialog, OnOffBadge, useAction } from "@/components/kit";
import { Alert, Loading } from "@/components/states";
import { Badge, Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type FeatureRow } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Draft = { key: string; enabled: boolean; codes: string };

export default function FeaturesPage() {
  const { t, dateTime } = useI18n();
  const list = useData<FeatureRow[]>("/admin/features");
  const [draft, setDraft] = useState<Draft | null>(null);
  const act = useAction();
  const dialog = useAction();

  const put = async (key: string, enabled: boolean, codes: string[] | null) => {
    return api.put(`/admin/features/${key}`, { enabled, country_codes: codes && codes.length ? codes : null });
  };
  const toggle = async (f: FeatureRow) => {
    const ok = await act.run(() => put(f.key, !f.enabled, f.country_codes), !f.enabled ? t("features.on", { name: t(`feature.${f.key}`) }) : t("features.off", { name: t(`feature.${f.key}`) }));
    if (ok) await list.reload();
  };
  const saveCountries = async () => {
    if (!draft) return;
    const codes = draft.codes
      .split(/[\s,،]+/)
      .map((c) => c.trim().toUpperCase())
      .filter(Boolean);
    const ok = await dialog.run(() => put(draft.key, draft.enabled, codes));
    if (ok) {
      act.setNotice(t("features.saved"));
      setDraft(null);
      await list.reload();
    }
  };

  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("features.title")} />
      <p className="hk-muted">{t("features.desc")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {!list.data && !list.error ? <Loading rows={4} /> : null}
      {list.data ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("features.feature")}</th>
                <th scope="col">{t("features.where")}</th>
                <th scope="col">{t("common.status")}</th>
                <th scope="col">
                  <span className="hk-sr">{t("common.actions")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((f) => {
                const locked = f.paid && !f.commercial_ready;
                return (
                  <tr key={f.key}>
                    <td>
                      <strong>{t(`feature.${f.key}`)}</strong> {f.paid ? <Badge tone="zafaran">{t("features.paid")}</Badge> : null}
                      <span className="hk-cell-sub">{t(`feature.${f.key}.desc`)}</span>
                      {locked ? <span className="hk-cell-sub">{t("features.needsCommercial")}</span> : null}
                      {f.updated_at ? <span className="hk-cell-sub">{t("settings.changed", { when: dateTime(f.updated_at) })}</span> : null}
                    </td>
                    <td>{f.country_codes && f.country_codes.length ? <span className="hk-mono">{f.country_codes.join(", ")}</span> : t("features.everywhere")}</td>
                    <td>
                      <OnOffBadge on={f.enabled} onLabel={t("features.statusOn")} offLabel={t("features.statusOff")} />
                    </td>
                    <td style={{ textAlign: "end", whiteSpace: "nowrap" }}>
                      <Button variant={f.enabled ? "secondary" : "ghost"} size="sm" disabled={locked && !f.enabled} onClick={() => void toggle(f)} aria-label={`${f.enabled ? t("features.turnOff") : t("features.turnOn")}: ${t(`feature.${f.key}`)}`}>
                        {f.enabled ? t("features.turnOff") : t("features.turnOn")}
                      </Button>
                      <Button variant="ghost" size="sm" icon="globe" disabled={locked} onClick={() => (dialog.setError(null), setDraft({ key: f.key, enabled: f.enabled, codes: (f.country_codes ?? []).join(", ") }))}>
                        {t("features.countries")}
                      </Button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}

      <FormDialog open={!!draft} title={draft ? t(`feature.${draft.key}`) : ""} submit={t("common.save")} busy={dialog.busy} onSubmit={() => void saveCountries()} onClose={() => setDraft(null)}>
        {dialog.error && !fieldError(dialog.error, "country_codes", t) ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        {draft ? (
          <Field
            label={t("features.countryCodes")}
            help={t("features.countryCodesHelp")}
            dir="ltr"
            value={draft.codes}
            placeholder="CA, DE"
            onChange={(e) => setDraft({ ...draft, codes: e.target.value })}
            error={fieldError(dialog.error, "country_codes", t)}
          />
        ) : null}
      </FormDialog>
    </>
  );
}
