"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Alert, ConfirmDialog, Loading } from "@/components/states";
import { Badge, Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, ApiError, type SessionInfo } from "@/lib/api";
import { deviceName } from "@/lib/device";
import { errorText, passwordProblem } from "@/lib/errors";

export default function SecurityPage() {
  const { t, relative, dateTime } = useI18n();
  const [pwBusy, setPwBusy] = useState(false);
  const [pwDone, setPwDone] = useState(false);
  const [pwError, setPwError] = useState<unknown>(null);
  const [pwProblem, setPwProblem] = useState<string | null>(null);

  const [sessions, setSessions] = useState<SessionInfo[] | null>(null);
  const [listError, setListError] = useState<unknown>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [confirmAll, setConfirmAll] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setSessions(await api.get<SessionInfo[]>("/me/sessions"));
      setListError(null);
    } catch (e) {
      setListError(e);
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  const changePassword = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    const next = String(data.get("new_password") ?? "");
    const p = passwordProblem(next) ?? (next !== data.get("confirm") ? "mismatch" : null);
    setPwProblem(p);
    setPwDone(false);
    setPwError(null);
    if (p) return;
    setPwBusy(true);
    try {
      await api.post("/me/password", { current_password: data.get("current_password"), new_password: next });
      form.reset();
      setPwDone(true);
      void load();
    } catch (err) {
      setPwError(err);
    } finally {
      setPwBusy(false);
    }
  };

  const revoke = async (id: string) => {
    setBusy(id);
    setActionError(null);
    try {
      await api.del(`/me/sessions/${id}`);
      await load();
    } catch (e) {
      setActionError(e);
    } finally {
      setBusy(null);
    }
  };

  const revokeOthers = async () => {
    setBusy("all");
    setActionError(null);
    try {
      await api.post("/me/sessions/revoke-others");
      setConfirmAll(false);
      await load();
    } catch (e) {
      setActionError(e);
    } finally {
      setBusy(null);
    }
  };

  const currentErr = pwError instanceof ApiError && pwError.field === "current_password" ? errorText(pwError, t) : undefined;
  const others = sessions?.filter((s) => !s.current).length ?? 0;

  return (
    <>
      <SectionHead as="h1" eyebrow={t("account.title")} title={t("account.security.title")} />

      <section className="hk-panel" aria-labelledby="pw-h">
        <h2 id="pw-h">{t("account.password.title")}</h2>
        <p className="hk-panel-desc">{t("account.password.desc")}</p>
        {pwDone ? <Alert tone="success">{t("account.password.done")}</Alert> : null}
        {pwError && !currentErr && !(pwError instanceof ApiError && pwError.field) ? <Alert tone="danger">{errorText(pwError, t)}</Alert> : null}
        <form className="hk-form" onSubmit={changePassword} noValidate>
          <Field label={t("field.currentPassword")} name="current_password" type="password" dir="ltr" autoComplete="current-password" required error={currentErr} />
          <Field
            label={t("field.newPassword")}
            name="new_password"
            type="password"
            dir="ltr"
            autoComplete="new-password"
            required
            help={t("password.rule")}
            error={pwProblem && pwProblem !== "mismatch" ? t(`password.rule.${pwProblem}`) : pwError instanceof ApiError && pwError.field === "new_password" ? errorText(pwError, t) : undefined}
          />
          <Field label={t("field.confirmPassword")} name="confirm" type="password" dir="ltr" autoComplete="new-password" required error={pwProblem === "mismatch" ? t("password.mismatch") : undefined} />
          <div>
            <Button type="submit" busy={pwBusy}>
              {t("account.password.submit")}
            </Button>
          </div>
        </form>
      </section>

      <section className="hk-panel" aria-labelledby="s-h">
        <div className="hk-row">
          <h2 id="s-h">{t("account.sessions.title")}</h2>
          {others > 0 ? (
            <Button className="hk-row-end" variant="secondary" size="sm" onClick={() => setConfirmAll(true)}>
              {t("account.sessions.revokeOthers")}
            </Button>
          ) : null}
        </div>
        <p className="hk-panel-desc">{t("account.sessions.desc")}</p>
        {actionError ? <Alert tone="danger">{errorText(actionError, t)}</Alert> : null}
        {listError ? (
          <Alert tone="danger">
            {errorText(listError, t)}{" "}
            <button className="hk-textlink" style={{ background: "none", border: 0, cursor: "pointer", font: "inherit" }} onClick={() => void load()}>
              {t("common.retry")}
            </button>
          </Alert>
        ) : !sessions ? (
          <Loading rows={2} />
        ) : (
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("account.sessions.device")}</th>
                  <th scope="col">{t("account.sessions.lastActive")}</th>
                  <th scope="col">{t("account.sessions.signedIn")}</th>
                  <th scope="col">
                    <span className="hk-sr">{t("common.actions")}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {sessions.map((s) => (
                  <tr key={s.id}>
                    <td>
                      <span>{deviceName(s.user_agent) ?? t("account.sessions.unknownDevice")}</span>
                      {s.ip ? <span className="hk-cell-sub hk-mono">{s.ip}</span> : null}
                    </td>
                    <td>{s.current ? <Badge tone="firuzeh" dot>{t("account.sessions.thisDevice")}</Badge> : relative(s.last_seen_at)}</td>
                    <td>{dateTime(s.created_at)}</td>
                    <td style={{ textAlign: "end" }}>
                      {s.current ? null : (
                        <Button variant="ghost" size="sm" busy={busy === s.id} onClick={() => void revoke(s.id)}>
                          {t("account.sessions.revoke")}
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <ConfirmDialog
        open={confirmAll}
        title={t("account.sessions.confirmTitle")}
        confirm={t("account.sessions.revokeOthers")}
        busy={busy === "all"}
        onConfirm={() => void revokeOthers()}
        onCancel={() => setConfirmAll(false)}
      >
        <p>{t("account.sessions.confirmBody", { count: others })}</p>
      </ConfirmDialog>
    </>
  );
}
