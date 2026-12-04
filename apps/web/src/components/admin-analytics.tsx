"use client";

import { useEffect, useState } from "react";

import { ReportView } from "./analytics";
import { DateRange } from "./date-picker";
import { StatusBadge, useAction } from "./kit";
import { Alert, Empty } from "./states";
import { Badge, Button, Field, SectionHead } from "./ui";
import { useI18n } from "@/i18n/client";
import { api, type ModerationStatus } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useSession } from "@/lib/session";

/* The administration's analytics (Phase 9). Reports need `analytics.read`, the money report `analytics.financial`,
   an export `analytics.export` with a fresh emailed code (the step-up dialog asks for it). The server checks all of
   this; the screens only hide what the account can't open. */

export const ADMIN_REPORTS = ["overview", "users", "content", "places", "search", "finance", "items"] as const;
export type AdminReport = (typeof ADMIN_REPORTS)[number];

export function AdminAnalytics({ report }: { report: AdminReport }) {
  const { t } = useI18n();
  const { can } = useSession();
  const exportPath = can("analytics.export") ? "/admin/analytics/export" : null;
  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.group.analytics")} title={t(`analytics.report.${report}`)} />
      <p className="hk-muted">{t(`analytics.report.${report}.desc`)}</p>
      {report === "items" ? (
        <ItemReport exportPath={exportPath} />
      ) : (
        <ReportView path={`/admin/analytics/${report}`} exportPath={exportPath} extra={{ report }} places name={report} />
      )}
      {report === "overview" ? <Recalculate /> : null}
    </>
  );
}

type Found = { kind: "business" | "organizer" | "event"; id: string; name: string; name_fa?: string; status: string };

/** Any business's, organizer's or event's analytics, found by name. */
function ItemReport({ exportPath }: { exportPath: string | null }) {
  const { t, locale } = useI18n();
  const [q, setQ] = useState("");
  const [found, setFound] = useState<Found[] | null>(null);
  const [pick, setPick] = useState<{ kind: Found["kind"]; id: string } | null>(null);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    const p = new URLSearchParams(window.location.search);
    const kind = p.get("kind");
    const id = p.get("id");
    if ((kind === "business" || kind === "organizer" || kind === "event") && id) setPick({ kind, id });
  }, []);
  const choose = (x: { kind: Found["kind"]; id: string } | null) => {
    setPick(x);
    const p = new URLSearchParams(window.location.search);
    if (x) {
      p.set("kind", x.kind);
      p.set("id", x.id);
    } else {
      p.delete("kind");
      p.delete("id");
    }
    const s = p.toString();
    window.history.replaceState(null, "", `${window.location.pathname}${s ? `?${s}` : ""}`);
  };
  const search = async () => {
    if (q.trim().length < 2) return;
    try {
      setFound((await api.get<{ items: Found[] }>(`/admin/analytics/lookup?q=${encodeURIComponent(q.trim())}`)).items);
      setError(null);
    } catch (e) {
      setError(e);
    }
  };
  return (
    <>
      <section className="hk-panel">
        <form
          className="hk-row"
          role="search"
          onSubmit={(e) => {
            e.preventDefault();
            void search();
          }}
        >
          <Field label={t("analytics.lookup")} value={q} onChange={(e) => setQ(e.target.value)} minLength={2} maxLength={80} icon="search" />
          <Button type="submit" variant="secondary">
            {t("analytics.lookupGo")}
          </Button>
        </form>
        {error ? <Alert tone="danger">{errorText(error, t)}</Alert> : null}
        {found && !found.length ? <Empty title={t("analytics.lookupNone")} /> : null}
        {found?.length ? (
          <ul className="hk-stack" style={{ listStyle: "none", margin: 0, padding: 0 }}>
            {found.map((x) => (
              <li key={`${x.kind}-${x.id}`} className="hk-row">
                <Button variant={pick?.id === x.id ? "primary" : "ghost"} onClick={() => choose({ kind: x.kind, id: x.id })} aria-pressed={pick?.id === x.id}>
                  <bdi>{locale === "fa" && x.name_fa ? x.name_fa : x.name}</bdi>
                </Button>
                <Badge tone="neutral">{t(`analytics.kind.${x.kind}`)}</Badge>
                <StatusBadge status={x.status as ModerationStatus} />
              </li>
            ))}
          </ul>
        ) : null}
      </section>
      {pick ? (
        <ReportView
          key={`${pick.kind}-${pick.id}`}
          path={`/admin/analytics/${pick.kind}`}
          exportPath={exportPath}
          extra={{ report: pick.kind, [`${pick.kind}_id`]: pick.id }}
          name={pick.kind}
        />
      ) : (
        <Empty title={t("analytics.lookupPick")} />
      )}
    </>
  );
}

/** Recompute the platform facts of a past range (after a correction): a fresh code, audited, done in the background. */
function Recalculate() {
  const { t } = useI18n();
  const { can } = useSession();
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const act = useAction();
  if (!can("analytics.read")) return null;
  return (
    <section className="hk-panel">
      <h2>{t("analytics.recalc")}</h2>
      <p className="hk-panel-desc">{t("analytics.recalcHelp")}</p>
      <DateRange from={from} to={to} onChange={(a, b) => (setFrom(a), setTo(b))} labels={{ from: t("analytics.from"), to: t("analytics.to") }} />
      <div className="hk-row">
        <Button variant="secondary" busy={act.busy} disabled={!from || !to} onClick={() => void act.run(() => api.post("/admin/analytics/recalculate", { from, to }), t("analytics.recalcQueued"))}>
          {t("analytics.recalcGo")}
        </Button>
      </div>
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
    </section>
  );
}
