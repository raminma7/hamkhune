"use client";

import Link from "next/link";
import { useState } from "react";

import { ScheduleBadge } from "@/components/events";
import { FilterTabs, StatusBadge, useAction } from "@/components/kit";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Badge, Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { formatEventDate, formatEventTime } from "@/i18n/format";
import { api, type EventSummary, type OrganizerCard, type Page } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Tab = "events" | "organizers";
type Counts = { pending_events: number; pending_organizers: number; verifications: number };

/** Every event and organizer, whatever their status, with what waits for a moderator. Administrators open any event
 *  in the editor (the same screens as its organizer). */
export default function EventsList() {
  const { t, locale, number } = useI18n();
  const [tab, setTab] = useState<Tab>("events");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ page: String(page) });
  if (query) params.set("q", query);
  if (status) params.set("status", status);
  const events = useData<Page<EventSummary> & { counts: Counts }>(tab === "events" ? `/admin/events/list?${params}` : null);
  const orgs = useData<Page<OrganizerCard & { owner_email: string | null }>>(tab === "organizers" ? `/admin/events/organizers?${params}` : null);
  const act = useAction();
  const counts = events.data?.counts;
  return (
    <>
      <Link className="hk-textlink hk-small" href={`/${locale}/admin/events`}>
        {t("ev.admin.title")}
      </Link>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("ev.admin.allEvents")} />
      {counts ? (
        <div className="hk-row">
          <Link className="hk-textlink" href={`/${locale}/admin/moderation?type=event`}>
            {t("ev.admin.pendingEvents", { count: counts.pending_events, n: number(counts.pending_events) })}
          </Link>
          <Link className="hk-textlink" href={`/${locale}/admin/moderation?type=organizer`}>
            {t("ev.admin.pendingOrganizers", { count: counts.pending_organizers, n: number(counts.pending_organizers) })}
          </Link>
          <Link className="hk-textlink" href={`/${locale}/admin/events/verification`}>
            {t("ev.admin.verifications", { count: counts.verifications, n: number(counts.verifications) })}
          </Link>
        </div>
      ) : null}
      <FilterTabs label={t("ev.admin.allEvents")} value={tab} onChange={(k) => (setTab(k), setPage(1))} options={(["events", "organizers"] as const).map((k) => ({ key: k, label: t(`ev.admin.list.${k}`) }))} />
      <form
        className="hk-row"
        onSubmit={(e) => {
          e.preventDefault();
          setQuery(q);
          setPage(1);
        }}
      >
        <Field label={t("common.search")} value={q} onChange={(e) => setQ(e.target.value)} />
        <FilterTabs
          label={t("moderation.filter")}
          value={status || "all"}
          onChange={(k) => (setStatus(k === "all" ? "" : k), setPage(1))}
          options={["all", "pending", "published", "draft", "suspended", "archived"].map((k) => ({ key: k, label: k === "all" ? t("search.kind.all") : t(`moderation.status.${k}`) }))}
        />
        <Button type="submit" variant="secondary" icon="search">
          {t("common.search")}
        </Button>
      </form>
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {tab === "events" ? (
        <>
          {events.loading && !events.data ? <Loading rows={3} /> : null}
          {events.data && !events.data.items.length ? <Empty title={t("org.noEvents")} tone="brand" /> : null}
          {events.data?.items.length ? (
            <div className="hk-table-wrap">
              <table className="hk-table">
                <thead>
                  <tr>
                    <th>{t("org.col.event")}</th>
                    <th>{t("org.col.date")}</th>
                    <th>{t("org.col.city")}</th>
                    <th>{t("org.col.status")}</th>
                  </tr>
                </thead>
                <tbody>
                  {events.data.items.map((e) => (
                    <tr key={e.id}>
                      <td>
                        <Link className="hk-textlink" href={`/${locale}/account/events/${e.id}`}>
                          <bdi>{e.title}</bdi>
                        </Link>
                        <span className="hk-cell-sub">
                          <bdi>{e.organizer}</bdi>
                        </span>
                      </td>
                      <td>{e.starts_at ? `${formatEventDate(e.starts_at, e.timezone, locale, { year: false })} · ${formatEventTime(e.starts_at, e.timezone, locale)}` : ""}</td>
                      <td>
                        <bdi>{locale === "fa" ? e.city_fa || e.city_en : e.city_en || e.city_fa}</bdi>
                      </td>
                      <td>
                        <span className="hk-badges">
                          <StatusBadge status={e.status} />
                          <ScheduleBadge status={e.schedule_status} past={e.phase === "past"} />
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          {events.data ? <Pager page={page} size={events.data.size} total={events.data.total} onPage={setPage} /> : null}
        </>
      ) : (
        <>
          {orgs.loading && !orgs.data ? <Loading rows={3} /> : null}
          {orgs.data && !orgs.data.items.length ? <Empty title={t("org.none")} tone="brand" /> : null}
          {orgs.data?.items.length ? (
            <div className="hk-table-wrap">
              <table className="hk-table">
                <thead>
                  <tr>
                    <th>{t("org.name")}</th>
                    <th>{t("ev.admin.owner")}</th>
                    <th>{t("org.col.status")}</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {orgs.data.items.map((o) => (
                    <tr key={o.id}>
                      <td>
                        <Link className="hk-textlink" href={`/${locale}/account/organizers/${o.id}`}>
                          <bdi>{o.name}</bdi>
                        </Link>
                      </td>
                      <td className="hk-ltr">{o.owner_email ?? ""}</td>
                      <td>
                        <span className="hk-badges">
                          <StatusBadge status={o.status} />
                          {o.verification === "verified" ? (
                            <Badge tone="firuzeh" icon="check">
                              {t("search.verified")}
                            </Badge>
                          ) : null}
                        </span>
                      </td>
                      <td>
                        <Button size="sm" variant="ghost" busy={act.busy} onClick={() => void act.run(async () => (await api.post(`/admin/events/organizers/${o.id}/verification`, { verified: o.verification !== "verified" }), await orgs.reload()))}>
                          {o.verification === "verified" ? t("ev.admin.unverify") : t("ev.admin.verify")}
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          {orgs.data ? <Pager page={page} size={orgs.data.size} total={orgs.data.total} onPage={setPage} /> : null}
        </>
      )}
    </>
  );
}
