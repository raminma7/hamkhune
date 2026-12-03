"use client";

import Link from "next/link";
import { DatePicker } from "@/components/date-picker";
import { useReasonText } from "@/components/moderation";
import { useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";

import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { type AuditEntry, type Page } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";
import { MaskedValue } from "@/components/security";

const ACTION_GROUPS = [
  "admin.",
  "auth.",
  "appeal.",
  "signal.",
  "pii.",
  "translation.",
  "user.login",
  "user.password",
  "user.email",
  "user.session",
  "user.registered",
  "geo.",
  "currency.",
  "timezone.",
  "settings.",
  "feature.",
  "media.",
  "moderation.",
  "report.",
  "notification.",
  "homepage.",
  "directory.",
  "business.",
  "review.",
  "search.",
  "organizer.",
  "event.",
  "events.",
  "ticketing.",
];

function AuditLog() {
  const { t, locale, dateTime } = useI18n();
  const reasonText = useReasonText();
  const target = useSearchParams().get("target") ?? "";
  const [filters, setFilters] = useState({ action: "", actor: "", since: "", until: "" });
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ page: String(page), size: "50" });
  if (filters.action) params.set("action", filters.action);
  if (filters.actor) params.set("actor", filters.actor);
  if (target) params.set("target_id", target);
  if (filters.since) params.set("since", new Date(filters.since + "T00:00:00").toISOString());
  if (filters.until) params.set("until", new Date(new Date(filters.until + "T00:00:00").getTime() + 86400000).toISOString());
  const { data, error, loading } = useData<Page<AuditEntry>>(`/admin/audit?${params}`);

  const apply = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const d = new FormData(e.currentTarget);
    setFilters({ action: String(d.get("action") ?? ""), actor: String(d.get("actor") ?? "").trim(), since: String(d.get("since") ?? ""), until: String(d.get("until") ?? "") });
    setPage(1);
  };

  const label = (action: string) => {
    const k = `audit.action.${action}`;
    const v = t(k);
    return v === k ? action : v;
  };

  const details = (e: AuditEntry) => {
    const d = e.data ?? {};
    const parts: string[] = [];
    if (Array.isArray(d.added) && d.added.length) parts.push(`${t("audit.added")}: ${(d.added as string[]).map((k) => t(`role.${k}`)).join("، ")}`);
    if (Array.isArray(d.removed) && d.removed.length) parts.push(`${t("audit.removed")}: ${(d.removed as string[]).map((k) => t(`role.${k}`)).join("، ")}`);
    if (typeof d.status_from === "string" && typeof d.status_to === "string")
      parts.push(`${t(`moderation.status.${d.status_from}`)} → ${t(`moderation.status.${d.status_to}`)}`);
    if (typeof d.reason === "string") parts.push(`${t("admin.user.reason")}: ${e.action.startsWith("moderation.") ? reasonText(d.reason) : d.reason}`);
    if (typeof d.code === "string") parts.push(d.code);
    if (typeof d.title === "string") parts.push(d.title);
    if (typeof d.recipients === "number") parts.push(t("audit.recipients", { count: d.recipients }));
    if (d.changes && typeof d.changes === "object") parts.push(Object.keys(d.changes as object).join(", "));
    if (typeof d.key === "string") parts.push(String(d.key));
    return parts.join(" · ");
  };

  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("admin.audit.title")} />
      <p className="hk-muted">{t("admin.audit.desc")}</p>
      <form className="hk-row" style={{ alignItems: "flex-end" }} onSubmit={apply}>
        <label className="hk-field">
          <span className="hk-field-label">{t("admin.audit.action")}</span>
          <select className="hk-select" name="action" defaultValue={filters.action}>
            <option value="">{t("common.all")}</option>
            {ACTION_GROUPS.map((g) => (
              <option key={g} value={g}>
                {t(`audit.group.${g}`)}
              </option>
            ))}
          </select>
        </label>
        <label className="hk-field">
          <span className="hk-field-label">{t("admin.audit.actor")}</span>
          <input className="hk-select" name="actor" dir="ltr" defaultValue={filters.actor} placeholder="name@example.com" />
        </label>
        <DatePicker label={t("admin.audit.from")} name="since" defaultValue={filters.since} />
        <DatePicker label={t("admin.audit.to")} name="until" defaultValue={filters.until} />
        <Button type="submit" variant="secondary" icon="filter">
          {t("common.filter")}
        </Button>
      </form>
      {target ? (
        <Alert tone="info">
          {t("admin.audit.forUser")}{" "}
          <Link className="hk-textlink" href={`/${locale}/admin/audit`}>
            {t("admin.audit.clear")}
          </Link>
        </Alert>
      ) : null}
      {error ? <Alert tone="danger">{errorText(error, t)}</Alert> : null}
      {loading && !data ? <Loading rows={5} /> : null}
      {data && data.items.length === 0 ? <Empty title={t("admin.audit.empty")} /> : null}
      {data && data.items.length > 0 ? (
        <div className="hk-table-wrap" aria-busy={loading}>
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("admin.audit.when")}</th>
                <th scope="col">{t("admin.audit.actor")}</th>
                <th scope="col">{t("admin.audit.action")}</th>
                <th scope="col">{t("admin.audit.details")}</th>
                <th scope="col">IP</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((e) => (
                <tr key={e.id}>
                  <td style={{ whiteSpace: "nowrap" }}>{dateTime(e.created_at)}</td>
                  <td>
                    {e.actor_name ? <bdi className="hk-ugc">{e.actor_name}</bdi> : <span className="hk-muted">{t("admin.audit.system")}</span>}
                    {e.actor_email ? <span className="hk-cell-sub hk-ltr">{e.actor_email}</span> : null}
                  </td>
                  <td>
                    {label(e.action)}
                    <span className="hk-cell-sub hk-mono">{e.action}</span>
                  </td>
                  <td>
                    {e.target_type === "user" && e.target_id ? (
                      <Link href={`/${locale}/admin/users/${e.target_id}`} className="hk-textlink">
                        {t("admin.audit.viewUser")}
                      </Link>
                    ) : null}
                    <span className="hk-cell-sub hk-ugc">{details(e)}</span>
                  </td>
                  <td className="hk-mono">
                    <MaskedValue value={e.ip} target={{ type: "audit", id: e.id, field: "ip" }} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {data ? <Pager page={page} size={data.size} total={data.total} onPage={setPage} /> : null}
    </>
  );
}

export default function AuditPage() {
  return (
    <Suspense>
      <AuditLog />
    </Suspense>
  );
}
