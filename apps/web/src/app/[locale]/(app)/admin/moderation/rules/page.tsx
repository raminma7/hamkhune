"use client";

import { useState } from "react";

import { Check, FilterTabs, FormDialog, OnOffBadge, TextArea, useAction } from "@/components/kit";
import { refreshReasonLabels } from "@/components/moderation";
import { Alert, ConfirmDialog, Empty, Loading } from "@/components/states";
import { Badge, Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type ModerationReasonRow, type ModerationRuleRow } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Tab = "rules" | "reasons";
const ACTIONS = ["reject", "suspend", "report", "appeal"] as const;
type Draft = Omit<ModerationReasonRow, "id" | "used"> & { id?: string };
const EMPTY: Draft = { key: "", label_en: "", label_fa: "", help_en: "", help_fa: "", content_types: [], actions: ["reject"], note_required: false, enabled: true, sort_order: 0 };

/** Configurable moderation: requirements per content type, and the administrators' own reasons (per type and action).
 *  Nothing is seeded: while a type and action has no reason of its own, the built-in list applies. */
export default function ModerationRulesPage() {
  const { t } = useI18n();
  const [tab, setTab] = useState<Tab>("rules");
  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.group.trust")} title={t("modrules.title")} />
      <p className="hk-muted">{t("modrules.desc")}</p>
      <FilterTabs label={t("modrules.tabs")} value={tab} onChange={setTab} options={(["rules", "reasons"] as Tab[]).map((k) => ({ key: k, label: t(`modrules.tab.${k}`) }))} />
      {tab === "rules" ? <Rules /> : <Reasons />}
    </>
  );
}

function Rules() {
  const { t } = useI18n();
  const list = useData<ModerationRuleRow[]>("/admin/moderation/rules");
  const [editing, setEditing] = useState<ModerationRuleRow | null>(null);
  const act = useAction();
  const dialog = useAction();
  return (
    <>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {!list.data && !list.error ? <Loading rows={3} /> : null}
      {list.data ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th>{t("modrules.type")}</th>
                <th>{t("modrules.preApproval")}</th>
                <th>{t("modrules.minAge")}</th>
                <th>{t("modrules.autoHold")}</th>
                <th>{t("modrules.holdFlagged")}</th>
                <th>{t("modrules.noteRequired")}</th>
                <th>
                  <span className="hk-sr">{t("common.actions")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((r) => (
                <tr key={r.content_type}>
                  <td>{t(`moderation.type.${r.content_type}`)}</td>
                  <td>{r.pre_approval === null ? t("modrules.notApplicable") : <OnOffBadge on={r.pre_approval} />}</td>
                  <td>{r.min_account_hours ? t("modrules.hours", { count: r.min_account_hours }) : t("modrules.none")}</td>
                  <td>{r.auto_hold_reports ? t("modrules.reports", { count: r.auto_hold_reports }) : t("modrules.never")}</td>
                  <td>
                    <OnOffBadge on={r.hold_flagged} />
                  </td>
                  <td>
                    <OnOffBadge on={r.note_required} />
                  </td>
                  <td>
                    <Button size="sm" variant="secondary" icon="edit" onClick={() => (dialog.setError(null), setEditing(r))}>
                      {t("common.edit")}
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <FormDialog
        open={!!editing}
        title={editing ? t("modrules.editTitle", { type: t(`moderation.type.${editing.content_type}`) }) : ""}
        submit={t("common.save")}
        busy={dialog.busy}
        onClose={() => setEditing(null)}
        onSubmit={async () => {
          if (!editing) return;
          const { content_type, pre_approval, min_account_hours, auto_hold_reports, hold_flagged, note_required } = editing;
          const ok = await dialog.run(() => api.put(`/admin/moderation/rules/${content_type}`, { pre_approval, min_account_hours, auto_hold_reports, hold_flagged, note_required }));
          if (ok) {
            setEditing(null);
            act.setNotice(t("modrules.saved"));
            await list.reload();
          }
        }}
      >
        {dialog.error ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        {editing ? (
          <>
            {editing.pre_approval !== null ? (
              <Check label={t("modrules.preApproval")} hint={t("modrules.preApprovalHelp")} checked={!!editing.pre_approval} onChange={(v) => setEditing({ ...editing, pre_approval: v })} />
            ) : null}
            <Field
              label={t("modrules.minAge")}
              help={t("modrules.minAgeHelp")}
              type="number"
              min={0}
              max={8760}
              value={editing.min_account_hours}
              onChange={(e) => setEditing({ ...editing, min_account_hours: Math.max(0, Number(e.target.value) || 0) })}
              dir="ltr"
            />
            <Field
              label={t("modrules.autoHold")}
              help={t("modrules.autoHoldHelp")}
              type="number"
              min={0}
              max={1000}
              value={editing.auto_hold_reports}
              onChange={(e) => setEditing({ ...editing, auto_hold_reports: Math.max(0, Number(e.target.value) || 0) })}
              dir="ltr"
            />
            <Check label={t("modrules.holdFlagged")} hint={t("modrules.holdFlaggedHelp")} checked={editing.hold_flagged} onChange={(v) => setEditing({ ...editing, hold_flagged: v })} />
            <Check label={t("modrules.noteRequired")} hint={t("modrules.noteRequiredHelp")} checked={editing.note_required} onChange={(v) => setEditing({ ...editing, note_required: v })} />
          </>
        ) : null}
      </FormDialog>
    </>
  );
}

function Reasons() {
  const { t } = useI18n();
  const list = useData<{ items: ModerationReasonRow[]; content_types: string[]; builtin: Record<string, string[]> }>("/admin/moderation/reasons");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [deleting, setDeleting] = useState<ModerationReasonRow | null>(null);
  const act = useAction();
  const dialog = useAction();
  const toggle = (arr: string[], v: string, on: boolean) => (on ? [...new Set([...arr, v])] : arr.filter((x) => x !== v));
  const save = async () => {
    if (!draft) return;
    const { id, key, ...body } = draft;
    const ok = await dialog.run(() => (id ? api.patch(`/admin/moderation/reasons/${id}`, body) : api.post("/admin/moderation/reasons", { key, ...body })));
    if (ok) {
      refreshReasonLabels();
      setDraft(null);
      act.setNotice(t("modrules.reasonSaved"));
      await list.reload();
    }
  };
  return (
    <>
      <p className="hk-small">{t("modrules.reasonsHelp")}</p>
      <div className="hk-row">
        <Button icon="plus" onClick={() => (dialog.setError(null), setDraft({ ...EMPTY }))}>
          {t("modrules.newReason")}
        </Button>
      </div>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {!list.data && !list.error ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={t("modrules.noReasons")} tone="zafaran" /> : null}
      {list.data && list.data.items.length ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th>{t("modrules.reason")}</th>
                <th>{t("modrules.actions")}</th>
                <th>{t("modrules.types")}</th>
                <th>{t("modrules.state")}</th>
                <th>
                  <span className="hk-sr">{t("common.actions")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((r) => (
                <tr key={r.id}>
                  <td>
                    <bdi lang="en">{r.label_en}</bdi>
                    <span className="hk-cell-sub">
                      <bdi lang="fa">{r.label_fa}</bdi>
                    </span>
                  </td>
                  <td>{r.actions.map((a) => t(`modrules.action.${a}`)).join(t("common.listSep"))}</td>
                  <td>{r.content_types.length ? r.content_types.map((x) => t(`appeals.subject.${x}`)).join(t("common.listSep")) : t("modrules.allTypes")}</td>
                  <td>
                    <OnOffBadge on={r.enabled} />
                    {r.used ? <span className="hk-cell-sub">{t("modrules.used", { count: r.used })}</span> : null}
                  </td>
                  <td>
                    <div className="hk-row">
                      <Button size="sm" variant="secondary" icon="edit" onClick={() => (dialog.setError(null), setDraft({ ...r }))}>
                        {t("common.edit")}
                      </Button>
                      {!r.used ? (
                        <Button size="sm" variant="ghost" onClick={() => setDeleting(r)}>
                          {t("common.delete")}
                        </Button>
                      ) : null}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {list.data ? (
        <details className="hk-small">
          <summary>{t("modrules.builtin")}</summary>
          {Object.entries(list.data.builtin).map(([a, keys]) => (
            <p key={a}>
              <strong>{t(`modrules.action.${a}`)}:</strong> {keys.map((k) => t(`moderation.reason.${k}`)).join(t("common.listSep"))}
            </p>
          ))}
        </details>
      ) : null}

      <FormDialog open={!!draft} title={draft?.id ? t("modrules.editReason") : t("modrules.newReason")} submit={t("common.save")} busy={dialog.busy} onClose={() => setDraft(null)} onSubmit={() => void save()}>
        {dialog.error && !["key", "label_en", "label_fa"].some((f) => fieldError(dialog.error, f, t)) ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        {draft ? (
          <>
            {!draft.id ? (
              <Field label={t("modrules.key")} help={t("modrules.keyHelp")} value={draft.key} onChange={(e) => setDraft({ ...draft, key: e.target.value.toLowerCase() })} dir="ltr" maxLength={30} error={fieldError(dialog.error, "key", t)} />
            ) : (
              <p className="hk-msg-key">{draft.key}</p>
            )}
            <div className="hk-row">
              <Field label={t("modrules.labelEn")} lang="en" dir="ltr" value={draft.label_en} maxLength={120} onChange={(e) => setDraft({ ...draft, label_en: e.target.value })} error={fieldError(dialog.error, "label_en", t)} />
              <Field label={t("modrules.labelFa")} lang="fa" dir="rtl" value={draft.label_fa} maxLength={120} onChange={(e) => setDraft({ ...draft, label_fa: e.target.value })} error={fieldError(dialog.error, "label_fa", t)} />
            </div>
            <TextArea label={t("modrules.helpEn")} lang="en" dir="ltr" value={draft.help_en} maxLength={500} onChange={(v) => setDraft({ ...draft, help_en: v })} />
            <TextArea label={t("modrules.helpFa")} lang="fa" dir="rtl" value={draft.help_fa} maxLength={500} onChange={(v) => setDraft({ ...draft, help_fa: v })} />
            <fieldset className="hk-fieldset">
              <legend className="hk-field-label">{t("modrules.actions")}</legend>
              <div className="hk-check-row">
                {ACTIONS.map((a) => (
                  <Check key={a} label={t(`modrules.action.${a}`)} checked={draft.actions.includes(a)} onChange={(v) => setDraft({ ...draft, actions: toggle(draft.actions, a, v) as Draft["actions"] })} />
                ))}
              </div>
            </fieldset>
            <fieldset className="hk-fieldset">
              <legend className="hk-field-label">{t("modrules.types")}</legend>
              <p className="hk-help">{t("modrules.typesHelp")}</p>
              <div className="hk-check-row">
                {(list.data?.content_types ?? []).map((ty) => (
                  <Check key={ty} label={t(`appeals.subject.${ty}`)} checked={draft.content_types.includes(ty)} onChange={(v) => setDraft({ ...draft, content_types: toggle(draft.content_types, ty, v) })} />
                ))}
              </div>
            </fieldset>
            <Check label={t("modrules.reasonNote")} checked={draft.note_required} onChange={(v) => setDraft({ ...draft, note_required: v })} />
            <Check label={t("modrules.enabled")} checked={draft.enabled} onChange={(v) => setDraft({ ...draft, enabled: v })} />
            <Field label={t("modrules.order")} type="number" min={0} max={10000} dir="ltr" value={draft.sort_order} onChange={(e) => setDraft({ ...draft, sort_order: Math.max(0, Number(e.target.value) || 0) })} />
            <p className="hk-help">{t("modrules.orderHelp")}</p>
          </>
        ) : null}
      </FormDialog>

      <ConfirmDialog
        open={!!deleting}
        title={t("modrules.deleteTitle")}
        confirm={t("common.delete")}
        busy={act.busy}
        onCancel={() => setDeleting(null)}
        onConfirm={async () => {
          if (!deleting) return;
          const ok = await act.run(() => api.del(`/admin/moderation/reasons/${deleting.id}`), t("modrules.deleted"));
          setDeleting(null);
          if (ok) {
            refreshReasonLabels();
            await list.reload();
          }
        }}
      >
        <p>
          {t("modrules.deleteBody")} <Badge tone="neutral">{deleting ? <bdi>{deleting.label_en}</bdi> : null}</Badge>
        </p>
      </ConfirmDialog>
    </>
  );
}
