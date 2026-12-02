"use client";

import Link from "next/link";
import { use } from "react";

import { StatusBadge, useAction } from "@/components/kit";
import { Alert, Empty, Loading } from "@/components/states";
import { Badge, Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { formatEventDate } from "@/i18n/format";
import { api, type CollectionMember, type EventCollection } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { localName } from "@/lib/names";
import { useData } from "@/lib/use-data";

/** One collection's events: organizers' tags waiting for a decision, events added or pinned by administrators,
 *  automatic matches of the rule, and exclusions. */
export default function CollectionEvents({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { t, locale } = useI18n();
  const data = useData<{ items: CollectionMember[]; collection: EventCollection }>(`/admin/events/collections/${id}/events`);
  const act = useAction();
  const set = (eventId: string, state: string) => act.run(async () => data.setData(await api.post(`/admin/events/collections/${id}/events`, { event_id: eventId, state })), t("dir.admin.saved"));
  return (
    <>
      <Link className="hk-textlink hk-small" href={`/${locale}/admin/events`}>
        {t("ev.admin.title")}
      </Link>
      <SectionHead as="h1" eyebrow={t("ev.admin.tab.collections")} title={data.data ? localName(data.data.collection, locale) : "…"} />
      <p className="hk-muted">{t("ev.admin.membersDesc")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {data.loading && !data.data ? <Loading rows={3} /> : null}
      {data.data && !data.data.items.length ? <Empty title={t("ev.admin.noMembers")} tone="zafaran" /> : null}
      {data.data?.items.length ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th>{t("org.col.event")}</th>
                <th>{t("org.col.date")}</th>
                <th>{t("ev.admin.source")}</th>
                <th>{t("org.col.status")}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {data.data.items.map((m) => (
                <tr key={m.id}>
                  <td>
                    <b>
                      <bdi>{m.title}</bdi>
                    </b>
                    <span className="hk-cell-sub">
                      <bdi>{m.organizer}</bdi>
                    </span>
                  </td>
                  <td>{m.starts_at ? formatEventDate(m.starts_at, m.timezone, locale, { year: false }) : ""}</td>
                  <td>{t(`ev.admin.source.${m.source}`)}</td>
                  <td>
                    <span className="hk-badges">
                      <Badge tone={m.state === "pending" ? "zafaran" : m.state === "excluded" ? "neutral" : "firuzeh"} dot>
                        {t(`ev.collectionState.${m.state}`)}
                      </Badge>
                      {!m.public ? <StatusBadge status={m.status} /> : null}
                    </span>
                  </td>
                  <td>
                    <span className="hk-row" style={{ gap: 4, justifyContent: "flex-end" }}>
                      {m.state !== "approved" && m.state !== "auto" ? (
                        <Button size="sm" variant="secondary" onClick={() => void set(m.id, "approved")}>
                          {m.state === "pending" ? t("dir.admin.approve") : t("ev.admin.include")}
                        </Button>
                      ) : null}
                      {m.state !== "pinned" ? (
                        <Button size="sm" variant="ghost" icon="star" onClick={() => void set(m.id, "pinned")}>
                          {t("ev.admin.pin")}
                        </Button>
                      ) : null}
                      {m.state !== "excluded" ? (
                        <Button size="sm" variant="ghost" onClick={() => void set(m.id, "excluded")}>
                          {m.state === "pending" ? t("dir.admin.reject") : t("ev.admin.exclude")}
                        </Button>
                      ) : null}
                      {m.source !== "rule" && m.state !== "pending" ? (
                        <Button size="sm" variant="ghost" onClick={() => void set(m.id, "remove")}>
                          {t("ev.admin.reset")}
                        </Button>
                      ) : null}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <AddEvent id={id} onAdded={() => void data.reload()} />
    </>
  );
}

function AddEvent({ id, onAdded }: { id: string; onAdded: () => void }) {
  const { t, locale } = useI18n();
  const act = useAction();
  const search = useData<{ items: { id: string; title: string; starts_at: string | null; timezone: string; status: string }[] }>(`/admin/events/list?phase=upcoming&status=published&size=50`);
  return (
    <section className="hk-panel">
      <h2>{t("ev.admin.addEvent")}</h2>
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <ul className="hk-team">
        {(search.data?.items ?? []).map((e) => (
          <li key={e.id}>
            <span>
              <b>
                <bdi>{e.title}</bdi>
              </b>
              <span className="hk-cell-sub">{e.starts_at ? formatEventDate(e.starts_at, e.timezone, locale) : ""}</span>
            </span>
            <Button size="sm" variant="secondary" icon="plus" busy={act.busy} onClick={() => void act.run(async () => (await api.post(`/admin/events/collections/${id}/events`, { event_id: e.id, state: "approved" }), onAdded()))}>
              {t("ev.admin.include")}
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
