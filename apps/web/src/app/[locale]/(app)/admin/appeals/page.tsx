"use client";

import Link from "next/link";
import { useState } from "react";

import { FilterTabs, FormDialog, TextArea, useAction } from "@/components/kit";
import { History, ReasonFields, useReasonText } from "@/components/moderation";
import { MaskedValue } from "@/components/security";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Badge, Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type AdminAppeal, type AppealStatus, type Page, type ReasonLabels } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Deciding = { appeal: AdminAppeal; outcome: "upheld" | "denied"; reason: string; note: string };
const TABS: AppealStatus[] = ["open", "upheld", "denied", "withdrawn"];

/** Appeals and correction requests from owners, authors and suspended accounts. Any reviewer may decide
 *  (owner's choice); upholding undoes the decision, denying is final and carries a reason. */
export default function AppealsPage() {
  const { t, locale, dateTime, number } = useI18n();
  const reasonText = useReasonText();
  const [tab, setTab] = useState<AppealStatus>("open");
  const [type, setType] = useState("");
  const [page, setPage] = useState(1);
  const q = new URLSearchParams({ status: tab, page: String(page), ...(type ? { subject_type: type } : {}) });
  const list = useData<Page<AdminAppeal> & { open: Record<string, number>; subject_types: string[] }>(`/admin/appeals?${q}`);
  const [deciding, setDeciding] = useState<Deciding | null>(null);
  const [history, setHistory] = useState<AdminAppeal | null>(null);
  const act = useAction();
  const dialog = useAction();
  const label = (code: string | null, own?: ReasonLabels) => (own ? (locale === "fa" ? own.fa : own.en) : reasonText(code));

  const decide = async () => {
    if (!deciding) return;
    const { appeal, outcome, reason, note } = deciding;
    const ok = await dialog.run(() => api.post(`/admin/appeals/${appeal.id}/decide`, { outcome, reason: outcome === "denied" ? reason || null : null, note }));
    if (ok) {
      setDeciding(null);
      act.setNotice(t(`appeals.done.${outcome}`));
      await list.reload();
    }
  };

  const typeOptions = [{ key: "", label: t("appeals.allTypes") }, ...(list.data?.subject_types ?? []).map((k) => ({ key: k, label: t(`appeals.subject.${k}`), count: list.data?.open[k] }))];

  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.group.trust")} title={t("appeals.admin.title")} />
      <p className="hk-muted">{t("appeals.admin.desc")}</p>
      <FilterTabs label={t("appeals.admin.filter")} value={tab} onChange={(k) => (setTab(k), setPage(1), act.setNotice(null))} options={TABS.map((k) => ({ key: k, label: t(`appeals.status.${k}`) }))} />
      <FilterTabs label={t("appeals.admin.type")} value={type} onChange={(k) => (setType(k), setPage(1))} options={typeOptions} />
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={tab === "open" ? t("appeals.admin.emptyOpen") : t("appeals.admin.empty")} tone="firuzeh" /> : null}
      {(list.data?.items ?? []).map((a) => (
        <section key={a.id} className="hk-panel">
          <div className="hk-row">
            <h2>
              <bdi>{a.subject?.label || t(`appeals.subject.${a.subject_type}`)}</bdi>
            </h2>
            <Badge tone="lajvard">{t(`appeals.subject.${a.subject_type}`)}</Badge>
            <Badge tone={a.decision === "suspended" ? "danger" : "zafaran"} dot>
              {t(`appeals.decision.${a.decision}`)}
            </Badge>
            {a.status !== "open" ? <Badge tone={a.status === "upheld" ? "firuzeh" : "neutral"}>{t(`appeals.status.${a.status}`)}</Badge> : null}
          </div>
          <dl className="hk-dl">
            <dt>{t("appeals.admin.appellant")}</dt>
            <dd>
              <bdi>{a.appellant_name}</bdi> · <MaskedValue value={a.appellant_email} />
            </dd>
            <dt>{t("appeals.admin.decisionReason")}</dt>
            <dd>{a.decision_reason ? label(a.decision_reason, a.decision_reason_labels) : t("appeals.admin.noReason")}</dd>
            <dt>{t("appeals.message")}</dt>
            <dd className="hk-ugc">
              <bdi>{a.message}</bdi>
            </dd>
            {a.media_ids.length ? (
              <>
                <dt>{t("appeals.documents")}</dt>
                <dd>
                  <ul className="hk-plainlist">
                    {a.media_ids.map((id, i) => (
                      <li key={id}>
                        <a className="hk-textlink" href={`/api/media/${id}/file`} target="_blank" rel="noopener">
                          {t("appeals.documentN", { n: number(i + 1) })}
                        </a>
                      </li>
                    ))}
                  </ul>
                </dd>
              </>
            ) : null}
            <dt>{t("appeals.admin.sent")}</dt>
            <dd>{dateTime(a.created_at)}</dd>
            {a.status !== "open" && a.decided_at ? (
              <>
                <dt>{t("appeals.admin.decided")}</dt>
                <dd>
                  {dateTime(a.decided_at)}
                  {a.decided_by_name ? (
                    <>
                      {" · "}
                      <bdi>{a.decided_by_name}</bdi>
                    </>
                  ) : null}
                  {a.reason ? ` · ${label(a.reason, a.reason_labels)}` : ""}
                  {a.note ? (
                    <>
                      {" · "}
                      <bdi className="hk-ugc">{a.note}</bdi>
                    </>
                  ) : null}
                </dd>
              </>
            ) : null}
          </dl>
          <div className="hk-row">
            {a.status === "open" ? (
              <>
                <Button variant="firuzeh" onClick={() => (dialog.setError(null), setDeciding({ appeal: a, outcome: "upheld", reason: "", note: "" }))}>
                  {t("appeals.admin.uphold")}
                </Button>
                <Button variant="ghost" onClick={() => (dialog.setError(null), setDeciding({ appeal: a, outcome: "denied", reason: "", note: "" }))}>
                  {t("appeals.admin.deny")}
                </Button>
              </>
            ) : null}
            {a.subject_type !== "account" && a.subject_type !== "claim" && a.subject_type !== "verification" ? (
              <Button variant="ghost" size="sm" icon="clock" onClick={() => setHistory(a)}>
                {t("moderation.history")}
              </Button>
            ) : null}
            {a.subject_type === "account" ? (
              <Link className="hk-textlink" href={`/${locale}/admin/users/${a.subject_id}`}>
                {t("appeals.admin.openAccount")}
              </Link>
            ) : null}
          </div>
        </section>
      ))}
      {list.data ? <Pager page={page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}

      <FormDialog
        open={!!deciding}
        title={deciding ? t(`appeals.admin.${deciding.outcome === "upheld" ? "upholdTitle" : "denyTitle"}`) : ""}
        submit={deciding ? t(`appeals.admin.${deciding.outcome === "upheld" ? "uphold" : "deny"}`) : ""}
        danger={deciding?.outcome === "denied"}
        busy={dialog.busy}
        onClose={() => setDeciding(null)}
        onSubmit={() => void decide()}
      >
        {dialog.error && !fieldError(dialog.error, "reason", t) && !fieldError(dialog.error, "note", t) ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        {deciding ? (
          <>
            <p className="hk-muted">{t(deciding.outcome === "upheld" ? "appeals.admin.upholdBody" : "appeals.admin.denyBody")}</p>
            {deciding.outcome === "denied" ? (
              <ReasonFields
                action="appeal"
                type={deciding.appeal.subject_type}
                reason={deciding.reason}
                note={deciding.note}
                onReason={(v) => setDeciding({ ...deciding, reason: v })}
                onNote={(v) => setDeciding({ ...deciding, note: v })}
                error={{ reason: fieldError(dialog.error, "reason", t), note: fieldError(dialog.error, "note", t) }}
              />
            ) : (
              <TextArea label={t("moderation.note")} value={deciding.note} onChange={(v) => setDeciding({ ...deciding, note: v })} maxLength={1000} />
            )}
          </>
        ) : null}
      </FormDialog>

      <FormDialog open={!!history} title={t("moderation.history")} submit={t("common.close")} onSubmit={() => setHistory(null)} onClose={() => setHistory(null)}>
        {history ? <History type={history.subject_type} id={history.subject_id} /> : null}
      </FormDialog>
    </>
  );
}
