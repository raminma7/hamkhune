"use client";

import Link from "next/link";
import { useState } from "react";

import { FilterTabs, FormDialog, StatusBadge, useAction } from "@/components/kit";
import { History, ReasonFields } from "@/components/moderation";
import { MaskedValue } from "@/components/security";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Rating } from "@/components/business";
import { Badge, Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type AdminReview, type ModerationStatus, type Page } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Decision = { review: AdminReview; to: "published" | "rejected" | "suspended"; reason: string; note: string };
const STATUSES: (ModerationStatus | "all")[] = ["all", "pending", "published", "rejected", "suspended", "archived"];

/** Review moderation: every review with its business and author, filters by status and rating, and the same decisions
 *  as the moderation queue (with reasons the owner sees). */
export default function ReviewsAdmin() {
  const { t, locale, dateTime, number } = useI18n();
  const [status, setStatus] = useState<ModerationStatus | "all">("pending");
  const [rating, setRating] = useState("all");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ page: String(page) });
  if (status !== "all") params.set("status", status);
  if (rating !== "all") params.set("rating", rating);
  if (query) params.set("q", query);
  const list = useData<Page<AdminReview> & { counts: Record<string, number> }>(`/admin/directory/reviews?${params}`);
  const [decision, setDecision] = useState<Decision | null>(null);
  const [history, setHistory] = useState<AdminReview | null>(null);
  const act = useAction();
  const dialog = useAction();

  const decide = async (d: Decision) => {
    const ok = await dialog.run(() => api.post(`/admin/moderation/review/${d.review.id}/transition`, { status: d.to, reason: d.to === "published" ? null : d.reason || null, note: d.note }));
    if (ok) {
      setDecision(null);
      act.setNotice(t(`moderation.done.${d.to}`, { name: d.review.business.name }));
      await list.reload();
    }
  };

  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.group.content")} title={t("rvadmin.title")} />
      <p className="hk-muted">{t("rvadmin.desc")}</p>
      <FilterTabs
        label={t("moderation.filter")}
        value={status}
        onChange={(k) => (setStatus(k), setPage(1), act.setNotice(null))}
        options={STATUSES.map((k) => ({ key: k, label: k === "all" ? t("common.all") : t(`moderation.status.${k}`), count: k !== "all" ? list.data?.counts[k] : undefined }))}
      />
      <form
        className="hk-row"
        onSubmit={(e) => {
          e.preventDefault();
          setQuery(q.trim());
          setPage(1);
        }}
      >
        <Field label={t("rvadmin.search")} value={q} onChange={(e) => setQ(e.target.value)} />
        <FilterTabs label={t("rvadmin.rating")} value={rating} onChange={(k) => (setRating(k), setPage(1))} options={["all", "5", "4", "3", "2", "1"].map((k) => ({ key: k, label: k === "all" ? t("rvadmin.anyRating") : t("rvadmin.stars", { count: Number(k) }) }))} />
        <Button type="submit" variant="secondary" icon="search">
          {t("common.search")}
        </Button>
      </form>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={t("rvadmin.empty")} tone="firuzeh" /> : null}
      {list.data && list.data.items.length ? (
        <ul className="hk-notes">
          {list.data.items.map((r) => (
            <li key={r.id} className="hk-note">
              <div className="hk-note-body">
                <div className="hk-row">
                  <Rating value={number(r.rating)} />
                  <StatusBadge status={r.status} />
                  {r.author_flagged ? (
                    <Badge tone="zafaran" dot>
                      {t("trust.flagged")}
                    </Badge>
                  ) : null}
                </div>
                <span>
                  {t("rvadmin.about")}{" "}
                  <Link className="hk-textlink" href={`/${locale}/businesses/${r.business.slug}`}>
                    <bdi>{r.business.name}</bdi>
                  </Link>
                </span>
                <p lang={r.lang} dir="auto" className="hk-ugc">
                  {r.body}
                </p>
                <span className="hk-cell-sub">
                  <bdi>{r.author_name}</bdi> · <MaskedValue value={r.author_email} target={{ type: "user", id: r.author_id, field: "email" }} /> · {dateTime(r.created_at)}
                  {r.edited_at ? ` · ${t("rvadmin.edited")}` : ""}
                </span>
                <div className="hk-media-actions">
                  {r.status === "pending" || r.status === "rejected" ? (
                    <Button size="sm" variant="firuzeh" onClick={() => (dialog.setError(null), setDecision({ review: r, to: "published", reason: "", note: "" }))}>
                      {t("moderation.to.published")}
                    </Button>
                  ) : null}
                  {r.status === "pending" ? (
                    <Button size="sm" variant="ghost" onClick={() => (dialog.setError(null), setDecision({ review: r, to: "rejected", reason: "", note: "" }))}>
                      {t("moderation.to.rejected")}
                    </Button>
                  ) : null}
                  {r.status === "published" ? (
                    <Button size="sm" variant="ghost" onClick={() => (dialog.setError(null), setDecision({ review: r, to: "suspended", reason: "", note: "" }))}>
                      {t("moderation.to.suspended")}
                    </Button>
                  ) : null}
                  {r.status === "suspended" ? (
                    <Button size="sm" variant="secondary" onClick={() => (dialog.setError(null), setDecision({ review: r, to: "published", reason: "", note: "" }))}>
                      {t("rvadmin.reinstate")}
                    </Button>
                  ) : null}
                  <Button size="sm" variant="ghost" icon="clock" onClick={() => setHistory(r)}>
                    {t("moderation.history")}
                  </Button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      ) : null}
      {list.data ? <Pager page={page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}

      <FormDialog
        open={!!decision}
        title={decision ? t(`moderation.confirm.${decision.to}`, { name: t("rvadmin.reviewOf", { name: decision.review.business.name }) }) : ""}
        submit={decision ? t(`moderation.to.${decision.to}`) : ""}
        danger={decision?.to !== "published"}
        busy={dialog.busy}
        onSubmit={() => decision && void decide(decision)}
        onClose={() => setDecision(null)}
      >
        {dialog.error && !fieldError(dialog.error, "reason", t) && !fieldError(dialog.error, "note", t) ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        {decision ? (
          decision.to === "published" ? (
            <p className="hk-muted">{t("moderation.ownerIsTold")}</p>
          ) : (
            <>
              <p className="hk-muted">{t("moderation.ownerIsTold")}</p>
              <ReasonFields
                action={decision.to === "suspended" ? "suspend" : "reject"}
                type="review"
                reason={decision.reason}
                note={decision.note}
                onReason={(v) => setDecision({ ...decision, reason: v })}
                onNote={(v) => setDecision({ ...decision, note: v })}
                error={{ reason: fieldError(dialog.error, "reason", t), note: fieldError(dialog.error, "note", t) }}
              />
            </>
          )
        ) : null}
      </FormDialog>
      <FormDialog open={!!history} title={t("moderation.history")} submit={t("common.close")} onSubmit={() => setHistory(null)} onClose={() => setHistory(null)}>
        {history ? <History type="review" id={history.id} /> : null}
      </FormDialog>
    </>
  );
}
