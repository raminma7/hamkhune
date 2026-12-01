"use client";

import { useI18n } from "@/i18n/client";
import { type HistoryEntry } from "@/lib/api";
import { useData } from "@/lib/use-data";

import { SelectField, StatusBadge, TextArea } from "./kit";
import { Alert, Loading } from "./states";
import { ArchImage, Icon } from "./ui";

/** Codes the API accepts (services/moderation.py REASONS and REPORT_REASONS). */
export const REASONS = ["spam", "offensive", "wrong_info", "fraud", "copyright", "low_quality", "other"] as const;
export const REPORT_REASONS = ["spam", "offensive", "wrong_info", "fraud", "copyright", "other"] as const;

/** A thumbnail for any moderated item: images in the Taq arch, documents as a labelled tile. */
export function ItemPreview({ kind, url, label, height = 160 }: { kind?: string; url?: string; label: string; height?: number }) {
  const { t } = useI18n();
  if (kind === "image" && url) return <ArchImage tone="firuzeh" height={height} src={url} alt={label} />;
  return (
    <div className="hk-doc" style={{ height }}>
      <Icon name="briefcase" />
      <span>{t("media.document")}</span>
    </div>
  );
}

export function ReasonFields({
  reason,
  note,
  onReason,
  onNote,
  error,
  reasons = REASONS,
  noteLabel,
}: {
  reason: string;
  note: string;
  onReason: (v: string) => void;
  onNote: (v: string) => void;
  error?: { reason?: string; note?: string };
  reasons?: readonly string[];
  noteLabel?: string;
}) {
  const { t } = useI18n();
  return (
    <>
      <SelectField label={t("moderation.reason")} value={reason} onChange={onReason} error={error?.reason}>
        <option value="">{t("moderation.chooseReason")}</option>
        {reasons.map((r) => (
          <option key={r} value={r}>
            {t(`moderation.reason.${r}`)}
          </option>
        ))}
      </SelectField>
      <TextArea label={noteLabel ?? t("moderation.note")} value={note} onChange={onNote} maxLength={1000} error={error?.note} />
    </>
  );
}

/** The status history of one item, newest first. */
export function History({ type, id }: { type: string; id: string }) {
  const { t, dateTime } = useI18n();
  const { data, error } = useData<HistoryEntry[]>(`/admin/moderation/${type}/${id}/history`);
  if (error) return <Alert tone="danger">{t("errors.generic")}</Alert>;
  if (!data) return <Loading rows={2} />;
  if (data.length === 0) return <p className="hk-muted">{t("moderation.noHistory")}</p>;
  return (
    <ol className="hk-notes">
      {data.map((h) => (
        <li key={h.id} className="hk-note">
          <div className="hk-note-body">
            <div className="hk-row">
              <StatusBadge status={h.from_status} />
              <Icon name="arrow" size={14} />
              <StatusBadge status={h.to_status} />
            </div>
            {h.reason ? (
              <p>
                {t("moderation.reason")}: {t(`moderation.reason.${h.reason}`)}
              </p>
            ) : null}
            {h.note ? (
              <p>
                <bdi className="hk-ugc">{h.note}</bdi>
              </p>
            ) : null}
            <span className="hk-cell-sub">
              {dateTime(h.created_at)} · {h.actor_name ? <bdi>{h.actor_name}</bdi> : t("admin.audit.system")}
            </span>
          </div>
        </li>
      ))}
    </ol>
  );
}
