"use client";

import Link from "next/link";

import { Alert, Loading } from "@/components/states";
import { SectionHead, StatCard, type IconName } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { type Overview } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";

type Queue = { key: string; label: string; value: number; href: string; perm: string; icon: IconName };

export default function AdminOverview() {
  const { t, number, locale } = useI18n();
  const { can } = useSession();
  const { data, error } = useData<Overview>("/admin/overview");
  const base = `/${locale}/admin`;
  const all: Queue[] = data
    ? [
        { key: "moderation", label: t("admin.overview.pending"), value: data.pending_moderation, href: `${base}/moderation`, perm: "moderation.review", icon: "eye" },
        { key: "reports", label: t("admin.overview.reports"), value: data.open_reports, href: `${base}/reports`, perm: "reports.manage", icon: "chat" },
        { key: "appeals", label: t("admin.overview.appeals"), value: data.open_appeals, href: `${base}/appeals`, perm: "appeals.review", icon: "back" },
        { key: "signals", label: t("admin.overview.signals"), value: data.open_signals, href: `${base}/signals`, perm: "signals.review", icon: "bell" },
        { key: "claims", label: t("admin.overview.claims"), value: data.pending_claims, href: `${base}/businesses/claims`, perm: "businesses.verify", icon: "check" },
        { key: "verifications", label: t("admin.overview.verifications"), value: data.pending_verifications, href: `${base}/events/verification`, perm: "organizers.verify", icon: "check" },
        { key: "duplicates", label: t("admin.overview.duplicates"), value: data.open_duplicates, href: `${base}/businesses/duplicates`, perm: "directory.manage", icon: "dots" },
      ]
    : [];
  const queues = all.filter((q) => can(q.perm));
  const byType = data ? Object.entries(data.pending_by_type).filter(([, n]) => n > 0) : [];
  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("admin.overview.title")} />
      {error ? <Alert tone="danger">{errorText(error, t)}</Alert> : null}
      {!data && !error ? <Loading rows={2} /> : null}
      {data ? (
        <>
          <section className="hk-stack" aria-labelledby="ov-queues">
            <h2 id="ov-queues" className="hk-subhead">
              {t("admin.overview.queues")}
            </h2>
            {queues.length ? (
              <div className="hk-stats">
                {queues.map((q) => (
                  <Link key={q.key} href={q.href} className="hk-stat-link">
                    <StatCard label={q.label} icon={q.icon} value={number(q.value)} tone={q.value ? "zafaran" : "firuzeh"} />
                  </Link>
                ))}
              </div>
            ) : (
              <p className="hk-muted">{t("admin.overview.noQueues")}</p>
            )}
            {byType.length && can("moderation.review") ? (
              <p className="hk-muted hk-small">
                {t("admin.overview.byType")}{" "}
                {byType.map(([type, n], i) => (
                  <span key={type}>
                    {i ? " · " : ""}
                    <Link className="hk-textlink" href={`${base}/moderation?type=${type}`}>
                      {t(`moderation.type.${type}`)}: {number(n)}
                    </Link>
                  </span>
                ))}
              </p>
            ) : null}
          </section>
          <section className="hk-stack" aria-labelledby="ov-people">
            <h2 id="ov-people" className="hk-subhead">
              {t("admin.overview.people")}
            </h2>
            <div className="hk-stats">
              <StatCard label={t("admin.overview.users")} icon="user" value={number(data.users)} tone="brand" />
              <StatCard label={t("admin.overview.verified")} icon="check" value={number(data.verified)} tone="firuzeh" />
              <StatCard label={t("admin.overview.new7d")} icon="sparkle" value={number(data.new_7d)} tone="zafaran" />
              <StatCard label={t("admin.overview.suspended")} icon="x" value={number(data.suspended)} tone="lajvard" />
              <StatCard label={t("admin.overview.flagged")} icon="bell" value={number(data.flagged_accounts)} tone="lajvard" />
            </div>
          </section>
        </>
      ) : null}
    </>
  );
}
