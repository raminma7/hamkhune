"use client";

import Link from "next/link";
import { useState } from "react";

import { groupPlace, PrivacyBadge, type Privacy } from "@/components/groups";
import { FilterTabs, StatusBadge } from "@/components/kit";
import { MaskedValue } from "@/components/security";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { type ModerationStatus, type Named, type Page } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Row = {
  id: string;
  slug: string;
  name: string;
  privacy: Privacy;
  status: ModerationStatus;
  member_count: number;
  posts: number;
  owner: { id: string; name: string; email: string } | null;
  created_at: string;
  country: (Named & { id: string; code: string }) | null;
  city: (Named & { id: string; slug: string }) | null;
};
type Tab = "all" | "pending" | "published" | "rejected" | "suspended" | "archived";

/** Every group, whatever its state. Approving, rejecting and suspending happen in the moderation queue, with reasons. */
export default function AdminCommunityPage() {
  const { t, locale, date, number } = useI18n();
  const [tab, setTab] = useState<Tab>("all");
  const [q, setQ] = useState("");
  const [draft, setDraft] = useState("");
  const [page, setPage] = useState(1);
  const qs = new URLSearchParams({ page: String(page) });
  if (tab !== "all") qs.set("status", tab);
  if (q) qs.set("q", q);
  const list = useData<Page<Row>>(`/admin/community/groups?${qs}`);
  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("adminCommunity.title")} />
      <p className="hk-muted">
        {t("adminCommunity.desc")}{" "}
        <Link className="hk-textlink" href={`/${locale}/admin/moderation`}>
          {t("admin.nav.moderation")}
        </Link>
      </p>
      <FilterTabs
        label={t("common.filter")}
        value={tab}
        onChange={(k) => (setTab(k), setPage(1))}
        options={(["all", "pending", "published", "rejected", "suspended", "archived"] as Tab[]).map((k) => ({ key: k, label: k === "all" ? t("common.all") : t(`moderation.status.${k}`) }))}
      />
      <form className="hk-row" role="search" onSubmit={(e) => (e.preventDefault(), setQ(draft.trim()), setPage(1))}>
        <Field label={t("groups.search")} type="search" icon="search" className="hk-grow" value={draft} onChange={(e) => setDraft(e.target.value)} />
        <Button type="submit" variant="secondary">
          {t("common.search")}
        </Button>
      </form>
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={t("adminCommunity.none")} tone="lajvard" /> : null}
      {list.data?.items.length ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("adminCommunity.group")}</th>
                <th scope="col">{t("adminCommunity.owner")}</th>
                <th scope="col">{t("common.status")}</th>
                <th scope="col">{t("adminCommunity.activity")}</th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((g) => (
                <tr key={g.id}>
                  <td>
                    <Link className="hk-textlink" href={`/${locale}/admin/community/${g.id}`}>
                      <bdi>{g.name}</bdi>
                    </Link>
                    <span className="hk-cell-sub">{groupPlace(g, locale)}</span>
                  </td>
                  <td>
                    {g.owner ? (
                      <>
                        <bdi>{g.owner.name}</bdi>
                        <span className="hk-cell-sub">
                          <MaskedValue value={g.owner.email} target={{ type: "user", id: g.owner.id, field: "email" }} />
                        </span>
                      </>
                    ) : (
                      t("common.none")
                    )}
                  </td>
                  <td>
                    <span className="hk-badges">
                      <StatusBadge status={g.status} />
                      <PrivacyBadge privacy={g.privacy} />
                    </span>
                    <span className="hk-cell-sub">{date(g.created_at)}</span>
                  </td>
                  <td>
                    {t("group.members", { count: g.member_count, n: number(g.member_count) })}
                    <span className="hk-cell-sub">{t("adminCommunity.posts", { count: g.posts, n: number(g.posts) })}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {list.data ? <Pager page={page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}
    </>
  );
}
