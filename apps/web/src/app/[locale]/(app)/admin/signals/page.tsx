"use client";

import Link from "next/link";
import { useState } from "react";

import { FilterTabs, FormDialog, StatusBadge, TextArea, useAction } from "@/components/kit";
import { MaskedValue } from "@/components/security";
import { Alert, ConfirmDialog, Empty, Loading, Pager } from "@/components/states";
import { Badge, Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type Page, type Signal } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Tab = "open" | "cleared" | "actioned";
type Closing = { signal: Signal; outcome: "cleared" | "actioned"; note: string };

/** Suspicious activity, spam and fraud: what the platform noticed, for a person to judge. Signals never suspend anyone;
 *  a flagged account's new content waits for review and its limits are stricter until someone lifts the flag. */
export default function SignalsPage() {
  const { t, locale, dateTime } = useI18n();
  const [tab, setTab] = useState<Tab>("open");
  const [kind, setKind] = useState("");
  const [page, setPage] = useState(1);
  const q = new URLSearchParams({ status: tab, page: String(page), ...(kind ? { kind } : {}) });
  const list = useData<Page<Signal> & { open: Record<string, number>; kinds: string[]; flagged_accounts: number }>(`/admin/signals?${q}`);
  const [closing, setClosing] = useState<Closing | null>(null);
  const [unflag, setUnflag] = useState<Signal | null>(null);
  const act = useAction();
  const dialog = useAction();

  const details = (s: Signal) => {
    const d = s.details as Record<string, number>;
    const n = d.count ?? d.copies ?? d.reports ?? d.links;
    return n !== undefined ? t(`trust.detail.${s.kind}`, { count: n }) : "";
  };

  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.group.trust")} title={t("trust.title")} />
      <p className="hk-muted">{t("trust.desc")}</p>
      {list.data ? <p className="hk-small">{t("trust.flaggedCount", { count: list.data.flagged_accounts })}</p> : null}
      <FilterTabs label={t("trust.filter")} value={tab} onChange={(k) => (setTab(k), setPage(1), act.setNotice(null))} options={(["open", "cleared", "actioned"] as Tab[]).map((k) => ({ key: k, label: t(`trust.status.${k}`) }))} />
      <FilterTabs
        label={t("trust.kindFilter")}
        value={kind}
        onChange={(k) => (setKind(k), setPage(1))}
        options={[{ key: "", label: t("trust.allKinds") }, ...(list.data?.kinds ?? []).map((k) => ({ key: k, label: t(`trust.kind.${k}`), count: list.data?.open[k] }))]}
      />
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={tab === "open" ? t("trust.emptyOpen") : t("trust.empty")} tone="firuzeh" /> : null}
      {list.data && list.data.items.length ? (
        <ul className="hk-notes">
          {list.data.items.map((s) => (
            <li key={s.id} className="hk-note">
              <div className="hk-note-body">
                <div className="hk-row">
                  <strong>{t(`trust.kind.${s.kind}`)}</strong>
                  <Badge tone="lajvard">{t(`trust.subject.${s.subject_type}`)}</Badge>
                  {s.subject.flagged ? <Badge tone="zafaran" dot>{t("trust.flagged")}</Badge> : null}
                </div>
                <p className="hk-small">{t(`trust.help.${s.kind}`)}</p>
                {details(s) ? <p className="hk-small">{details(s)}</p> : null}
                {s.subject_type === "user" ? (
                  <span>
                    <Link className="hk-textlink" href={`/${locale}/admin/users/${s.subject_id}`}>
                      <bdi>{s.subject.label ?? "—"}</bdi>
                    </Link>{" "}
                    · <MaskedValue value={s.subject.email} target={{ type: "user", id: s.subject_id, field: "email" }} />
                  </span>
                ) : s.subject_type === "network" ? (
                  <span className="hk-small">
                    {t("trust.network")} <span className="hk-ltr">{s.subject.label}</span>
                  </span>
                ) : null}
                {s.target ? (
                  <span className="hk-row">
                    <span>
                      {t(`moderation.type.${s.target.type}`)}: <bdi className="hk-ugc">{s.target.label}</bdi>
                    </span>
                    <StatusBadge status={s.target.status} />
                    <Link className="hk-textlink" href={`/${locale}/admin/moderation?type=${s.target.type}`}>
                      {t("trust.openQueue")}
                    </Link>
                  </span>
                ) : null}
                <span className="hk-cell-sub">
                  {dateTime(s.created_at)}
                  {s.resolved_at ? ` · ${t(`trust.status.${s.status}`)} ${dateTime(s.resolved_at)}` : ""}
                </span>
                {s.status === "open" ? (
                  <div className="hk-media-actions">
                    <Button size="sm" variant="secondary" onClick={() => (dialog.setError(null), setClosing({ signal: s, outcome: "cleared", note: "" }))}>
                      {t("trust.clear")}
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => (dialog.setError(null), setClosing({ signal: s, outcome: "actioned", note: "" }))}>
                      {t("trust.markActioned")}
                    </Button>
                    {s.subject_type === "user" && s.subject.flagged ? (
                      <Button size="sm" variant="ghost" onClick={() => setUnflag(s)}>
                        {t("trust.unflag")}
                      </Button>
                    ) : null}
                  </div>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      ) : null}
      {list.data ? <Pager page={page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}
      {list.data && tab === "open" ? <p className="hk-help">{t("trust.totalOpen", { count: Object.values(list.data.open).reduce((a, b) => a + b, 0) })}</p> : null}

      <FormDialog
        open={!!closing}
        title={closing ? t(closing.outcome === "cleared" ? "trust.clearTitle" : "trust.actionedTitle") : ""}
        submit={closing ? t(closing.outcome === "cleared" ? "trust.clear" : "trust.markActioned") : ""}
        busy={dialog.busy}
        onClose={() => setClosing(null)}
        onSubmit={async () => {
          if (!closing) return;
          const ok = await dialog.run(() => api.post(`/admin/signals/${closing.signal.id}/resolve`, { outcome: closing.outcome, note: closing.note }));
          if (ok) {
            act.setNotice(t(`trust.done.${closing.outcome}`));
            setClosing(null);
            await list.reload();
          }
        }}
      >
        {dialog.error ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        {closing ? (
          <>
            <p className="hk-muted">{t(closing.outcome === "cleared" ? "trust.clearBody" : "trust.actionedBody")}</p>
            <TextArea label={t("moderation.note")} value={closing.note} onChange={(v) => setClosing({ ...closing, note: v })} maxLength={500} />
          </>
        ) : null}
      </FormDialog>

      <ConfirmDialog
        open={!!unflag}
        title={t("trust.unflagTitle")}
        confirm={t("trust.unflag")}
        busy={act.busy}
        onCancel={() => setUnflag(null)}
        onConfirm={async () => {
          if (!unflag) return;
          const ok = await act.run(() => api.post(`/admin/users/${unflag.subject_id}/unflag`), t("trust.unflagged"));
          setUnflag(null);
          if (ok) await list.reload();
        }}
      >
        <p>{t("trust.unflagBody", { name: unflag?.subject.label ?? "" })}</p>
      </ConfirmDialog>
    </>
  );
}
