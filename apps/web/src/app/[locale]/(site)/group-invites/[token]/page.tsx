"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";

import { useAction } from "@/components/kit";
import { groupPlace, LoadProblem, PrivacyBadge, type Group } from "@/components/groups";
import { Alert, Loading } from "@/components/states";
import { Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Preview = { group: Pick<Group, "slug" | "name" | "privacy" | "country" | "city">; for_you: boolean };

/** An emailed group invitation: only the invited address can accept it. */
export default function GroupInvitePage() {
  const { token } = useParams<{ token: string }>();
  const { t, locale } = useI18n();
  const router = useRouter();
  const preview = useData<Preview>(`/group-invites/${encodeURIComponent(token)}`);
  const act = useAction();
  const p = preview.data;
  return (
    <div className="hk-wrap hk-home-section hk-stack hk-narrow">
      <SectionHead as="h1" title={t("groupInvite.title")} />
      {preview.error ? <LoadProblem error={preview.error} /> : null}
      {!p && !preview.error ? <Loading rows={2} /> : null}
      {p ? (
        <div className="hk-panel">
          <h2>
            <bdi>{p.group.name}</bdi>
          </h2>
          <span className="hk-meta">{groupPlace(p.group, locale)}</span>
          <span className="hk-badges">
            <PrivacyBadge privacy={p.group.privacy} />
          </span>
          {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
          {p.for_you ? (
            <div className="hk-row">
              <Button
                busy={act.busy}
                onClick={async () => {
                  if (await act.run(() => api.post(`/group-invites/${encodeURIComponent(token)}/accept`))) router.push(`/${locale}/groups/${p.group.slug}`);
                }}
              >
                {t("groupInvite.accept")}
              </Button>
              <Link className="hk-btn hk-btn-secondary" href={`/${locale}/groups`}>
                {t("groupInvite.notNow")}
              </Link>
            </div>
          ) : (
            <Alert tone="warn">{t("groupInvite.otherAccount")}</Alert>
          )}
        </div>
      ) : null}
    </div>
  );
}
