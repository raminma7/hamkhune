"use client";

import { useState } from "react";

import { Check, FormDialog, OnOffBadge, useAction } from "@/components/kit";
import { Alert, ConfirmDialog, Empty, Loading } from "@/components/states";
import { Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, ApiError, type Currency } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { localName } from "@/lib/names";
import { useData } from "@/lib/use-data";

type Draft = { id?: string; code: string; name_en: string; name_fa: string; symbol: string; minor_units: string; enabled: boolean };

export default function CurrenciesPage() {
  const { t, locale, number } = useI18n();
  const list = useData<Currency[]>("/admin/currencies");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [deleting, setDeleting] = useState<Currency | null>(null);
  const act = useAction();
  const dialog = useAction();

  const save = async () => {
    if (!draft) return;
    const body = { name_en: draft.name_en, name_fa: draft.name_fa, symbol: draft.symbol, minor_units: Number(draft.minor_units), enabled: draft.enabled };
    const ok = await dialog.run(() => (draft.id ? api.patch(`/admin/currencies/${draft.id}`, body) : api.post("/admin/currencies", { ...body, code: draft.code })));
    if (ok) {
      act.setNotice(draft.id ? t("currency.saved") : t("currency.created"));
      setDraft(null);
      await list.reload();
    }
  };

  const remove = async () => {
    if (!deleting) return;
    await act.run(() => api.del(`/admin/currencies/${deleting.id}`), t("currency.deleted"));
    setDeleting(null);
    await list.reload();
  };

  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("currency.title")} />
      <p className="hk-muted">{t("currency.desc")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <div>
        <Button icon="plus" onClick={() => (dialog.setError(null), setDraft({ code: "", name_en: "", name_fa: "", symbol: "", minor_units: "2", enabled: true }))}>
          {t("currency.new")}
        </Button>
      </div>
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {!list.data && !list.error ? <Loading rows={3} /> : null}
      {list.data && list.data.length === 0 ? (
        <Empty title={t("currency.empty")} tone="zafaran">
          <p>{t("currency.emptyHint")}</p>
        </Empty>
      ) : null}
      {list.data && list.data.length > 0 ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("currency.currency")}</th>
                <th scope="col">{t("currency.code")}</th>
                <th scope="col">{t("currency.symbol")}</th>
                <th scope="col">{t("currency.minorUnits")}</th>
                <th scope="col">{t("currency.countries")}</th>
                <th scope="col">{t("common.status")}</th>
                <th scope="col">
                  <span className="hk-sr">{t("common.actions")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((c) => (
                <tr key={c.id}>
                  <td>
                    <bdi>{localName(c, locale)}</bdi>
                  </td>
                  <td className="hk-mono">{c.code}</td>
                  <td>
                    <bdi>{c.symbol || "—"}</bdi>
                  </td>
                  <td>{number(c.minor_units)}</td>
                  <td>{number(c.countries ?? 0)}</td>
                  <td>
                    <OnOffBadge on={c.enabled} />
                  </td>
                  <td style={{ textAlign: "end", whiteSpace: "nowrap" }}>
                    <Button
                      variant="ghost"
                      size="sm"
                      icon="edit"
                      onClick={() => (dialog.setError(null), setDraft({ id: c.id, code: c.code, name_en: c.name_en, name_fa: c.name_fa, symbol: c.symbol, minor_units: String(c.minor_units), enabled: c.enabled }))}
                    >
                      {t("common.edit")}
                    </Button>
                    <Button variant="ghost" size="sm" icon="x" onClick={() => setDeleting(c)}>
                      {t("common.delete")}
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      <FormDialog open={!!draft} title={draft?.id ? t("currency.edit") : t("currency.new")} submit={t("common.save")} busy={dialog.busy} onSubmit={() => void save()} onClose={() => setDraft(null)}>
        {dialog.error && !(dialog.error instanceof ApiError && dialog.error.field) ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        {draft ? (
          <>
            {!draft.id ? (
              <Field
                label={t("currency.code")}
                help={t("currency.codeHelp")}
                dir="ltr"
                value={draft.code}
                maxLength={3}
                required
                onChange={(e) => setDraft({ ...draft, code: e.target.value.toUpperCase() })}
                error={fieldError(dialog.error, "code", t)}
              />
            ) : null}
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <Field label={t("common.nameFa")} lang="fa" dir="rtl" value={draft.name_fa} required maxLength={120} onChange={(e) => setDraft({ ...draft, name_fa: e.target.value })} error={fieldError(dialog.error, "name_fa", t)} />
              <Field label={t("common.nameEn")} lang="en" dir="ltr" value={draft.name_en} required maxLength={120} onChange={(e) => setDraft({ ...draft, name_en: e.target.value })} error={fieldError(dialog.error, "name_en", t)} />
            </div>
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <Field label={t("currency.symbol")} help={t("common.optional")} value={draft.symbol} maxLength={8} onChange={(e) => setDraft({ ...draft, symbol: e.target.value })} error={fieldError(dialog.error, "symbol", t)} />
              <Field
                label={t("currency.minorUnits")}
                help={t("currency.minorUnitsHelp")}
                type="number"
                min={0}
                max={4}
                dir="ltr"
                value={draft.minor_units}
                onChange={(e) => setDraft({ ...draft, minor_units: e.target.value })}
                error={fieldError(dialog.error, "minor_units", t)}
              />
            </div>
            <Check label={t("geo.enabledLabel")} checked={draft.enabled} onChange={(v) => setDraft({ ...draft, enabled: v })} />
          </>
        ) : null}
      </FormDialog>

      <ConfirmDialog open={!!deleting} title={t("geo.deleteTitle")} confirm={t("common.delete")} busy={act.busy} onConfirm={() => void remove()} onCancel={() => setDeleting(null)}>
        <p>{deleting ? t("geo.deleteBody", { name: `${deleting.code} · ${localName(deleting, locale)}` }) : null}</p>
      </ConfirmDialog>
    </>
  );
}
