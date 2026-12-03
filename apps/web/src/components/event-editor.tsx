"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { useI18n } from "@/i18n/client";
import { formatEventDate, formatEventTime } from "@/i18n/format";
import { api, type EventCategory, type EventCollection, type EventStats, type Media, type MyOrganizer, type OwnedEvent, type PublicCityRow, type PublicCountry } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { weekdayNames } from "@/lib/hours";
import { localName } from "@/lib/names";
import { useData } from "@/lib/use-data";

import { PromotionPanel } from "./billing";
import { DatePicker } from "./date-picker";
import { ScheduleBadge } from "./events";
import { Check, FormDialog, SelectField, StatusBadge, TextArea, useAction } from "./kit";
import { MediaPicker } from "./media-picker";
import { missingText } from "./organizer";
import { LanguageChecks } from "./owner";
import { Alert, ConfirmDialog, Loading } from "./states";
import { ArchImage, Badge, Button, ButtonLink, Chip, Field, Icon, StatCard } from "./ui";
import { useReasonText } from "./moderation";
import { AppealButton } from "./appeals";
import { AttendeesTab, CheckInTab, SellingLink, SellingTab } from "./ticketing-organizer";

/* The event editor. Times are typed as the venue's local wall-clock time (date with the Persian or Gregorian date
   picker, plus a time); the server stores them with the city's timezone. Once an event has been public its date only
   changes through Reschedule, Postpone or Cancel, so the status is shown in words and people who saved it are told. */

type Ctx = { e: OwnedEvent; setE: (e: OwnedEvent) => void; reload: () => Promise<void> };

const split = (local: string | null) => ({ date: local?.slice(0, 10) ?? "", time: local?.slice(11, 16) ?? "" });
const dayMs = (iso: string) => Date.parse(`${iso}T00:00:00Z`);
/** When the start date moves, the end date moves with it, so the event keeps its length. */
function follow(prevStart: { date: string }, nextStart: { date: string }, end: { date: string; time: string }) {
  if (!end.date || !prevStart.date || !nextStart.date) return end;
  const shifted = new Date(dayMs(end.date) + (dayMs(nextStart.date) - dayMs(prevStart.date))).toISOString().slice(0, 10);
  return { ...end, date: shifted };
}
const join = (date: string, time: string) => (date ? `${date}T${time || "00:00"}` : null);

/* ---------- city picker that starts from the event's country ---------- */

export function EventCityPicker({ value, country: initialCountry, onChange, error }: { value: string; country: string | null; onChange: (cityId: string) => void; error?: string }) {
  const { t, locale } = useI18n();
  const countries = useData<PublicCountry[]>("/geo/countries");
  const [country, setCountry] = useState(initialCountry ?? "");
  const cities = useData<PublicCityRow[]>(country ? `/geo/countries/${country}/cities` : null);
  return (
    <div className="hk-grid-2">
      <SelectField label={t("place.country")} value={country} onChange={(v) => (setCountry(v), onChange(""))}>
        <option value="">{t("place.chooseCountry")}</option>
        {(countries.data ?? []).map((c) => (
          <option key={c.code} value={c.code}>
            {localName(c, locale)}
          </option>
        ))}
      </SelectField>
      <SelectField label={t("place.city")} value={value} onChange={onChange} error={error}>
        <option value="">{t("owner.chooseCity")}</option>
        {(cities.data ?? []).map((c) => (
          <option key={c.id} value={c.id}>
            {localName(c, locale)}
          </option>
        ))}
      </SelectField>
    </div>
  );
}

function CategorySelect({ value, onChange, error }: { value: string; onChange: (v: string) => void; error?: string }) {
  const { t, locale } = useI18n();
  const cats = useData<{ items: EventCategory[] }>("/events/categories");
  if (cats.data && !cats.data.items.length) return <Alert tone="info">{t("ev.noCategories")}</Alert>;
  return (
    <SelectField label={t("ev.category")} value={value} onChange={onChange} error={error}>
      <option value="">{t("ev.chooseCategory")}</option>
      {(cats.data?.items ?? []).map((c) => (
        <option key={c.id} value={c.id}>
          {localName(c, locale)}
        </option>
      ))}
    </SelectField>
  );
}

/** Date (with the calendar of the interface language) and time, local to the venue. */
function WhenFields({ label, value, onChange, min, error }: { label: string; value: { date: string; time: string }; onChange: (v: { date: string; time: string }) => void; min?: string; error?: string }) {
  const { t } = useI18n();
  return (
    <div className="hk-grid-2">
      <DatePicker label={label} value={value.date} min={min} onChange={(d) => onChange({ ...value, date: d })} error={error} />
      <Field label={t("ev.time")} type="time" dir="ltr" value={value.time} onChange={(x) => onChange({ ...value, time: x.target.value })} />
    </div>
  );
}

/* ---------- create ---------- */

export function NewEvent({ organizerId }: { organizerId: string | null }) {
  const { t, locale } = useI18n();
  const router = useRouter();
  const mine = useData<{ items: MyOrganizer[] }>("/me/organizers");
  const [org, setOrg] = useState(organizerId ?? "");
  const [f, setF] = useState({ title: "", title_alt: "", category_id: "", city_id: "", venue_name: "", description_fa: "", description_en: "" });
  const [start, setStart] = useState({ date: "", time: "19:00" });
  const [end, setEnd] = useState({ date: "", time: "" });
  const act = useAction();
  useEffect(() => {
    if (!org && mine.data?.items.length === 1) setOrg(mine.data.items[0].id);
  }, [mine.data, org]);
  if (mine.data && !mine.data.items.length)
    return (
      <Alert tone="info">
        {t("ev.needOrganizer")}{" "}
        <Link className="hk-textlink" href={`/${locale}/account/organizers/new`}>
          {t("org.create")}
        </Link>
      </Alert>
    );
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));
  return (
    <form
      className="hk-form"
      noValidate
      onSubmit={(ev) => {
        ev.preventDefault();
        void act.run(async () => {
          const body = {
            ...f,
            category_id: f.category_id || null,
            city_id: f.city_id || null,
            starts_local: f.city_id ? join(start.date, start.time) : null,
            ends_local: f.city_id && end.date ? join(end.date, end.time) : null,
          };
          const e = await api.post<OwnedEvent>(`/me/organizers/${org}/events`, body);
          router.push(`/${locale}/account/events/${e.id}`);
        });
      }}
    >
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <section className="hk-panel">
        <h2>{t("ev.basics")}</h2>
        <SelectField label={t("ev.organizer")} value={org} onChange={setOrg}>
          <option value="">{t("ev.chooseOrganizer")}</option>
          {(mine.data?.items ?? []).map((o) => (
            <option key={o.id} value={o.id}>
              {o.name}
            </option>
          ))}
        </SelectField>
        <div className="hk-grid-2">
          <Field label={t("ev.title")} help={t("ev.titleHelp")} value={f.title} maxLength={200} onChange={(x) => set("title", x.target.value)} error={fieldError(act.error, "title", t)} />
          <Field label={t("ev.titleAlt")} help={t("owner.nameAltHelp")} value={f.title_alt} maxLength={200} onChange={(x) => set("title_alt", x.target.value)} />
        </div>
        <CategorySelect value={f.category_id} onChange={(v) => set("category_id", v)} error={fieldError(act.error, "category_id", t)} />
      </section>
      <section className="hk-panel">
        <h2>{t("ev.whenWhere")}</h2>
        <EventCityPicker value={f.city_id} country={null} onChange={(v) => set("city_id", v)} error={fieldError(act.error, "city_id", t)} />
        <p className="hk-muted hk-small">{t("ev.localTimeHelp")}</p>
        <WhenFields label={t("ev.startDate")} value={start} onChange={setStart} error={fieldError(act.error, "starts_local", t)} />
        <WhenFields label={t("ev.endDate")} value={end} onChange={setEnd} min={start.date || undefined} error={fieldError(act.error, "ends_local", t)} />
        <Field label={t("ev.venue")} value={f.venue_name} maxLength={200} onChange={(x) => set("venue_name", x.target.value)} />
      </section>
      <section className="hk-panel">
        <h2>{t("event.about")}</h2>
        <TextArea label={t("owner.descFa")} value={f.description_fa} onChange={(v) => set("description_fa", v)} maxLength={10000} lang="fa" dir="rtl" />
        <TextArea label={t("owner.descEn")} value={f.description_en} onChange={(v) => set("description_en", v)} maxLength={10000} lang="en" dir="ltr" />
      </section>
      <div className="hk-row">
        <Button type="submit" busy={act.busy} disabled={!org || !f.title.trim()} icon="plus">
          {t("ev.createDraft")}
        </Button>
      </div>
    </form>
  );
}

/* ---------- details ---------- */

function SeriesScope({ e, value, onChange }: { e: OwnedEvent; value: boolean; onChange: (v: boolean) => void }) {
  const { t, number } = useI18n();
  if (!e.series_id || e.series.length < 2) return null;
  return <Check label={t("ev.applySeries", { n: number(e.series.length - 1) })} checked={value} onChange={onChange} />;
}

function Details({ e, setE }: Ctx) {
  const { t } = useI18n();
  const [f, setF] = useState({
    title: e.title,
    title_alt: e.title_alt,
    description_fa: e.description_fa,
    description_en: e.description_en,
    category_id: e.category?.id ?? "",
    languages: e.languages,
    capacity: e.capacity != null ? String(e.capacity) : "",
    age_min: e.age_min != null ? String(e.age_min) : "",
    age_note_fa: e.age_note_fa,
    age_note_en: e.age_note_en,
    accessibility_fa: e.accessibility_fa,
    accessibility_en: e.accessibility_en,
    contact_email: e.contact_email,
    contact_phone: e.contact_phone,
    contact_website: e.contact_website,
    cancellation_policy_fa: e.cancellation_policy_fa,
    cancellation_policy_en: e.cancellation_policy_en,
  });
  const [series, setSeries] = useState(false);
  const act = useAction();
  const set = (k: keyof typeof f, v: unknown) => setF((x) => ({ ...x, [k]: v }));
  return (
    <form
      className="hk-form"
      noValidate
      onSubmit={(ev) => {
        ev.preventDefault();
        void act.run(async () => {
          const body = { ...f, category_id: f.category_id || null, capacity: f.capacity ? Number(f.capacity) : null, age_min: f.age_min ? Number(f.age_min) : null };
          setE(await api.patch<OwnedEvent>(`/me/events/${e.id}${series ? "?scope=series" : ""}`, body));
        }, t("owner.saved"));
      }}
    >
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <section className="hk-panel">
        <h2>{t("ev.basics")}</h2>
        <div className="hk-grid-2">
          <Field label={t("ev.title")} help={t("ev.titleHelp")} value={f.title} maxLength={200} onChange={(x) => set("title", x.target.value)} error={fieldError(act.error, "title", t)} />
          <Field label={t("ev.titleAlt")} help={t("owner.nameAltHelp")} value={f.title_alt} maxLength={200} onChange={(x) => set("title_alt", x.target.value)} />
        </div>
        <CategorySelect value={f.category_id} onChange={(v) => set("category_id", v)} error={fieldError(act.error, "category_id", t)} />
        <TextArea label={t("owner.descFa")} value={f.description_fa} onChange={(v) => set("description_fa", v)} maxLength={10000} lang="fa" dir="rtl" />
        <TextArea label={t("owner.descEn")} value={f.description_en} onChange={(v) => set("description_en", v)} maxLength={10000} lang="en" dir="ltr" />
        <LanguageChecks value={f.languages} onChange={(v) => set("languages", v)} />
      </section>
      <section className="hk-panel">
        <h2>{t("ev.forGuests")}</h2>
        <div className="hk-grid-2">
          <Field label={t("event.capacity")} type="number" min={1} inputMode="numeric" value={f.capacity} onChange={(x) => set("capacity", x.target.value)} error={fieldError(act.error, "capacity", t)} />
          <Field label={t("ev.ageMin")} type="number" min={0} max={99} inputMode="numeric" value={f.age_min} onChange={(x) => set("age_min", x.target.value)} error={fieldError(act.error, "age_min", t)} />
          <Field label={t("ev.ageNoteFa")} lang="fa" dir="rtl" value={f.age_note_fa} maxLength={300} onChange={(x) => set("age_note_fa", x.target.value)} />
          <Field label={t("ev.ageNoteEn")} lang="en" dir="ltr" value={f.age_note_en} maxLength={300} onChange={(x) => set("age_note_en", x.target.value)} />
        </div>
        <TextArea label={t("ev.accessibilityFa")} value={f.accessibility_fa} onChange={(v) => set("accessibility_fa", v)} maxLength={2000} lang="fa" dir="rtl" />
        <TextArea label={t("ev.accessibilityEn")} value={f.accessibility_en} onChange={(v) => set("accessibility_en", v)} maxLength={2000} lang="en" dir="ltr" />
        <TextArea label={t("ev.policyFa")} value={f.cancellation_policy_fa} onChange={(v) => set("cancellation_policy_fa", v)} maxLength={3000} lang="fa" dir="rtl" />
        <TextArea label={t("ev.policyEn")} value={f.cancellation_policy_en} onChange={(v) => set("cancellation_policy_en", v)} maxLength={3000} lang="en" dir="ltr" />
      </section>
      <section className="hk-panel">
        <h2>{t("event.contact")}</h2>
        <div className="hk-grid-2">
          <Field label={t("biz.phone")} value={f.contact_phone} dir="ltr" inputMode="tel" maxLength={32} onChange={(x) => set("contact_phone", x.target.value)} error={fieldError(act.error, "contact_phone", t)} />
          <Field label={t("biz.email")} type="email" dir="ltr" value={f.contact_email} onChange={(x) => set("contact_email", x.target.value)} error={fieldError(act.error, "contact_email", t)} />
          <Field label={t("biz.website")} type="url" placeholder="https://" dir="ltr" value={f.contact_website} onChange={(x) => set("contact_website", x.target.value)} error={fieldError(act.error, "contact_website", t)} />
        </div>
      </section>
      <SeriesScope e={e} value={series} onChange={setSeries} />
      <div className="hk-row">
        <Button type="submit" busy={act.busy}>
          {t("common.save")}
        </Button>
      </div>
    </form>
  );
}

/* ---------- schedule: date, status, recurrence ---------- */

function Schedule({ e, setE, reload }: Ctx) {
  const { t, locale, number } = useI18n();
  const [start, setStart] = useState(split(e.starts_local));
  const [end, setEnd] = useState(split(e.ends_local));
  const [dialog, setDialog] = useState<"reschedule" | "postpone" | "cancel" | "restore" | null>(null);
  const [newStart, setNewStart] = useState(split(e.starts_local));
  const [newEnd, setNewEnd] = useState(split(e.ends_local));
  const [note, setNote] = useState({ en: "", fa: "" });
  const act = useAction();
  const dialogAct = useAction();
  const wasPublic = !!e.first_published_at;
  const doAction = async () => {
    if (!dialog) return;
    const ok = await dialogAct.run(async () => {
      const body: Record<string, unknown> = { action: dialog, note_en: note.en, note_fa: note.fa };
      if (dialog === "reschedule") {
        body.starts_local = join(newStart.date, newStart.time);
        body.ends_local = newEnd.date ? join(newEnd.date, newEnd.time) : null;
      }
      setE(await api.post<OwnedEvent>(`/me/events/${e.id}/schedule`, body));
    }, t(`ev.done.${dialog}`));
    if (ok) {
      setDialog(null);
      setNote({ en: "", fa: "" });
    }
  };
  return (
    <>
      {act.notice || dialogAct.notice ? <Alert tone="success">{act.notice ?? dialogAct.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <section className="hk-panel">
        <div className="hk-row" style={{ justifyContent: "space-between" }}>
          <h2>{t("ev.date")}</h2>
          <span className="hk-badges">
            <ScheduleBadge status={e.schedule_status} past={e.phase === "past"} />
            {e.schedule_status === "scheduled" && e.phase !== "past" ? <Badge tone="neutral">{t("event.schedule.scheduled")}</Badge> : null}
          </span>
        </div>
        {!e.place ? <Alert tone="info">{t("ev.cityFirst")}</Alert> : null}
        {wasPublic ? (
          <>
            {e.starts_at ? (
              <p>
                <b>{formatEventDate(e.starts_at, e.timezone, locale)}</b> · {formatEventTime(e.starts_at, e.timezone, locale)}
                {e.ends_at ? `–${formatEventTime(e.ends_at, e.timezone, locale)}` : ""} <span className="hk-small hk-muted hk-ltr">({e.timezone})</span>
              </p>
            ) : null}
            <p className="hk-panel-desc">{t("ev.publicDateHelp")}</p>
            <div className="hk-row">
              {e.schedule_status !== "cancelled" ? (
                <Button variant="secondary" icon="calendar" onClick={() => setDialog("reschedule")}>
                  {t("ev.action.reschedule")}
                </Button>
              ) : null}
              {e.schedule_status !== "cancelled" && e.schedule_status !== "postponed" && e.phase !== "past" ? (
                <Button variant="secondary" icon="clock" onClick={() => setDialog("postpone")}>
                  {t("ev.action.postpone")}
                </Button>
              ) : null}
              {e.schedule_status !== "cancelled" ? (
                <Button variant="danger" icon="x" onClick={() => setDialog("cancel")}>
                  {t("ev.action.cancel")}
                </Button>
              ) : null}
              {e.schedule_status === "cancelled" || e.schedule_status === "postponed" ? (
                <Button variant="secondary" icon="check" onClick={() => setDialog("restore")}>
                  {t("ev.action.restore")}
                </Button>
              ) : null}
            </div>
          </>
        ) : (
          <form
            className="hk-form"
            noValidate
            onSubmit={(ev) => {
              ev.preventDefault();
              void act.run(async () => setE(await api.patch<OwnedEvent>(`/me/events/${e.id}`, { starts_local: join(start.date, start.time), ends_local: end.date ? join(end.date, end.time) : null })), t("owner.saved"));
            }}
          >
            <p className="hk-muted hk-small">{t("ev.localTimeIn", { zone: e.timezone })}</p>
            <WhenFields label={t("ev.startDate")} value={start} onChange={(v) => (setEnd((x) => follow(start, v, x)), setStart(v))} error={fieldError(act.error, "starts_local", t)} />
            <WhenFields label={t("ev.endDate")} value={end} onChange={setEnd} min={start.date || undefined} error={fieldError(act.error, "ends_local", t)} />
            <p className="hk-muted hk-small">{t("ev.noEndHelp", { n: number(e.default_duration_hours) })}</p>
            <div className="hk-row">
              <Button type="submit" busy={act.busy} disabled={!e.place}>
                {t("common.save")}
              </Button>
            </div>
          </form>
        )}
      </section>
      <Recurrence e={e} reload={reload} />
      {e.series.length > 1 ? (
        <section className="hk-panel">
          <h2>{t("ev.series")}</h2>
          <ul className="hk-series">
            {e.series.map((x) => (
              <li key={x.id}>
                {x.id === e.id ? (
                  <b>{x.starts_at ? `${formatEventDate(x.starts_at, x.timezone, locale)} · ${formatEventTime(x.starts_at, x.timezone, locale)}` : t("org.noDate")}</b>
                ) : (
                  <Link className="hk-textlink" href={`/${locale}/account/events/${x.id}/schedule`}>
                    {x.starts_at ? `${formatEventDate(x.starts_at, x.timezone, locale)} · ${formatEventTime(x.starts_at, x.timezone, locale)}` : t("org.noDate")}
                  </Link>
                )}
                <span className="hk-badges">
                  <StatusBadge status={x.status} />
                  <ScheduleBadge status={x.schedule_status} past={x.phase === "past"} />
                </span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <FormDialog
        open={!!dialog}
        title={dialog ? t(`ev.action.${dialog}`) : ""}
        submit={dialog ? t(`ev.action.${dialog}`) : ""}
        busy={dialogAct.busy}
        danger={dialog === "cancel"}
        onClose={() => setDialog(null)}
        onSubmit={() => void doAction()}
      >
        {dialogAct.error ? <Alert tone="danger">{errorText(dialogAct.error, t)}</Alert> : null}
        {dialog ? <p className="hk-muted">{t(`ev.actionHelp.${dialog}`)}</p> : null}
        {dialog === "reschedule" ? (
          <>
            <WhenFields label={t("ev.newStart")} value={newStart} onChange={(v) => (setNewEnd((x) => follow(newStart, v, x)), setNewStart(v))} error={fieldError(dialogAct.error, "starts_local", t)} />
            <WhenFields label={t("ev.endDate")} value={newEnd} onChange={setNewEnd} min={newStart.date || undefined} error={fieldError(dialogAct.error, "ends_local", t)} />
          </>
        ) : null}
        {dialog && dialog !== "restore" ? (
          <>
            <TextArea label={t("ev.noteFa")} value={note.fa} onChange={(v) => setNote((x) => ({ ...x, fa: v }))} maxLength={1000} lang="fa" dir="rtl" />
            <TextArea label={t("ev.noteEn")} value={note.en} onChange={(v) => setNote((x) => ({ ...x, en: v }))} maxLength={1000} lang="en" dir="ltr" />
          </>
        ) : null}
      </FormDialog>
    </>
  );
}

function Recurrence({ e, reload }: { e: OwnedEvent; reload: () => Promise<void> }) {
  const { t, locale, number } = useI18n();
  const [kind, setKind] = useState<"weekly" | "monthly" | "dates">("weekly");
  const start = e.starts_local ? new Date(`${e.starts_local.slice(0, 10)}T12:00:00Z`) : null;
  const startDow = start ? (start.getUTCDay() + 6) % 7 : 0;
  const [weekdays, setWeekdays] = useState<number[]>([startDow]);
  const [every, setEvery] = useState("1");
  const [by, setBy] = useState<"day" | "weekday">("day");
  const [nth, setNth] = useState("1");
  const [endBy, setEndBy] = useState<"count" | "until">("count");
  const [count, setCount] = useState("4");
  const [until, setUntil] = useState("");
  const [dates, setDates] = useState<string[]>([""]);
  const [created, setCreated] = useState<number | null>(null);
  const act = useAction();
  const names = weekdayNames(locale);
  if (!e.starts_at || !e.place || e.phase === "past" || e.status === "archived") return null;
  const submit = () =>
    act.run(async () => {
      const body: Record<string, unknown> = { kind };
      if (kind === "weekly") Object.assign(body, { weekdays, interval: Number(every) });
      if (kind === "monthly") Object.assign(body, { by, day: start ? start.getUTCDate() : 1, nth: Number(nth), weekday: startDow });
      if (kind !== "dates") Object.assign(body, endBy === "count" ? { count: Number(count) } : { until });
      if (kind === "dates") body.dates = dates.filter(Boolean);
      const r = await api.post<{ created: unknown[] }>(`/me/events/${e.id}/recurrence`, body);
      setCreated(r.created.length);
      await reload();
    });
  return (
    <section className="hk-panel">
      <h2>{t("ev.recurrence")}</h2>
      <p className="hk-panel-desc">{t("ev.recurrenceHelp")}</p>
      {created != null ? <Alert tone="success">{t("ev.recurrenceCreated", { count: created, n: number(created) })}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <div className="hk-row" role="group" aria-label={t("ev.recurrence")}>
        {(["weekly", "monthly", "dates"] as const).map((k) => (
          <Chip key={k} active={kind === k} onClick={() => setKind(k)}>
            {t(`ev.repeat.${k}`)}
          </Chip>
        ))}
      </div>
      {kind === "weekly" ? (
        <>
          <fieldset className="hk-filter">
            <legend>{t("ev.onDays")}</legend>
            <div className="hk-row" style={{ gap: 6 }}>
              {names.map((n, i) => (
                <Chip key={i} active={weekdays.includes(i)} onClick={() => setWeekdays((w) => (w.includes(i) ? w.filter((x) => x !== i) : [...w, i]))}>
                  {n}
                </Chip>
              ))}
            </div>
          </fieldset>
          <SelectField label={t("ev.every")} value={every} onChange={setEvery}>
            {["1", "2", "3", "4"].map((n) => (
              <option key={n} value={n}>
                {t("ev.everyWeeks", { count: Number(n), n: number(Number(n)) })}
              </option>
            ))}
          </SelectField>
        </>
      ) : null}
      {kind === "monthly" && start ? (
        <div className="hk-grid-2">
          <SelectField label={t("ev.monthlyBy")} value={by} onChange={(v) => setBy(v as "day" | "weekday")}>
            <option value="day">{t("ev.monthlyDay", { n: number(start.getUTCDate()) })}</option>
            <option value="weekday">{t("ev.monthlyWeekday", { day: names[startDow] })}</option>
          </SelectField>
          {by === "weekday" ? (
            <SelectField label={t("ev.which")} value={nth} onChange={setNth}>
              {["1", "2", "3", "4", "-1"].map((n) => (
                <option key={n} value={n}>
                  {t(`ev.nth.${n === "-1" ? "last" : n}`)}
                </option>
              ))}
            </SelectField>
          ) : null}
        </div>
      ) : null}
      {kind !== "dates" ? (
        <div className="hk-grid-2">
          <SelectField label={t("ev.ends")} value={endBy} onChange={(v) => setEndBy(v as "count" | "until")}>
            <option value="count">{t("ev.endsAfter")}</option>
            <option value="until">{t("ev.endsOn")}</option>
          </SelectField>
          {endBy === "count" ? (
            <Field label={t("ev.occurrences")} type="number" min={2} max={366} inputMode="numeric" value={count} onChange={(x) => setCount(x.target.value)} error={fieldError(act.error, "count", t)} />
          ) : (
            <DatePicker label={t("ev.until")} value={until} min={e.starts_local?.slice(0, 10)} onChange={setUntil} error={fieldError(act.error, "until", t)} />
          )}
        </div>
      ) : (
        <div className="hk-form" style={{ gap: 8 }}>
          {dates.map((d, i) => (
            <div key={i} className="hk-row">
              <DatePicker label={t("ev.dateN", { n: number(i + 1) })} value={d} min={e.starts_local?.slice(0, 10)} onChange={(v) => setDates((x) => x.map((y, j) => (j === i ? v : y)))} />
              {dates.length > 1 ? (
                <Button size="sm" variant="ghost" onClick={() => setDates((x) => x.filter((_, j) => j !== i))}>
                  {t("common.remove")}
                </Button>
              ) : null}
            </div>
          ))}
          <div>
            <Button size="sm" variant="secondary" icon="plus" onClick={() => setDates((x) => [...x, ""])}>
              {t("ev.addDate")}
            </Button>
          </div>
        </div>
      )}
      <div className="hk-row">
        <Button variant="secondary" busy={act.busy} onClick={() => void submit()} disabled={kind === "weekly" ? !weekdays.length : kind === "dates" ? !dates.some(Boolean) : endBy === "until" ? !until : !count}>
          {t("ev.createOccurrences")}
        </Button>
      </div>
    </section>
  );
}

/* ---------- venue ---------- */

function Venue({ e, setE }: Ctx) {
  const { t } = useI18n();
  const [city, setCity] = useState(e.place?.city_id ?? "");
  const [f, setF] = useState({ venue_name: e.venue_name, address: e.address, latitude: e.latitude != null ? String(e.latitude) : "", longitude: e.longitude != null ? String(e.longitude) : "" });
  const [loc, setLoc] = useState(e.venue_business?.location_id ?? "");
  const [series, setSeries] = useState(false);
  const venues = useData<{ items: { location_id: string; name: string; address: string; mine: boolean; latitude: number | null; longitude: number | null }[] }>(city ? `/me/venues?city=${city}` : null);
  const act = useAction();
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));
  return (
    <form
      className="hk-form"
      noValidate
      onSubmit={(ev) => {
        ev.preventDefault();
        void act.run(async () => {
          const body = {
            city_id: city || null,
            venue_name: f.venue_name,
            address: f.address,
            latitude: f.latitude ? Number(f.latitude) : null,
            longitude: f.longitude ? Number(f.longitude) : null,
            venue_location_id: loc || null,
          };
          setE(await api.patch<OwnedEvent>(`/me/events/${e.id}${series ? "?scope=series" : ""}`, body));
        }, t("owner.saved"));
      }}
    >
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <section className="hk-panel">
        <h2>{t("event.location")}</h2>
        <EventCityPicker value={city} country={e.place?.country_code ?? null} onChange={(v) => (setCity(v), setLoc(""))} error={fieldError(act.error, "city_id", t)} />
        <p className="hk-muted hk-small">{t("ev.cityTimeHelp")}</p>
        {venues.data?.items.length ? (
          <SelectField
            label={t("ev.venueBusiness")}
            value={loc}
            onChange={(v) => {
              setLoc(v);
              const x = venues.data?.items.find((y) => y.location_id === v);
              if (x) setF((f0) => ({ ...f0, venue_name: f0.venue_name || x.name, address: f0.address || x.address, latitude: x.latitude != null ? String(x.latitude) : f0.latitude, longitude: x.longitude != null ? String(x.longitude) : f0.longitude }));
            }}
            error={fieldError(act.error, "venue_location_id", t)}
          >
            <option value="">{t("ev.noVenueBusiness")}</option>
            {venues.data.items.map((v) => (
              <option key={v.location_id} value={v.location_id}>
                {v.name}
                {v.address ? ` · ${v.address}` : ""}
              </option>
            ))}
          </SelectField>
        ) : null}
        <div className="hk-grid-2">
          <Field label={t("ev.venue")} value={f.venue_name} maxLength={200} onChange={(x) => set("venue_name", x.target.value)} />
          <Field label={t("owner.address")} dir="auto" value={f.address} maxLength={300} onChange={(x) => set("address", x.target.value)} />
          <Field label={t("owner.latitude")} dir="ltr" inputMode="decimal" value={f.latitude} onChange={(x) => set("latitude", x.target.value)} error={fieldError(act.error, "latitude", t)} />
          <Field label={t("owner.longitude")} dir="ltr" inputMode="decimal" value={f.longitude} onChange={(x) => set("longitude", x.target.value)} />
        </div>
      </section>
      <SeriesScope e={e} value={series} onChange={setSeries} />
      <div className="hk-row">
        <Button type="submit" busy={act.busy}>
          {t("common.save")}
        </Button>
      </div>
    </form>
  );
}

/* ---------- performers ---------- */

function Performers({ e, setE }: Ctx) {
  const { t } = useI18n();
  const [items, setItems] = useState(e.performers.map((p) => ({ name: p.name, role_fa: p.role_fa, role_en: p.role_en })));
  const [series, setSeries] = useState(false);
  const act = useAction();
  return (
    <section className="hk-panel">
      <h2>{t("event.performers")}</h2>
      <p className="hk-panel-desc">{t("ev.performersHelp")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {items.map((p, i) => (
        <div key={i} className="hk-service-edit">
          <div className="hk-grid-2">
            <Field label={t("ev.performerName")} value={p.name} maxLength={150} onChange={(x) => setItems((a) => a.map((y, j) => (j === i ? { ...y, name: x.target.value } : y)))} />
            <Field label={t("ev.roleFa")} lang="fa" dir="rtl" value={p.role_fa} maxLength={120} onChange={(x) => setItems((a) => a.map((y, j) => (j === i ? { ...y, role_fa: x.target.value } : y)))} />
            <Field label={t("ev.roleEn")} lang="en" dir="ltr" value={p.role_en} maxLength={120} onChange={(x) => setItems((a) => a.map((y, j) => (j === i ? { ...y, role_en: x.target.value } : y)))} />
          </div>
          <Button size="sm" variant="ghost" onClick={() => setItems((a) => a.filter((_, j) => j !== i))}>
            {t("common.remove")}
          </Button>
        </div>
      ))}
      <div className="hk-row">
        <Button size="sm" variant="secondary" icon="plus" onClick={() => setItems((a) => [...a, { name: "", role_fa: "", role_en: "" }])}>
          {t("ev.addPerformer")}
        </Button>
      </div>
      <SeriesScope e={e} value={series} onChange={setSeries} />
      <div className="hk-row">
        <Button busy={act.busy} onClick={() => void act.run(async () => setE(await api.put<OwnedEvent>(`/me/events/${e.id}/performers${series ? "?scope=series" : ""}`, { items: items.filter((x) => x.name.trim()) })), t("owner.saved"))}>
          {t("common.save")}
        </Button>
      </div>
    </section>
  );
}

/* ---------- tickets: the organizer's prices and links ---------- */

type Currency = { id: string; code: string; name_en: string; name_fa: string; minor_units: number };

function Tickets({ e, setE }: Ctx) {
  const { t, locale } = useI18n();
  const currencies = useData<Currency[]>("/currencies");
  const [free, setFree] = useState(e.is_free);
  const [prices, setPrices] = useState(e.prices.map((p) => ({ label_fa: p.label_fa, label_en: p.label_en, amount: p.amount, currency_id: p.currency_id, note_fa: p.note_fa, note_en: p.note_en })));
  const [links, setLinks] = useState(e.ticket_links.map((l) => ({ label_fa: l.label_fa, label_en: l.label_en, url: l.url })));
  const [series, setSeries] = useState(false);
  const act = useAction();
  const scope = series ? "?scope=series" : "";
  const blank = () => ({ label_fa: "", label_en: "", amount: "", currency_id: currencies.data?.[0]?.id ?? "", note_fa: "", note_en: "" });
  return (
    <>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <section className="hk-panel">
        <h2>{t("ev.prices")}</h2>
        <p className="hk-panel-desc">{t("ev.pricesHelp")}</p>
        <div className="hk-row" role="group" aria-label={t("ev.prices")}>
          <Chip active={free} onClick={() => setFree(true)}>
            {t("event.free")}
          </Chip>
          <Chip active={!free} onClick={() => setFree(false)}>
            {t("ev.paid")}
          </Chip>
        </div>
        {!free ? (
          <>
            {currencies.data && !currencies.data.length ? <Alert tone="info">{t("ev.noCurrencies")}</Alert> : null}
            {prices.map((p, i) => (
              <div key={i} className="hk-service-edit">
                <div className="hk-grid-2">
                  <Field label={t("ev.priceLabelFa")} lang="fa" dir="rtl" value={p.label_fa} maxLength={120} onChange={(x) => setPrices((a) => a.map((y, j) => (j === i ? { ...y, label_fa: x.target.value } : y)))} />
                  <Field label={t("ev.priceLabelEn")} lang="en" dir="ltr" value={p.label_en} maxLength={120} onChange={(x) => setPrices((a) => a.map((y, j) => (j === i ? { ...y, label_en: x.target.value } : y)))} />
                  <Field label={t("ev.amount")} dir="ltr" inputMode="decimal" value={p.amount} onChange={(x) => setPrices((a) => a.map((y, j) => (j === i ? { ...y, amount: x.target.value } : y)))} error={fieldError(act.error, "amount", t)} />
                  <SelectField label={t("ev.currency")} value={p.currency_id} onChange={(v) => setPrices((a) => a.map((y, j) => (j === i ? { ...y, currency_id: v } : y)))}>
                    {(currencies.data ?? []).map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.code} · {localName(c, locale)}
                      </option>
                    ))}
                  </SelectField>
                  <Field label={t("ev.noteFa")} lang="fa" dir="rtl" value={p.note_fa} maxLength={300} onChange={(x) => setPrices((a) => a.map((y, j) => (j === i ? { ...y, note_fa: x.target.value } : y)))} />
                  <Field label={t("ev.noteEn")} lang="en" dir="ltr" value={p.note_en} maxLength={300} onChange={(x) => setPrices((a) => a.map((y, j) => (j === i ? { ...y, note_en: x.target.value } : y)))} />
                </div>
                <Button size="sm" variant="ghost" onClick={() => setPrices((a) => a.filter((_, j) => j !== i))}>
                  {t("common.remove")}
                </Button>
              </div>
            ))}
            <div className="hk-row">
              <Button size="sm" variant="secondary" icon="plus" disabled={!currencies.data?.length} onClick={() => setPrices((a) => [...a, blank()])}>
                {t("ev.addPrice")}
              </Button>
            </div>
          </>
        ) : null}
        <div className="hk-row">
          <Button busy={act.busy} onClick={() => void act.run(async () => setE(await api.put<OwnedEvent>(`/me/events/${e.id}/prices${scope}`, { is_free: free, items: free ? [] : prices.filter((p) => p.amount !== "") })), t("owner.saved"))}>
            {t("common.save")}
          </Button>
        </div>
      </section>
      <section className="hk-panel">
        <h2>{t("ev.links")}</h2>
        <p className="hk-panel-desc">{t("ev.linksHelp")}</p>
        {links.map((l, i) => (
          <div key={i} className="hk-service-edit">
            <div className="hk-grid-2">
              <Field label={t("ev.linkUrl")} type="url" placeholder="https://" dir="ltr" value={l.url} maxLength={500} onChange={(x) => setLinks((a) => a.map((y, j) => (j === i ? { ...y, url: x.target.value } : y)))} error={fieldError(act.error, "url", t)} />
              <Field label={t("ev.linkLabelFa")} lang="fa" dir="rtl" value={l.label_fa} maxLength={120} onChange={(x) => setLinks((a) => a.map((y, j) => (j === i ? { ...y, label_fa: x.target.value } : y)))} />
              <Field label={t("ev.linkLabelEn")} lang="en" dir="ltr" value={l.label_en} maxLength={120} onChange={(x) => setLinks((a) => a.map((y, j) => (j === i ? { ...y, label_en: x.target.value } : y)))} />
            </div>
            <Button size="sm" variant="ghost" onClick={() => setLinks((a) => a.filter((_, j) => j !== i))}>
              {t("common.remove")}
            </Button>
          </div>
        ))}
        <div className="hk-row">
          <Button size="sm" variant="secondary" icon="plus" onClick={() => setLinks((a) => [...a, { label_fa: "", label_en: "", url: "" }])}>
            {t("ev.addLink")}
          </Button>
        </div>
        <div className="hk-row">
          <Button busy={act.busy} onClick={() => void act.run(async () => setE(await api.put<OwnedEvent>(`/me/events/${e.id}/links${scope}`, { items: links.filter((l) => l.url.trim()) })), t("owner.saved"))}>
            {t("common.save")}
          </Button>
        </div>
      </section>
      <SeriesScope e={e} value={series} onChange={setSeries} />
      <section className="hk-panel">
        <div className="hk-row">
          <h2>{t("org.nativeTicketing")}</h2>
        </div>
        <p className="hk-muted">{t("org.nativeTicketingBody")}</p>
        <div className="hk-row">
          <SellingLink id={e.id} />
        </div>
      </section>
    </>
  );
}

/* ---------- media ---------- */

function MediaTab({ e, setE }: Ctx) {
  const { t, locale } = useI18n();
  const [picking, setPicking] = useState<"cover" | "gallery" | null>(null);
  const act = useAction();
  const current = { cover_id: e.cover?.id ?? null, gallery: e.gallery.map((g) => g.id) };
  const save = (body: typeof current) => act.run(async () => setE(await api.put<OwnedEvent>(`/me/events/${e.id}/media`, body)), t("owner.saved"));
  const alt = (m: { alt_en: string; alt_fa: string }) => (locale === "fa" ? m.alt_fa || m.alt_en : m.alt_en || m.alt_fa);
  return (
    <>
      <p className="hk-muted">{t("owner.mediaHelp")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <section className="hk-panel">
        <h2>{t("ev.cover")}</h2>
        <div style={{ maxWidth: 280 }}>
          <ArchImage tone="brand" height={320} src={e.cover?.url} alt={e.cover ? alt(e.cover) : ""} />
        </div>
        <div className="hk-row">
          <Button size="sm" variant="secondary" onClick={() => setPicking("cover")}>
            {e.cover ? t("owner.change") : t("owner.choose")}
          </Button>
          {e.cover ? (
            <Button size="sm" variant="ghost" onClick={() => void save({ ...current, cover_id: null })}>
              {t("common.remove")}
            </Button>
          ) : null}
        </div>
      </section>
      <section className="hk-panel">
        <h2>{t("biz.gallery")}</h2>
        {e.gallery.length ? (
          <div className="hk-gallery">
            {e.gallery.map((m) => (
              <div key={m.id} className="hk-form" style={{ gap: 6 }}>
                <ArchImage tone="brand" height={140} src={m.url} alt={alt(m)} />
                {m.status && m.status !== "published" ? <StatusBadge status={m.status} /> : null}
                <Button size="sm" variant="ghost" onClick={() => void save({ ...current, gallery: current.gallery.filter((x) => x !== m.id) })}>
                  {t("common.remove")}
                </Button>
              </div>
            ))}
          </div>
        ) : (
          <p className="hk-muted">{t("owner.noGallery")}</p>
        )}
        <div className="hk-row">
          <Button size="sm" variant="secondary" icon="plus" onClick={() => setPicking("gallery")}>
            {t("owner.chooseGallery")}
          </Button>
          <Link className="hk-textlink hk-small" href={`/${locale}/account/media`}>
            {t("owner.altHint")}
          </Link>
        </div>
      </section>
      {picking ? (
        <MediaPicker
          open
          kind="image"
          multiple={picking === "gallery"}
          title={picking === "cover" ? t("ev.cover") : t("owner.chooseGallery")}
          initial={picking === "gallery" ? current.gallery : []}
          onClose={() => setPicking(null)}
          onPick={(files: Media[]) => {
            const ids = files.map((f) => f.id);
            void save(picking === "cover" ? { ...current, cover_id: ids[0] ?? null } : { ...current, gallery: ids });
            setPicking(null);
          }}
        />
      ) : null}
    </>
  );
}

/* ---------- collections ---------- */

function Collections({ e }: Ctx) {
  const { t, locale } = useI18n();
  const data = useData<{ items: EventCollection[] }>(`/me/events/${e.id}/collections`);
  const [chosen, setChosen] = useState<string[] | null>(null);
  const act = useAction();
  const items = data.data?.items ?? [];
  const tagged = chosen ?? items.filter((c) => c.source === "organizer" && (c.state === "pending" || c.state === "approved")).map((c) => c.id);
  return (
    <section className="hk-panel">
      <h2>{t("ev.collections")}</h2>
      <p className="hk-panel-desc">{t("ev.collectionsHelp")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {data.loading && !data.data ? <Loading rows={2} /> : null}
      {data.data && !items.length ? <p className="hk-muted">{t("ev.noCollections")}</p> : null}
      <ul className="hk-team">
        {items.map((c) => {
          const locked = c.source === "admin" || c.state === "excluded" || c.state === "pinned";
          return (
            <li key={c.id}>
              <span>
                {c.accept_tags && !locked ? (
                  <Check label={localName(c, locale)} checked={tagged.includes(c.id)} disabled={!c.fits} onChange={(v) => setChosen(v ? [...tagged, c.id] : tagged.filter((x) => x !== c.id))} hint={!c.fits ? t("ev.collectionOutside") : undefined} />
                ) : (
                  <b>{localName(c, locale)}</b>
                )}
              </span>
              {c.rule && !c.state ? <Badge tone="zafaran">{t("ev.collectionAuto")}</Badge> : null}
              {c.state ? <Badge tone={c.state === "excluded" ? "neutral" : c.state === "pending" ? "zafaran" : "firuzeh"} dot>{t(`ev.collectionState.${c.state}`)}</Badge> : null}
            </li>
          );
        })}
      </ul>
      {items.some((c) => c.accept_tags) ? (
        <div className="hk-row">
          <Button busy={act.busy} onClick={() => void act.run(async () => (await api.put(`/me/events/${e.id}/collections`, { ids: tagged }), setChosen(null), await data.reload()), t("owner.saved"))}>
            {t("common.save")}
          </Button>
        </div>
      ) : null}
    </section>
  );
}

/* ---------- statistics, promotion ---------- */

function Stats({ e }: Ctx) {
  const { t, number } = useI18n();
  const stats = useData<EventStats>(`/me/events/${e.id}/stats?days=30`);
  const s = stats.data;
  const bars = (k: "views" | "saves" | "shares" | "ticket_clicks") => (s ? s.series.slice(-14).map((x) => x[k]) : []);
  return (
    <>
      {stats.error ? <Alert tone="danger">{errorText(stats.error, t)}</Alert> : null}
      <div className="hk-stats">
        <StatCard label={t("org.stat.eventViews")} icon="eye" value={s ? number(s.totals.views) : "…"} bars={bars("views")} />
        <StatCard label={t("org.stat.saves")} icon="heart" value={s ? number(s.totals.saved_now) : "…"} bars={bars("saves")} tone="zafaran" />
        <StatCard label={t("org.stat.shares")} icon="share" value={s ? number(s.totals.shares) : "…"} bars={bars("shares")} tone="lajvard" />
        <StatCard label={t("org.stat.ticketClicks")} icon="ticket" value={s ? number(s.totals.ticket_clicks) : "…"} bars={bars("ticket_clicks")} tone="firuzeh" />
      </div>
      <p className="hk-muted hk-small">{t("org.statsNote")}</p>
    </>
  );
}

function Promotion({ e }: { e: OwnedEvent }) {
  return <PromotionPanel eventId={e.id} canBuy={e.role === "owner"} />;
}

/* ---------- the frame ---------- */

export const EVENT_TABS = ["details", "schedule", "venue", "performers", "tickets", "selling", "attendees", "checkin", "media", "collections", "stats", "promotion"] as const;
export type EventTab = (typeof EVENT_TABS)[number];
const TAB_ICON: Record<EventTab, Parameters<typeof Icon>[0]["name"]> = {
  details: "edit",
  schedule: "calendar",
  venue: "pin",
  performers: "music",
  tickets: "ticket",
  selling: "chart",
  attendees: "user",
  checkin: "qr",
  media: "sparkle",
  collections: "star",
  stats: "chart",
  promotion: "sparkle",
};

export function EventEditor({ id, tab }: { id: string; tab: EventTab }) {
  const { t, locale } = useI18n();
  const reasonText = useReasonText();
  const router = useRouter();
  const data = useData<OwnedEvent>(`/me/events/${id}`);
  const act = useAction();
  const [e, setE] = useState<OwnedEvent | null>(null);
  const [dup, setDup] = useState(false);
  const [dupStart, setDupStart] = useState({ date: "", time: "" });
  const [archiving, setArchiving] = useState(false);
  useEffect(() => setE(data.data), [data.data]);
  if (data.error) return <Alert tone="danger">{errorText(data.error, t)}</Alert>;
  if (!e) return <Loading rows={4} />;
  const ctx: Ctx = { e, setE, reload: async () => void (await data.reload()) };
  const base = `/${locale}/account/events/${e.id}`;
  const canSubmit = ["draft", "rejected"].includes(e.status);
  return (
    <>
      <Link className="hk-textlink hk-small" href={`/${locale}/account/organizers/${e.organizer.id}/events`}>
        <bdi>{e.organizer.name}</bdi>
      </Link>
      <div className="hk-owner-head">
        <div className="hk-row" style={{ gap: 14 }}>
          {e.cover ? (
            <span className="hk-owner-logo">
              <ArchImage tone="brand" height={64} src={e.cover.url} alt="" />
            </span>
          ) : (
            <span className="hk-arch hk-tone-brand hk-result-arch" aria-hidden="true">
              <Icon name="calendar" size={24} />
            </span>
          )}
          <div>
            <span className="hk-shead-eyebrow">{t("ev.editorTitle")}</span>
            <h1 className="hk-shead-title">
              <bdi>{e.title}</bdi>
            </h1>
            <div className="hk-badges">
              <StatusBadge status={e.status} />
              <ScheduleBadge status={e.schedule_status} past={e.phase === "past"} />
              {e.series_id ? <Badge tone="neutral">{t("org.inSeries")}</Badge> : null}
            </div>
          </div>
        </div>
        <div className="hk-row">
          {e.public ? (
            <ButtonLink href={`/${locale}/events/${e.slug}`} variant="secondary" icon="eye">
              {t("owner.viewPage")}
            </ButtonLink>
          ) : null}
          <Button variant="secondary" icon="plus" onClick={() => setDup(true)}>
            {t("ev.duplicate")}
          </Button>
          {canSubmit ? (
            <Button busy={act.busy} onClick={() => void act.run(async () => setE(await api.post<OwnedEvent>(`/me/events/${e.id}/submit`)))}>
              {e.needs_approval || e.status === "rejected" ? t("owner.submit") : t("owner.publish")}
            </Button>
          ) : null}
        </div>
      </div>
      {act.error ? (
        <Alert tone="danger">
          {errorText(act.error, t)}
          {missingText(act.error, t, "ev.part")}
        </Alert>
      ) : null}
      {e.status === "draft" && e.missing.length ? <Alert tone="info">{t("ev.missing", { parts: e.missing.map((m) => t(`ev.part.${m}`)).join(t("common.listSep")) })}</Alert> : null}
      {e.status === "draft" && !e.missing.length ? <Alert tone="info">{t("ev.draftNote")}</Alert> : null}
      {e.status === "pending" ? <Alert tone="info">{t("ev.pendingNote")}</Alert> : null}
      {e.status === "published" && !e.public ? <Alert tone="warn">{e.organizer_status !== "published" ? t("ev.organizerNotPublic") : t("ev.notPublic")}</Alert> : null}
      {e.status === "rejected" ? <Alert tone="warn">{t("owner.rejectedNote", { reason: e.status_reason ? reasonText(e.status_reason) : "", note: e.status_note })}</Alert> : null}
      {e.status === "suspended" ? <Alert tone="danger">{t("ev.suspendedNote")}</Alert> : null}
      {e.status === "rejected" || e.status === "suspended" ? <AppealButton subjectType="event" subjectId={e.id} /> : null}
      {e.phase === "past" ? <Alert tone="info">{t("ev.pastNote")}</Alert> : null}
      <nav className="hk-tabs hk-tabs-brand" aria-label={t("owner.sections")}>
        {EVENT_TABS.map((x) => (
          <Link key={x} href={x === "details" ? base : `${base}/${x}`} aria-current={tab === x ? "page" : undefined}>
            <Icon name={TAB_ICON[x]} size={16} />
            {t(`ev.tab.${x}`)}
          </Link>
        ))}
      </nav>
      {tab === "details" ? <Details {...ctx} /> : null}
      {tab === "schedule" ? <Schedule {...ctx} /> : null}
      {tab === "venue" ? <Venue {...ctx} /> : null}
      {tab === "performers" ? <Performers {...ctx} /> : null}
      {tab === "tickets" ? <Tickets {...ctx} /> : null}
      {tab === "selling" ? <SellingTab e={e} /> : null}
      {tab === "attendees" ? <AttendeesTab e={e} /> : null}
      {tab === "checkin" ? <CheckInTab e={e} /> : null}
      {tab === "media" ? <MediaTab {...ctx} /> : null}
      {tab === "collections" ? <Collections {...ctx} /> : null}
      {tab === "stats" ? <Stats {...ctx} /> : null}
      {tab === "promotion" ? <Promotion e={e} /> : null}
      {tab === "details" ? (
        <section className="hk-panel">
          <h2>{e.status === "archived" ? t("owner.restore") : t("ev.unpublish")}</h2>
          <p className="hk-panel-desc">{e.status === "archived" ? t("ev.restoreHelp") : t("ev.unpublishHelp")}</p>
          <div className="hk-row">
            {e.status === "archived" ? (
              <Button variant="ghost" busy={act.busy} onClick={() => void act.run(async () => setE(await api.post<OwnedEvent>(`/me/events/${e.id}/restore`)))}>
                {t("owner.restore")}
              </Button>
            ) : (
              <Button variant="ghost" onClick={() => setArchiving(true)}>
                {t("ev.unpublish")}
              </Button>
            )}
          </div>
        </section>
      ) : null}
      <ConfirmDialog
        open={archiving}
        title={t("ev.unpublishTitle")}
        confirm={t("ev.unpublish")}
        busy={act.busy}
        onCancel={() => setArchiving(false)}
        onConfirm={async () => {
          await act.run(async () => setE(await api.post<OwnedEvent>(`/me/events/${e.id}/archive`)));
          setArchiving(false);
        }}
      >
        <p>{t("ev.unpublishHelp")}</p>
      </ConfirmDialog>
      <FormDialog
        open={dup}
        title={t("ev.duplicate")}
        submit={t("ev.duplicate")}
        busy={act.busy}
        onClose={() => setDup(false)}
        onSubmit={() =>
          void act.run(async () => {
            const copy = await api.post<OwnedEvent>(`/me/events/${e.id}/duplicate`, dupStart.date ? { starts_local: join(dupStart.date, dupStart.time || split(e.starts_local).time) } : {});
            setDup(false);
            router.push(`/${locale}/account/events/${copy.id}`);
          })
        }
      >
        <p className="hk-muted">{t("ev.duplicateHelp")}</p>
        <WhenFields label={t("ev.newStart")} value={dupStart} onChange={setDupStart} />
      </FormDialog>
    </>
  );
}
