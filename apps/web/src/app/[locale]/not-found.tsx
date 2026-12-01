"use client";

import { SectionHead, ButtonLink } from "@/components/ui";
import { Empty } from "@/components/states";
import { useI18n } from "@/i18n/client";

export default function NotFound() {
  const { t, locale } = useI18n();
  return (
    <main id="main" className="hk-wrap" style={{ paddingBlock: 64 }}>
      <SectionHead as="h1" title={t("notFound.title")} />
      <Empty title={t("notFound.body")} tone="zafaran">
        <ButtonLink href={`/${locale}`} variant="primary" icon="home">
          {t("notFound.home")}
        </ButtonLink>
      </Empty>
    </main>
  );
}
