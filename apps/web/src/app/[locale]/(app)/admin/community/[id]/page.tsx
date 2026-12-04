"use client";

import Link from "next/link";
import { useParams } from "next/navigation";

import { groupPlace, PostCard, PrivacyBadge, type Group, type GroupPost, type GroupRole } from "@/components/groups";
import { StatusBadge } from "@/components/kit";
import { MaskedValue } from "@/components/security";
import { Alert, Empty, Loading } from "@/components/states";
import { Badge, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Member = { user_id: string; name: string; email: string; role: GroupRole; status: "active" | "requested" | "banned"; since: string };
type Detail = { group: Group; members: Member[]; posts: GroupPost[] };

/** One group for administrators: its members (emails masked, revealed only with pii.reveal) and recent posts,
 *  hidden ones included. Decisions about the group itself go through the moderation queue. */
export default function AdminGroupPage() {
  const { id } = useParams<{ id: string }>();
  const { t, locale, date, number } = useI18n();
  const data = useData<Detail>(`/admin/community/groups/${encodeURIComponent(id)}`);
  const d = data.data;
  if (data.error) return <Alert tone="danger">{errorText(data.error, t)}</Alert>;
  if (!d) return <Loading rows={4} />;
  const g = d.group;
  return (
    <>
      <nav className="hk-crumbs" aria-label={t("place.breadcrumbs")}>
        <ol>
          <li><Link href={`/${locale}/admin/community`}>{t("adminCommunity.title")}</Link></li>
        </ol>
      </nav>
      <SectionHead as="h1" eyebrow={groupPlace(g, locale)} title={<bdi>{g.name}</bdi>} />
      <section className="hk-panel">
        <span className="hk-badges">
          <StatusBadge status={g.status} />
          <PrivacyBadge privacy={g.privacy} />
          <Badge>{t(`group.posting.${g.posting}`)}</Badge>
        </span>
        {g.description ? (
          <p className="hk-ugc">
            <bdi>{g.description}</bdi>
          </p>
        ) : null}
        {g.rules ? (
          <details>
            <summary>{t("group.rulesTitle")}</summary>
            <p className="hk-ugc">
              <bdi>{g.rules}</bdi>
            </p>
          </details>
        ) : null}
        <p className="hk-help">
          {t("adminCommunity.decideHint")}{" "}
          <Link className="hk-textlink" href={`/${locale}/admin/moderation`}>
            {t("admin.nav.moderation")}
          </Link>
          {g.status === "published" ? (
            <>
              {" · "}
              <Link className="hk-textlink" href={`/${locale}/groups/${g.slug}`}>
                {t("adminCommunity.openGroup")}
              </Link>
            </>
          ) : null}
        </p>
      </section>
      <SectionHead title={t("group.members", { count: d.members.length, n: number(d.members.length) })} />
      {!d.members.length ? <Empty title={t("adminCommunity.noMembers")} tone="lajvard" /> : null}
      {d.members.length ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("adminCommunity.member")}</th>
                <th scope="col">{t("adminCommunity.role")}</th>
                <th scope="col">{t("common.status")}</th>
              </tr>
            </thead>
            <tbody>
              {d.members.map((m) => (
                <tr key={m.user_id}>
                  <td>
                    <bdi>{m.name}</bdi>
                    <span className="hk-cell-sub">
                      <MaskedValue value={m.email} target={{ type: "user", id: m.user_id, field: "email" }} />
                    </span>
                  </td>
                  <td>{t(`group.role.${m.role}`)}</td>
                  <td>
                    {t(`group.memberStatus.${m.status}`)}
                    <span className="hk-cell-sub">{date(m.since)}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <SectionHead title={t("group.posts")} />
      {!d.posts.length ? <Empty title={t("group.noPosts")} tone="lajvard" /> : null}
      <div className="hk-result-list">
        {d.posts.map((p) => (
          <PostCard key={p.id} slug={g.slug} post={p} />
        ))}
      </div>
    </>
  );
}
