import type { Metadata } from "next";

import { ConsentConfirm } from "@/components/email-links";
import { SectionHead } from "@/components/ui";
import { isLocale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  return { title: makeT(isLocale(locale) ? locale : "en")("consent.confirmTitle"), robots: { index: false } };
}

/** Double opt-in: the link in the confirmation email lands here. */
export default async function ConsentConfirmPage({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Promise<{ token?: string }> }) {
  const { locale } = await params;
  const { token } = await searchParams;
  const t = makeT(isLocale(locale) ? locale : "en");
  return (
    <div className="hk-wrap hk-home-section hk-stack hk-narrow">
      <SectionHead as="h1" title={t("consent.confirmTitle")} />
      <ConsentConfirm token={typeof token === "string" ? token : ""} />
    </div>
  );
}
