"use client";

import { useState } from "react";

import { FilterTabs, FormDialog, StatusBadge, useAction } from "@/components/kit";
import { History, ItemPreview } from "@/components/moderation";
import { Alert, ConfirmDialog, Empty, Loading, Pager } from "@/components/states";
import { Badge, Button, SearchBar, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type Media, type Page } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { fileSize } from "@/lib/names";
import { useData } from "@/lib/use-data";

type Kind = "all" | "image" | "document";

export default function AdminMediaPage() {
  const { t, number, dateTime } = useI18n();
  const [q, setQ] = useState("");
  const [kind, setKind] = useState<Kind>("all");
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ page: String(page), size: "24" });
  if (q) params.set("q", q);
  if (kind !== "all") params.set("kind", kind);
  const list = useData<Page<Media>>(`/admin/media?${params}`);
  const [deleting, setDeleting] = useState<Media | null>(null);
  const [history, setHistory] = useState<Media | null>(null);
  const act = useAction();

  const remove = async () => {
    if (!deleting) return;
    await act.run(() => api.del(`/admin/media/${deleting.id}`), t("media.deleted"));
    setDeleting(null);
    await list.reload();
  };

  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("media.adminTitle")} />
      <p className="hk-muted">{t("media.adminDesc")}</p>
      <SearchBar placeholder={t("media.searchPlaceholder")} button={t("common.search")} onSubmit={(v) => (setQ(v.trim()), setPage(1))} />
      <FilterTabs
        label={t("media.kind")}
        value={kind}
        onChange={(k) => (setKind(k), setPage(1))}
        options={[
          { key: "all", label: t("common.all") },
          { key: "image", label: t("media.images") },
          { key: "document", label: t("media.documents") },
        ]}
      />
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && list.data.items.length === 0 ? <Empty title={q ? t("common.noResults") : t("media.adminEmpty")} tone="lajvard" /> : null}
      {list.data && list.data.items.length > 0 ? (
        <div className="hk-media-grid">
          {list.data.items.map((m) => (
            <article key={m.id} className="hk-media-card" aria-label={m.original_name || m.id}>
              <ItemPreview kind={m.kind} url={m.url} label={(m.alt_en || m.alt_fa || m.original_name) ?? ""} />
              <div className="hk-media-meta">
                <strong>
                  <bdi>{m.original_name || t("media.untitled")}</bdi>
                </strong>
                <div className="hk-row">
                  <StatusBadge status={m.status} />
                  <Badge tone={m.visibility === "public" ? "lajvard" : "neutral"}>{t(`media.visibility.${m.visibility}`)}</Badge>
                </div>
                <span>
                  {t("moderation.by")} <bdi>{m.owner_name}</bdi> · <span className="hk-ltr">{m.owner_email}</span>
                </span>
                <span>
                  {fileSize(m.size, number, t)}
                  {m.width && m.height ? ` · ${number(m.width)}×${number(m.height)}` : ""} · {dateTime(m.created_at)}
                </span>
              </div>
              <div className="hk-media-actions">
                <a className="hk-btn hk-btn-ghost hk-btn-sm" href={m.url} target="_blank" rel="noopener noreferrer">
                  {t("media.open")}
                </a>
                <Button size="sm" variant="ghost" icon="clock" onClick={() => setHistory(m)}>
                  {t("moderation.history")}
                </Button>
                <Button size="sm" variant="ghost" icon="x" onClick={() => setDeleting(m)}>
                  {t("common.delete")}
                </Button>
              </div>
            </article>
          ))}
        </div>
      ) : null}
      {list.data ? <Pager page={page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}

      <ConfirmDialog open={!!deleting} title={t("media.deleteTitle")} confirm={t("common.delete")} busy={act.busy} onConfirm={() => void remove()} onCancel={() => setDeleting(null)}>
        <p>{t("media.adminDeleteBody")}</p>
      </ConfirmDialog>
      <FormDialog open={!!history} title={t("moderation.history")} submit={t("common.close")} onSubmit={() => setHistory(null)} onClose={() => setHistory(null)}>
        {history ? <History type="media" id={history.id} /> : null}
      </FormDialog>
    </>
  );
}
