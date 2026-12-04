"use client";

import { useState } from "react";

import { FormDialog, TextArea, useAction } from "@/components/kit";
import { GroupRow, LoadProblem, type Group } from "@/components/groups";
import { Alert, Empty, Loading } from "@/components/states";
import { Button, ButtonLink, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useReasonText } from "@/components/moderation";
import { useData } from "@/lib/use-data";

/** The member's groups, and the groups they proposed that are waiting or came back with a reason. */
export default function MyGroups() {
  const { t, locale } = useI18n();
  const reasonText = useReasonText();
  const data = useData<{ groups: Group[]; proposals: Group[] }>("/me/groups");
  const act = useAction();
  const [edit, setEdit] = useState<{ slug: string; name: string; description: string; rules: string } | null>(null);
  return (
    <>
      <SectionHead as="h1" eyebrow={t("account.title")} title={t("groups.mine")} />
      <p className="hk-muted">{t("groups.mineDesc")}</p>
      <div className="hk-row">
        <ButtonLink href={`/${locale}/groups`} size="sm" variant="secondary" icon="search">
          {t("groups.browse")}
        </ButtonLink>
        <ButtonLink href={`/${locale}/groups/new`} size="sm" icon="plus">
          {t("groups.propose")}
        </ButtonLink>
      </div>
      {data.error ? <LoadProblem error={data.error} /> : null}
      {data.loading && !data.data ? <Loading rows={3} /> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {data.data?.proposals.length ? (
        <>
          <SectionHead title={t("groups.proposals")} />
          <div className="hk-result-list">
            {data.data.proposals.map((g) => (
              <div key={g.id} className="hk-stack">
                <GroupRow g={g} showStatus />
                {g.reason ? (
                  <Alert tone="warn">
                    {reasonText(g.reason)}
                    {g.note ? (
                      <>
                        {" — "}
                        <bdi>{g.note}</bdi>
                      </>
                    ) : null}
                  </Alert>
                ) : null}
                {g.status === "rejected" ? (
                  <div className="hk-row">
                    <Button size="sm" variant="secondary" icon="edit" onClick={() => (act.setError(null), setEdit({ slug: g.slug, name: g.name, description: g.description, rules: g.rules }))}>
                      {t("groups.editProposal")}
                    </Button>
                    <Button size="sm" busy={act.busy} onClick={async () => (await act.run(() => api.post(`/groups/${g.slug}/submit`), t("groups.resubmitted"))) && (await data.reload())}>
                      {t("groups.resubmit")}
                    </Button>
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        </>
      ) : null}
      <SectionHead title={t("groups.joined")} />
      {data.data && !data.data.groups.length ? <Empty title={t("groups.noneJoined")} tone="lajvard" /> : null}
      <div className="hk-result-list">
        {(data.data?.groups ?? []).map((g) => (
          <GroupRow key={g.id} g={g} />
        ))}
      </div>
      <FormDialog
        open={!!edit}
        title={t("groups.editProposal")}
        submit={t("common.save")}
        busy={act.busy}
        onClose={() => setEdit(null)}
        onSubmit={async () => {
          if (!edit) return;
          const { slug, ...body } = edit;
          if (await act.run(() => api.patch(`/groups/${slug}`, body), t("common.saved"))) {
            setEdit(null);
            await data.reload();
          }
        }}
      >
        {edit ? (
          <>
            {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
            <Field label={t("groups.name")} value={edit.name} maxLength={120} onChange={(e) => setEdit({ ...edit, name: e.target.value })} error={fieldError(act.error, "name", t)} />
            <TextArea label={t("groups.description")} value={edit.description} maxLength={2000} onChange={(v) => setEdit({ ...edit, description: v })} />
            <TextArea label={t("groups.rules")} value={edit.rules} maxLength={3000} onChange={(v) => setEdit({ ...edit, rules: v })} />
          </>
        ) : null}
      </FormDialog>
    </>
  );
}
