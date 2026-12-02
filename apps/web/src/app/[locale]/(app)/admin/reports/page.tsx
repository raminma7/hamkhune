"use client";

import { useState } from "react";

import { Check, FilterTabs, FormDialog, StatusBadge, TextArea, useAction } from "@/components/kit";
import { History, ItemPreview, ReasonFields } from "@/components/moderation";
import { MaskedValue } from "@/components/security";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Badge, Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type Page, type Report } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";
import { useReasonText } from "@/components/moderation";

type Tab = "open" | "resolved" | "dismissed";
type Closing = { report: Report; mode: "resolve" | "dismiss"; suspend: boolean; reason: string; note: string };

export default function ReportsPage() {
  const { t, dateTime, locale } = useI18n();
  const reasonText = useReasonText();
  const { can } = useSession();
  const [tab, setTab] = useState<Tab>("open");
  const [page, setPage] = useState(1);
  const list = useData<Page<Report>>(`/admin/reports?status=${tab}&page=${page}`);
  const [closing, setClosing] = useState<Closing | null>(null);
  const [history, setHistory] = useState<Report | null>(null);
  const act = useAction();
  const dialog = useAction();

  const submit = async () => {
    if (!closing) return;
    const { report, mode } = closing;
    const ok = await dialog.run(() =>
      mode === "dismiss"
        ? api.post(`/admin/reports/${report.id}/dismiss`, { note: closing.note })
        : api.post(`/admin/reports/${report.id}/resolve`, { note: closing.note, suspend: closing.suspend, reason: closing.suspend ? closing.reason || null : null }),
    );
    if (ok) {
      act.setNotice(mode === "dismiss" ? t("reports.dismissed") : t("reports.resolved"));
      setClosing(null);
      await list.reload();
    }
  };

  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("reports.title")} />
      <p className="hk-muted">{t("reports.desc")}</p>
      <FilterTabs
        label={t("reports.filter")}
        value={tab}
        onChange={(k) => (setTab(k), setPage(1), act.setNotice(null))}
        options={(["open", "resolved", "dismissed"] as Tab[]).map((k) => ({ key: k, label: t(`reports.status.${k}`) }))}
      />
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && list.data.items.length === 0 ? <Empty title={tab === "open" ? t("reports.emptyOpen") : t("reports.empty")} tone="firuzeh" /> : null}
      {list.data && list.data.items.length > 0 ? (
        <ul className="hk-notes">
          {list.data.items.map((r) => (
            <li key={r.id} className="hk-note">
              <div style={{ width: 120, flex: "none" }}>
                {r.target ? <ItemPreview kind={r.target.kind} url={r.target.url} label={r.target.label} height={110} /> : <Badge tone="neutral">{t("reports.itemGone")}</Badge>}
              </div>
              <div className="hk-note-body">
                <div className="hk-row">
                  <strong>{r.reason_labels ? (locale === "fa" ? r.reason_labels.fa : r.reason_labels.en) : reasonText(r.reason)}</strong>
                  {r.target ? <StatusBadge status={r.target.status} /> : null}
                  {r.status === "open" && r.open_reports > 1 ? <Badge tone="zafaran">{t("reports.others", { count: r.open_reports })}</Badge> : null}
                </div>
                {r.target ? (
                  <span>
                    {t("reports.about")} <bdi className="hk-ugc">{r.target.label}</bdi>
                  </span>
                ) : null}
                {r.details ? (
                  <p>
                    <bdi className="hk-ugc">{r.details}</bdi>
                  </p>
                ) : null}
                <span className="hk-cell-sub">
                  {t("reports.reportedBy")} <bdi>{r.reporter_name ?? "—"}</bdi> <MaskedValue value={r.reporter_email} target={{ type: "user", id: r.reporter_id, field: "email" }} /> · {dateTime(r.created_at)}
                </span>
                {r.status !== "open" ? (
                  <span className="hk-cell-sub">
                    {t(`reports.status.${r.status}`)} · <span className="hk-ltr">{r.resolved_by_email ?? ""}</span>
                    {r.resolved_at ? ` · ${dateTime(r.resolved_at)}` : ""}
                    {r.resolution_note ? (
                      <>
                        {" · "}
                        <bdi className="hk-ugc">{r.resolution_note}</bdi>
                      </>
                    ) : null}
                  </span>
                ) : null}
                <div className="hk-media-actions">
                  {r.status === "open" ? (
                    <>
                      <Button size="sm" variant="secondary" onClick={() => (dialog.setError(null), setClosing({ report: r, mode: "resolve", suspend: false, reason: r.reason, note: "" }))}>
                        {t("reports.resolve")}
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => (dialog.setError(null), setClosing({ report: r, mode: "dismiss", suspend: false, reason: "", note: "" }))}>
                        {t("reports.dismiss")}
                      </Button>
                    </>
                  ) : null}
                  {r.target?.url ? (
                    <a className="hk-btn hk-btn-ghost hk-btn-sm" href={r.target.url} target="_blank" rel="noopener noreferrer">
                      {t("media.open")}
                    </a>
                  ) : null}
                  {r.target ? (
                    <Button size="sm" variant="ghost" icon="clock" onClick={() => setHistory(r)}>
                      {t("moderation.history")}
                    </Button>
                  ) : null}
                </div>
              </div>
            </li>
          ))}
        </ul>
      ) : null}
      {list.data ? <Pager page={page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}

      <FormDialog
        open={!!closing}
        title={closing?.mode === "dismiss" ? t("reports.dismissTitle") : t("reports.resolveTitle")}
        submit={closing?.mode === "dismiss" ? t("reports.dismiss") : t("reports.resolve")}
        busy={dialog.busy}
        danger={!!closing?.suspend}
        onSubmit={() => void submit()}
        onClose={() => setClosing(null)}
      >
        {dialog.error && !fieldError(dialog.error, "reason", t) && !fieldError(dialog.error, "note", t) ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        {closing ? (
          <>
            {closing.mode === "resolve" && closing.report.target?.status === "published" && can("moderation.review") ? (
              <Check label={t("reports.suspendToo")} hint={t("reports.suspendHint")} checked={closing.suspend} onChange={(v) => setClosing({ ...closing, suspend: v })} />
            ) : null}
            {closing.suspend ? (
              <ReasonFields
                action="suspend"
                type={closing.report.target_type}
                reason={closing.reason}
                note={closing.note}
                onReason={(v) => setClosing({ ...closing, reason: v })}
                onNote={(v) => setClosing({ ...closing, note: v })}
                error={{ reason: fieldError(dialog.error, "reason", t), note: fieldError(dialog.error, "note", t) }}
              />
            ) : (
              <TextArea label={t("reports.note")} value={closing.note} onChange={(v) => setClosing({ ...closing, note: v })} maxLength={1000} />
            )}
          </>
        ) : null}
      </FormDialog>

      <FormDialog open={!!history} title={t("moderation.history")} submit={t("common.close")} onSubmit={() => setHistory(null)} onClose={() => setHistory(null)}>
        {history ? <History type={history.target_type} id={history.target_id} /> : null}
      </FormDialog>
    </>
  );
}
