"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { ReportDialog } from "@/components/business";
import { StatusBadge, TextArea, useAction } from "@/components/kit";
import { LoadProblem, type Group, type GroupComment, type GroupPost } from "@/components/groups";
import { Alert, ConfirmDialog, Empty, Loading } from "@/components/states";
import { Badge, Button, Field, Icon } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, ApiError } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type PostDetail = GroupPost & { comments: GroupComment[]; group: { slug: string; name: string }; can_comment: boolean };
type Reporting = { type: "group_post" | "group_comment"; id: string };

/** A discussion with its comments (one level). Authors edit and delete their own words; the group's admins hide, pin
 *  and close; anyone signed in can report to the site's moderators. */
export default function PostPage() {
  const { slug, id } = useParams<{ slug: string; id: string }>();
  const { t, locale, date } = useI18n();
  const router = useRouter();
  const base = `/groups/${encodeURIComponent(slug)}`;
  const post = useData<PostDetail>(`${base}/posts/${encodeURIComponent(id)}`);
  const group = useData<Group>(base);
  const [comment, setComment] = useState("");
  const [editing, setEditing] = useState<{ title: string; body: string } | null>(null);
  const [editingComment, setEditingComment] = useState<{ id: string; body: string } | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [reporting, setReporting] = useState<Reporting | null>(null);
  const act = useAction();
  const p = post.data;
  const g = group.data;
  if (post.error)
    return (
      <div className="hk-wrap hk-home-section hk-stack">
        {post.error instanceof ApiError && post.error.status === 404 && post.error.code !== "feature_disabled" ? (
          <Empty title={t("group.postNotFound")} tone="lajvard">
            <Link className="hk-textlink" href={`/${locale}/groups/${slug}`}>
              {t("group.backToGroup")}
            </Link>
          </Empty>
        ) : (
          <LoadProblem error={post.error} />
        )}
      </div>
    );
  if (!p)
    return (
      <div className="hk-wrap hk-home-section">
        <Loading rows={4} />
      </div>
    );
  const admin = !!g?.can.admin;
  const signedIn = !!g && (g.can.report || !!g.membership);
  const run = async (fn: () => Promise<unknown>, done?: string) => {
    const ok = await act.run(fn, done);
    if (ok) await post.reload();
    return ok;
  };
  const moderate = (action: string) => run(() => api.post(`${base}/posts/${p.id}/moderate`, { action }), t("common.saved"));
  return (
    <div className="hk-wrap hk-home-section hk-stack">
      <nav className="hk-crumbs" aria-label={t("place.breadcrumbs")}>
        <ol>
          <li><Link href={`/${locale}/groups`}>{t("groups.title")}</Link></li>
          <li>
            <Link href={`/${locale}/groups/${p.group.slug}`}>
              <bdi>{p.group.name}</bdi>
            </Link>
          </li>
        </ol>
      </nav>
      <div aria-live="polite">
        {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
        {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      </div>
      <article className={`hk-post${p.pinned ? " is-pinned" : ""}`}>
        <span className="hk-badges">
          {p.kind === "announcement" ? <Badge tone="brand">{t("group.kind.announcement")}</Badge> : null}
          {p.pinned ? <Badge tone="zafaran">{t("group.pinned")}</Badge> : null}
          {p.locked ? <Badge tone="neutral">{t("group.locked")}</Badge> : null}
          {p.hidden ? <Badge tone="danger">{t("group.hidden")}</Badge> : null}
          {p.status !== "published" ? <StatusBadge status={p.status} /> : null}
        </span>
        {editing ? (
          <form
            className="hk-stack"
            noValidate
            onSubmit={async (e) => {
              e.preventDefault();
              if (await run(() => api.patch(`${base}/posts/${p.id}`, editing), t("common.saved"))) setEditing(null);
            }}
          >
            <Field label={t("group.postTitle")} value={editing.title} maxLength={150} onChange={(e) => setEditing({ ...editing, title: e.target.value })} error={fieldError(act.error, "title", t)} />
            <TextArea label={t("group.postBody")} value={editing.body} maxLength={5000} onChange={(v) => setEditing({ ...editing, body: v })} error={fieldError(act.error, "body", t)} />
            <div className="hk-row">
              <Button type="submit" busy={act.busy}>
                {t("common.save")}
              </Button>
              <Button variant="secondary" onClick={() => setEditing(null)}>
                {t("common.cancel")}
              </Button>
            </div>
          </form>
        ) : (
          <>
            <h1 className="hk-shead-title">
              <bdi>{p.title || t("group.hiddenTitle")}</bdi>
            </h1>
            <span className="hk-meta">
              <Icon name="user" size={15} />
              <bdi>{p.author?.name ?? t("group.formerMember")}</bdi> · {date(p.created_at)}
              {p.edited_at ? ` · ${t("group.edited")}` : ""}
            </span>
            {p.body ? (
              <p className="hk-ugc">
                <bdi>{p.body}</bdi>
              </p>
            ) : (
              <p className="hk-muted">{t("group.hiddenBody")}</p>
            )}
          </>
        )}
        {p.status === "pending" && p.mine ? <p className="hk-muted hk-small">{t("group.pendingMine")}</p> : null}
        {!editing ? (
          <div className="hk-row">
            {p.mine && p.status !== "suspended" ? (
              <Button size="sm" variant="secondary" icon="edit" onClick={() => setEditing({ title: p.title, body: p.body })}>
                {t("common.edit")}
              </Button>
            ) : null}
            {p.mine ? (
              <Button size="sm" variant="ghost" onClick={() => setDeleting(true)}>
                {t("common.delete")}
              </Button>
            ) : null}
            {admin ? (
              <>
                <Button size="sm" variant="secondary" busy={act.busy} onClick={() => void moderate(p.pinned ? "unpin" : "pin")}>
                  {t(`group.postAction.${p.pinned ? "unpin" : "pin"}`)}
                </Button>
                <Button size="sm" variant="secondary" busy={act.busy} onClick={() => void moderate(p.locked ? "unlock" : "lock")}>
                  {t(`group.postAction.${p.locked ? "unlock" : "lock"}`)}
                </Button>
                <Button size="sm" variant="ghost" busy={act.busy} onClick={() => void moderate(p.hidden ? "unhide" : "hide")}>
                  {t(`group.postAction.${p.hidden ? "unhide" : "hide"}`)}
                </Button>
              </>
            ) : null}
            {signedIn && !p.mine ? (
              <Button size="sm" variant="ghost" onClick={() => setReporting({ type: "group_post", id: p.id })}>
                {t("group.reportPost")}
              </Button>
            ) : null}
          </div>
        ) : null}
      </article>

      <section className="hk-panel" aria-labelledby="comments-title">
        <h2 id="comments-title">{t("group.commentsTitle")}</h2>
        {!p.comments.length ? <p className="hk-muted">{t("group.noComments")}</p> : null}
        <div className="hk-comments">
          {p.comments.map((c) => (
            <div key={c.id} className="hk-comment">
              <span className="hk-meta">
                <b>
                  <bdi>{c.author?.name ?? t("group.formerMember")}</bdi>
                </b>{" "}
                · {date(c.created_at)}
                {c.edited_at ? ` · ${t("group.edited")}` : ""}
              </span>
              {c.hidden || c.status !== "published" ? (
                <span className="hk-badges">
                  {c.hidden ? <Badge tone="danger">{t("group.hidden")}</Badge> : null}
                  {c.status !== "published" ? <StatusBadge status={c.status} /> : null}
                </span>
              ) : null}
              {editingComment?.id === c.id ? (
                <form
                  className="hk-stack"
                  noValidate
                  onSubmit={async (e) => {
                    e.preventDefault();
                    if (await run(() => api.patch(`${base}/posts/${p.id}/comments/${c.id}`, { body: editingComment.body }), t("common.saved"))) setEditingComment(null);
                  }}
                >
                  <TextArea label={t("group.commentBody")} value={editingComment.body} maxLength={2000} onChange={(v) => setEditingComment({ id: c.id, body: v })} />
                  <div className="hk-row">
                    <Button type="submit" size="sm" busy={act.busy}>
                      {t("common.save")}
                    </Button>
                    <Button size="sm" variant="secondary" onClick={() => setEditingComment(null)}>
                      {t("common.cancel")}
                    </Button>
                  </div>
                </form>
              ) : c.body ? (
                <p className="hk-ugc">
                  <bdi>{c.body}</bdi>
                </p>
              ) : (
                <p className="hk-muted">{t("group.hiddenBody")}</p>
              )}
              <div className="hk-row">
                {c.mine && c.status !== "suspended" && editingComment?.id !== c.id ? (
                  <Button size="sm" variant="ghost" onClick={() => setEditingComment({ id: c.id, body: c.body })}>
                    {t("common.edit")}
                  </Button>
                ) : null}
                {c.mine ? (
                  <Button size="sm" variant="ghost" onClick={() => void run(() => api.del(`${base}/posts/${p.id}/comments/${c.id}`), t("group.commentDeleted"))}>
                    {t("common.delete")}
                  </Button>
                ) : null}
                {admin ? (
                  <Button size="sm" variant="ghost" onClick={() => void run(() => api.post(`${base}/posts/${p.id}/comments/${c.id}/moderate`, { action: c.hidden ? "unhide" : "hide" }), t("common.saved"))}>
                    {t(`group.commentAction.${c.hidden ? "unhide" : "hide"}`)}
                  </Button>
                ) : null}
                {signedIn && !c.mine ? (
                  <Button size="sm" variant="ghost" onClick={() => setReporting({ type: "group_comment", id: c.id })}>
                    {t("group.reportComment")}
                  </Button>
                ) : null}
              </div>
            </div>
          ))}
        </div>
        {p.can_comment ? (
          <form
            className="hk-stack"
            noValidate
            onSubmit={async (e) => {
              e.preventDefault();
              let held = false;
              const ok = await run(async () => {
                const c = await api.post<GroupComment>(`${base}/posts/${p.id}/comments`, { body: comment });
                held = c.status !== "published";
              });
              if (ok) {
                act.setNotice(held ? t("group.commentHeld") : t("group.commented"));
                setComment("");
              }
            }}
          >
            <TextArea label={t("group.addComment")} value={comment} maxLength={2000} onChange={setComment} error={fieldError(act.error, "body", t)} />
            <div className="hk-row">
              <Button type="submit" busy={act.busy} disabled={!comment.trim()}>
                {t("group.sendComment")}
              </Button>
            </div>
          </form>
        ) : (
          <p className="hk-muted hk-small">{p.locked ? t("group.lockedHint") : t("group.joinToComment")}</p>
        )}
      </section>

      <ConfirmDialog
        open={deleting}
        title={t("group.deletePost")}
        confirm={t("common.delete")}
        busy={act.busy}
        onCancel={() => setDeleting(false)}
        onConfirm={async () => {
          if (await act.run(() => api.del(`${base}/posts/${p.id}`))) router.push(`/${locale}/groups/${p.group.slug}`);
          setDeleting(false);
        }}
      >
        <p>{t("group.deletePostHelp")}</p>
      </ConfirmDialog>
      {reporting ? (
        <ReportDialog open onClose={() => setReporting(null)} targetType={reporting.type} targetId={reporting.id} title={reporting.type === "group_post" ? t("group.reportPost") : t("group.reportComment")} />
      ) : null}
    </div>
  );
}
