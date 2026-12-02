"use client";

import Link from "next/link";
import { useState } from "react";

import { FilterTabs, FormDialog, useAction } from "@/components/kit";
import { ReasonFields } from "@/components/moderation";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Badge, Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type OrganizerVerification, type Page } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useData } from "@/lib/use-data";
import { useReasonText } from "@/components/moderation";

type Tab = "pending" | "approved" | "rejected";
type Item = OrganizerVerification & { documents?: { id: string; name: string; url: string }[] };

/** Organizers asking for the Verified badge: private documents to check, and whether the phone code was confirmed.
 *  Verification never depends on a paid plan. */
export default function OrganizerVerifications() {
  const { t, locale, dateTime } = useI18n();
  const reasonText = useReasonText();
  const [tab, setTab] = useState<Tab>("pending");
  const [page, setPage] = useState(1);
  const list = useData<Page<Item>>(`/admin/events/verifications?status=${tab}&page=${page}`);
  const [rejecting, setRejecting] = useState<Item | null>(null);
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const act = useAction();
  const dialog = useAction();
  return (
    <>
      <SectionHead as="h1" eyebrow={t("ev.admin.title")} title={t("ev.admin.verificationTitle")} />
      <p className="hk-muted">{t("ev.admin.verificationDesc")}</p>
      <FilterTabs label={t("moderation.filter")} value={tab} onChange={(k) => (setTab(k), setPage(1))} options={(["pending", "approved", "rejected"] as Tab[]).map((k) => ({ key: k, label: t(`claim.status.${k}`) }))} />
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={t("ev.admin.noVerifications")} tone="brand" /> : null}
      {(list.data?.items ?? []).map((v) => (
        <section key={v.id} className="hk-panel">
          <div className="hk-row">
            <h2>
              <Link className="hk-textlink" href={`/${locale}/account/organizers/${v.organizer?.id}`}>
                <bdi>{v.organizer?.name}</bdi>
              </Link>
            </h2>
            <Badge tone={v.phone_checked ? "firuzeh" : "neutral"} dot>
              {v.phone_checked ? t("ev.admin.phoneChecked") : t("ev.admin.phoneNotChecked")}
            </Badge>
          </div>
          <dl className="hk-dl">
            <dt>{t("dir.admin.requester")}</dt>
            <dd>
              <bdi>{v.user?.name}</bdi> · <span className="hk-ltr">{v.user?.email}</span>
            </dd>
            <dt>{t("dir.admin.sent")}</dt>
            <dd>{v.submitted_at ? dateTime(v.submitted_at) : ""}</dd>
            {v.phone ? (
              <>
                <dt>{t("biz.phone")}</dt>
                <dd className="hk-ltr">{v.phone_masked || v.phone}</dd>
              </>
            ) : null}
            {v.message ? (
              <>
                <dt>{t("claim.message")}</dt>
                <dd className="hk-ugc">{v.message}</dd>
              </>
            ) : null}
            <dt>{t("dir.admin.documents")}</dt>
            <dd>
              <ul className="hk-plainlist">
                {(v.documents ?? []).map((d) => (
                  <li key={d.id}>
                    <a className="hk-textlink" href={d.url} target="_blank" rel="noopener">
                      <bdi>{d.name || t("media.untitled")}</bdi>
                    </a>
                  </li>
                ))}
              </ul>
            </dd>
            {v.reason ? (
              <>
                <dt>{t("moderation.reason")}</dt>
                <dd>
                  {reasonText(v.reason)}
                  {v.note ? ` · ${v.note}` : ""}
                </dd>
              </>
            ) : null}
          </dl>
          {tab === "pending" ? (
            <div className="hk-row">
              <Button busy={act.busy} onClick={() => void act.run(async () => (await api.post(`/admin/events/verifications/${v.id}/approve`, {}), await list.reload()), t("ev.admin.verified"))}>
                {t("dir.admin.approve")}
              </Button>
              <Button variant="ghost" onClick={() => (setRejecting(v), setReason(""), setNote(""))}>
                {t("dir.admin.reject")}
              </Button>
            </div>
          ) : null}
        </section>
      ))}
      {list.data ? <Pager page={page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}
      <FormDialog
        open={!!rejecting}
        title={t("dir.admin.reject")}
        submit={t("dir.admin.reject")}
        danger
        busy={dialog.busy}
        onClose={() => setRejecting(null)}
        onSubmit={async () => {
          if (!rejecting) return;
          if (await dialog.run(() => api.post(`/admin/events/verifications/${rejecting.id}/reject`, { reason, note }))) {
            setRejecting(null);
            act.setNotice(t("ev.admin.rejected"));
            await list.reload();
          }
        }}
      >
        {dialog.error ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        <ReasonFields action="reject" type="verification" reason={reason} note={note} onReason={setReason} onNote={setNote} error={{ reason: fieldError(dialog.error, "reason", t), note: fieldError(dialog.error, "note", t) }} />
      </FormDialog>
    </>
  );
}
