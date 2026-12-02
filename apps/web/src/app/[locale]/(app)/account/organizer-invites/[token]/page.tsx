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

/** Accept an invitation to manage an organizer and its events (only the account with the invited email can). */
export default function Invite({ params }: { params: Promise<{ token: string }> }) {
  const { token } = use(params);
  const { t, locale } = useI18n();
  const router = useRouter();
  const inv = useData<{ organizer: { id: string; name: string }; email: string; matches: boolean }>(`/me/organizer-invites/${encodeURIComponent(token)}`);
  const act = useAction();
  return (
    <>
      <SectionHead as="h1" eyebrow={t("org.mine")} title={t("org.inviteTitle")} />
      {inv.error ? <Alert tone="danger">{errorText(inv.error, t)}</Alert> : null}
      {inv.loading && !inv.data ? <Loading rows={2} /> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {inv.data ? (
        <section className="hk-panel">
          <p>{t("org.inviteBody", { name: inv.data.organizer.name })}</p>
          {inv.data.matches ? (
            <div className="hk-row">
              <Button
                variant="primary"
                busy={act.busy}
                onClick={async () => {
                  const ok = await act.run(() => api.post(`/me/organizer-invites/${encodeURIComponent(token)}/accept`));
                  if (ok) router.push(`/${locale}/account/organizers/${inv.data!.organizer.id}`);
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
