"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { ReportDialog } from "@/components/business";
import { Check, StatusBadge, TextArea, useAction } from "@/components/kit";
import { groupPlace, LoadProblem, PostCard, PrivacyBadge, signInHref, type Group, type GroupPost } from "@/components/groups";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Badge, Button, ButtonLink, Field, Icon, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, ApiError } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useData } from "@/lib/use-data";

function Composer({ g, onPosted }: { g: Group; onPosted: () => void }) {
  const { t } = useI18n();
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [announce, setAnnounce] = useState(g.posting === "admins" && g.can.announce);
  const act = useAction();
  return (
    <form
      className="hk-panel"
      noValidate
      onSubmit={async (e) => {
        e.preventDefault();
        let held = false;
        const ok = await act.run(async () => {
          const p = await api.post<GroupPost>(`/groups/${g.slug}/posts`, { title, body, kind: announce ? "announcement" : "discussion" });
          held = p.status !== "published";
        });
        if (ok) {
          act.setNotice(held ? t("group.postHeld") : t("group.posted"));
          setTitle("");
          setBody("");
          onPosted();
        }
      }}
    >
      <h2>{t("group.newPost")}</h2>
      <div aria-live="polite">
        {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
        {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      </div>
      <Field label={t("group.postTitle")} value={title} maxLength={150} onChange={(e) => setTitle(e.target.value)} error={fieldError(act.error, "title", t)} />
      <TextArea label={t("group.postBody")} value={body} maxLength={5000} onChange={setBody} error={fieldError(act.error, "body", t)} />
      <p className="hk-muted hk-small">{t("group.postHelp")}</p>
      {g.can.announce ? <Check label={t("group.asAnnouncement")} hint={t("group.asAnnouncementHelp")} checked={announce} onChange={setAnnounce} /> : null}
      <div className="hk-row">
        <Button type="submit" busy={act.busy} disabled={title.trim().length < 3 || !body.trim()}>
          {t("group.publish")}
        </Button>
      </div>
    </form>
  );
}

/** A group: who it's for, membership, and its discussions for those who may read them. */
export default function GroupPage() {
  const { slug } = useParams<{ slug: string }>();
  const { t, locale, number } = useI18n();
  const group = useData<Group>(`/groups/${encodeURIComponent(slug)}`);
  const [page, setPage] = useState(1);
  const g = group.data;
  const posts = useData<{ items: GroupPost[]; total: number; page: number; size: number }>(g?.can.read ? `/groups/${g.slug}/posts?page=${page}` : null);
  const [reporting, setReporting] = useState(false);
  const act = useAction();
  if (group.error)
    return (
      <div className="hk-wrap hk-home-section hk-stack">
        {group.error instanceof ApiError && group.error.status === 404 && group.error.code !== "feature_disabled" ? (
          <Empty title={t("groups.notFound")} tone="lajvard">
            <Link className="hk-textlink" href={`/${locale}/groups`}>
              {t("groups.backToList")}
            </Link>
          </Empty>
        ) : (
          <LoadProblem error={group.error} />
        )}
      </div>
    );
  if (!g)
    return (
      <div className="hk-wrap hk-home-section">
        <Loading rows={4} />
      </div>
    );
  const ms = g.membership;
  const member = async (what: "join" | "leave") => {
    const ok = await act.run(() => api.post(`/groups/${g.slug}/${what}`));
    if (ok) await group.reload();
  };
  return (
    <div className="hk-wrap hk-home-section hk-stack">
      <nav className="hk-crumbs" aria-label={t("place.breadcrumbs")}>
        <ol>
          <li><Link href={`/${locale}/groups`}>{t("groups.title")}</Link></li>
        </ol>
      </nav>
      <header className="hk-group-head">
        <span className="hk-kicker hk-kicker-lajvard">{g.city ? t("groups.cityGroup") : t("groups.countryGroup")}</span>
        <h1>
          <bdi>{g.name}</bdi>
        </h1>
        <span className="hk-meta">
          <Icon name="pin" size={15} />
          {groupPlace(g, locale)} · {t("group.members", { count: g.member_count, n: number(g.member_count) })}
        </span>
        <span className="hk-badges">
          <PrivacyBadge privacy={g.privacy} />
          {g.status !== "published" ? <StatusBadge status={g.status} /> : null}
          {ms?.status === "active" ? (
            <Badge tone="firuzeh" icon="check">
              {t(`group.role.${ms.role}`)}
            </Badge>
          ) : null}
          {ms?.status === "requested" ? <Badge tone="zafaran">{t("group.memberStatus.requested")}</Badge> : null}
        </span>
        {g.description ? (
          <p className="hk-ugc">
            <bdi>{g.description}</bdi>
          </p>
        ) : null}
        <div aria-live="polite">{act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}</div>
        <div className="hk-row">
          {g.can.join ? (
            <Button busy={act.busy} icon="plus" onClick={() => void member("join")}>
              {g.privacy === "closed" ? t("group.requestJoin") : t("group.join")}
            </Button>
          ) : null}
          {!ms && g.privacy !== "private" && g.status === "published" && !g.can.join ? (
            <ButtonLink href={signInHref(locale)} icon="plus">
              {t("group.signInToJoin")}
            </ButtonLink>
          ) : null}
          {ms?.status === "requested" ? (
            <Button variant="secondary" busy={act.busy} onClick={() => void member("leave")}>
              {t("group.cancelRequest")}
            </Button>
          ) : null}
          {ms?.status === "active" && ms.role !== "owner" ? (
            <Button variant="ghost" busy={act.busy} onClick={() => void member("leave")}>
              {t("group.leave")}
            </Button>
          ) : null}
          {g.can.admin ? (
            <ButtonLink variant="secondary" href={`/${locale}/groups/${g.slug}/manage`} icon="edit">
              {t("group.manage")}
            </ButtonLink>
          ) : null}
          {g.can.report ? (
            <Button variant="ghost" size="sm" onClick={() => setReporting(true)}>
              {t("group.report")}
            </Button>
          ) : null}
        </div>
        {ms?.role === "owner" ? <p className="hk-muted hk-small">{t("group.ownerLeaveHint")}</p> : null}
      </header>
      {g.rules ? (
        <details className="hk-panel">
          <summary>{t("group.rulesTitle")}</summary>
          <p className="hk-ugc">
            <bdi>{g.rules}</bdi>
          </p>
        </details>
      ) : null}
      {g.can.post ? <Composer g={g} onPosted={() => void posts.reload()} /> : null}
      {!g.can.post && ms?.status === "active" && g.posting === "admins" ? <Alert tone="info">{t("group.adminsPostOnly")}</Alert> : null}
      <SectionHead title={t("group.posts")} />
      {!g.can.read ? <Alert tone="info">{g.privacy === "closed" ? t("group.closedMembersOnly") : t("group.membersOnly")}</Alert> : null}
      {posts.error ? <LoadProblem error={posts.error} /> : null}
      {g.can.read && posts.loading && !posts.data ? <Loading rows={3} /> : null}
      {posts.data && !posts.data.items.length ? <Empty title={t("group.noPosts")} tone="lajvard" /> : null}
      <div className="hk-result-list">
        {(posts.data?.items ?? []).map((p) => (
          <PostCard key={p.id} slug={g.slug} post={p} />
        ))}
      </div>
      {posts.data ? <Pager page={posts.data.page} size={posts.data.size} total={posts.data.total} onPage={setPage} /> : null}
      {reporting ? <ReportDialog open onClose={() => setReporting(false)} targetType="group" targetId={g.id} title={t("group.report")} /> : null}
    </div>
  );
}
