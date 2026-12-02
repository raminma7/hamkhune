"use client";

import Link from "next/link";
import { useState } from "react";

import { FilterTabs, FormDialog, useAction } from "@/components/kit";
import { ReasonFields } from "@/components/moderation";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Badge, Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type Claim, type Page } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useData } from "@/lib/use-data";
import { useReasonText } from "@/components/moderation";
import { MaskedValue } from "@/components/security";

type Tab = "pending" | "approved" | "rejected";

/** Requests to claim a listing or verify a business, with their private documents. Approving makes the person the owner
 *  (claims) and marks the business verified; it never depends on a paid plan. */
export default function Claims() {
  const { t, locale, dateTime } = useI18n();
  const reasonText = useReasonText();
  const [tab, setTab] = useState<Tab>("pending");
  const [page, setPage] = useState(1);
  const list = useData<Page<Claim>>(`/admin/directory/claims?status=${tab}&page=${page}`);
  const [rejecting, setRejecting] = useState<Claim | null>(null);
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const act = useAction();
  const dialog = useAction();
  return (
    <>
      <SectionHead as="h1" eyebrow={t("dir.admin.businesses")} title={t("dir.admin.claims")} />
      <p className="hk-muted">{t("dir.admin.claimsDesc")}</p>
      <FilterTabs label={t("moderation.filter")} value={tab} onChange={(k) => (setTab(k), setPage(1))} options={(["pending", "approved", "rejected"] as Tab[]).map((k) => ({ key: k, label: t(`claim.status.${k}`) }))} />
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={t("dir.admin.noClaims")} tone="firuzeh" /> : null}
      {(list.data?.items ?? []).map((c) => (
        <section key={c.id} className="hk-panel">
          <div className="hk-row">
            <h2>
              <Link className="hk-textlink" href={`/${locale}/businesses/${c.business?.slug}`}>
                <bdi>{c.business?.name}</bdi>
              </Link>
            </h2>
            <Badge tone="lajvard">{t(`claim.kind.${c.kind}`)}</Badge>
            {c.claimed && c.kind === "claim" && tab === "pending" ? <Badge tone="danger">{t("dir.admin.alreadyClaimed")}</Badge> : null}
          </div>
          <dl className="hk-dl">
            <dt>{t("dir.admin.requester")}</dt>
            <dd>
              <bdi>{c.user?.name}</bdi> · {c.user ? <MaskedValue value={c.user.email} target={{ type: "user", id: c.user.id, field: "email" }} /> : null}
            </dd>
            <dt>{t("dir.admin.sent")}</dt>
            <dd>{dateTime(c.created_at)}</dd>
            {c.message ? (
              <>
                <dt>{t("claim.message")}</dt>
                <dd className="hk-ugc">{c.message}</dd>
              </>
            ) : null}
            <dt>{t("dir.admin.documents")}</dt>
            <dd>
              <ul className="hk-plainlist">
                {(c.documents ?? []).map((d) => (
                  <li key={d.id}>
                    <a className="hk-textlink" href={d.url} target="_blank" rel="noopener">
                      <bdi>{d.name || t("media.untitled")}</bdi>
                    </a>
                  </li>
                ))}
              </ul>
            </dd>
            {c.reason ? (
              <>
                <dt>{t("moderation.reason")}</dt>
                <dd>
                  {reasonText(c.reason)}
                  {c.note ? ` · ${c.note}` : ""}
                </dd>
              </>
            ) : null}
          </dl>
          {tab === "pending" ? (
            <div className="hk-row">
              <Button variant="firuzeh" busy={act.busy} onClick={() => void act.run(async () => (await api.post(`/admin/directory/claims/${c.id}/approve`, {}), await list.reload()), t("dir.admin.claimApproved"))}>
                {t("dir.admin.approve")}
              </Button>
              <Button variant="ghost" onClick={() => (setRejecting(c), setReason(""), setNote(""))}>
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
          const ok = await dialog.run(() => api.post(`/admin/directory/claims/${rejecting.id}/reject`, { reason, note }));
          if (ok) {
            setRejecting(null);
            act.setNotice(t("dir.admin.claimRejected"));
            await list.reload();
          }
        }}
      >
        {dialog.error ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        <ReasonFields action="reject" type="claim" reason={reason} note={note} onReason={setReason} onNote={setNote} error={{ reason: fieldError(dialog.error, "reason", t), note: fieldError(dialog.error, "note", t) }} />
      </FormDialog>
    </>
  );
}
