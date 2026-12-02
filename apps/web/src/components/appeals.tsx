"use client";

import { useState } from "react";

import { useI18n } from "@/i18n/client";
import { api, type AppealCheck, type Media } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useData } from "@/lib/use-data";

import { FormDialog, TextArea, useAction } from "./kit";
import { MediaPicker } from "./media-picker";
import { Alert } from "./states";
import { Badge, Button } from "./ui";

/** "Appeal this decision" for the owner or author of a rejected or suspended item, request or account: one appeal
 *  per decision, within the appeal window; shows the appeal's state once sent. Renders nothing for anyone else. */
export function AppealButton({ subjectType, subjectId }: { subjectType: string; subjectId: string }) {
  const { t, date } = useI18n();
  const check = useData<AppealCheck>(`/appeals/check?subject_type=${encodeURIComponent(subjectType)}&subject_id=${encodeURIComponent(subjectId)}`);
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState("");
  const [docs, setDocs] = useState<Media[]>([]);
  const [picking, setPicking] = useState(false);
  const act = useAction();
  if (!check.data) return null;
  const c = check.data;
  if (c.appeal)
    return (
      <p className="hk-row hk-small">
        <Badge tone={c.appeal.status === "upheld" ? "firuzeh" : c.appeal.status === "open" ? "zafaran" : "neutral"} dot>
          {t(`appeals.mine.${c.appeal.status}`)}
        </Badge>
        {c.appeal.status === "denied" && c.appeal.note ? <bdi className="hk-ugc">{c.appeal.note}</bdi> : null}
      </p>
    );
  if (!c.can_appeal) return <p className="hk-help">{t("appeals.windowClosed")}</p>;
  return (
    <>
      <div className="hk-row">
        <Button size="sm" variant="secondary" icon="back" onClick={() => (act.setError(null), setOpen(true))}>
          {t("appeals.appeal")}
        </Button>
        <span className="hk-help">{t("appeals.until", { date: date(c.deadline) })}</span>
      </div>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      <FormDialog
        open={open}
        title={t("appeals.dialogTitle")}
        submit={t("appeals.submit")}
        busy={act.busy}
        onClose={() => setOpen(false)}
        onSubmit={async () => {
          const ok = await act.run(
            () => api.post("/appeals", { subject_type: subjectType, subject_id: subjectId, message, media_ids: docs.map((d) => d.id) }),
            t("appeals.sent"),
          );
          if (ok) {
            setOpen(false);
            await check.reload();
          }
        }}
      >
        {act.error && !fieldError(act.error, "message", t) ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
        <p className="hk-muted">{t("appeals.dialogBody")}</p>
        <TextArea label={t("appeals.message")} value={message} onChange={setMessage} maxLength={2000} required error={fieldError(act.error, "message", t)} />
        <p className="hk-help">{t("appeals.messageHelp")}</p>
        <div className="hk-row">
          <Button variant="ghost" size="sm" icon="plus" onClick={() => setPicking(true)}>
            {t("appeals.addDocuments")}
          </Button>
          {docs.length ? <span className="hk-small">{t("appeals.documentsChosen", { count: docs.length })}</span> : null}
        </div>
      </FormDialog>
      <MediaPicker open={picking} kind="document" multiple title={t("appeals.addDocuments")} initial={docs.map((d) => d.id)} onPick={(f) => (setDocs(f.slice(0, 5)), setPicking(false))} onClose={() => setPicking(false)} />
    </>
  );
}
