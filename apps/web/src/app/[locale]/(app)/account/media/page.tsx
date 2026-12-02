"use client";

import Link from "next/link";
import { useRef, useState } from "react";

import { FormDialog, StatusBadge, useAction } from "@/components/kit";
import { ItemPreview } from "@/components/moderation";
import { Alert, ConfirmDialog, Empty, Loading, Pager } from "@/components/states";
import { Badge, Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type Media, type ModerationStatus, type MyMedia } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { fileSize } from "@/lib/names";
import { useData } from "@/lib/use-data";
import { useReasonText } from "@/components/moderation";
import { AppealButton } from "@/components/appeals";

/** What the owner can do from each status (the API's TRANSITIONS table, owner rows). */
function ownerMoves(status: ModerationStatus, preApproval: boolean): ModerationStatus[] {
  switch (status) {
    case "draft":
      return preApproval ? ["pending", "archived"] : ["published", "archived"];
    case "pending":
    case "published":
      return ["archived"];
    case "rejected":
      return ["pending", "archived"];
    case "archived":
      return ["draft"];
    default:
      return [];
  }
}

type AltDraft = { id: string; alt_en: string; alt_fa: string };

export default function MyMediaPage() {
  const { t, locale, number, dateTime } = useI18n();
  const reasonText = useReasonText();
  const [page, setPage] = useState(1);
  const list = useData<MyMedia>(`/me/media?page=${page}`);
  const input = useRef<HTMLInputElement>(null);
  const [alt, setAlt] = useState<AltDraft | null>(null);
  const [deleting, setDeleting] = useState<Media | null>(null);
  const up = useAction();
  const act = useAction();

  const upload = async (file: File | undefined) => {
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    const ok = await up.run(() => api.upload("/media", form), t("media.uploaded"));
    if (input.current) input.current.value = "";
    if (ok) {
      setPage(1);
      await list.reload();
    }
  };
  const move = async (m: Media, to: ModerationStatus) => {
    const ok = await act.run(() => api.post(`/media/${m.id}/status`, { status: to }), t(`media.moved.${to}`));
    if (ok) await list.reload();
  };
  const saveAlt = async () => {
    if (!alt) return;
    const ok = await act.run(() => api.patch(`/media/${alt.id}`, { alt_en: alt.alt_en, alt_fa: alt.alt_fa }), t("media.altSaved"));
    if (ok) {
      setAlt(null);
      await list.reload();
    }
  };
  const remove = async () => {
    if (!deleting) return;
    await act.run(() => api.del(`/media/${deleting.id}`), t("media.deleted"));
    setDeleting(null);
    await list.reload();
  };

  const d = list.data;
  const percent = d ? Math.min(100, Math.round((d.used_bytes / Math.max(1, d.quota_bytes)) * 100)) : 0;

  return (
    <>
      <SectionHead as="h1" eyebrow={t("account.title")} title={t("media.title")} />
      <p className="hk-muted">{t("media.desc")}</p>
      <div className="hk-upload">
        <input
          ref={input}
          id="hk-upload"
          type="file"
          className="hk-sr"
          accept="image/jpeg,image/png,image/webp,application/pdf"
          onChange={(e) => void upload(e.target.files?.[0])}
        />
        <Button icon="plus" busy={up.busy} onClick={() => input.current?.click()}>
          {t("media.upload")}
        </Button>
        <span className="hk-muted">{t("media.uploadHelp")}</span>
      </div>
      {up.notice ? <Alert tone="success">{up.notice}</Alert> : null}
      {up.error ? <Alert tone="danger">{errorText(up.error, t)}</Alert> : null}
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {d ? (
        <div className="hk-form" style={{ gap: 6 }}>
          <span className="hk-cell-sub">{t("media.space", { used: fileSize(d.used_bytes, number, t), total: fileSize(d.quota_bytes, number, t) })}</span>
          <div className="hk-meter" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} aria-label={t("media.spaceLabel")}>
            <span style={{ width: `${percent}%` }} />
          </div>
          {d.pre_approval ? <Alert tone="info">{t("media.preApproval")}</Alert> : null}
        </div>
      ) : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !d ? <Loading rows={3} /> : null}
      {d && d.items.length === 0 ? (
        <Empty title={t("media.empty")} tone="firuzeh">
          <p>{t("media.emptyHint")}</p>
        </Empty>
      ) : null}
      {d && d.items.length > 0 ? (
        <div className="hk-media-grid">
          {d.items.map((m) => {
            const altText = locale === "fa" ? m.alt_fa || m.alt_en : m.alt_en || m.alt_fa;
            return (
              <article key={m.id} className="hk-media-card" aria-label={m.original_name || t("media.untitled")}>
                <ItemPreview kind={m.kind} url={m.url} label={altText || m.original_name} />
                <div className="hk-media-meta">
                  <strong>
                    <bdi>{m.original_name || t("media.untitled")}</bdi>
                  </strong>
                  <div className="hk-row">
                    <StatusBadge status={m.status} />
                    <Badge tone={m.visibility === "public" ? "lajvard" : "neutral"}>{t(`media.visibility.${m.visibility}`)}</Badge>
                  </div>
                  {m.status_reason ? (
                    <span>
                      {t("moderation.reason")}: {reasonText(m.status_reason)}
                      {m.status_note ? (
                        <>
                          {" · "}
                          <bdi className="hk-ugc">{m.status_note}</bdi>
                        </>
                      ) : null}
                    </span>
                  ) : null}
                  {m.status === "rejected" || m.status === "suspended" ? <AppealButton subjectType="media" subjectId={m.id} /> : null}
                  <span>
                    {fileSize(m.size, number, t)} · {dateTime(m.created_at)}
                  </span>
                </div>
                <div className="hk-media-actions">
                  {ownerMoves(m.status, d.pre_approval).map((to) => (
                    <Button key={to} size="sm" variant="secondary" busy={act.busy} onClick={() => void move(m, to)}>
                      {t(`media.move.${to}`)}
                    </Button>
                  ))}
                  {m.status === "published" && m.visibility === "public" ? (
                    <Link className="hk-btn hk-btn-ghost hk-btn-sm" href={`/${locale}/media/${m.id}`}>
                      {t("media.view")}
                    </Link>
                  ) : (
                    <a className="hk-btn hk-btn-ghost hk-btn-sm" href={m.url} target="_blank" rel="noopener noreferrer">
                      {t("media.open")}
                    </a>
                  )}
                  {m.kind === "image" ? (
                    <Button size="sm" variant="ghost" icon="edit" onClick={() => setAlt({ id: m.id, alt_en: m.alt_en, alt_fa: m.alt_fa })}>
                      {t("media.alt")}
                    </Button>
                  ) : null}
                  <Button size="sm" variant="ghost" icon="x" onClick={() => setDeleting(m)}>
                    {t("common.delete")}
                  </Button>
                </div>
              </article>
            );
          })}
        </div>
      ) : null}
      {d ? <Pager page={page} size={d.size} total={d.total} onPage={setPage} /> : null}

      <FormDialog open={!!alt} title={t("media.alt")} submit={t("common.save")} busy={act.busy} onSubmit={() => void saveAlt()} onClose={() => setAlt(null)}>
        <p className="hk-muted">{t("media.altHelp")}</p>
        {alt ? (
          <>
            <Field label={t("media.altFa")} lang="fa" dir="rtl" value={alt.alt_fa} maxLength={300} onChange={(e) => setAlt({ ...alt, alt_fa: e.target.value })} />
            <Field label={t("media.altEn")} lang="en" dir="ltr" value={alt.alt_en} maxLength={300} onChange={(e) => setAlt({ ...alt, alt_en: e.target.value })} />
          </>
        ) : null}
      </FormDialog>
      <ConfirmDialog open={!!deleting} title={t("media.deleteTitle")} confirm={t("common.delete")} busy={act.busy} onConfirm={() => void remove()} onCancel={() => setDeleting(null)}>
        <p>{t("media.deleteBody")}</p>
      </ConfirmDialog>
    </>
  );
}
