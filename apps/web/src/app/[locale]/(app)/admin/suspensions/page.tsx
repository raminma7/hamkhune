"use client";

import Link from "next/link";
import { useState } from "react";

import { FilterTabs } from "@/components/kit";
import { useReasonText } from "@/components/moderation";
import { MaskedValue } from "@/components/security";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { type Page, type ReasonLabels } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";

type Kind = "accounts" | "content";
type AccountRow = { id: string; name: string; email: string; reason: string | null; since: string | null };
type ContentRow = { type: string; id: string; label: string; since: string; reason: string | null; reason_labels: ReasonLabels; note: string };

/** Everything suspended, in one place: accounts (lifted from the account's page) and content of every type
 *  (reinstated from the moderation queue, with its history). */
export default function SuspensionsPage() {
  const { t, locale, dateTime } = useI18n();
  const { can } = useSession();
  const reasonText = useReasonText();
  const kinds = (["accounts", "content"] as Kind[]).filter((k) => (k === "accounts" ? can("users.read") : can("moderation.review")));
  const [kind, setKind] = useState<Kind>(kinds[0] ?? "accounts");
  const [type, setType] = useState("");
  const [page, setPage] = useState(1);
  const q = new URLSearchParams({ kind, page: String(page), ...(kind === "content" && type ? { type } : {}) });
  const list = useData<Page<AccountRow | ContentRow> & { type?: string; counts?: Record<string, number> }>(kinds.length ? `/admin/suspensions?${q}` : null);
  const currentType = list.data?.type ?? type;
  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.group.people")} title={t("susp.title")} />
      <p className="hk-muted">{t("susp.desc")}</p>
      <FilterTabs label={t("susp.kind")} value={kind} onChange={(k) => (setKind(k), setPage(1))} options={kinds.map((k) => ({ key: k, label: t(`susp.kind.${k}`) }))} />
      {kind === "content" && list.data?.counts ? (
        <FilterTabs
          label={t("susp.type")}
          value={currentType}
          onChange={(k) => (setType(k), setPage(1))}
          options={Object.entries(list.data.counts).map(([k, n]) => ({ key: k, label: t(`moderation.type.${k}`), count: n }))}
        />
      ) : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={t("susp.empty")} tone="firuzeh" /> : null}
      {list.data && list.data.items.length ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th>{kind === "accounts" ? t("susp.account") : t("susp.item")}</th>
                <th>{t("moderation.reason")}</th>
                <th>{t("susp.since")}</th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((row) =>
                kind === "accounts" ? (
                  (() => {
                    const a = row as AccountRow;
                    return (
                      <tr key={a.id}>
                        <td>
                          <Link href={`/${locale}/admin/users/${a.id}`}>
                            <bdi>{a.name}</bdi>
                          </Link>
                          <span className="hk-cell-sub">
                            <MaskedValue value={a.email} target={{ type: "user", id: a.id, field: "email" }} />
                          </span>
                        </td>
                        <td>
                          <bdi className="hk-ugc">{a.reason ?? ""}</bdi>
                        </td>
                        <td>{a.since ? dateTime(a.since) : ""}</td>
                      </tr>
                    );
                  })()
                ) : (
                  (() => {
                    const c = row as ContentRow;
                    return (
                      <tr key={c.id}>
                        <td>
                          <Link href={`/${locale}/admin/moderation?type=${c.type}`}>
                            <bdi>{c.label}</bdi>
                          </Link>
                          <span className="hk-cell-sub">{t(`moderation.type.${c.type}`)}</span>
                        </td>
                        <td>
                          {c.reason_labels ? (locale === "fa" ? c.reason_labels.fa : c.reason_labels.en) : reasonText(c.reason)}
                          {c.note ? (
                            <span className="hk-cell-sub">
                              <bdi className="hk-ugc">{c.note}</bdi>
                            </span>
                          ) : null}
                        </td>
                        <td>{dateTime(c.since)}</td>
                      </tr>
                    );
                  })()
                ),
              )}
            </tbody>
          </table>
        </div>
      ) : null}
      {list.data ? <Pager page={page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}
    </>
  );
}
