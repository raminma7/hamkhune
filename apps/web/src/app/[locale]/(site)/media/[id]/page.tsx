"use client";

import Link from "next/link";
import { useParams, usePathname } from "next/navigation";
import { useState } from "react";

import { FormDialog, useAction } from "@/components/kit";
import { ReasonFields } from "@/components/moderation";
import { Alert, Empty, Loading } from "@/components/states";
import { Button } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, ApiError, type Media } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useData } from "@/lib/use-data";

/** A published file on its own page, with a way to report it. Businesses and events will show media in Phases 3–4. */
export default function MediaViewer() {
  const { id } = useParams<{ id: string }>();
  const pathname = usePathname();
  const { t, locale, date } = useI18n();
  const media = useData<Media>(`/media/${id}`);
  const [report, setReport] = useState<{ reason: string; details: string } | null>(null);
  const act = useAction();

  const send = async () => {
    if (!report) return;
    const ok = await act.run(() => api.post("/reports", { target_type: "media", target_id: id, reason: report.reason, details: report.details }), t("report.thanks"));
    if (ok) setReport(null);
  };

  const m = media.data;
  const alt = m ? (locale === "fa" ? m.alt_fa || m.alt_en : m.alt_en || m.alt_fa) : "";
  const needsSignIn = act.error instanceof ApiError && (act.error.status === 401 || act.error.code === "email_not_verified");

  return (
    <div className="hk-wrap hk-viewer">
      {media.error ? <Empty title={t("media.notFound")} tone="zafaran" /> : null}
      {!m && !media.error ? <Loading rows={3} /> : null}
      {m ? (
        <>
          <h1 style={{ margin: 0 }}>
            <bdi>{alt || m.original_name || t("media.untitled")}</bdi>
          </h1>
          {m.kind === "image" ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={m.url} alt={alt} width={m.width ?? undefined} height={m.height ?? undefined} />
          ) : (
            <a className="hk-textlink" href={m.url}>
              {t("media.download")}
            </a>
          )}
          <span className="hk-cell-sub">{date(m.created_at)}</span>
          {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
          {needsSignIn ? (
            <Alert tone="info">
              {t("report.signIn")}{" "}
              <Link className="hk-textlink" href={`/${locale}/sign-in?next=${encodeURIComponent(pathname)}`}>
                {t("chrome.signIn")}
              </Link>
            </Alert>
          ) : act.error && !report ? (
            <Alert tone="danger">{errorText(act.error, t)}</Alert>
          ) : null}
          <div>
            <Button variant="ghost" icon="x" onClick={() => (act.setError(null), act.setNotice(null), setReport({ reason: "", details: "" }))}>
              {t("report.action")}
            </Button>
          </div>
        </>
      ) : null}

      <FormDialog open={!!report} title={t("report.title")} submit={t("report.send")} busy={act.busy} onSubmit={() => void send()} onClose={() => setReport(null)}>
        <p className="hk-muted">{t("report.desc")}</p>
        {act.error && !fieldError(act.error, "reason", t) ? (
          needsSignIn ? (
            <Alert tone="info">
              {t("report.signIn")}{" "}
              <Link className="hk-textlink" href={`/${locale}/sign-in?next=${encodeURIComponent(pathname)}`}>
                {t("chrome.signIn")}
              </Link>
            </Alert>
          ) : (
            <Alert tone="danger">{errorText(act.error, t)}</Alert>
          )
        ) : null}
        {report ? (
          <ReasonFields
            action="report"
            type="media"
            noteLabel={t("report.details")}
            reason={report.reason}
            note={report.details}
            onReason={(v) => setReport({ ...report, reason: v })}
            onNote={(v) => setReport({ ...report, details: v })}
            error={{ reason: fieldError(act.error, "reason", t) }}
          />
        ) : null}
      </FormDialog>
    </div>
  );
}
