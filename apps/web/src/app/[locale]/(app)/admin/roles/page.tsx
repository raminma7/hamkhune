"use client";

import { useState, type FormEvent } from "react";

import { Alert, ConfirmDialog, Loading } from "@/components/states";
import { Badge, Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, ApiError, type PermissionInfo, type Role } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { roleName, useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";

type Draft = { id?: string; key: string; name_en: string; name_fa: string; description_en: string; description_fa: string; permissions: Set<string> };
const EMPTY: Draft = { key: "", name_en: "", name_fa: "", description_en: "", description_fa: "", permissions: new Set() };

export default function RolesPage() {
  const { t, locale, number } = useI18n();
  const { can, user } = useSession();
  const roles = useData<Role[]>("/admin/roles");
  const catalogue = useData<PermissionInfo[]>("/admin/permissions");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<Role | null>(null);
  const manage = can("roles.manage");
  const mine = new Set(user.permissions);

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!draft) return;
    setBusy(true);
    setError(null);
    const body = {
      name_en: draft.name_en,
      name_fa: draft.name_fa,
      description_en: draft.description_en,
      description_fa: draft.description_fa,
      permissions: [...draft.permissions],
    };
    try {
      if (draft.id) await api.patch(`/admin/roles/${draft.id}`, body);
      else await api.post("/admin/roles", { ...body, key: draft.key });
      setNotice(draft.id ? t("admin.roles.updated") : t("admin.roles.created"));
      setDraft(null);
      await roles.reload();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!deleting) return;
    setBusy(true);
    setError(null);
    try {
      await api.del(`/admin/roles/${deleting.id}`);
      setNotice(t("admin.roles.deleted"));
      setDeleting(null);
      await roles.reload();
    } catch (err) {
      setError(err);
      setDeleting(null);
    } finally {
      setBusy(false);
    }
  };

  const fieldErr = (f: string) => (error instanceof ApiError && error.field === f ? (error.code === "invalid_input" ? t(`field.invalid.${f}`) : errorText(error, t)) : undefined);
  const groups = [...new Set((catalogue.data ?? []).map((p) => p.group))];

  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("admin.roles.title")} />
      <p className="hk-muted">{t("admin.roles.desc")}</p>
      {notice ? <Alert tone="success">{notice}</Alert> : null}
      {error && !(error instanceof ApiError && error.field) ? <Alert tone="danger">{errorText(error, t)}</Alert> : null}
      {manage && !draft ? (
        <div>
          <Button icon="plus" onClick={() => (setDraft({ ...EMPTY, permissions: new Set() }), setNotice(null), setError(null))}>
            {t("admin.roles.new")}
          </Button>
        </div>
      ) : null}

      {draft ? (
        <form className="hk-panel" onSubmit={save} noValidate aria-labelledby="draft-h">
          <h2 id="draft-h">{draft.id ? t("admin.roles.edit") : t("admin.roles.new")}</h2>
          {!draft.id ? (
            <Field
              label={t("admin.roles.key")}
              help={t("admin.roles.keyHelp")}
              dir="ltr"
              value={draft.key}
              required
              pattern="[a-z][a-z0-9_]{2,63}"
              onChange={(e) => setDraft({ ...draft, key: e.target.value })}
              error={fieldErr("key")}
            />
          ) : null}
          <div className="hk-row" style={{ alignItems: "flex-start" }}>
            <Field label={t("admin.roles.nameFa")} lang="fa" dir="rtl" value={draft.name_fa} required maxLength={80} onChange={(e) => setDraft({ ...draft, name_fa: e.target.value })} error={fieldErr("name_fa")} />
            <Field label={t("admin.roles.nameEn")} lang="en" dir="ltr" value={draft.name_en} required maxLength={80} onChange={(e) => setDraft({ ...draft, name_en: e.target.value })} error={fieldErr("name_en")} />
          </div>
          <div className="hk-row" style={{ alignItems: "flex-start" }}>
            <Field label={t("admin.roles.descFa")} lang="fa" dir="rtl" value={draft.description_fa} maxLength={300} onChange={(e) => setDraft({ ...draft, description_fa: e.target.value })} />
            <Field label={t("admin.roles.descEn")} lang="en" dir="ltr" value={draft.description_en} maxLength={300} onChange={(e) => setDraft({ ...draft, description_en: e.target.value })} />
          </div>
          <fieldset style={{ border: 0, padding: 0, margin: 0 }} className="hk-form">
            <legend className="hk-field-label" style={{ marginBottom: 8 }}>
              {t("admin.roles.permissions")}
            </legend>
            {groups.map((g) => (
              <div key={g} className="hk-checks">
                {(catalogue.data ?? [])
                  .filter((p) => p.group === g)
                  .map((p) => {
                    const held = mine.has(p.key);
                    return (
                      <label key={p.key} className={`hk-check${held ? "" : " is-disabled"}`}>
                        <input
                          type="checkbox"
                          disabled={!held}
                          checked={draft.permissions.has(p.key)}
                          onChange={(e) => {
                            const next = new Set(draft.permissions);
                            if (e.target.checked) next.add(p.key);
                            else next.delete(p.key);
                            setDraft({ ...draft, permissions: next });
                          }}
                        />
                        <span>
                          {t(`permission.${p.key}`)} {p.sensitive ? <Badge tone="zafaran">{t("admin.roles.sensitive")}</Badge> : null}
                          <small className="hk-mono">{p.key}</small>
                        </span>
                      </label>
                    );
                  })}
              </div>
            ))}
          </fieldset>
          <div className="hk-row">
            <Button type="submit" busy={busy}>
              {t("common.save")}
            </Button>
            <Button variant="secondary" onClick={() => (setDraft(null), setError(null))}>
              {t("common.cancel")}
            </Button>
          </div>
        </form>
      ) : null}

      {roles.error ? <Alert tone="danger">{errorText(roles.error, t)}</Alert> : null}
      {!roles.data && !roles.error ? <Loading rows={4} /> : null}
      {roles.data ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("admin.roles.role")}</th>
                <th scope="col">{t("admin.roles.permissions")}</th>
                <th scope="col">{t("admin.roles.people")}</th>
                <th scope="col">
                  <span className="hk-sr">{t("common.actions")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {roles.data.map((r) => (
                <tr key={r.id}>
                  <td>
                    <strong>{roleName(r, locale, t)}</strong> {r.is_system ? <Badge tone="neutral">{t("admin.roles.system")}</Badge> : null}
                    <span className="hk-cell-sub">{r.is_system ? t(`role.${r.key}.desc`) : locale === "fa" ? r.description_fa : r.description_en}</span>
                  </td>
                  <td>
                    {r.all_permissions ? (
                      <Badge tone="zafaran">{t("admin.roles.all")}</Badge>
                    ) : r.permissions.length === 0 ? (
                      <span className="hk-muted">{t("admin.roles.none")}</span>
                    ) : (
                      <div className="hk-badges">
                        {r.permissions.map((p) => (
                          <Badge key={p} tone="lajvard">
                            {t(`permission.${p}`)}
                          </Badge>
                        ))}
                      </div>
                    )}
                  </td>
                  <td>{number(r.users)}</td>
                  <td style={{ textAlign: "end", whiteSpace: "nowrap" }}>
                    {manage && !r.is_system ? (
                      <>
                        <Button
                          variant="ghost"
                          size="sm"
                          icon="edit"
                          onClick={() => {
                            setNotice(null);
                            setError(null);
                            setDraft({ id: r.id, key: r.key, name_en: r.name_en, name_fa: r.name_fa, description_en: r.description_en, description_fa: r.description_fa, permissions: new Set(r.permissions) });
                          }}
                        >
                          {t("common.edit")}
                        </Button>
                        <Button variant="ghost" size="sm" icon="x" onClick={() => setDeleting(r)}>
                          {t("common.delete")}
                        </Button>
                      </>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      <ConfirmDialog
        open={!!deleting}
        title={t("admin.roles.deleteTitle")}
        confirm={t("common.delete")}
        busy={busy}
        onConfirm={() => void remove()}
        onCancel={() => setDeleting(null)}
      >
        <p>{deleting ? t("admin.roles.deleteBody", { name: roleName(deleting, locale, t), count: deleting.users }) : null}</p>
      </ConfirmDialog>
    </>
  );
}
