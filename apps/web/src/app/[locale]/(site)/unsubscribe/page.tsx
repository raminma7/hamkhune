import type { Metadata } from "next";

import { Unsubscribe } from "@/components/email-links";
import { SectionHead } from "@/components/ui";
import { isLocale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  return { title: makeT(isLocale(locale) ? locale : "en")("unsub.title"), robots: { index: false } };
}

/** The unsubscribe link in every marketing email (the email also carries List-Unsubscribe for one-click). */
export default async function UnsubscribePage({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Promise<{ token?: string }> }) {
  const { locale } = await params;
  const { token } = await searchParams;
  const t = makeT(isLocale(locale) ? locale : "en");
  return (
    <div className="hk-wrap hk-home-section hk-stack hk-narrow">
      <SectionHead as="h1" title={t("unsub.title")} />
      <Unsubscribe token={typeof token === "string" ? token : ""} />
    </div>
  );
}
