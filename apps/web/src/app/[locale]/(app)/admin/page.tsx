"use client";

import { Alert, Loading } from "@/components/states";
import { SectionHead, StatCard } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Overview = { users: number; verified: number; suspended: number; new_7d: number };

export default function AdminOverview() {
  const { t, number } = useI18n();
  const { data, error } = useData<Overview>("/admin/overview");
  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("admin.overview.title")} />
      {error ? <Alert tone="danger">{errorText(error, t)}</Alert> : null}
      {!data && !error ? <Loading rows={2} /> : null}
      {data ? (
        <div className="hk-stats">
          <StatCard label={t("admin.overview.users")} icon="user" value={number(data.users)} tone="brand" />
          <StatCard label={t("admin.overview.verified")} icon="check" value={number(data.verified)} tone="firuzeh" />
          <StatCard label={t("admin.overview.new7d")} icon="sparkle" value={number(data.new_7d)} tone="zafaran" />
          <StatCard label={t("admin.overview.suspended")} icon="x" value={number(data.suspended)} tone="lajvard" />
        </div>
      ) : null}
    </>
  );
}
