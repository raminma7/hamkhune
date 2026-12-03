"use client";

import { use } from "react";

import { InvoiceDocument } from "@/components/billing";
import { Alert, Loading } from "@/components/states";
import { Button, ButtonLink } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { type Invoice } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

/** A printable invoice or credit note, in the interface language. */
export default function InvoicePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { t, locale } = useI18n();
  const data = useData<Invoice>(`/me/billing/invoices/${id}`);
  return (
    <>
      <div className="hk-row hk-no-print">
        <ButtonLink href={`/${locale}/account/billing`} variant="ghost" icon="back">
          {t("billing.title")}
        </ButtonLink>
        {data.data ? (
          <Button variant="secondary" onClick={() => window.print()}>
            {t("billing.print")}
          </Button>
        ) : null}
      </div>
      {data.error ? <Alert tone="danger">{errorText(data.error, t)}</Alert> : null}
      {!data.data && !data.error ? <Loading rows={5} /> : null}
      {data.data ? <InvoiceDocument inv={data.data} /> : null}
    </>
  );
}
