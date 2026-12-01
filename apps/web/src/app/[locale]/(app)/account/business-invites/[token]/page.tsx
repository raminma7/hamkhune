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

/** Accept an invitation to manage a business (only the account with the invited email can). */
export default function Invite({ params }: { params: Promise<{ token: string }> }) {
  const { token } = use(params);
  const { t, locale } = useI18n();
  const router = useRouter();
  const inv = useData<{ business: { id: string; name: string }; email: string; matches: boolean }>(`/me/business-invites/${encodeURIComponent(token)}`);
  const act = useAction();
  return (
    <>
      <SectionHead as="h1" eyebrow={t("owner.myBusinesses")} title={t("owner.inviteTitle")} />
      {inv.error ? <Alert tone="danger">{errorText(inv.error, t)}</Alert> : null}
      {inv.loading && !inv.data ? <Loading rows={2} /> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {inv.data ? (
        <section className="hk-panel">
          <p>{t("owner.inviteBody", { name: inv.data.business.name })}</p>
          {inv.data.matches ? (
            <div className="hk-row">
              <Button
                variant="firuzeh"
                busy={act.busy}
                onClick={async () => {
                  const ok = await act.run(() => api.post(`/me/business-invites/${encodeURIComponent(token)}/accept`));
                  if (ok) router.push(`/${locale}/account/businesses/${inv.data!.business.id}`);
                }}
              >
                {t("owner.acceptInvite")}
              </Button>
            </div>
          ) : (
            <Alert tone="warn">{t("errors.invite_wrong_account")}</Alert>
          )}
        </section>
      ) : null}
    </>
  );
}
