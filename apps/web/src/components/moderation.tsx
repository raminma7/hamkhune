"use client";

import { useEffect, useState } from "react";

import { useI18n } from "@/i18n/client";
import { api, type HistoryEntry } from "@/lib/api";
import { useData } from "@/lib/use-data";

import { SelectField, StatusBadge, TextArea } from "./kit";
import { Alert, Loading } from "./states";
import { ArchImage, Icon } from "./ui";

/** Codes the API accepts (services/moderation.py REASONS and REPORT_REASONS). */
export const REASONS = ["spam", "offensive", "wrong_info", "fraud", "copyright", "low_quality", "other"] as const;
export const REPORT_REASONS = ["spam", "offensive", "wrong_info", "fraud", "copyright", "other"] as const;

type ReasonLabels = Record<string, { en: string; fa: string; help_en: string; help_fa: string }>;
let labelsPromise: Promise<ReasonLabels> | null = null;

/** Loads the administrators' own reasons once per page (built-in reasons are labelled by the dictionaries). */
function loadLabels(): Promise<ReasonLabels> {
  labelsPromise ??= api.get<ReasonLabels>("/moderation/reasons/labels").catch(() => {
    labelsPromise = null;
    return {};
  });
  return labelsPromise;
}

/** Forgets the cached labels (after an administrator edits reasons). */
export function refreshReasonLabels() {
  labelsPromise = null;
}

/** A function from a reason code to its label in the interface language: built-in reasons from the dictionaries,
 *  administrator-defined ones (`c_…`) from the API. */
export function useReasonText(): (code: string | null | undefined) => string {
  const { t, locale } = useI18n();
  const [labels, setLabels] = useState<ReasonLabels>({});
  useEffect(() => {
    let live = true;
    void loadLabels().then((l) => live && setLabels(l));
    return () => {
      live = false;
    };
  }, []);
  return (code) => {
    if (!code) return "";
    if (code.startsWith("c_")) {
      const l = labels[code];
      return l ? (locale === "fa" ? l.fa || l.en : l.en || l.fa) : "…";
    }
    return t(`moderation.reason.${code}`);
  };
}

type Choice = { key: string; custom: boolean; label_en?: string; label_fa?: string; help_en?: string; help_fa?: string; note_required: boolean };

/** The reasons offered for an action on a content type (the administrators' own, or the built-in list). */
export function useReasonChoices(action: "reject" | "suspend" | "report" | "appeal", type?: string): Choice[] | null {
  const q = new URLSearchParams({ action, ...(type ? { type } : {}) });
  return useData<Choice[]>(`/moderation/reasons?${q}`).data;
}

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

/** Reason and note for a decision. With `action`, the choices come from the API for that action and content type
 *  (administrators can define their own per type); `reasons` is the built-in fallback while they load. */
export function ReasonFields({
  reason,
  note,
  onReason,
  onNote,
  error,
  reasons = REASONS,
  noteLabel,
  action,
  type,
}: {
  reason: string;
  note: string;
  onReason: (v: string) => void;
  onNote: (v: string) => void;
  error?: { reason?: string; note?: string };
  reasons?: readonly string[];
  noteLabel?: string;
  action?: "reject" | "suspend" | "report" | "appeal";
  type?: string;
}) {
  const { t, locale } = useI18n();
  const choices = useReasonChoices(action ?? "reject", type);
  const list: Choice[] = action && choices ? choices : reasons.map((k) => ({ key: k, custom: false, note_required: k === "other" }));
  const chosen = list.find((c) => c.key === reason);
  const label = (c: Choice) => (c.custom ? (locale === "fa" ? c.label_fa || c.label_en : c.label_en || c.label_fa) ?? c.key : t(`moderation.reason.${c.key}`));
  const help = chosen?.custom ? (locale === "fa" ? chosen.help_fa : chosen.help_en) : "";
  // A built-in code chosen before custom reasons loaded isn't valid for this type: start again.
  useEffect(() => {
    if (action && choices && reason && !choices.some((c) => c.key === reason)) onReason("");
  }, [action, choices, reason, onReason]);
  return (
    <>
      <SelectField label={t("moderation.reason")} value={reason} onChange={onReason} error={error?.reason}>
        <option value="">{t("moderation.chooseReason")}</option>
        {list.map((r) => (
          <option key={r.key} value={r.key}>
            {label(r)}
          </option>
        ))}
      </SelectField>
      {help ? <p className="hk-help">{help}</p> : null}
      <TextArea
        label={(noteLabel ?? t("moderation.note")) + (chosen?.note_required ? ` (${t("moderation.noteNeeded")})` : "")}
        value={note}
        onChange={onNote}
        maxLength={1000}
        error={error?.note}
      />
    </>
  );
}

/** The status history of one item, newest first. */
export function History({ type, id }: { type: string; id: string }) {
  const { t, dateTime } = useI18n();
  const reasonText = useReasonText();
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
                {t("moderation.reason")}: {reasonText(h.reason)}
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
