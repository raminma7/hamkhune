"use client";

import { useEffect, useRef, type ReactNode } from "react";

import { useI18n } from "@/i18n/client";

import { ArchImage, Button, Icon, type IconName } from "./ui";

export function Alert({ tone, children }: { tone: "danger" | "success" | "info" | "warn"; children: ReactNode }) {
  const icon: IconName = tone === "success" ? "check" : tone === "danger" ? "x" : "bell";
  return (
    <div className={`hk-alert hk-alert-${tone}`} role={tone === "danger" ? "alert" : "status"}>
      <Icon name={icon} size={16} />
      <div>{children}</div>
    </div>
  );
}

export function Empty({ title, children, tone = "lajvard" }: { title: ReactNode; children?: ReactNode; tone?: "brand" | "firuzeh" | "lajvard" | "zafaran" }) {
  return (
    <div className="hk-empty">
      <ArchImage tone={tone} height={110} />
      <strong>{title}</strong>
      {children}
    </div>
  );
}

export function Loading({ rows = 3 }: { rows?: number }) {
  const { t } = useI18n();
  return (
    <div className="hk-loading" aria-busy="true" aria-live="polite">
      <span className="hk-sr">{t("common.loading")}</span>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="hk-skel" style={{ height: i === 0 ? 32 : 56, width: i === 0 ? "40%" : "100%" }} />
      ))}
    </div>
  );
}

/** A confirmation for destructive actions (native <dialog>, so focus and Escape work). */
export function ConfirmDialog({
  open,
  title,
  children,
  confirm,
  busy,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: ReactNode;
  children?: ReactNode;
  confirm: ReactNode;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const { t } = useI18n();
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} className="hk-dialog" onCancel={onCancel} aria-labelledby="hk-dialog-title">
      <div className="hk-dialog-body">
        <h2 id="hk-dialog-title">{title}</h2>
        {children}
        <div className="hk-dialog-actions">
          <Button variant="secondary" onClick={onCancel}>
            {t("common.cancel")}
          </Button>
          <Button variant="danger" busy={busy} onClick={onConfirm}>
            {confirm}
          </Button>
        </div>
      </div>
    </dialog>
  );
}

export function Pager({ page, size, total, onPage }: { page: number; size: number; total: number; onPage: (p: number) => void }) {
  const { t } = useI18n();
  const pages = Math.max(1, Math.ceil(total / size));
  if (total <= size) return null;
  return (
    <nav className="hk-pager" aria-label={t("common.pagination")}>
      <span>{t("common.pageOf", { page, pages })}</span>
      <div className="hk-row">
        <Button variant="secondary" size="sm" icon="back" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          {t("common.previous")}
        </Button>
        <Button variant="secondary" size="sm" iconEnd="chevron" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          {t("common.next")}
        </Button>
      </div>
    </nav>
  );
}
