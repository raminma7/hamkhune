"use client";

import Link from "next/link";
import { useState } from "react";

import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Badge, SearchBar, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { type AdminUser, type Page, type Role } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { roleName } from "@/lib/session";
import { useData } from "@/lib/use-data";

export default function UsersPage() {
  const { t, locale, date, relative } = useI18n();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [role, setRole] = useState("");
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ page: String(page), size: "25" });
  if (q) params.set("q", q);
  if (status) params.set("status", status);
  if (role) params.set("role", role);
  const { data, error, loading } = useData<Page<AdminUser>>(`/admin/users?${params}`);
  const roles = useData<Role[]>("/admin/roles");

  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("admin.users.title")} />
      <SearchBar
        placeholder={t("admin.users.search")}
        button={t("common.search")}
        defaultValue={q}
        onSubmit={(v) => {
          setQ(v.trim());
          setPage(1);
        }}
      />
      <div className="hk-row">
        <label className="hk-field">
          <span className="hk-field-label">{t("admin.users.status")}</span>
          <select className="hk-select" value={status} onChange={(e) => (setStatus(e.target.value), setPage(1))}>
            <option value="">{t("common.all")}</option>
            <option value="active">{t("status.active")}</option>
            <option value="suspended">{t("status.suspended")}</option>
          </select>
        </label>
        <label className="hk-field">
          <span className="hk-field-label">{t("admin.users.role")}</span>
          <select className="hk-select" value={role} onChange={(e) => (setRole(e.target.value), setPage(1))}>
            <option value="">{t("common.all")}</option>
            {(roles.data ?? []).map((r) => (
              <option key={r.id} value={r.key}>
                {roleName(r, locale, t)}
              </option>
            ))}
          </select>
        </label>
        {data ? <span className="hk-row-end hk-muted">{t("admin.users.count", { count: data.total })}</span> : null}
      </div>
      {error ? <Alert tone="danger">{errorText(error, t)}</Alert> : null}
      {loading && !data ? <Loading rows={4} /> : null}
      {data && data.items.length === 0 ? <Empty title={t("admin.users.empty")} /> : null}
      {data && data.items.length > 0 ? (
        <div className="hk-table-wrap" aria-busy={loading}>
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("admin.users.person")}</th>
                <th scope="col">{t("admin.users.roles")}</th>
                <th scope="col">{t("admin.users.status")}</th>
                <th scope="col">{t("admin.users.lastLogin")}</th>
                <th scope="col">{t("admin.users.joined")}</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((u) => (
                <tr key={u.id}>
                  <td>
                    <Link href={`/${locale}/admin/users/${u.id}`} className="hk-ugc">
                      {u.display_name}
                    </Link>
                    <span className="hk-cell-sub hk-ltr">{u.email}</span>
                  </td>
                  <td>
                    <div className="hk-badges">
                      {u.risk_flagged_at ? (
                        <Badge tone="zafaran" dot>
                          {t("trust.flagged")}
                        </Badge>
                      ) : null}
                      {u.roles
                        .filter((r) => r.key !== "member")
                        .map((r) => (
                          <Badge key={r.id} tone="lajvard">
                            {roleName(r, locale, t)}
                          </Badge>
                        ))}
                    </div>
                  </td>
                  <td>
                    <div className="hk-badges">
                      {u.status === "suspended" ? <Badge tone="danger">{t("status.suspended")}</Badge> : <Badge tone="neutral" dot>{t("status.active")}</Badge>}
                      {!u.is_verified ? <Badge tone="zafaran">{t("status.unverified")}</Badge> : null}
                    </div>
                  </td>
                  <td>{u.last_login_at ? relative(u.last_login_at) : t("common.never")}</td>
                  <td>{date(u.created_at)}</td>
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
