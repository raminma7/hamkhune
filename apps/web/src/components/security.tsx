"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";

import { useI18n } from "@/i18n/client";
import { api, setStepUpHandler } from "@/lib/api";
import { useSession } from "@/lib/session";
import { errorText } from "@/lib/errors";

import { Alert } from "./states";
import { Button, Field } from "./ui";

/** Mounted once in the administration: when an action needs a fresh code, emails one and asks for it, then lets the
 *  action go through. Cancelling leaves the action refused (the screen shows its usual error). */
export function StepUpDialog() {
  const { t } = useI18n();
  const ref = useRef<HTMLDialogElement>(null);
  const resolver = useRef<((ok: boolean) => void) | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [code, setCode] = useState("");

  useEffect(() => {
    setStepUpHandler(
      () =>
        new Promise<boolean>((resolve) => {
          resolver.current = resolve;
          setCode("");
          setError(null);
          setOpen(true);
          void api.post("/auth/mfa/send", { purpose: "step_up" }).catch(setError);
        }),
    );
    return () => setStepUpHandler(null);
  }, []);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);

  const finish = (ok: boolean) => {
    setOpen(false);
    resolver.current?.(ok);
    resolver.current = null;
  };
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post("/auth/mfa/verify", { code, purpose: "step_up" });
      finish(true);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };
  const resend = () => {
    setError(null);
    void api.post("/auth/mfa/send", { purpose: "step_up" }).catch(setError);
  };
  return (
    <dialog ref={ref} className="hk-dialog" onCancel={() => finish(false)} aria-labelledby="hk-stepup-title">
      {open ? (
        <form className="hk-dialog-body" onSubmit={submit} noValidate>
          <h2 id="hk-stepup-title">{t("auth.stepUp.title")}</h2>
          <p>{t("auth.stepUp.body")}</p>
          {error ? <Alert tone="danger">{errorText(error, t)}</Alert> : null}
          <Field
            label={t("auth.code.field")}
            name="code"
            value={code}
            onChange={(e) => setCode(e.target.value)}
            inputMode="numeric"
            autoComplete="one-time-code"
            dir="ltr"
            maxLength={8}
            required
          />
          <div className="hk-dialog-actions">
            <Button variant="ghost" onClick={resend}>
              {t("auth.code.resend")}
            </Button>
            <Button variant="secondary" onClick={() => finish(false)}>
              {t("common.cancel")}
            </Button>
            <Button type="submit" busy={busy}>
              {t("auth.code.submit")}
            </Button>
          </div>
        </form>
      ) : null}
    </dialog>
  );
}

/** A masked email, phone or address. Holders of `pii.reveal` can show it in full once; each reveal is logged. */
export function MaskedValue({
  value,
  target,
}: {
  value: string | null | undefined;
  target?: { type: "user" | "audit" | "verification" | "email_log" | "invoice" | "ticket_order" | "ticket"; id: string; field: "email" | "ip" | "phone" | "to" | "name" };
}) {
  const { t } = useI18n();
  const { can } = useSession();
  const [full, setFull] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  if (!value) return null;
  const reveal = async () => {
    if (!target) return;
    setBusy(true);
    setFailed(false);
    try {
      const r = await api.post<{ value: string | null }>("/admin/pii/reveal", { target_type: target.type, target_id: target.id, field: target.field });
      setFull(r.value ?? "");
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };
  return (
    <span className="hk-masked">
      <bdi className="hk-ltr">{full ?? value}</bdi>
      {target && full === null && can("pii.reveal") ? (
        <Button variant="ghost" size="sm" onClick={() => void reveal()} busy={busy} aria-label={t("pii.revealLabel")}>
          {t("pii.reveal")}
        </Button>
      ) : null}
      {failed ? <span className="hk-help is-error">{t("pii.failed")}</span> : null}
    </span>
  );
}
