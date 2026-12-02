"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { FilterTabs, FormDialog, StatusBadge, useAction } from "@/components/kit";
import { History, ItemPreview, ReasonFields } from "@/components/moderation";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type ModerationStatus, type Queue, type QueueItem } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Tab = "pending" | "published" | "suspended" | "rejected";
type Decision = { item: QueueItem; to: Extract<ModerationStatus, "published" | "rejected" | "suspended">; reason: string; note: string };

/** What a reviewer can do from each status (the API's TRANSITIONS table). */
const ACTIONS: Record<Tab, Decision["to"][]> = { pending: ["published", "rejected"], published: ["suspended"], suspended: ["published"], rejected: [] };

export default function ModerationPage() {
  return (
    <Suspense fallback={<Loading rows={3} />}>
      <Moderation />
    </Suspense>
  );
}

/* One queue per content type (files, businesses, reviews, replies, offers); the address can choose one (?type=). */
function Moderation() {
  const { t, dateTime, locale } = useI18n();
  const sp = useSearchParams();
  const [type, setType] = useState(sp.get("type") ?? "media");
  const [tab, setTab] = useState<Tab>("pending");
  const [page, setPage] = useState(1);
  const queue = useData<Queue>(`/admin/moderation/queue?type=${encodeURIComponent(type)}&status=${tab}&page=${page}`);
  const [decision, setDecision] = useState<Decision | null>(null);
  const [history, setHistory] = useState<QueueItem | null>(null);
  const act = useAction();
  const dialog = useAction();

  const decide = async (d: Decision) => {
    const needsReason = d.to !== "published";
    const runner = needsReason ? dialog : act;
    const ok = await runner.run(() => api.post(`/admin/moderation/${d.item.type}/${d.item.id}/transition`, { status: d.to, reason: d.reason || null, note: d.note }));
    if (ok) {
      act.setNotice(t(`moderation.done.${d.to}`, { name: d.item.label }));
      setDecision(null);
      await queue.reload();
    }
  };

  const actionLabel = (status: Tab, to: Decision["to"]) => (status === "suspended" && to === "published" ? t("moderation.reinstate") : t(`moderation.to.${to}`));

  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("moderation.title")} />
      <p className="hk-muted">{t("moderation.desc")}</p>
      <FilterTabs
        label={t("moderation.type")}
        value={type}
        onChange={(k) => (setType(k), setPage(1), act.setNotice(null))}
        options={(queue.data?.types ?? ["media"]).map((k) => ({ key: k, label: t(`moderation.type.${k}`), count: queue.data?.pending[k] }))}
      />
      <FilterTabs
        label={t("moderation.filter")}
        value={tab}
        onChange={(k) => (setTab(k), setPage(1), act.setNotice(null))}
        options={(["pending", "published", "suspended", "rejected"] as Tab[]).map((k) => ({ key: k, label: t(`moderation.status.${k}`), count: k === "pending" ? queue.data?.pending[type] : undefined }))}
      />
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {queue.error ? <Alert tone="danger">{errorText(queue.error, t)}</Alert> : null}
      {queue.loading && !queue.data ? <Loading rows={3} /> : null}
      {queue.data && queue.data.items.length === 0 ? <Empty title={tab === "pending" ? t("moderation.emptyPending") : t("moderation.empty")} tone="firuzeh" /> : null}
      {queue.data && queue.data.items.length > 0 ? (
        <div className="hk-media-grid">
          {queue.data.items.map((it) => (
            <article key={it.id} className="hk-media-card" aria-label={it.label}>
              {it.type === "media" ? (
                <ItemPreview kind={it.kind} url={it.url} label={it.label} />
              ) : (
                <div className="hk-preview">
                  <b>{t(`moderation.type.${it.type}`)}</b>
                  {it.rating != null ? <span>{t("moderation.rating", { n: it.rating })}</span> : null}
                  <p className="hk-ugc">{it.body ?? (locale === "fa" ? it.title_fa || it.title_en : it.title_en || it.title_fa) ?? it.label}</p>
                </div>
              )}
              <div className="hk-media-meta">
                <strong>
                  <bdi>{it.label}</bdi>
                </strong>
                <StatusBadge status={it.status} />
                <span>
                  {it.owner_email ? (
                  <>
                    {t("moderation.by")} <bdi>{it.owner_name}</bdi> · <span className="hk-ltr">{it.owner_email}</span>
                  </>
                ) : (
                  t("dir.admin.unclaimed")
                )}
                </span>
                <span>{dateTime(it.status_changed_at)}</span>
              </div>
              <div className="hk-media-actions">
                {ACTIONS[tab].map((to) => (
                  <Button
                    key={to}
                    size="sm"
                    variant={to === "published" ? "secondary" : "ghost"}
                    busy={act.busy && decision?.item.id === it.id}
                    onClick={() => {
                      dialog.setError(null);
                      const d: Decision = { item: it, to, reason: "", note: "" };
                      if (to === "published") void decide(d);
                      else setDecision(d);
                    }}
                  >
                    {actionLabel(tab, to)}
                  </Button>
                ))}
                {it.url ? (
                  <a className="hk-btn hk-btn-ghost hk-btn-sm" href={it.type === "media" ? it.url : `/${locale}${it.url}`} target="_blank" rel="noopener noreferrer">
                    {t("media.open")}
                  </a>
                ) : null}
                <Button size="sm" variant="ghost" icon="clock" onClick={() => setHistory(it)}>
                  {t("moderation.history")}
                </Button>
              </div>
            </article>
          ))}
        </div>
      ) : null}
      {queue.data ? <Pager page={page} size={queue.data.size} total={queue.data.total} onPage={setPage} /> : null}

      <FormDialog
        open={!!decision}
        title={decision ? t(`moderation.confirm.${decision.to}`, { name: decision.item.label }) : ""}
        submit={decision ? t(`moderation.to.${decision.to}`) : ""}
        danger
        busy={dialog.busy}
        onSubmit={() => decision && void decide(decision)}
        onClose={() => setDecision(null)}
      >
        {dialog.error && !fieldError(dialog.error, "reason", t) && !fieldError(dialog.error, "note", t) ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        {decision ? (
          <>
            <p className="hk-muted">{t("moderation.ownerIsTold")}</p>
            <ReasonFields
              action={decision.to === "suspended" ? "suspend" : "reject"}
              type={type}
              reason={decision.reason}
              note={decision.note}
              onReason={(v) => setDecision({ ...decision, reason: v })}
              onNote={(v) => setDecision({ ...decision, note: v })}
              error={{ reason: fieldError(dialog.error, "reason", t), note: fieldError(dialog.error, "note", t) }}
            />
          </>
        ) : null}
      </FormDialog>

      <FormDialog open={!!history} title={t("moderation.history")} submit={t("common.close")} onSubmit={() => setHistory(null)} onClose={() => setHistory(null)}>
        {history ? <History type={history.type} id={history.id} /> : null}
      </FormDialog>
    </>
  );
}
