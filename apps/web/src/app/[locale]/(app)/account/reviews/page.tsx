"use client";

import Link from "next/link";

import { StatusBadge } from "@/components/kit";
import { Alert, Empty, Loading } from "@/components/states";
import { Icon, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { type Review } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";
import { useReasonText } from "@/components/moderation";
import { AppealButton } from "@/components/appeals";

/** The reviews this account wrote, with their moderation status; editing happens on the business's page. */
export default function MyReviews() {
  const { t, locale, date, number } = useI18n();
  const reasonText = useReasonText();
  const list = useData<{ items: Review[] }>("/me/reviews");
  return (
    <>
      <SectionHead as="h1" eyebrow={t("account.title")} title={t("reviews.myTitle")} />
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={t("reviews.myEmpty")} tone="zafaran" /> : null}
      {(list.data?.items ?? []).map((r) => (
        <article key={r.id} className="hk-panel hk-review">
          <div className="hk-row">
            <Link className="hk-textlink" href={`/${locale}/businesses/${r.business?.slug}`}>
              <bdi>{r.business?.name}</bdi>
            </Link>
            <span className="hk-rating">
              <Icon name="star" size={15} />
              <b>{number(r.rating)}</b>
            </span>
            {r.status ? <StatusBadge status={r.status} /> : null}
            <span className="hk-muted hk-small">{date(r.created_at)}</span>
          </div>
          {r.status_reason ? (
            <p className="hk-muted hk-small">
              {t("moderation.reason")}: {reasonText(r.status_reason)}
            </p>
          ) : null}
          {r.status === "rejected" || r.status === "suspended" ? <AppealButton subjectType="review" subjectId={r.id} /> : null}
          <p className="hk-ugc" lang={r.lang}>
            {r.body}
          </p>
          {r.reply ? (
            <div className="hk-reply">
              <b>{t("reviews.ownerReply")}</b>
              <p className="hk-ugc">{r.reply.body}</p>
            </div>
          ) : null}
        </article>
      ))}
    </>
  );
}
