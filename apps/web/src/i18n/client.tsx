"use client";

import { createContext, useContext, useMemo, type ReactNode } from "react";

import { dirOf, type Locale } from "./config";
import { formatDate, formatDateTime, formatNumber, formatRelative } from "./format";
import { makeT, type T } from "./translate";

type I18n = {
  locale: Locale;
  dir: "rtl" | "ltr";
  t: T;
  date: (v: string | Date) => string;
  dateTime: (v: string | Date) => string;
  relative: (v: string | Date) => string;
  number: (n: number) => string;
};

const Ctx = createContext<I18n | null>(null);

export function I18nProvider({ locale, children }: { locale: Locale; children: ReactNode }) {
  const value = useMemo<I18n>(
    () => ({
      locale,
      dir: dirOf(locale),
      t: makeT(locale),
      date: (v) => formatDate(v, locale),
      dateTime: (v) => formatDateTime(v, locale),
      relative: (v) => formatRelative(v, locale),
      number: (n) => formatNumber(n, locale),
    }),
    [locale],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useI18n(): I18n {
  const v = useContext(Ctx);
  if (!v) throw new Error("useI18n outside I18nProvider");
  return v;
}
