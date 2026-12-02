"use client";

import { MyOrganizers } from "@/components/organizer";
import { ButtonLink, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";

/** The organizer profiles this account owns or manages. */
export default function OrganizersPage() {
  const { t, locale } = useI18n();
  return (
    <>
      <SectionHead as="h1" eyebrow={t("account.title")} title={t("org.mine")} />
      <p className="hk-muted">{t("org.mineDesc")}</p>
      <div className="hk-row">
        <ButtonLink href={`/${locale}/account/organizers/new`} icon="plus">
          {t("org.create")}
        </ButtonLink>
        <ButtonLink href={`/${locale}/account/events/new`} variant="secondary" icon="calendar">
          {t("org.createEvent")}
        </ButtonLink>
      </div>
      <MyOrganizers />
    </>
  );
}
