import type { Metadata } from "next";
import type { ReactNode } from "react";

import { isLocale, type Locale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";
import { pageMeta } from "@/lib/seo";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale: l } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  return pageMeta(locale, "/search", t("search.title"), t("search.metaDescription"));
}

export default function SearchLayout({ children }: { children: ReactNode }) {
  return children;
}
