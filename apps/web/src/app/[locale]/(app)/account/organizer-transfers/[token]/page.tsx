"use client";

import { useRouter } from "next/navigation";
import { use } from "react";

import { useAction } from "@/components/kit";
import { Alert, Loading } from "@/components/states";
import { Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

/** Accept or decline becoming the owner of an organizer profile. */
export default function Transfer({ params }: { params: Promise<{ token: string }> }) {
  const { token } = use(params);
  const { t, locale, date } = useI18n();
  const router = useRouter();
  const tr = useData<{ organizer: { id: string; name: string }; from_name: string; expires_at: string }>(`/me/organizer-transfers/${encodeURIComponent(token)}`);
  const act = useAction();
  const decide = async (d: "accept" | "decline") => {
    const ok = await act.run(() => api.post(`/me/organizer-transfers/${encodeURIComponent(token)}/${d}`), d === "decline" ? t("owner.transferDeclined") : undefined);
    if (ok && d === "accept") router.push(`/${locale}/account/organizers/${tr.data!.organizer.id}`);
  };
  return (
    <>
      <SectionHead as="h1" eyebrow={t("org.mine")} title={t("org.transferTitle")} />
      {tr.error ? <Alert tone="danger">{errorText(tr.error, t)}</Alert> : null}
      {tr.loading && !tr.data ? <Loading rows={2} /> : null}
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {tr.data && !act.notice ? (
        <section className="hk-panel">
          <p>{t("org.transferBody", { name: tr.data.organizer.name, from: tr.data.from_name, date: date(tr.data.expires_at) })}</p>
          <div className="hk-row">
            <Button variant="primary" busy={act.busy} onClick={() => void decide("accept")}>
              {t("owner.acceptTransfer")}
            </Button>
            <Button variant="ghost" onClick={() => void decide("decline")}>
              {t("owner.declineTransfer")}
            </Button>
          </div>
        </section>
      ) : null}
    </>
  );
}
