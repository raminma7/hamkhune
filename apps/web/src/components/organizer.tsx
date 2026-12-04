"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { useI18n } from "@/i18n/client";
import { formatEventDate, formatEventTime } from "@/i18n/format";
import { api, type BusinessSummary, type Campaign, type EventSummary, type Media, type OrganizerStats, type OrganizerVerification, type OwnedOrganizer, type Page, type Team } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useData } from "@/lib/use-data";

import { ReportView } from "./analytics";
import { CampaignList } from "./billing";
import { ScheduleBadge } from "./events";
import { Check, FilterTabs, SelectField, StatusBadge, TextArea, useAction } from "./kit";
import { MediaPicker } from "./media-picker";
import { LanguageChecks, SOCIAL } from "./owner";
import { Alert, ConfirmDialog, Empty, Loading, Pager } from "./states";
import { ArchImage, Badge, Button, ButtonLink, Field, Icon, StatCard } from "./ui";
import { useReasonText } from "./moderation";
import { AppealButton } from "./appeals";
import { PayoutsTab } from "./ticketing-organizer";

/* The organizer dashboard (WebOrganizer of the design system, in the account's frame): overview with statistics and
   the next event, the events table, profile, images, team and transfer, verification, and promotion (Phase 6). The
   primary action is always "Create event". */

type Ctx = { o: OwnedOrganizer; setO: (o: OwnedOrganizer) => void; reload: () => Promise<void> };

export function missingText(err: unknown, t: (k: string) => string, prefix: string): string {
  if (err && typeof err === "object" && "data" in err) {
    const m = (err as { data: { missing?: string[] } }).data?.missing;
    if (Array.isArray(m)) return ` ${m.map((x) => t(`${prefix}.${x}`)).join(t("common.listSep"))}`;
  }
  return "";
}

/* ---------- overview ---------- */

function Overview({ o }: Ctx) {
  const { t, number, locale } = useI18n();
  const stats = useData<OrganizerStats>(`/me/organizers/${o.id}/stats?days=30`);
  const next = useData<Page<EventSummary>>(`/me/organizers/${o.id}/events?when=upcoming&status=published&size=1`);
  const s = stats.data;
  const bars = (k: keyof OrganizerStats["series"][number]) => (s ? s.series.slice(-14).map((x) => Number(x[k]) || 0) : []);
  const e = next.data?.items[0];
  return (
    <>
      {stats.error ? <Alert tone="danger">{errorText(stats.error, t)}</Alert> : null}
      <div className="hk-stats">
        <StatCard label={t("org.stat.eventViews")} icon="eye" value={s ? number(s.totals.event_views) : "…"} bars={bars("event_views")} />
        <StatCard label={t("org.stat.saves")} icon="heart" value={s ? number(s.totals.saves) : "…"} bars={bars("saves")} tone="zafaran" />
        <StatCard label={t("org.stat.ticketClicks")} icon="ticket" value={s ? number(s.totals.ticket_clicks) : "…"} bars={bars("ticket_clicks")} tone="firuzeh" />
        <StatCard label={t("org.stat.followers")} icon="user" value={s ? number(s.totals.followers) : "…"} bars={bars("follows")} tone="lajvard" />
      </div>
      <p className="hk-muted hk-small">{t("org.statsNote")}</p>
      <section className="hk-panel">
        <h2>{t("org.nextEvent")}</h2>
        {e && e.starts_at ? (
          <div className="hk-row" style={{ justifyContent: "space-between" }}>
            <span>
              <b>
                <bdi>{e.title}</bdi>
              </b>
              <span className="hk-cell-sub">
                {formatEventDate(e.starts_at, e.timezone, locale)} · {formatEventTime(e.starts_at, e.timezone, locale)}
              </span>
            </span>
            <ButtonLink href={`/${locale}/account/events/${e.id}`} variant="secondary" size="sm" icon="edit">
              {t("org.manageEvent")}
            </ButtonLink>
          </div>
        ) : (
          <p className="hk-muted">{t("org.noNextEvent")}</p>
        )}
      </section>
      <EventsTable o={o} compact />
    </>
  );
}

/* ---------- events ---------- */

function EventsTable({ o, compact }: { o: OwnedOrganizer; compact?: boolean }) {
  const { t, locale, number } = useI18n();
  const [when, setWhen] = useState<"upcoming" | "past" | "all">("upcoming");
  const [page, setPage] = useState(1);
  const list = useData<Page<EventSummary>>(`/me/organizers/${o.id}/events?when=${when}&page=${page}&size=${compact ? 5 : 25}`);
  return (
    <section className="hk-panel">
      <div className="hk-row" style={{ justifyContent: "space-between" }}>
        <h2>{t("org.yourEvents")}</h2>
        {compact ? (
          <Link className="hk-link" href={`/${locale}/account/organizers/${o.id}/events`}>
            {t("org.allEvents")}
            <Icon name="arrow" size={16} />
          </Link>
        ) : null}
      </div>
      {!compact ? (
        <FilterTabs
          label={t("org.yourEvents")}
          value={when}
          options={(["upcoming", "past", "all"] as const).map((k) => ({ key: k, label: t(`org.when.${k}`) }))}
          onChange={(k) => (setWhen(k), setPage(1))}
        />
      ) : null}
      {list.loading && !list.data ? <Loading rows={2} /> : null}
      {list.data && !list.data.items.length ? <p className="hk-muted">{t("org.noEvents")}</p> : null}
      {list.data?.items.length ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th>{t("org.col.event")}</th>
                <th>{t("org.col.date")}</th>
                <th>{t("org.col.city")}</th>
                <th>{t("org.col.views")}</th>
                <th>{t("org.col.status")}</th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((e) => (
                <tr key={e.id}>
                  <td>
                    <Link className="hk-textlink" href={`/${locale}/account/events/${e.id}`}>
                      <bdi>{e.title}</bdi>
                    </Link>
                    {e.series_id ? <span className="hk-cell-sub">{t("org.inSeries")}</span> : null}
                  </td>
                  <td>{e.starts_at ? `${formatEventDate(e.starts_at, e.timezone, locale, { year: false })} · ${formatEventTime(e.starts_at, e.timezone, locale)}` : t("org.noDate")}</td>
                  <td>
                    <bdi>{locale === "fa" ? e.city_fa || e.city_en : e.city_en || e.city_fa}</bdi>
                  </td>
                  <td>{number(e.views ?? 0)}</td>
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
      {!compact && list.data ? <Pager page={list.data.page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}
    </section>
  );
}

/* ---------- profile ---------- */

function Profile({ o, setO }: Ctx) {
  const { t } = useI18n();
  const [f, setF] = useState({
    name: o.name,
    name_alt: o.name_alt,
    description_en: o.description_en,
    description_fa: o.description_fa,
    email: o.email,
    phone: o.phone,
    website: o.website,
    social: { ...o.social } as Record<string, string>,
    languages: o.languages,
    business_id: o.business?.id ?? "",
  });
  const mine = useData<{ items: BusinessSummary[] }>("/me/businesses");
  const act = useAction();
  const set = (k: keyof typeof f, v: unknown) => setF((x) => ({ ...x, [k]: v }));
  return (
    <form
      className="hk-form"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        void act.run(async () => setO(await api.patch<OwnedOrganizer>(`/me/organizers/${o.id}`, { ...f, business_id: f.business_id || null })), t("owner.saved"));
      }}
    >
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <section className="hk-panel">
        <h2>{t("owner.identity")}</h2>
        <div className="hk-grid-2">
          <Field label={t("org.name")} help={t("org.nameHelp")} value={f.name} maxLength={150} onChange={(e) => set("name", e.target.value)} error={fieldError(act.error, "name", t)} />
          <Field label={t("owner.nameAlt")} help={t("owner.nameAltHelp")} value={f.name_alt} maxLength={150} onChange={(e) => set("name_alt", e.target.value)} />
        </div>
        <TextArea label={t("owner.descFa")} value={f.description_fa} onChange={(v) => set("description_fa", v)} maxLength={5000} lang="fa" dir="rtl" />
        <TextArea label={t("owner.descEn")} value={f.description_en} onChange={(v) => set("description_en", v)} maxLength={5000} lang="en" dir="ltr" />
        <LanguageChecks value={f.languages} onChange={(v) => set("languages", v)} />
      </section>
      <section className="hk-panel">
        <h2>{t("biz.contact")}</h2>
        <div className="hk-grid-2">
          <Field label={t("biz.phone")} help={t("org.phoneHelp")} value={f.phone} dir="ltr" inputMode="tel" maxLength={32} onChange={(e) => set("phone", e.target.value)} error={fieldError(act.error, "phone", t)} />
          <Field label={t("biz.email")} type="email" value={f.email} dir="ltr" onChange={(e) => set("email", e.target.value)} error={fieldError(act.error, "email", t)} />
          <Field label={t("biz.website")} type="url" placeholder="https://" value={f.website} dir="ltr" onChange={(e) => set("website", e.target.value)} error={fieldError(act.error, "website", t)} />
        </div>
        <div className="hk-grid-2">
          {SOCIAL.map((k) => (
            <Field key={k} label={t(`biz.social.${k}`)} placeholder="https://" dir="ltr" value={f.social[k] ?? ""} onChange={(e) => set("social", { ...f.social, [k]: e.target.value })} />
          ))}
        </div>
      </section>
      <section className="hk-panel">
        <h2>{t("org.business")}</h2>
        <p className="hk-panel-desc">{t("org.businessHelp")}</p>
        <SelectField label={t("org.business")} value={f.business_id} onChange={(v) => set("business_id", v)} error={fieldError(act.error, "business_id", t)}>
          <option value="">{t("org.noBusiness")}</option>
          {o.business && !(mine.data?.items ?? []).some((b) => b.id === o.business?.id) ? <option value={o.business.id}>{o.business.name}</option> : null}
          {(mine.data?.items ?? []).map((b) => (
            <option key={b.id} value={b.id}>
              {b.name}
            </option>
          ))}
        </SelectField>
      </section>
      <div className="hk-row">
        <Button type="submit" busy={act.busy}>
          {t("common.save")}
        </Button>
      </div>
    </form>
  );
}

/* ---------- images ---------- */

function MediaTab({ o, setO }: Ctx) {
  const { t, locale } = useI18n();
  const [picking, setPicking] = useState<"logo" | "cover" | null>(null);
  const act = useAction();
  const current = { logo_id: o.logo?.id ?? null, cover_id: o.cover?.id ?? null };
  const save = (body: typeof current) => act.run(async () => setO(await api.put<OwnedOrganizer>(`/me/organizers/${o.id}/media`, body)), t("owner.saved"));
  return (
    <>
      <p className="hk-muted">{t("owner.mediaHelp")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <div className="hk-grid-2">
        {(["logo", "cover"] as const).map((k) => {
          const m = k === "logo" ? o.logo : o.cover;
          return (
            <section key={k} className="hk-panel">
              <h2>{t(`org.${k}`)}</h2>
              <ArchImage tone="brand" height={k === "logo" ? 140 : 180} src={m?.url} alt={m ? (locale === "fa" ? m.alt_fa || m.alt_en : m.alt_en || m.alt_fa) : ""} />
              <div className="hk-row">
                <Button size="sm" variant="secondary" onClick={() => setPicking(k)}>
                  {m ? t("owner.change") : t("owner.choose")}
                </Button>
                {m ? (
                  <Button size="sm" variant="ghost" onClick={() => void save({ ...current, [`${k}_id`]: null })}>
                    {t("common.remove")}
                  </Button>
                ) : null}
              </div>
            </section>
          );
        })}
      </div>
      <Link className="hk-textlink hk-small" href={`/${locale}/account/media`}>
        {t("owner.altHint")}
      </Link>
      {picking ? (
        <MediaPicker
          open
          kind="image"
          title={t(`org.${picking}`)}
          onClose={() => setPicking(null)}
          onPick={(files) => {
            void save({ ...current, [`${picking}_id`]: files[0]?.id ?? null });
            setPicking(null);
          }}
        />
      ) : null}
    </>
  );
}

/* ---------- team and transfer ---------- */

function TeamTab({ o, reload }: Ctx) {
  const { t, date } = useI18n();
  const team = useData<Team>(`/me/organizers/${o.id}/team`);
  const [email, setEmail] = useState("");
  const [tEmail, setTEmail] = useState("");
  const [keep, setKeep] = useState(true);
  const [removing, setRemoving] = useState<Team["members"][number] | null>(null);
  const act = useAction();
  const owner = o.role === "owner";
  const base = `/me/organizers/${o.id}`;
  return (
    <>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <section className="hk-panel">
        <h2>{t("owner.team")}</h2>
        <p className="hk-panel-desc">{t("org.teamHelp")}</p>
        {team.loading && !team.data ? <Loading rows={2} /> : null}
        <ul className="hk-team">
          {(team.data?.members ?? []).map((m) => (
            <li key={m.user_id}>
              <span>
                <b>
                  <bdi>{m.name}</bdi>
                </b>
                <span className="hk-cell-sub hk-ltr">{m.email}</span>
              </span>
              <Badge tone={m.role === "owner" ? "brand" : "neutral"}>{t(`owner.role.${m.role}`)}</Badge>
              {m.role === "manager" && (owner || o.role === "admin") ? (
                <Button size="sm" variant="ghost" onClick={() => setRemoving(m)}>
                  {t("owner.remove")}
                </Button>
              ) : null}
            </li>
          ))}
          {(team.data?.invites ?? []).map((i) => (
            <li key={i.id}>
              <span>
                <span className="hk-ltr">{i.email}</span>
                <span className="hk-cell-sub">{t("owner.invitedUntil", { date: date(i.expires_at) })}</span>
              </span>
              <Badge tone="zafaran" dot>
                {t("owner.invited")}
              </Badge>
              <Button size="sm" variant="ghost" onClick={() => void act.run(async () => (await api.del(`${base}/team/invites/${i.id}`), await team.reload()), t("owner.inviteCancelled"))}>
                {t("common.cancel")}
              </Button>
            </li>
          ))}
        </ul>
        {owner ? (
          <form
            className="hk-row"
            onSubmit={async (e) => {
              e.preventDefault();
              if (await act.run(() => api.post(`${base}/team/invites`, { email }), t("owner.inviteSent"))) {
                setEmail("");
                await team.reload();
              }
            }}
          >
            <Field label={t("owner.inviteEmail")} type="email" dir="ltr" value={email} onChange={(e) => setEmail(e.target.value)} error={fieldError(act.error, "email", t)} />
            <Button type="submit" variant="secondary" icon="plus" disabled={!email}>
              {t("owner.invite")}
            </Button>
          </form>
        ) : o.role === "manager" ? (
          <Button variant="ghost" onClick={() => setRemoving({ user_id: "me", name: "", email: "", role: "manager", since: "" })}>
            {t("owner.leave")}
          </Button>
        ) : null}
      </section>
      {owner ? (
        <section className="hk-panel">
          <h2>{t("owner.transfer")}</h2>
          <p className="hk-panel-desc">{t("org.transferHelp")}</p>
          {o.transfer ? (
            <>
              <Alert tone="info">{t("owner.transferPending", { email: o.transfer.to_email ?? "", date: date(o.transfer.expires_at) })}</Alert>
              <div className="hk-row">
                <Button variant="ghost" onClick={() => void act.run(async () => (await api.del(`${base}/transfer`), await reload()), t("owner.transferCancelled"))}>
                  {t("owner.cancelTransfer")}
                </Button>
              </div>
            </>
          ) : (
            <form
              className="hk-form"
              onSubmit={async (e) => {
                e.preventDefault();
                if (await act.run(() => api.post(`${base}/transfer`, { email: tEmail, keep_as_manager: keep }), t("owner.transferSent"))) {
                  setTEmail("");
                  await reload();
                }
              }}
            >
              <Field label={t("owner.transferEmail")} type="email" dir="ltr" value={tEmail} onChange={(e) => setTEmail(e.target.value)} error={fieldError(act.error, "email", t)} />
              <Check label={t("owner.keepAsManager")} checked={keep} onChange={setKeep} />
              <div className="hk-row">
                <Button type="submit" variant="secondary" disabled={!tEmail}>
                  {t("owner.startTransfer")}
                </Button>
              </div>
            </form>
          )}
        </section>
      ) : null}
      <ConfirmDialog
        open={!!removing}
        title={removing?.user_id === "me" ? t("org.leaveTitle") : t("owner.removeTitle", { name: removing?.name ?? "" })}
        confirm={removing?.user_id === "me" ? t("owner.leave") : t("owner.remove")}
        busy={act.busy}
        onCancel={() => setRemoving(null)}
        onConfirm={async () => {
          if (!removing) return;
          if (removing.user_id === "me") {
            const me = await api.get<{ id: string }>("/me");
            if (await act.run(() => api.del(`${base}/team/${me.id}`))) window.location.assign(window.location.pathname.split("/account/")[0] + "/account/organizers");
          } else {
            await act.run(async () => (await api.del(`${base}/team/${removing.user_id}`), await team.reload()), t("owner.removed"));
          }
          setRemoving(null);
        }}
      />
    </>
  );
}

/* ---------- verification ---------- */

function VerificationTab({ o, reload }: Ctx) {
  const { t } = useI18n();
  const reasonText = useReasonText();
  const data = useData<{ verification: string; request: OrganizerVerification | null; sms_available: boolean }>(o.role === "owner" ? `/me/organizers/${o.id}/verification` : null);
  const [docs, setDocs] = useState<Media[]>([]);
  const [picking, setPicking] = useState(false);
  const [message, setMessage] = useState("");
  const [phone, setPhone] = useState(o.phone);
  const [code, setCode] = useState("");
  const act = useAction();
  const req = data.data?.request ?? null;
  useEffect(() => {
    if (req && req.status === "draft") {
      setMessage(req.message);
      setPhone(req.phone || o.phone);
    }
  }, [req, o.phone]);
  if (o.role !== "owner") return <p className="hk-muted">{t("owner.verificationOwnerOnly")}</p>;
  if (data.loading && !data.data) return <Loading rows={2} />;
  const base = `/me/organizers/${o.id}/verification`;
  const sms = !!data.data?.sms_available;
  const docIds = docs.length ? docs.map((d) => d.id) : (req?.status === "draft" ? req.document_ids : []);
  const saveDraft = () => api.put<OrganizerVerification>(base, { document_ids: docIds, message, phone });
  return (
    <section className="hk-panel">
      <h2>{t("org.verification")}</h2>
      <p className="hk-panel-desc">{sms ? t("org.verificationHelp") : t("org.verificationHelpNoSms")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {o.verification === "verified" ? (
        <Alert tone="success">{t("org.isVerified")}</Alert>
      ) : req?.status === "pending" ? (
        <Alert tone="info">{t("owner.verificationPending")}</Alert>
      ) : (
        <>
          {req?.status === "rejected" ? <Alert tone="warn">{t("owner.verificationRejected", { reason: req.reason ? reasonText(req.reason) : "" })}</Alert> : null}
          {req?.status === "rejected" ? <AppealButton subjectType="verification" subjectId={req.id} /> : null}
          <ol className="hk-steps" style={{ display: "flex", flexDirection: "column", gap: 16, paddingInlineStart: 20, margin: 0 }}>
            <li>
              <b>{t("org.step.documents")}</b>
              <div className="hk-row">
                <Button variant="secondary" icon="plus" onClick={() => setPicking(true)}>
                  {t("claim.addDocuments")}
                </Button>
                {docIds.length ? <span className="hk-muted">{t("claim.documentsChosen", { count: docIds.length })}</span> : null}
              </div>
              <TextArea label={t("claim.message")} value={message} onChange={setMessage} maxLength={1000} />
            </li>
            <li>
              <b>{t("org.step.phone")}</b>
              {sms ? (
                <>
                  <div className="hk-row">
                    <Field label={t("biz.phone")} help={t("org.phoneCodeHelp")} value={phone} dir="ltr" inputMode="tel" onChange={(e) => setPhone(e.target.value)} error={fieldError(act.error, "phone", t)} />
                    <Button variant="secondary" busy={act.busy} disabled={!phone} onClick={() => void act.run(async () => (await saveDraft(), await api.post(`${base}/code`), await data.reload()), t("claim.codeSent"))}>
                      {req?.code_sent ? t("claim.resend") : t("org.sendCode")}
                    </Button>
                  </div>
                  {req?.phone_checked ? (
                    <Badge tone="firuzeh" icon="check">
                      {t("org.phoneChecked")}
                    </Badge>
                  ) : req?.code_sent ? (
                    <form
                      className="hk-row"
                      onSubmit={(e) => {
                        e.preventDefault();
                        void act.run(async () => (await api.post(`${base}/check`, { code }), await data.reload()), t("org.phoneChecked"));
                      }}
                    >
                      <Field label={t("claim.code")} value={code} dir="ltr" inputMode="numeric" maxLength={6} autoComplete="one-time-code" onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} error={fieldError(act.error, "code", t)} />
                      <Button type="submit" variant="secondary" disabled={code.length !== 6}>
                        {t("claim.verify")}
                      </Button>
                    </form>
                  ) : null}
                </>
              ) : (
                <p className="hk-muted">
                  {t("org.smsUnavailable")}{" "}
                  <Badge tone="neutral" dot>
                    {t("home.soon")}
                  </Badge>
                </p>
              )}
            </li>
          </ol>
          <div className="hk-row">
            <Button
              busy={act.busy}
              disabled={!docIds.length || (sms && !req?.phone_checked)}
              onClick={() => void act.run(async () => (await saveDraft(), await api.post(`${base}/submit`), await data.reload(), await reload()), t("owner.verificationSent"))}
            >
              {t("owner.requestVerification")}
            </Button>
          </div>
          <MediaPicker open={picking} kind="document" multiple title={t("claim.addDocuments")} initial={docIds} onClose={() => setPicking(false)} onPick={(f) => (setDocs(f), setPicking(false))} />
        </>
      )}
      <p className="hk-muted hk-small">{t("owner.verificationFree")}</p>
    </section>
  );
}

/* ---------- promotion (Phase 6 hook) ---------- */

/** The organizer's promotions: each event is promoted from its own Promotion tab; this lists them all. */
function PromotionTab({ o }: { o: OwnedOrganizer }) {
  const { t, locale } = useI18n();
  const campaigns = useData<{ items: Campaign[] }>(`/me/promotions?organizer_id=${o.id}`);
  return (
    <>
      <section className="hk-panel">
        <h2>{t("org.promote")}</h2>
        <p className="hk-muted">{t("promo.organizerHelp")}</p>
        <Link href={`/${locale}/account/organizers/${o.id}/events`}>{t("promo.chooseEvent")}</Link>
      </section>
      <section className="hk-panel">
        <h2>{t("promo.campaigns")}</h2>
        {campaigns.error ? <Alert tone="danger">{errorText(campaigns.error, t)}</Alert> : null}
        {!campaigns.data && !campaigns.error ? <Loading rows={2} /> : null}
        {campaigns.data ? <CampaignList items={campaigns.data.items} /> : null}
      </section>
      <section className="hk-panel">
        <div className="hk-row">
          <h2>{t("org.nativeTicketing")}</h2>
        </div>
        <p className="hk-muted">{t("org.nativeTicketingBody")}</p>
        <div className="hk-row">
          <ButtonLink variant="secondary" icon="briefcase" href={`/${locale}/account/organizers/${o.id}/payouts`}>
            {t("org.tab.payouts")}
          </ButtonLink>
        </div>
      </section>
    </>
  );
}

/* ---------- the frame ---------- */

export const ORG_TABS = ["overview", "analytics", "events", "profile", "media", "team", "verification", "promotion", "payouts"] as const;
export type OrgTab = (typeof ORG_TABS)[number];
const TAB_ICON: Record<OrgTab, Parameters<typeof Icon>[0]["name"]> = {
  overview: "home",
  analytics: "chart",
  events: "calendar",
  profile: "edit",
  media: "sparkle",
  team: "user",
  verification: "check",
  promotion: "sparkle",
  payouts: "briefcase",
};

export function OrganizerDashboard({ id, tab }: { id: string; tab: OrgTab }) {
  const { t, locale } = useI18n();
  const reasonText = useReasonText();
  const data = useData<OwnedOrganizer>(`/me/organizers/${id}`);
  const act = useAction();
  const [o, setO] = useState<OwnedOrganizer | null>(null);
  useEffect(() => setO(data.data), [data.data]);
  if (data.error) return <Alert tone="danger">{errorText(data.error, t)}</Alert>;
  if (!o) return <Loading rows={4} />;
  const ctx: Ctx = { o, setO, reload: async () => void (await data.reload()) };
  const base = `/${locale}/account/organizers/${o.id}`;
  const canSubmit = ["draft", "rejected"].includes(o.status);
  const usable = !["archived", "suspended"].includes(o.status);
  return (
    <>
      <div className="hk-owner-head">
        <div className="hk-row" style={{ gap: 14 }}>
          {o.logo ? (
            <span className="hk-owner-logo">
              <ArchImage tone="brand" height={64} src={o.logo.url} alt="" />
            </span>
          ) : (
            <span className="hk-arch hk-tone-brand hk-result-arch" aria-hidden="true">
              <Icon name="user" size={24} />
            </span>
          )}
          <div>
            <span className="hk-shead-eyebrow">{t("org.title")}</span>
            <h1 className="hk-shead-title">
              <bdi>{o.name}</bdi>
            </h1>
            <div className="hk-badges">
              <StatusBadge status={o.status} />
              {o.verification === "verified" ? (
                <Badge tone="firuzeh" icon="check">
                  {t("search.verified")}
                </Badge>
              ) : null}
              <Badge tone="neutral">{t(`owner.role.${o.role}`)}</Badge>
            </div>
          </div>
        </div>
        <div className="hk-row">
          {o.status === "published" ? (
            <ButtonLink href={`/${locale}/organizers/${o.slug}`} variant="secondary" icon="eye">
              {t("owner.viewPage")}
            </ButtonLink>
          ) : null}
          {canSubmit ? (
            <Button variant="secondary" busy={act.busy} onClick={() => void act.run(async () => setO(await api.post<OwnedOrganizer>(`/me/organizers/${o.id}/submit`)))}>
              {o.needs_approval || o.status === "rejected" ? t("owner.submit") : t("owner.publish")}
            </Button>
          ) : null}
          {usable ? (
            <ButtonLink href={`/${locale}/account/events/new?organizer=${o.id}`} icon="plus">
              {t("org.createEvent")}
            </ButtonLink>
          ) : null}
        </div>
      </div>
      {act.error ? (
        <Alert tone="danger">
          {errorText(act.error, t)}
          {missingText(act.error, t, "org.part")}
        </Alert>
      ) : null}
      {o.status === "pending" ? <Alert tone="info">{t("org.pendingNote")}</Alert> : null}
      {o.status === "rejected" ? <Alert tone="warn">{t("owner.rejectedNote", { reason: o.status_reason ? reasonText(o.status_reason) : "", note: o.status_note })}</Alert> : null}
      {o.status === "suspended" ? <Alert tone="danger">{t("org.suspendedNote")}</Alert> : null}
      {(o.status === "rejected" || o.status === "suspended") && o.role === "owner" ? <AppealButton subjectType="organizer" subjectId={o.id} /> : null}
      {o.status === "draft" ? <Alert tone="info">{t("org.draftNote")}</Alert> : null}
      <nav className="hk-tabs hk-tabs-brand" aria-label={t("owner.sections")}>
        {ORG_TABS.map((x) => (
          <Link key={x} href={x === "overview" ? base : `${base}/${x}`} aria-current={tab === x ? "page" : undefined}>
            <Icon name={TAB_ICON[x]} size={16} />
            {t(`org.tab.${x}`)}
          </Link>
        ))}
      </nav>
      {tab === "overview" ? <Overview {...ctx} /> : null}
      {tab === "analytics" ? <ReportView path={`/me/organizers/${o.id}/analytics`} exportPath={`/me/organizers/${o.id}/analytics/export`} name="organizer" /> : null}
      {tab === "events" ? <EventsTable o={o} /> : null}
      {tab === "profile" ? <Profile {...ctx} /> : null}
      {tab === "media" ? <MediaTab {...ctx} /> : null}
      {tab === "team" ? <TeamTab {...ctx} /> : null}
      {tab === "verification" ? <VerificationTab {...ctx} /> : null}
      {tab === "promotion" ? <PromotionTab o={o} /> : null}
      {tab === "payouts" ? <PayoutsTab o={o} /> : null}
      {o.role === "owner" && tab === "profile" ? (
        <section className="hk-panel">
          <h2>{o.status === "archived" ? t("owner.restore") : t("owner.archive")}</h2>
          <p className="hk-panel-desc">{o.status === "archived" ? t("org.restoreHelp") : t("org.archiveHelp")}</p>
          <div className="hk-row">
            <Button variant="ghost" busy={act.busy} onClick={() => void act.run(async () => setO(await api.post<OwnedOrganizer>(`/me/organizers/${o.id}/${o.status === "archived" ? "restore" : "archive"}`)))}>
              {o.status === "archived" ? t("owner.restore") : t("owner.archive")}
            </Button>
          </div>
        </section>
      ) : null}
    </>
  );
}

/** The organizer profiles of this account, and "Create organizer". */
export function MyOrganizers() {
  const { t, locale, number } = useI18n();
  const list = useData<{ items: (OwnedOrganizer & { drafts: number })[]; can_create: boolean }>("/me/organizers");
  return (
    <>
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? (
        <Empty title={t("org.none")} tone="brand">
          <p>{t("org.noneHint")}</p>
        </Empty>
      ) : null}
      {list.data?.items.length ? (
        <div className="hk-result-list">
          {list.data.items.map((o) => (
            <Link key={o.id} href={`/${locale}/account/organizers/${o.id}`} className="hk-card hk-bizrow hk-result">
              {o.logo ? (
                <ArchImage tone="brand" height={84} src={o.logo.url} alt="" />
              ) : (
                <span className="hk-arch hk-tone-brand hk-result-arch" aria-hidden="true">
                  <Icon name="user" size={24} />
                </span>
              )}
              <span className="hk-bizrow-main">
                <span className="hk-card-title">
                  <bdi>{o.name}</bdi>
                </span>
                <span className="hk-meta">
                  <span>{t("organizer.upcomingCount", { count: o.upcoming, n: number(o.upcoming) })}</span>
                  {o.drafts ? <span>· {t("org.draftsCount", { count: o.drafts, n: number(o.drafts) })}</span> : null}
                </span>
                <span className="hk-badges">
                  <StatusBadge status={o.status} />
                  {o.verification === "verified" ? (
                    <Badge tone="firuzeh" icon="check">
                      {t("search.verified")}
                    </Badge>
                  ) : null}
                  <Badge tone="neutral">{t(`owner.role.${o.role}`)}</Badge>
                </span>
              </span>
              <Icon name="chevron" size={18} className="hk-bizrow-go" />
            </Link>
          ))}
        </div>
      ) : null}
    </>
  );
}
