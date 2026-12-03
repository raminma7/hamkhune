"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { PaymentBadge } from "@/components/billing";
import { Alert, Loading } from "@/components/states";
import { ButtonLink, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type Payment } from "@/lib/api";
import { errorText } from "@/lib/errors";

const SAFE_NEXT = /^\/account\/[A-Za-z0-9/_-]{1,200}$/;

/** Back from the provider's page. Nothing is activated here: the page waits for the provider's signed confirmation. */
function Return() {
  const { t, locale } = useI18n();
  const q = useSearchParams();
  const id = q.get("payment") ?? "";
  const next = q.get("next") ?? "";
  const back = SAFE_NEXT.test(next) ? `/${locale}${next}` : `/${locale}/account/billing`;
  const [pay, setPay] = useState<Payment | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [tries, setTries] = useState(0);
  const settled = pay && pay.status !== "pending";
  useEffect(() => {
    if (!/^[0-9a-f-]{36}$/.test(id) || settled || tries > 30) return;
    const timer = window.setTimeout(
      () =>
        void api
          .get<Payment>(`/me/billing/payments/${id}`)
          .then((p) => (setPay(p), setTries((n) => n + 1)))
          .catch((e) => setError(e)),
      tries ? 2000 : 0,
    );
    return () => window.clearTimeout(timer);
  }, [id, settled, tries]);
  return (
    <>
      <SectionHead as="h1" eyebrow={t("billing.title")} title={t("billing.returnTitle")} />
      {error ? <Alert tone="danger">{errorText(error, t)}</Alert> : null}
      {!pay && !error ? <Loading rows={2} /> : null}
      {pay ? (
        <section className="hk-panel" aria-live="polite">
          <div className="hk-row">
            <PaymentBadge status={pay.status} />
          </div>
          {pay.status === "pending" ? <p>{tries > 30 ? t("billing.returnSlow") : t("billing.returnWaiting")}</p> : null}
          {pay.status === "succeeded" ? <p>{pay.kind === "promotion" ? t("billing.returnPromotion") : t("billing.returnPlan")}</p> : null}
          {pay.status === "failed" ? <p>{t("billing.returnFailed")}</p> : null}
          {pay.status === "canceled" ? <p>{t("billing.returnCanceled")}</p> : null}
          <div className="hk-row">
            <ButtonLink href={back}>{t("billing.returnContinue")}</ButtonLink>
          </div>
        </section>
      ) : null}
    </>
  );
}

export default function ReturnPage() {
  return (
    <Suspense fallback={<Loading rows={2} />}>
      <Return />
    </Suspense>
  );
}
