"use client";

import { useState } from "react";

import { useAction } from "@/components/kit";
import { Alert, Loading } from "@/components/states";
import { Badge, Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Referrals = {
  enabled: boolean;
  code: string | null;
  link: string | null;
  joined: number;
  confirmed: number;
  rewards: { available: boolean; days: number; placement: string | null };
  granted_days: number;
};

/** The member's invitation link and how many people joined through it. A reward exists only when administrators set
 *  one up; otherwise the page says there is none. */
export default function ReferralsPage() {
  const { t, number } = useI18n();
  const r = useData<Referrals>("/me/referrals");
  const [email, setEmail] = useState("");
  const act = useAction();
  const copy = async () => {
    if (!r.data?.link) return;
    try {
      await navigator.clipboard.writeText(r.data.link);
      act.setNotice(t("referrals.copied"));
    } catch {
      /* the visitor can copy it by hand */
    }
  };
  return (
    <>
      <SectionHead as="h1" eyebrow={t("account.title")} title={t("referrals.title")} />
      <p className="hk-muted">{t("referrals.desc")}</p>
      <div aria-live="polite">
        {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
        {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      </div>
      {r.error ? <Alert tone="danger">{errorText(r.error, t)}</Alert> : null}
      {!r.data && !r.error ? <Loading rows={2} /> : null}
      {r.data && !r.data.enabled ? (
        <Alert tone="info">
          <Badge tone="neutral">{t("common.notAvailable")}</Badge> {t("referrals.off")}
        </Alert>
      ) : null}
      {r.data?.enabled && r.data.link ? (
        <>
          <div className="hk-panel hk-stack">
            <span className="hk-field-label">{t("referrals.yourLink")}</span>
            <code className="hk-ltr hk-mono">{r.data.link}</code>
            <div className="hk-row">
              <Button size="sm" variant="secondary" icon="share" onClick={() => void copy()}>
                {t("referrals.copy")}
              </Button>
            </div>
          </div>
          <div className="hk-panel">
            <dl className="hk-dl">
              <dt>{t("referrals.joined")}</dt>
              <dd>{number(r.data.joined)}</dd>
              <dt>{t("referrals.confirmed")}</dt>
              <dd>{number(r.data.confirmed)}</dd>
            </dl>
            <p className="hk-muted hk-small">
              {r.data.rewards.available ? t("referrals.rewardOn", { days: number(r.data.rewards.days) }) : t("referrals.rewardOff")}
            </p>
            {r.data.granted_days ? <p>{t("referrals.granted", { days: number(r.data.granted_days) })}</p> : null}
          </div>
          <form
            className="hk-panel hk-form"
            onSubmit={(e) => {
              e.preventDefault();
              void act.run(async () => (await api.post("/me/referrals/invite", { email }), setEmail("")), t("referrals.sent"));
            }}
          >
            <Field label={t("referrals.inviteLabel")} type="email" required value={email} onChange={(e) => setEmail(e.target.value)} dir="ltr" autoComplete="off" help={t("referrals.inviteHelp")} />
            <Button type="submit" busy={act.busy}>
              {t("referrals.invite")}
            </Button>
          </form>
        </>
      ) : null}
    </>
  );
}
