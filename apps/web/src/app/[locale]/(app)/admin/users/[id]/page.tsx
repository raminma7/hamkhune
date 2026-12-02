"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { MaskedValue } from "@/components/security";
import { Alert, ConfirmDialog, Loading } from "@/components/states";
import { Avatar, Badge, Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type AdminUser, type Role } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { roleName, useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";

export default function UserDetail() {
  const { id } = useParams<{ id: string }>();
  const { t, locale, dateTime, number } = useI18n();
  const { user: me, can } = useSession();
  const { data: u, error, reload } = useData<AdminUser>(`/admin/users/${id}`);
  const roles = useData<Role[]>("/admin/roles");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [suspending, setSuspending] = useState(false);
  const [reason, setReason] = useState("");

  useEffect(() => {
    if (u) setSelected(new Set(u.roles.map((r) => r.id)));
  }, [u]);

  if (error) return <Alert tone="danger">{errorText(error, t)}</Alert>;
  if (!u) return <Loading rows={4} />;

  const self = u.id === me.id;
  const mine = new Set(me.permissions);
  const amSuper = me.roles.some((r) => r.key === "super_admin");
  // Mirrors the API's rule so people see what they can't change; the API enforces it.
  const canManage = (r: Role) => (r.key === "super_admin" ? amSuper : r.permissions.every((p) => mine.has(p)));
  const dirty = roles.data ? roles.data.some((r) => selected.has(r.id) !== u.roles.some((x) => x.id === r.id)) : false;

  const act = async (name: string, fn: () => Promise<unknown>, done: string) => {
    setBusy(name);
    setActionError(null);
    setNotice(null);
    try {
      await fn();
      await reload();
      setNotice(done);
      return true;
    } catch (e) {
      setActionError(e);
      return false;
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <Link className="hk-link" href={`/${locale}/admin/users`}>
        {t("admin.users.back")}
      </Link>
      <div className="hk-row">
        <Avatar name={u.display_name} tone="lajvard" size={56} />
        <SectionHead as="h1" title={<bdi className="hk-ugc">{u.display_name}</bdi>} />
        <div className="hk-badges">
          {u.status === "suspended" ? <Badge tone="danger">{t("status.suspended")}</Badge> : <Badge tone="neutral" dot>{t("status.active")}</Badge>}
          {u.is_verified ? <Badge tone="firuzeh" icon="check">{t("status.verified")}</Badge> : <Badge tone="zafaran">{t("status.unverified")}</Badge>}
          {u.risk_flagged_at ? (
            <Badge tone="zafaran" dot>
              {t("trust.flagged")}
            </Badge>
          ) : null}
        </div>
      </div>
      {notice ? <Alert tone="success">{notice}</Alert> : null}
      {actionError ? <Alert tone="danger">{errorText(actionError, t)}</Alert> : null}
      {self ? <Alert tone="info">{t("admin.user.self")}</Alert> : null}
      {u.risk_flagged_at && can("signals.review") ? (
        <Alert tone="warn">
          {t("trust.flaggedSince", { date: dateTime(u.risk_flagged_at) })}{" "}
          <Button size="sm" variant="secondary" busy={busy === "unflag"} onClick={() => void act("unflag", () => api.post(`/admin/users/${u.id}/unflag`), t("trust.unflagged"))}>
            {t("trust.unflag")}
          </Button>
        </Alert>
      ) : null}

      <section className="hk-panel" aria-labelledby="d-h">
        <h2 id="d-h">{t("admin.user.details")}</h2>
        <dl className="hk-dl">
          <dt>{t("field.email")}</dt>
          <dd>
            <MaskedValue value={u.email} target={{ type: "user", id: u.id, field: "email" }} />
          </dd>
          <dt>{t("admin.user.language")}</dt>
          <dd>{u.locale === "fa" ? "فارسی" : "English"}</dd>
          <dt>{t("admin.users.joined")}</dt>
          <dd>{dateTime(u.created_at)}</dd>
          <dt>{t("admin.users.lastLogin")}</dt>
          <dd>{u.last_login_at ? dateTime(u.last_login_at) : t("common.never")}</dd>
          <dt>{t("admin.user.sessions")}</dt>
          <dd>{number(u.active_sessions ?? 0)}</dd>
          {u.suspended_reason ? (
            <>
              <dt>{t("admin.user.reason")}</dt>
              <dd className="hk-ugc">{u.suspended_reason}</dd>
            </>
          ) : null}
        </dl>
        {can("audit.read") ? (
          <Link className="hk-link" href={`/${locale}/admin/audit?target=${u.id}`}>
            {t("admin.user.activity")}
          </Link>
        ) : null}
      </section>

      {can("users.roles") ? (
        <section className="hk-panel" aria-labelledby="r-h">
          <h2 id="r-h">{t("admin.user.roles")}</h2>
          <p className="hk-panel-desc">{t("admin.user.rolesDesc")}</p>
          {!roles.data ? (
            <Loading rows={2} />
          ) : (
            <div className="hk-checks">
              {roles.data.map((r) => {
                const locked = self || r.is_default || !canManage(r);
                return (
                  <label key={r.id} className={`hk-check${locked ? " is-disabled" : ""}`}>
                    <input
                      type="checkbox"
                      checked={selected.has(r.id)}
                      disabled={locked}
                      onChange={(e) => {
                        const next = new Set(selected);
                        if (e.target.checked) next.add(r.id);
                        else next.delete(r.id);
                        setSelected(next);
                      }}
                    />
                    <span>
                      {roleName(r, locale, t)}
                      <small>{r.is_system ? t(`role.${r.key}.desc`) : locale === "fa" ? r.description_fa : r.description_en}</small>
                    </span>
                  </label>
                );
              })}
            </div>
          )}
          <div>
            <Button
              disabled={self || !dirty}
              busy={busy === "roles"}
              onClick={() => void act("roles", () => api.put(`/admin/users/${u.id}/roles`, { role_ids: [...selected] }), t("admin.user.rolesSaved"))}
            >
              {t("admin.user.saveRoles")}
            </Button>
          </div>
        </section>
      ) : null}

      {can("users.suspend") && !self ? (
        <section className="hk-panel" aria-labelledby="s-h">
          <h2 id="s-h">{u.status === "suspended" ? t("admin.user.reactivateTitle") : t("admin.user.suspendTitle")}</h2>
          <p className="hk-panel-desc">{u.status === "suspended" ? t("admin.user.reactivateDesc") : t("admin.user.suspendDesc")}</p>
          <div>
            {u.status === "suspended" ? (
              <Button variant="secondary" busy={busy === "reactivate"} onClick={() => void act("reactivate", () => api.post(`/admin/users/${u.id}/reactivate`), t("admin.user.reactivated"))}>
                {t("admin.user.reactivate")}
              </Button>
            ) : (
              <Button variant="danger" onClick={() => setSuspending(true)}>
                {t("admin.user.suspend")}
              </Button>
            )}
          </div>
        </section>
      ) : null}

      <ConfirmDialog
        open={suspending}
        title={t("admin.user.suspendConfirm")}
        confirm={t("admin.user.suspend")}
        busy={busy === "suspend"}
        onCancel={() => setSuspending(false)}
        onConfirm={() => {
          if (!reason.trim()) return;
          void act("suspend", () => api.post(`/admin/users/${u.id}/suspend`, { reason }), t("admin.user.suspended")).then((ok) => {
            if (ok) {
              setSuspending(false);
              setReason("");
            }
          });
        }}
      >
        <label className="hk-field">
          <span className="hk-field-label">{t("admin.user.reason")}</span>
          <textarea className="hk-textarea" value={reason} maxLength={500} required onChange={(e) => setReason(e.target.value)} />
          <span className="hk-help">{t("admin.user.reasonHelp")}</span>
        </label>
      </ConfirmDialog>
    </>
  );
}
