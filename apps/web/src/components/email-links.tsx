"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { useI18n } from "@/i18n/client";
import { api } from "@/lib/api";
import { errorText } from "@/lib/errors";

import { useAction } from "./kit";
import { Alert, Loading } from "./states";
import { Button } from "./ui";

/* Pages behind links in emails. Opening a link never changes anything (mail scanners open links); the member presses a
   button, which POSTs the signed token. No session is needed: the token says who. */

function usePurposeText() {
  const { t } = useI18n();
  return (purpose: string) =>
    purpose.startsWith("category:") ? t("unsub.purpose.category", { category: t(`notification.category.${purpose.slice(9)}`) }) : t(`unsub.purpose.${purpose}`);
}

/** Unsubscribe: says what the link stops and for which (masked) address, then does it on one press. */
export function Unsubscribe({ token }: { token: string }) {
  const { t, locale } = useI18n();
  const purposeText = usePurposeText();
  const [info, setInfo] = useState<{ purpose: string; email: string } | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [done, setDone] = useState(false);
  const act = useAction();
  useEffect(() => {
    if (!token) return setLoadError(new Error("invalid_token"));
    api.get<{ purpose: string; email: string }>(`/unsubscribe?token=${encodeURIComponent(token)}`).then(setInfo, setLoadError);
  }, [token]);
  if (loadError) return <Alert tone="danger">{token ? errorText(loadError, t) : t("errors.invalid_token")}</Alert>;
  if (!info) return <Loading rows={2} />;
  const what = purposeText(info.purpose);
  return (
    <div className="hk-stack">
      {done ? (
        <Alert tone="success">{t("unsub.done", { what })}</Alert>
      ) : (
        <>
          <p>
            {t("unsub.confirm", { what })} <b className="hk-ltr hk-masked">{info.email}</b>
          </p>
          {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
          <div className="hk-row">
            <Button busy={act.busy} onClick={async () => setDone(await act.run(() => api.post("/unsubscribe", { token })))}>
              {t("unsub.button")}
            </Button>
          </div>
        </>
      )}
      <p className="hk-muted hk-small">
        {t("unsub.manageHint")}{" "}
        <Link className="hk-textlink" href={`/${locale}/account/notifications/settings`}>
          {t("unsub.manageLink")}
        </Link>
      </p>
    </div>
  );
}

/** The second step of double opt-in: the member confirms from their inbox. */
export function ConsentConfirm({ token }: { token: string }) {
  const { t, locale } = useI18n();
  const [state, setState] = useState<"idle" | "done">("idle");
  const act = useAction();
  if (!token) return <Alert tone="danger">{t("errors.invalid_token")}</Alert>;
  return (
    <div className="hk-stack">
      {state === "done" ? (
        <Alert tone="success">{t("consent.confirmed")}</Alert>
      ) : (
        <>
          <p>{t("consent.confirmPrompt")}</p>
          {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
          <div className="hk-row">
            <Button busy={act.busy} onClick={async () => (await act.run(() => api.post("/consent/confirm", { token }))) && setState("done")}>
              {t("consent.confirmButton")}
            </Button>
          </div>
        </>
      )}
      <p className="hk-muted hk-small">
        {t("consent.withdrawHint")}{" "}
        <Link className="hk-textlink" href={`/${locale}/account/notifications/settings`}>
          {t("unsub.manageLink")}
        </Link>
      </p>
    </div>
  );
}
