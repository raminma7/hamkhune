"use client";

import { useState } from "react";

import { useAction } from "@/components/kit";
import { useReasonText } from "@/components/moderation";
import { Alert, ConfirmDialog, Empty, Loading } from "@/components/states";
import { Badge, Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type Appeal } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

/** The appeals I sent, their state and the answer. Appeals are started from the item itself (dashboard, my files,
 *  my reviews, claims and verification). */
export default function MyAppeals() {
  const { t, locale, dateTime } = useI18n();
  const reasonText = useReasonText();
  const list = useData<Appeal[]>("/me/appeals");
  const [withdrawing, setWithdrawing] = useState<Appeal | null>(null);
  const act = useAction();
  return (
    <>
      <SectionHead as="h1" title={t("appeals.mine.title")} />
      <p className="hk-muted">{t("appeals.mine.desc")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {!list.data && !list.error ? <Loading rows={2} /> : null}
      {list.data && !list.data.length ? <Empty title={t("appeals.mine.empty")} tone="firuzeh" /> : null}
      {(list.data ?? []).map((a) => (
        <section key={a.id} className="hk-panel">
          <div className="hk-row">
            <h2>{t(`appeals.subject.${a.subject_type}`)}</h2>
            <Badge tone={a.status === "upheld" ? "firuzeh" : a.status === "open" ? "zafaran" : "neutral"} dot>
              {t(`appeals.mine.${a.status}`)}
            </Badge>
          </div>
          <dl className="hk-dl">
            <dt>{t("appeals.mine.decision")}</dt>
            <dd>
              {t(`appeals.decision.${a.decision}`)}
              {a.decision_reason ? ` · ${a.decision_reason_labels ? (locale === "fa" ? a.decision_reason_labels.fa : a.decision_reason_labels.en) : reasonText(a.decision_reason)}` : ""}
            </dd>
            <dt>{t("appeals.message")}</dt>
            <dd className="hk-ugc">
              <bdi>{a.message}</bdi>
            </dd>
            <dt>{t("appeals.admin.sent")}</dt>
            <dd>{dateTime(a.created_at)}</dd>
            {a.decided_at && a.status !== "open" ? (
              <>
                <dt>{t("appeals.mine.answer")}</dt>
                <dd>
                  {dateTime(a.decided_at)}
                  {a.reason ? ` · ${a.reason_labels ? (locale === "fa" ? a.reason_labels.fa : a.reason_labels.en) : reasonText(a.reason)}` : ""}
                  {a.note ? (
                    <>
                      {" · "}
                      <bdi className="hk-ugc">{a.note}</bdi>
                    </>
                  ) : null}
                </dd>
              </>
            ) : null}
          </dl>
          {a.status === "open" ? (
            <div className="hk-row">
              <Button size="sm" variant="ghost" onClick={() => setWithdrawing(a)}>
                {t("appeals.mine.withdraw")}
              </Button>
            </div>
          ) : null}
        </section>
      ))}
      <ConfirmDialog
        open={!!withdrawing}
        title={t("appeals.mine.withdrawTitle")}
        confirm={t("appeals.mine.withdraw")}
        busy={act.busy}
        onCancel={() => setWithdrawing(null)}
        onConfirm={async () => {
          if (!withdrawing) return;
          const ok = await act.run(() => api.post(`/appeals/${withdrawing.id}/withdraw`), t("appeals.mine.withdrawn"));
          setWithdrawing(null);
          if (ok) await list.reload();
        }}
      >
        <p>{t("appeals.mine.withdrawBody")}</p>
      </ConfirmDialog>
    </>
  );
}
