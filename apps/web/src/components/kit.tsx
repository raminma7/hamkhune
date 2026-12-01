"use client";

import { useCallback, useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";

import { useI18n } from "@/i18n/client";
import { type ModerationStatus } from "@/lib/api";

import { Badge, Button, Chip, type Tone } from "./ui";

/** A form in a modal (native <dialog>: focus trap and Escape for free). */
export function FormDialog({
  open,
  title,
  submit,
  busy,
  onSubmit,
  onClose,
  children,
  danger,
}: {
  open: boolean;
  title: ReactNode;
  submit: ReactNode;
  busy?: boolean;
  onSubmit: () => void;
  onClose: () => void;
  children: ReactNode;
  danger?: boolean;
}) {
  const { t } = useI18n();
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  const send = (e: FormEvent) => {
    e.preventDefault();
    onSubmit();
  };
  return (
    <dialog ref={ref} className="hk-dialog hk-dialog-wide" onCancel={onClose} aria-labelledby="hk-form-dialog-title">
      {open ? (
        <form className="hk-dialog-body" onSubmit={send} noValidate>
          <h2 id="hk-form-dialog-title">{title}</h2>
          {children}
          <div className="hk-dialog-actions">
            <Button variant="secondary" onClick={onClose}>
              {t("common.cancel")}
            </Button>
            <Button type="submit" variant={danger ? "danger" : undefined} busy={busy}>
              {submit}
            </Button>
          </div>
        </form>
      ) : null}
    </dialog>
  );
}

const STATUS_TONE: Record<ModerationStatus, Tone> = {
  draft: "neutral",
  pending: "zafaran",
  published: "firuzeh",
  rejected: "danger",
  suspended: "danger",
  archived: "neutral",
};

/** A moderation status: always a word, the colour only supports it. */
export function StatusBadge({ status }: { status: ModerationStatus }) {
  const { t } = useI18n();
  return (
    <Badge tone={STATUS_TONE[status] ?? "neutral"} dot={STATUS_TONE[status] !== "neutral"}>
      {t(`moderation.status.${status}`)}
    </Badge>
  );
}

export function OnOffBadge({ on, onLabel, offLabel }: { on: boolean; onLabel?: string; offLabel?: string }) {
  const { t } = useI18n();
  return (
    <Badge tone={on ? "firuzeh" : "neutral"} dot={on}>
      {on ? (onLabel ?? t("common.enabled")) : (offLabel ?? t("common.disabled"))}
    </Badge>
  );
}

/** busy / error / notice around an async action, the way every admin screen needs them. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const run = useCallback(async (fn: () => Promise<unknown>, done?: string): Promise<boolean> => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await fn();
      if (done) setNotice(done);
      return true;
    } catch (e) {
      setError(e);
      return false;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, notice, setError, setNotice, run };
}

/** A labelled <select>, styled like the design system's fields. */
export function SelectField({
  label,
  value,
  onChange,
  children,
  error,
  name,
}: {
  label: ReactNode;
  value: string;
  onChange: (v: string) => void;
  children: ReactNode;
  error?: string;
  name?: string;
}) {
  const id = useId();
  return (
    <div className="hk-field">
      <label className="hk-field-label" htmlFor={id}>
        {label}
      </label>
      <select id={id} className="hk-select" name={name} value={value} onChange={(e) => onChange(e.target.value)} aria-invalid={error ? true : undefined}>
        {children}
      </select>
      {error ? (
        <span className="hk-help is-error" role="alert">
          {error}
        </span>
      ) : null}
    </div>
  );
}

export function TextArea({
  label,
  value,
  onChange,
  maxLength,
  error,
  lang,
  dir,
  required,
}: {
  label: ReactNode;
  value: string;
  onChange: (v: string) => void;
  maxLength?: number;
  error?: string;
  lang?: string;
  dir?: "rtl" | "ltr";
  required?: boolean;
}) {
  const id = useId();
  return (
    <div className="hk-field">
      <label className="hk-field-label" htmlFor={id}>
        {label}
      </label>
      <textarea
        id={id}
        className="hk-textarea"
        value={value}
        lang={lang}
        dir={dir}
        maxLength={maxLength}
        required={required}
        aria-invalid={error ? true : undefined}
        onChange={(e) => onChange(e.target.value)}
      />
      {error ? (
        <span className="hk-help is-error" role="alert">
          {error}
        </span>
      ) : null}
    </div>
  );
}

/** A checkbox in the design system's check style. */
export function Check({ label, checked, onChange, disabled, hint }: { label: ReactNode; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; hint?: ReactNode }) {
  return (
    <label className={`hk-check${disabled ? " is-disabled" : ""}`}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span>
        {label}
        {hint ? <small>{hint}</small> : null}
      </span>
    </label>
  );
}

/** Tabs as a row of chips that filter a list (aria-pressed). */
export function FilterTabs<K extends string>({ value, options, onChange, label }: { value: K; options: { key: K; label: string; count?: number }[]; onChange: (k: K) => void; label: string }) {
  const { number } = useI18n();
  return (
    <div className="hk-row" role="group" aria-label={label}>
      {options.map((o) => (
        <Chip key={o.key} active={value === o.key} count={o.count != null ? number(o.count) : undefined} onClick={() => onChange(o.key)}>
          {o.label}
        </Chip>
      ))}
    </div>
  );
}
