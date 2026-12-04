"use client";

import { useState } from "react";

import { Check, FilterTabs, TextArea, useAction } from "@/components/kit";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Badge, Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type EmailLogEntry, type Page, type Role } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { roleName, useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";
import { MaskedValue } from "@/components/security";
import { PlacePicker } from "@/components/groups";

type Draft = { title_en: string; title_fa: string; body_en: string; body_fa: string; roles: Set<string>; locales: Set<"fa" | "en">; email: boolean; country: string; city: string };
const EMPTY: Draft = { title_en: "", title_fa: "", body_en: "", body_fa: "", roles: new Set(), locales: new Set(), email: false, country: "", city: "" };
type SentAnnouncement = { id: string; title_en: string; title_fa: string; country_id: string | null; city_id: string | null; roles: string[]; locales: string[]; email: boolean; recipients: number; created_at: string };
type LogTab = "all" | "queued" | "sent" | "failed";

function Announce() {
  const { t, locale } = useI18n();
  const roles = useData<Role[]>("/admin/roles");
  const [d, setD] = useState<Draft>({ ...EMPTY, roles: new Set(), locales: new Set() });
  const [confirming, setConfirming] = useState(false);
  const act = useAction();

  const send = async () => {
    const ok = await act.run(async () => {
      const r = await api.post<{ recipients: number }>("/admin/announcements", {
        title_en: d.title_en,
        title_fa: d.title_fa,
        body_en: d.body_en,
        body_fa: d.body_fa,
        roles: [...d.roles],
        locales: [...d.locales],
        email: d.email,
        country_id: d.country || null,
        city_id: d.city || null,
      });
      act.setNotice(t("announce.sent", { count: r.recipients }));
    });
    setConfirming(false);
    if (ok) setD({ ...EMPTY, roles: new Set(), locales: new Set() });
  };

  const toggle = <K,>(set: Set<K>, k: K, on: boolean) => {
    const next = new Set(set);
    if (on) next.add(k);
    else next.delete(k);
    return next;
  };

  return (
    <form
      className="hk-panel"
      noValidate
      aria-labelledby="announce-h"
      onSubmit={(e) => {
        e.preventDefault();
        setConfirming(true);
      }}
    >
      <h2 id="announce-h">{t("announce.title")}</h2>
      <p className="hk-panel-desc">{t("announce.desc")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error && !fieldError(act.error, "title_en", t) && !fieldError(act.error, "title_fa", t) && !fieldError(act.error, "body_en", t) && !fieldError(act.error, "body_fa", t) ? (
        <Alert tone="danger">{errorText(act.error, t)}</Alert>
      ) : null}
      <div className="hk-grid-2">
        <div className="hk-form">
          <Field label={t("announce.titleFa")} lang="fa" dir="rtl" value={d.title_fa} maxLength={120} required onChange={(e) => setD({ ...d, title_fa: e.target.value })} error={fieldError(act.error, "title_fa", t)} />
          <TextArea label={t("announce.bodyFa")} lang="fa" dir="rtl" value={d.body_fa} maxLength={2000} required onChange={(v) => setD({ ...d, body_fa: v })} error={fieldError(act.error, "body_fa", t)} />
        </div>
        <div className="hk-form">
          <Field label={t("announce.titleEn")} lang="en" dir="ltr" value={d.title_en} maxLength={120} required onChange={(e) => setD({ ...d, title_en: e.target.value })} error={fieldError(act.error, "title_en", t)} />
          <TextArea label={t("announce.bodyEn")} lang="en" dir="ltr" value={d.body_en} maxLength={2000} required onChange={(v) => setD({ ...d, body_en: v })} error={fieldError(act.error, "body_en", t)} />
        </div>
      </div>
      <fieldset className="hk-form" style={{ border: 0, padding: 0, margin: 0 }}>
        <legend className="hk-field-label" style={{ marginBottom: 8 }}>
          {t("announce.audience")}
        </legend>
        <p className="hk-help">{t("announce.audienceHelp")}</p>
        <div className="hk-checks">
          {(roles.data ?? []).map((r) => (
            <Check key={r.id} label={roleName(r, locale, t)} hint={t("announce.people", { count: r.users })} checked={d.roles.has(r.key)} onChange={(v) => setD({ ...d, roles: toggle(d.roles, r.key, v) })} />
          ))}
        </div>
        <div className="hk-checks">
          {(["fa", "en"] as const).map((l) => (
            <Check key={l} label={t(`announce.locale.${l}`)} checked={d.locales.has(l)} onChange={(v) => setD({ ...d, locales: toggle(d.locales, l, v) })} />
          ))}
        </div>
        <p className="hk-help">{t("announce.placeHelp")}</p>
        <PlacePicker countryId={d.country} cityId={d.city} anyLabel={t("announce.everywhere")} onChange={(c, ci) => setD({ ...d, country: c, city: ci })} />
        <Check label={t("announce.email")} hint={t("announce.emailHint")} checked={d.email} onChange={(v) => setD({ ...d, email: v })} />
      </fieldset>
      {d.title_fa || d.title_en ? (
        <div className="hk-grid-2" aria-label={t("announce.preview")}>
          <div className="hk-preview" lang="fa" dir="rtl">
            <strong>{d.title_fa}</strong>
            <p>{d.body_fa}</p>
          </div>
          <div className="hk-preview" lang="en" dir="ltr">
            <strong>{d.title_en}</strong>
            <p>{d.body_en}</p>
          </div>
        </div>
      ) : null}
      {confirming ? (
        <Alert tone="warn">
          {t("announce.confirm")}{" "}
          <span className="hk-row" style={{ marginTop: 8 }}>
            <Button busy={act.busy} onClick={() => void send()}>
              {t("announce.send")}
            </Button>
            <Button variant="secondary" onClick={() => setConfirming(false)}>
              {t("common.cancel")}
            </Button>
          </span>
        </Alert>
      ) : (
        <div>
          <Button type="submit" icon="bell">
            {t("announce.review")}
          </Button>
        </div>
      )}
    </form>
  );
}

/** What was sent, to how many people (the audit log has who sent it). */
function SentList() {
  const { t, locale, dateTime, number } = useI18n();
  const [page, setPage] = useState(1);
  const list = useData<Page<SentAnnouncement>>(`/admin/announcements?page=${page}`);
  return (
    <section className="hk-panel" aria-labelledby="sent-h">
      <h2 id="sent-h">{t("announce.sentTitle")}</h2>
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.data && !list.data.items.length ? <Empty title={t("announce.noneSent")} tone="lajvard" /> : null}
      {list.data?.items.length ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("admin.audit.when")}</th>
                <th scope="col">{t("announce.titleCol")}</th>
                <th scope="col">{t("announce.recipients")}</th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((a) => (
                <tr key={a.id}>
                  <td style={{ whiteSpace: "nowrap" }}>{dateTime(a.created_at)}</td>
                  <td>
                    <bdi>{locale === "fa" ? a.title_fa || a.title_en : a.title_en || a.title_fa}</bdi>
                    <span className="hk-cell-sub">{a.city_id ? t("announce.oneCity") : a.country_id ? t("announce.oneCountry") : t("announce.everywhere")}</span>
                  </td>
                  <td>
                    {number(a.recipients)}
                    {a.email ? <span className="hk-cell-sub">{t("announce.withEmail")}</span> : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {list.data ? <Pager page={page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}
    </section>
  );
}

function EmailLog() {
  const { t, dateTime } = useI18n();
  const [tab, setTab] = useState<LogTab>("all");
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ page: String(page), size: "50" });
  if (tab !== "all") params.set("status", tab);
  const log = useData<Page<EmailLogEntry>>(`/admin/email-log?${params}`);
  const tone = { queued: "zafaran", sent: "firuzeh", failed: "danger" } as const;
  return (
    <section className="hk-panel" aria-labelledby="log-h">
      <h2 id="log-h">{t("emailLog.title")}</h2>
      <p className="hk-panel-desc">{t("emailLog.desc")}</p>
      <FilterTabs
        label={t("emailLog.filter")}
        value={tab}
        onChange={(k) => (setTab(k), setPage(1))}
        options={(["all", "queued", "sent", "failed"] as LogTab[]).map((k) => ({ key: k, label: k === "all" ? t("common.all") : t(`emailLog.status.${k}`) }))}
      />
      {log.error ? <Alert tone="danger">{errorText(log.error, t)}</Alert> : null}
      {log.loading && !log.data ? <Loading rows={3} /> : null}
      {log.data && log.data.items.length === 0 ? <Empty title={t("emailLog.empty")} tone="lajvard" /> : null}
      {log.data && log.data.items.length > 0 ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("admin.audit.when")}</th>
                <th scope="col">{t("emailLog.to")}</th>
                <th scope="col">{t("emailLog.subject")}</th>
                <th scope="col">{t("common.status")}</th>
              </tr>
            </thead>
            <tbody>
              {log.data.items.map((e) => (
                <tr key={e.id}>
                  <td style={{ whiteSpace: "nowrap" }}>{dateTime(e.created_at)}</td>
                  <td>
                    <MaskedValue value={e.to} target={{ type: "email_log", id: e.id, field: "to" }} />
                  </td>
                  <td>
                    <bdi lang={e.locale}>{e.subject}</bdi>
                    <span className="hk-cell-sub hk-mono">{e.template}</span>
                  </td>
                  <td>
                    <Badge tone={tone[e.status]} dot>
                      {t(`emailLog.status.${e.status}`)}
                    </Badge>
                    <span className="hk-cell-sub">{t("emailLog.attempts", { count: e.attempts })}</span>
                    {e.last_error ? <span className="hk-cell-sub hk-mono">{e.last_error}</span> : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {log.data ? <Pager page={page} size={log.data.size} total={log.data.total} onPage={setPage} /> : null}
    </section>
  );
}

export default function AdminNotificationsPage() {
  const { t } = useI18n();
  const { can } = useSession();
  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("announce.pageTitle")} />
      <Announce />
      <SentList />
      {can("email_log.read") ? <EmailLog /> : null}
    </>
  );
}
