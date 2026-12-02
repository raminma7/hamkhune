import { type Locale } from "./config";
import { lookup } from "./lookup";
import en from "./locales/en.json";
import fa from "./locales/fa.json";

/* Messages are keyed by id ("auth.signIn.title"). A value is a string with {named} placeholders, or plural forms
   chosen by the `count` parameter with Intl.PluralRules. A missing Persian message falls back to English, then to
   the key, so nothing renders blank. `npm run i18n` checks both files have every key with the same placeholders. */
export type Plural = Partial<Record<Intl.LDMLPluralRule, string>>;
export type Dict = Record<string, string | Plural>;
export type Params = Record<string, string | number>;
export type T = (key: string, params?: Params) => string;

export const DICTS: Record<Locale, Dict> = { en: en as Dict, fa: fa as Dict };

/* Administrators' replacements for single messages (Administration → Translations), fetched from the API on the
   server (refreshed every minute) and handed to the browser with the page. They win over the bundled text. */
const OVERRIDES: Record<Locale, Dict> = { en: {}, fa: {} };

export function setOverrides(locale: Locale, overrides: Dict): void {
  OVERRIDES[locale] = overrides;
}

export function intlTag(locale: Locale): string {
  return locale === "fa" ? "fa-IR" : "en-GB";
}

export function makeT(locale: Locale, overrides?: Dict): T {
  const extra = overrides ?? OVERRIDES[locale];
  const extraEn = locale === "en" ? extra : OVERRIDES.en;
  const dict = DICTS[locale];
  const rules = new Intl.PluralRules(intlTag(locale));
  const num = new Intl.NumberFormat(intlTag(locale));
  return (key, params) => {
    let v = lookup(key, [extra, dict, extraEn, DICTS.en]);
    if (v === undefined) return key;
    if (typeof v === "object") {
      const n = Number(params?.count ?? 0);
      v = v[rules.select(n)] ?? v.other ?? "";
    }
    if (!params) return v;
    return v.replace(/\{(\w+)\}/g, (m, name: string) => {
      const p = params[name];
      if (p === undefined) return m;
      return typeof p === "number" ? num.format(p) : p;
    });
  };
}
