"use client";

import { useState } from "react";

import { OnOffBadge } from "@/components/kit";
import { MaskedValue } from "@/components/security";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Badge, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { type Page } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Who = { id: string; name: string; email: string } | null;
type Row = { id: string; referrer: Who; referred: Who; created_at: string; confirmed_at: string | null; reward: string | null; reward_days: number };
type Referrals = Page<Row> & { enabled: boolean; reward: { days: number; placement: string } | null; confirmed: number };

/** Who invited whom. Rewards exist only when administrators configure them (settings); nothing is granted otherwise. */
export default function AdminReferralsPage() {
  const { t, date, number } = useI18n();
  const [page, setPage] = useState(1);
  const data = useData<Referrals>(`/admin/referrals?page=${page}`);
  const d = data.data;
  const person = (w: Who) =>
    w ? (
      <>
        <bdi>{w.name}</bdi>
        <span className="hk-cell-sub">
          <MaskedValue value={w.email} target={{ type: "user", id: w.id, field: "email" }} />
        </span>
      </>
    ) : (
      t("common.none")
    );
  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("adminReferrals.title")} />
      <p className="hk-muted">{t("adminReferrals.desc")}</p>
      {data.error ? <Alert tone="danger">{errorText(data.error, t)}</Alert> : null}
      {!d && !data.error ? <Loading rows={3} /> : null}
      {d ? (
        <section className="hk-panel">
          <dl className="hk-dl">
            <dt>{t("adminReferrals.program")}</dt>
            <dd>
              <OnOffBadge on={d.enabled} />
            </dd>
            <dt>{t("adminReferrals.reward")}</dt>
            <dd>{d.reward ? t("adminReferrals.rewardSet", { n: number(d.reward.days), placement: t(`promo.placement.${d.reward.placement}`) }) : t("adminReferrals.noReward")}</dd>
            <dt>{t("adminReferrals.joined")}</dt>
            <dd>{number(d.total)}</dd>
            <dt>{t("adminReferrals.confirmed")}</dt>
            <dd>{number(d.confirmed)}</dd>
          </dl>
          <p className="hk-help">{t("adminReferrals.settingsHint")}</p>
        </section>
      ) : null}
      {d && !d.items.length ? <Empty title={t("adminReferrals.none")} tone="lajvard" /> : null}
      {d?.items.length ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("adminReferrals.referrer")}</th>
                <th scope="col">{t("adminReferrals.referred")}</th>
                <th scope="col">{t("common.status")}</th>
              </tr>
            </thead>
            <tbody>
              {d.items.map((r) => (
                <tr key={r.id}>
                  <td>{person(r.referrer)}</td>
                  <td>
                    {person(r.referred)}
                    <span className="hk-cell-sub">{date(r.created_at)}</span>
                  </td>
                  <td>
                    <Badge tone={r.confirmed_at ? "firuzeh" : "zafaran"} dot>
                      {r.confirmed_at ? t("adminReferrals.statusConfirmed") : t("adminReferrals.statusWaiting")}
                    </Badge>
                    {r.reward ? <span className="hk-cell-sub">{t("adminReferrals.granted", { n: number(r.reward_days) })}</span> : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {d ? <Pager page={page} size={d.size} total={d.total} onPage={setPage} /> : null}
    </>
  );
}
