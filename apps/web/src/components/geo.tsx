"use client";

import { Check, SelectField } from "@/components/kit";
import { Field } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { type Currency, type Timezone } from "@/lib/api";
import { fieldError } from "@/lib/errors";
import { localName } from "@/lib/names";
import { useData } from "@/lib/use-data";

export type CountryDraft = {
  code: string;
  name_en: string;
  name_fa: string;
  enabled: boolean;
  sort_order: string;
  default_currency_id: string;
  default_timezone: string;
};
export const EMPTY_COUNTRY: CountryDraft = { code: "", name_en: "", name_fa: "", enabled: false, sort_order: "0", default_currency_id: "", default_timezone: "" };

/** Fields of the country form, shared by "new country" and the country page. */
export function CountryFields({ draft, setDraft, error, isNew }: { draft: CountryDraft; setDraft: (d: CountryDraft) => void; error: unknown; isNew: boolean }) {
  const { t, locale } = useI18n();
  const currencies = useData<Currency[]>("/currencies");
  const timezones = useData<Timezone[]>("/timezones");
  return (
    <>
      {isNew ? (
        <Field
          label={t("geo.code")}
          help={t("geo.countryCodeHelp")}
          dir="ltr"
          value={draft.code}
          maxLength={2}
          required
          onChange={(e) => setDraft({ ...draft, code: e.target.value.toUpperCase() })}
          error={fieldError(error, "code", t)}
        />
      ) : null}
      <div className="hk-row" style={{ alignItems: "flex-start" }}>
        <Field label={t("common.nameFa")} lang="fa" dir="rtl" value={draft.name_fa} required maxLength={120} onChange={(e) => setDraft({ ...draft, name_fa: e.target.value })} error={fieldError(error, "name_fa", t)} />
        <Field label={t("common.nameEn")} lang="en" dir="ltr" value={draft.name_en} required maxLength={120} onChange={(e) => setDraft({ ...draft, name_en: e.target.value })} error={fieldError(error, "name_en", t)} />
      </div>
      <div className="hk-row" style={{ alignItems: "flex-start" }}>
        <SelectField label={t("geo.defaultCurrency")} value={draft.default_currency_id} onChange={(v) => setDraft({ ...draft, default_currency_id: v })} error={fieldError(error, "default_currency_id", t)}>
          <option value="">{t("common.none")}</option>
          {(currencies.data ?? []).map((c) => (
            <option key={c.id} value={c.id}>
              {c.code} · {localName(c, locale)}
            </option>
          ))}
        </SelectField>
        <SelectField label={t("geo.defaultTimezone")} value={draft.default_timezone} onChange={(v) => setDraft({ ...draft, default_timezone: v })} error={fieldError(error, "default_timezone", t)}>
          <option value="">{t("common.none")}</option>
          {(timezones.data ?? []).map((z) => (
            <option key={z.name} value={z.name}>
              {z.name}
            </option>
          ))}
        </SelectField>
      </div>
      {currencies.data && currencies.data.length === 0 ? <p className="hk-help">{t("geo.noCurrenciesYet")}</p> : null}
      <Field
        label={t("geo.sortOrder")}
        help={t("geo.sortOrderHelp")}
        type="number"
        dir="ltr"
        value={draft.sort_order}
        onChange={(e) => setDraft({ ...draft, sort_order: e.target.value })}
        error={fieldError(error, "sort_order", t)}
      />
      <Check label={t("geo.enabledLabel")} hint={t("geo.countryEnabledHint")} checked={draft.enabled} onChange={(v) => setDraft({ ...draft, enabled: v })} />
    </>
  );
}

export function countryBody(d: CountryDraft) {
  return {
    name_en: d.name_en,
    name_fa: d.name_fa,
    enabled: d.enabled,
    sort_order: Number(d.sort_order) || 0,
    default_currency_id: d.default_currency_id || null,
    default_timezone: d.default_timezone || null,
  };
}
