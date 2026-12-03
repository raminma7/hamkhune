"use client";

import { PaymentsPanel } from "@/components/billing";
import { SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";

/** Everything the member has paid for (plans and promotions), with invoices and credit notes. */
export default function BillingPage() {
  const { t } = useI18n();
  return (
    <>
      <SectionHead as="h1" eyebrow={t("account.title")} title={t("billing.title")} />
      <p className="hk-muted">{t("billing.desc")}</p>
      <PaymentsPanel url="/me/billing/payments" title={t("billing.history")} />
    </>
  );
}
