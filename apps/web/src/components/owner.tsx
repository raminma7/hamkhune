"use client";

import Link from "next/link";
import { DatePicker } from "./date-picker";
import { useEffect, useState } from "react";

import { useI18n } from "@/i18n/client";
import {
  api,
  type BusinessLocation,
  type BusinessStats,
  type CategoryNode,
  type Hours,
  type Media,
  type Offer,
  type OwnedBusiness,
  type PublicCityRow,
  type PublicCountry,
  type Review,
  type SpecialHours,
  type Team,
} from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { languageName, weekdayNames } from "@/lib/hours";
import { localName } from "@/lib/names";
import { useData } from "@/lib/use-data";

import { categoryIcon, ratingText } from "@/lib/biz";

import { ClosureBadge } from "./business";
import { Check, FormDialog, SelectField, StatusBadge, TextArea, useAction } from "./kit";
import { MediaPicker } from "./media-picker";
import { Alert, ConfirmDialog, Empty, Loading } from "./states";
import { ArchImage, Badge, Button, ButtonLink, Field, Icon, StatCard } from "./ui";
import { useReasonChoices, useReasonText } from "./moderation";
import { AppealButton } from "./appeals";

export const SOCIAL = ["instagram", "facebook", "telegram", "whatsapp", "linkedin", "x", "youtube", "tiktok"] as const;
export const COMMON_LANGS = ["fa", "en", "fr", "de", "es", "tr", "ar", "ku", "az", "hy", "sv", "nl", "it"];

type Ctx = { b: OwnedBusiness; reload: () => Promise<void>; setB: (b: OwnedBusiness) => void };

/* ---------- picking a city ---------- */

export function CityPicker({ value, onChange, error }: { value: string; onChange: (cityId: string) => void; error?: string }) {
  const { t, locale } = useI18n();
  const countries = useData<PublicCountry[]>("/geo/countries");
  const [country, setCountry] = useState("");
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

export function CategoryChecks({ value, onChange }: { value: string[]; onChange: (ids: string[]) => void }) {
  const { t, locale } = useI18n();
  const tree = useData<{ items: CategoryNode[] }>("/directory/categories");
  const toggle = (id: string, on: boolean) => onChange(on ? (value.length >= 5 ? value : [...value, id]) : value.filter((x) => x !== id));
  if (tree.loading && !tree.data) return <Loading rows={1} />;
  if (!tree.data?.items.length) return <p className="hk-muted">{t("owner.noCategories")}</p>;
  return (
    <fieldset className="hk-filter">
      <legend>{t("owner.categories")}</legend>
      <p className="hk-muted hk-small">{t("owner.categoriesHelp")}</p>
      {tree.data.items.map((c) => (
        <div key={c.id} className="hk-checks">
          <Check label={localName(c, locale)} checked={value.includes(c.id)} onChange={(v) => toggle(c.id, v)} />
          {c.children.map((x) => (
            <Check key={x.id} label={`${localName(c, locale)} › ${localName(x, locale)}`} checked={value.includes(x.id)} onChange={(v) => toggle(x.id, v)} />
          ))}
        </div>
      ))}
    </fieldset>
  );
}

export function LanguageChecks({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  const { t, locale } = useI18n();
  return (
    <fieldset className="hk-filter">
      <legend>{t("owner.languages")}</legend>
      <div className="hk-row" style={{ gap: 6 }}>
        {[...new Set([...COMMON_LANGS, ...value])].map((x) => (
          <button key={x} type="button" className={`hk-chip${value.includes(x) ? " is-on" : ""}`} aria-pressed={value.includes(x)} onClick={() => onChange(value.includes(x) ? value.filter((y) => y !== x) : [...value, x])}>
            <span>{languageName(x, locale)}</span>
          </button>
        ))}
      </div>
    </fieldset>
  );
}

/* ---------- overview ---------- */

export function Overview({ b }: Ctx) {
  const { t, locale, number } = useI18n();
  const stats = useData<BusinessStats>(`/me/businesses/${b.id}/stats?days=30`);
  const reviews = useData<{ items: Review[] }>(`/me/businesses/${b.id}/reviews?unanswered=true&size=3`);
  const bars = (k: "views" | "calls" | "website") => (stats.data?.series ?? []).slice(-7).map((x) => x[k]);
  const pct = b.completeness.percent;
  return (
    <>
      <div className="hk-owner-top">
        <div className="hk-panel hk-complete">
          <svg width={104} height={104} viewBox="0 0 36 36" role="img" aria-label={t("owner.complete", { n: number(pct) })}>
            <circle cx={18} cy={18} r={15.9} fill="none" stroke="var(--firuzeh-soft)" strokeWidth={4} />
            <circle cx={18} cy={18} r={15.9} fill="none" stroke="var(--firuzeh)" strokeWidth={4} strokeDasharray={`${pct} 100`} strokeLinecap="round" transform="rotate(-90 18 18)" />
            <text x={18} y={21.5} textAnchor="middle" fontSize={9} fontWeight={800} fill="var(--ink)">
              {t("owner.percent", { n: number(pct) })}
            </text>
          </svg>
          <div className="hk-form" style={{ gap: 8 }}>
            <b>{pct >= 100 ? t("owner.completeDone") : t("owner.completeTitle")}</b>
            {b.completeness.missing.length ? <span className="hk-muted hk-small">{t("owner.missing", { items: b.completeness.missing.map((m) => t(`owner.part.${m}`)).join(t("common.listSep")) })}</span> : null}
          </div>
        </div>
        <div className="hk-stats">
          <StatCard label={t("owner.stat.views")} icon="eye" value={stats.data ? number(stats.data.totals.views) : "…"} tone="firuzeh" bars={bars("views")} />
          <StatCard label={t("owner.stat.contacts")} icon="phone" value={stats.data ? number(stats.data.totals.calls + stats.data.totals.website + stats.data.totals.directions) : "…"} tone="lajvard" bars={bars("calls")} />
          <StatCard label={t("owner.stat.rating")} icon="star" value={b.rating.average != null ? ratingText(b.rating.average, locale) : t("owner.noRatingYet")} delta={t("owner.reviewsCount", { count: b.rating.count })} tone="zafaran" />
        </div>
      </div>
      <p className="hk-muted hk-small">{t("owner.statsNote")}</p>
      <section className="hk-panel">
        <div className="hk-row">
          <h2>{t("owner.unanswered")}</h2>
          <Link className="hk-textlink hk-row-end" href={`/${locale}/account/businesses/${b.id}/reviews`}>
            {t("owner.allReviews")}
          </Link>
        </div>
        {reviews.data?.items.length ? (
          reviews.data.items.map((r) => (
            <div key={r.id} className="hk-review">
              <b>
                <bdi>{r.author_name}</bdi> · {number(r.rating)}/{number(5)}
              </b>
              <p className="hk-ugc">{r.body}</p>
            </div>
          ))
        ) : (
          <p className="hk-muted">{t("owner.noUnanswered")}</p>
        )}
      </section>
    </>
  );
}

/* ---------- profile ---------- */

export function Profile({ b, setB }: Ctx) {
  const { t } = useI18n();
  const [f, setF] = useState({
    name: b.name,
    name_alt: b.name_alt,
    description_en: b.description_en,
    description_fa: b.description_fa,
    mode: b.mode,
    phone: b.phone,
    email: b.email,
    website: b.website,
    social: { ...b.social } as Record<string, string>,
    languages: b.languages,
  });
  const [cats, setCats] = useState(b.categories.map((c) => c.id));
  const [op, setOp] = useState({ status: b.operating_status as string, reopens_on: b.reopens_on ?? "" });
  const act = useAction();
  const save = async () => {
    await act.run(async () => {
      let x = await api.patch<OwnedBusiness>(`/me/businesses/${b.id}`, f);
      x = await api.put<OwnedBusiness>(`/me/businesses/${b.id}/categories`, { ids: cats });
      if (op.status !== b.operating_status || (op.reopens_on || null) !== b.reopens_on) {
        x = await api.put<OwnedBusiness>(`/me/businesses/${b.id}/operating`, { status: op.status, reopens_on: op.reopens_on || null });
      }
      setB(x);
    }, t("owner.saved"));
  };
  const set = (k: keyof typeof f, v: unknown) => setF((x) => ({ ...x, [k]: v }));
  return (
    <form
      className="hk-form"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
      noValidate
    >
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <section className="hk-panel">
        <h2>{t("owner.identity")}</h2>
        <div className="hk-grid-2">
          <Field label={t("owner.name")} help={t("owner.nameHelp")} value={f.name} maxLength={150} onChange={(e) => set("name", e.target.value)} error={fieldError(act.error, "name", t)} />
          <Field label={t("owner.nameAlt")} help={t("owner.nameAltHelp")} value={f.name_alt} maxLength={150} onChange={(e) => set("name_alt", e.target.value)} />
        </div>
        <TextArea label={t("owner.descFa")} value={f.description_fa} onChange={(v) => set("description_fa", v)} maxLength={5000} lang="fa" dir="rtl" />
        <TextArea label={t("owner.descEn")} value={f.description_en} onChange={(v) => set("description_en", v)} maxLength={5000} lang="en" dir="ltr" />
        <SelectField label={t("owner.mode")} value={f.mode} onChange={(v) => set("mode", v)}>
          {["physical", "online", "hybrid"].map((m) => (
            <option key={m} value={m}>
              {t(`biz.mode.${m}`)}
            </option>
          ))}
        </SelectField>
        <CategoryChecks value={cats} onChange={setCats} />
        <LanguageChecks value={f.languages} onChange={(v) => set("languages", v)} />
      </section>
      <section className="hk-panel">
        <h2>{t("biz.contact")}</h2>
        <div className="hk-grid-2">
          <Field label={t("biz.phone")} help={t("owner.phoneHelp")} value={f.phone} dir="ltr" inputMode="tel" maxLength={32} onChange={(e) => set("phone", e.target.value)} error={fieldError(act.error, "phone", t)} />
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
        <h2>{t("owner.operating")}</h2>
        <div className="hk-grid-2">
          <SelectField label={t("owner.operatingStatus")} value={op.status} onChange={(v) => setOp((x) => ({ ...x, status: v }))}>
            {["open", "temporarily_closed", ...(b.role !== "manager" ? ["permanently_closed"] : [])].map((s) => (
              <option key={s} value={s}>
                {t(`biz.operating.${s}`)}
              </option>
            ))}
          </SelectField>
          {op.status === "temporarily_closed" ? <DatePicker label={t("owner.reopensOn")} value={op.reopens_on ?? ""} onChange={(v) => setOp((x) => ({ ...x, reopens_on: v }))} /> : null}
        </div>
        {op.status === "permanently_closed" ? <Alert tone="warn">{t("owner.permanentNote")}</Alert> : null}
      </section>
      <div className="hk-row">
        <Button type="submit" busy={act.busy}>
          {t("common.save")}
        </Button>
      </div>
    </form>
  );
}

/* ---------- services and service areas ---------- */

type ServiceDraft = { name_en: string; name_fa: string; description_en: string; description_fa: string };

export function Services({ b, setB }: Ctx) {
  const { t } = useI18n();
  const [items, setItems] = useState<ServiceDraft[]>(b.services.map((s) => ({ name_en: s.name_en, name_fa: s.name_fa, description_en: s.description_en, description_fa: s.description_fa })));
  const [areas, setAreas] = useState<string[]>(b.service_areas.map((a) => a.id));
  const [areaNames, setAreaNames] = useState(b.service_areas);
  const [pick, setPick] = useState("");
  const act = useAction();
  const upd = (i: number, k: keyof ServiceDraft, v: string) => setItems((xs) => xs.map((x, j) => (j === i ? { ...x, [k]: v } : x)));
  const save = () =>
    act.run(async () => {
      await api.put(`/me/businesses/${b.id}/services`, { items: items.filter((x) => x.name_en.trim() || x.name_fa.trim()) });
      const x = await api.put<OwnedBusiness>(`/me/businesses/${b.id}/service-areas`, { ids: areas });
      setB(x);
      setAreaNames(x.service_areas);
    }, t("owner.saved"));
  return (
    <div className="hk-form">
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <section className="hk-panel">
        <h2>{t("biz.services")}</h2>
        <p className="hk-panel-desc">{t("owner.servicesHelp")}</p>
        {items.map((s, i) => (
          <div key={i} className="hk-service-edit">
            <div className="hk-grid-2">
              <Field label={t("owner.serviceFa")} lang="fa" dir="rtl" value={s.name_fa} maxLength={150} onChange={(e) => upd(i, "name_fa", e.target.value)} />
              <Field label={t("owner.serviceEn")} lang="en" dir="ltr" value={s.name_en} maxLength={150} onChange={(e) => upd(i, "name_en", e.target.value)} />
              <Field label={t("owner.serviceDescFa")} lang="fa" dir="rtl" value={s.description_fa} maxLength={1000} onChange={(e) => upd(i, "description_fa", e.target.value)} />
              <Field label={t("owner.serviceDescEn")} lang="en" dir="ltr" value={s.description_en} maxLength={1000} onChange={(e) => upd(i, "description_en", e.target.value)} />
            </div>
            <Button variant="ghost" size="sm" icon="x" onClick={() => setItems((xs) => xs.filter((_, j) => j !== i))}>
              {t("common.remove")}
            </Button>
          </div>
        ))}
        <div className="hk-row">
          <Button variant="secondary" size="sm" icon="plus" onClick={() => setItems((xs) => [...xs, { name_en: "", name_fa: "", description_en: "", description_fa: "" }])}>
            {t("owner.addService")}
          </Button>
        </div>
      </section>
      <section className="hk-panel">
        <h2>{t("biz.serviceAreas")}</h2>
        <p className="hk-panel-desc">{t("owner.areasHelp")}</p>
        <div className="hk-row">
          {areas.map((id) => {
            const a = areaNames.find((x) => x.id === id);
            return (
              <button key={id} type="button" className="hk-chip is-on" aria-pressed onClick={() => setAreas((xs) => xs.filter((x) => x !== id))}>
                <span>{a ? <AreaName a={a} /> : id.slice(0, 6)}</span>
                <Icon name="x" size={14} />
              </button>
            );
          })}
        </div>
        <CityPicker value={pick} onChange={(id) => (setPick(id), id && !areas.includes(id) ? (setAreas((xs) => [...xs, id]), setAreaNames((n) => [...n, { id, name_en: "", name_fa: "", country_code: "" }])) : null)} />
      </section>
      <div className="hk-row">
        <Button busy={act.busy} onClick={() => void save()}>
          {t("common.save")}
        </Button>
      </div>
    </div>
  );
}

function AreaName({ a }: { a: { name_en: string; name_fa: string } }) {
  const { locale, t } = useI18n();
  return <>{localName(a, locale) || t("owner.newArea")}</>;
}

/* ---------- locations and hours ---------- */

type LocDraft = { id?: string; city_id: string; label_en: string; label_fa: string; address: string; postal_code: string; latitude: string; longitude: string; phone: string; is_primary: boolean };

function locDraft(l?: BusinessLocation): LocDraft {
  return {
    id: l?.id,
    city_id: l?.city.id ?? "",
    label_en: l?.label_en ?? "",
    label_fa: l?.label_fa ?? "",
    address: l?.address ?? "",
    postal_code: l?.postal_code ?? "",
    latitude: l?.latitude != null ? String(l.latitude) : "",
    longitude: l?.longitude != null ? String(l.longitude) : "",
    phone: l?.phone ?? "",
    is_primary: l?.is_primary ?? false,
  };
}

export function Locations({ b, setB }: Ctx) {
  const { t, locale } = useI18n();
  const [edit, setEdit] = useState<LocDraft | null>(null);
  const [hours, setHours] = useState<BusinessLocation | null>(null);
  const [del, setDel] = useState<BusinessLocation | null>(null);
  const act = useAction();
  const dialog = useAction();
  const saveLoc = async () => {
    if (!edit) return;
    const body = { ...edit, latitude: edit.latitude ? Number(edit.latitude) : null, longitude: edit.longitude ? Number(edit.longitude) : null };
    delete (body as { id?: string }).id;
    const ok = await dialog.run(async () => setB(edit.id ? await api.put<OwnedBusiness>(`/me/businesses/${b.id}/locations/${edit.id}`, body) : await api.post<OwnedBusiness>(`/me/businesses/${b.id}/locations`, body)));
    if (ok) {
      setEdit(null);
      act.setNotice(t("owner.saved"));
    }
  };
  return (
    <>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {!b.locations.length ? <Empty title={t("owner.noLocations")} tone="firuzeh" /> : null}
      {b.locations.map((l) => (
        <section key={l.id} className="hk-panel">
          <div className="hk-row">
            <h2>{(locale === "fa" ? l.label_fa || l.label_en : l.label_en || l.label_fa) || localName(l.city, locale)}</h2>
            {l.is_primary ? <Badge tone="firuzeh">{t("owner.primary")}</Badge> : null}
          </div>
          <p>
            <bdi>{[l.address, l.postal_code].filter(Boolean).join(", ")}</bdi>
            {l.address ? t("common.listSep") : ""}
            {localName(l.city, locale)}
          </p>
          <p className="hk-muted hk-small">{l.hours.length ? t("owner.hoursSet", { count: l.hours.length }) : t("owner.noHoursYet")}</p>
          <div className="hk-row">
            <Button size="sm" variant="secondary" icon="edit" onClick={() => setEdit(locDraft(l))}>
              {t("common.edit")}
            </Button>
            <Button size="sm" variant="secondary" icon="clock" onClick={() => setHours(l)}>
              {t("owner.editHours")}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setDel(l)}>
              {t("common.delete")}
            </Button>
          </div>
        </section>
      ))}
      <div className="hk-row">
        <Button icon="plus" variant="secondary" onClick={() => setEdit(locDraft())}>
          {t("owner.addLocation")}
        </Button>
      </div>
      <FormDialog open={!!edit} title={edit?.id ? t("owner.editLocation") : t("owner.addLocation")} submit={t("common.save")} busy={dialog.busy} onClose={() => (setEdit(null), dialog.setError(null))} onSubmit={() => void saveLoc()}>
        {dialog.error ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        {edit ? (
          <>
            {edit.id ? <p className="hk-muted hk-small">{t("owner.cityAgain")}</p> : null}
            <CityPicker value={edit.city_id} onChange={(v) => setEdit({ ...edit, city_id: v })} error={fieldError(dialog.error, "city_id", t)} />
            <div className="hk-grid-2">
              <Field label={t("owner.address")} dir="auto" value={edit.address} maxLength={300} onChange={(e) => setEdit({ ...edit, address: e.target.value })} />
              <Field label={t("owner.postalCode")} dir="ltr" value={edit.postal_code} maxLength={20} onChange={(e) => setEdit({ ...edit, postal_code: e.target.value })} />
              <Field label={t("owner.labelFa")} lang="fa" dir="rtl" value={edit.label_fa} maxLength={120} onChange={(e) => setEdit({ ...edit, label_fa: e.target.value })} />
              <Field label={t("owner.labelEn")} lang="en" dir="ltr" value={edit.label_en} maxLength={120} onChange={(e) => setEdit({ ...edit, label_en: e.target.value })} />
              <Field label={t("owner.latitude")} dir="ltr" inputMode="decimal" value={edit.latitude} onChange={(e) => setEdit({ ...edit, latitude: e.target.value })} />
              <Field label={t("owner.longitude")} dir="ltr" inputMode="decimal" value={edit.longitude} onChange={(e) => setEdit({ ...edit, longitude: e.target.value })} />
              <Field label={t("owner.locationPhone")} dir="ltr" value={edit.phone} maxLength={32} onChange={(e) => setEdit({ ...edit, phone: e.target.value })} />
            </div>
            <p className="hk-muted hk-small">{t("owner.coordsHelp")}</p>
            <Check label={t("owner.makePrimary")} checked={edit.is_primary} onChange={(v) => setEdit({ ...edit, is_primary: v })} />
          </>
        ) : null}
      </FormDialog>
      {hours ? <HoursDialog b={b} loc={hours} onClose={() => setHours(null)} onSaved={(x) => (setB(x), setHours(null), act.setNotice(t("owner.saved")))} /> : null}
      <ConfirmDialog
        open={!!del}
        title={t("owner.deleteLocation")}
        confirm={t("common.delete")}
        busy={act.busy}
        onCancel={() => setDel(null)}
        onConfirm={async () => {
          if (!del) return;
          await act.run(async () => setB(await api.del<OwnedBusiness>(`/me/businesses/${b.id}/locations/${del.id}`)), t("owner.saved"));
          setDel(null);
        }}
      />
    </>
  );
}

function HoursDialog({ b, loc, onClose, onSaved }: { b: OwnedBusiness; loc: BusinessLocation; onClose: () => void; onSaved: (b: OwnedBusiness) => void }) {
  const { t, locale } = useI18n();
  const names = weekdayNames(locale);
  const [weekly, setWeekly] = useState<Hours[]>(loc.hours);
  const [special, setSpecial] = useState<SpecialHours[]>(loc.special_hours);
  const act = useAction();
  const add = (d: number) => setWeekly((w) => [...w, { weekday: d, opens: "09:00", closes: "17:00" }]);
  return (
    <FormDialog
      open
      title={t("owner.editHours")}
      submit={t("common.save")}
      busy={act.busy}
      onClose={onClose}
      onSubmit={() => void act.run(async () => onSaved(await api.put<OwnedBusiness>(`/me/businesses/${b.id}/locations/${loc.id}/hours`, { weekly, special })))}
    >
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <p className="hk-muted hk-small">{t("owner.hoursHelp", { zone: loc.timezone })}</p>
      <div className="hk-hours-edit">
        {names.map((n, d) => (
          <div key={d} className="hk-hours-day">
            <b>{n}</b>
            {weekly
              .map((h, i) => ({ h, i }))
              .filter(({ h }) => h.weekday === d)
              .map(({ h, i }) => (
                <span key={i} className="hk-row" style={{ gap: 6 }}>
                  <input className="hk-select" type="time" aria-label={t("owner.opens")} value={h.opens} onChange={(e) => setWeekly((w) => w.map((x, j) => (j === i ? { ...x, opens: e.target.value } : x)))} />
                  <span>–</span>
                  <input className="hk-select" type="time" aria-label={t("owner.closes")} value={h.closes} onChange={(e) => setWeekly((w) => w.map((x, j) => (j === i ? { ...x, closes: e.target.value } : x)))} />
                  <Button variant="ghost" size="sm" icon="x" aria-label={t("common.remove")} onClick={() => setWeekly((w) => w.filter((_, j) => j !== i))} />
                </span>
              ))}
            <Button variant="ghost" size="sm" icon="plus" onClick={() => add(d)}>
              {weekly.some((h) => h.weekday === d) ? t("owner.addInterval") : t("owner.openThisDay")}
            </Button>
          </div>
        ))}
      </div>
      <h3>{t("owner.specialHours")}</h3>
      <p className="hk-muted hk-small">{t("owner.specialHelp")}</p>
      {special.map((s, i) => (
        <div key={i} className="hk-panel hk-special-edit">
          <div className="hk-grid-2">
            <DatePicker label={t("owner.date")} value={s.day} clearable={false} onChange={(v) => setSpecial((x) => x.map((y, j) => (j === i ? { ...y, day: v } : y)))} />
            <Check label={t("biz.closed")} checked={s.closed} onChange={(v) => setSpecial((x) => x.map((y, j) => (j === i ? { ...y, closed: v, opens: v ? null : "10:00", closes: v ? null : "14:00" } : y)))} />
            {!s.closed ? (
              <>
                <Field type="time" label={t("owner.opens")} value={s.opens ?? ""} onChange={(e) => setSpecial((x) => x.map((y, j) => (j === i ? { ...y, opens: e.target.value } : y)))} />
                <Field type="time" label={t("owner.closes")} value={s.closes ?? ""} onChange={(e) => setSpecial((x) => x.map((y, j) => (j === i ? { ...y, closes: e.target.value } : y)))} />
              </>
            ) : null}
            <Field label={t("owner.noteFa")} lang="fa" dir="rtl" value={s.note_fa} maxLength={200} onChange={(e) => setSpecial((x) => x.map((y, j) => (j === i ? { ...y, note_fa: e.target.value } : y)))} />
            <Field label={t("owner.noteEn")} lang="en" dir="ltr" value={s.note_en} maxLength={200} onChange={(e) => setSpecial((x) => x.map((y, j) => (j === i ? { ...y, note_en: e.target.value } : y)))} />
          </div>
          <Button variant="ghost" size="sm" icon="x" onClick={() => setSpecial((x) => x.filter((_, j) => j !== i))}>
            {t("common.remove")}
          </Button>
        </div>
      ))}
      <div className="hk-row">
        <Button variant="secondary" size="sm" icon="plus" onClick={() => setSpecial((x) => [...x, { day: new Date().toISOString().slice(0, 10), closed: true, opens: null, closes: null, note_en: "", note_fa: "" }])}>
          {t("owner.addSpecial")}
        </Button>
      </div>
    </FormDialog>
  );
}

/* ---------- media ---------- */

export function MediaSection({ b, setB }: Ctx) {
  const { t, locale } = useI18n();
  const [picking, setPicking] = useState<"logo" | "cover" | "gallery" | null>(null);
  const act = useAction();
  const save = (body: { logo_id: string | null; cover_id: string | null; gallery: string[] }) => act.run(async () => setB(await api.put<OwnedBusiness>(`/me/businesses/${b.id}/media`, body)), t("owner.saved"));
  const current = { logo_id: b.logo?.id ?? null, cover_id: b.cover?.id ?? null, gallery: b.gallery.map((g) => g.id) };
  const alt = (m: { alt_en: string; alt_fa: string }) => (locale === "fa" ? m.alt_fa || m.alt_en : m.alt_en || m.alt_fa);
  const onPick = (files: Media[]) => {
    const ids = files.map((f) => f.id);
    if (picking === "logo") void save({ ...current, logo_id: ids[0] ?? null });
    if (picking === "cover") void save({ ...current, cover_id: ids[0] ?? null });
    if (picking === "gallery") void save({ ...current, gallery: ids });
    setPicking(null);
  };
  return (
    <>
      <p className="hk-muted">{t("owner.mediaHelp")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <div className="hk-grid-2">
        {(["logo", "cover"] as const).map((k) => {
          const m = k === "logo" ? b.logo : b.cover;
          return (
            <section key={k} className="hk-panel">
              <h2>{t(`owner.${k}`)}</h2>
              <ArchImage tone="firuzeh" height={k === "logo" ? 140 : 180} src={m?.url} alt={m ? alt(m) : ""} />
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
      <section className="hk-panel">
        <h2>{t("biz.gallery")}</h2>
        {b.gallery.length ? (
          <div className="hk-gallery">
            {b.gallery.map((m) => (
              <div key={m.id} className="hk-form" style={{ gap: 6 }}>
                <ArchImage tone="firuzeh" height={140} src={m.url} alt={alt(m)} />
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
        <MediaPicker open kind="image" multiple={picking === "gallery"} title={t(`owner.${picking === "gallery" ? "chooseGallery" : picking}`)} initial={picking === "gallery" ? current.gallery : []} onClose={() => setPicking(null)} onPick={onPick} />
      ) : null}
    </>
  );
}

/* ---------- team and transfer ---------- */

export function TeamSection({ b, reload }: Ctx) {
  const { t, date } = useI18n();
  const team = useData<Team>(`/me/businesses/${b.id}/team`);
  const [email, setEmail] = useState("");
  const [tEmail, setTEmail] = useState("");
  const [keep, setKeep] = useState(true);
  const [removing, setRemoving] = useState<Team["members"][number] | null>(null);
  const act = useAction();
  const owner = b.role === "owner";
  return (
    <>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <section className="hk-panel">
        <h2>{t("owner.team")}</h2>
        <p className="hk-panel-desc">{t("owner.teamHelp")}</p>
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
              <Badge tone={m.role === "owner" ? "firuzeh" : "neutral"}>{t(`owner.role.${m.role}`)}</Badge>
              {m.role === "manager" && (owner || b.role === "admin") ? (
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
              <Button size="sm" variant="ghost" onClick={() => void act.run(async () => (await api.del(`/me/businesses/${b.id}/team/invites/${i.id}`), await team.reload()), t("owner.inviteCancelled"))}>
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
              const ok = await act.run(() => api.post(`/me/businesses/${b.id}/team/invites`, { email }), t("owner.inviteSent"));
              if (ok) {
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
        ) : b.role === "manager" ? (
          <Button variant="ghost" onClick={() => setRemoving({ user_id: "me", name: "", email: "", role: "manager", since: "" })}>
            {t("owner.leave")}
          </Button>
        ) : null}
      </section>
      {owner ? (
        <section className="hk-panel">
          <h2>{t("owner.transfer")}</h2>
          <p className="hk-panel-desc">{t("owner.transferHelp")}</p>
          {b.transfer ? (
            <>
              <Alert tone="info">{t("owner.transferPending", { email: b.transfer.to_email ?? "", date: date(b.transfer.expires_at) })}</Alert>
              <div className="hk-row">
                <Button variant="ghost" onClick={() => void act.run(async () => (await api.del(`/me/businesses/${b.id}/transfer`), await reload()), t("owner.transferCancelled"))}>
                  {t("owner.cancelTransfer")}
                </Button>
              </div>
            </>
          ) : (
            <form
              className="hk-form"
              onSubmit={async (e) => {
                e.preventDefault();
                const ok = await act.run(() => api.post(`/me/businesses/${b.id}/transfer`, { email: tEmail, keep_as_manager: keep }), t("owner.transferSent"));
                if (ok) {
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
        title={removing?.user_id === "me" ? t("owner.leaveTitle") : t("owner.removeTitle", { name: removing?.name ?? "" })}
        confirm={removing?.user_id === "me" ? t("owner.leave") : t("owner.remove")}
        busy={act.busy}
        onCancel={() => setRemoving(null)}
        onConfirm={async () => {
          if (!removing) return;
          if (removing.user_id === "me") {
            const me = await api.get<{ id: string }>("/me");
            const ok = await act.run(() => api.del(`/me/businesses/${b.id}/team/${me.id}`));
            if (ok) window.location.assign(window.location.pathname.split("/account/")[0] + "/account/businesses");
          } else {
            await act.run(async () => (await api.del(`/me/businesses/${b.id}/team/${removing.user_id}`), await team.reload()), t("owner.removed"));
          }
          setRemoving(null);
        }}
      />
    </>
  );
}

/* ---------- reviews (answer and report; never delete) ---------- */

export function ReviewsOwner({ b }: Ctx) {
  const reportChoices = useReasonChoices("report", "review");
  const { t, date, number } = useI18n();
  const reasonText = useReasonText();
  const [unanswered, setUnanswered] = useState(false);
  const list = useData<{ items: Review[]; total: number }>(`/me/businesses/${b.id}/reviews?unanswered=${unanswered}`);
  const [replying, setReplying] = useState<Review | null>(null);
  const [text, setText] = useState("");
  const [reporting, setReporting] = useState<Review | null>(null);
  const [reason, setReason] = useState("");
  const [details, setDetails] = useState("");
  const act = useAction();
  const dialog = useAction();
  const isMember = b.role !== "admin";
  return (
    <>
      <p className="hk-muted">{t("owner.reviewsHelp")}</p>
      {b.pending_reviews ? <Alert tone="info">{t("owner.pendingReviews", { count: b.pending_reviews })}</Alert> : null}
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      <Check label={t("owner.onlyUnanswered")} checked={unanswered} onChange={setUnanswered} />
      {list.data && !list.data.items.length ? <Empty title={t("owner.noReviews")} tone="zafaran" /> : null}
      {(list.data?.items ?? []).map((r) => (
        <article key={r.id} className="hk-panel hk-review">
          <div className="hk-row">
            <b>
              <bdi>{r.author_name}</bdi>
            </b>
            <span className="hk-rating">
              <Icon name="star" size={15} />
              <b>{number(r.rating)}</b>
            </span>
            <span className="hk-muted hk-small">{date(r.created_at)}</span>
          </div>
          <p className="hk-ugc" lang={r.lang}>
            {r.body}
          </p>
          {r.reply ? (
            <div className="hk-reply">
              <b>{t("reviews.ownerReply")}</b>
              <p className="hk-ugc">{r.reply.body}</p>
              {r.reply.status === "suspended" ? <StatusBadge status="suspended" /> : null}
              {r.reply.status === "suspended" ? <AppealButton subjectType="review_reply" subjectId={r.reply.id} /> : null}
            </div>
          ) : null}
          {isMember ? (
            <div className="hk-row">
              <Button size="sm" variant="secondary" icon="chat" onClick={() => (setReplying(r), setText(r.reply?.body ?? ""))}>
                {r.reply ? t("owner.editReply") : t("owner.reply")}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => (setReporting(r), setReason(""), setDetails(""))}>
                {t("reviews.report")}
              </Button>
            </div>
          ) : null}
        </article>
      ))}
      <FormDialog
        open={!!replying}
        title={t("owner.reply")}
        submit={t("owner.publishReply")}
        busy={dialog.busy}
        onClose={() => setReplying(null)}
        onSubmit={async () => {
          if (!replying) return;
          const ok = await dialog.run(() => api.put(`/reviews/${replying.id}/reply`, { body: text }));
          if (ok) {
            setReplying(null);
            act.setNotice(t("owner.replied"));
            await list.reload();
          }
        }}
      >
        {dialog.error ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        <p className="hk-muted hk-small">{t("owner.replyHelp")}</p>
        <TextArea label={t("owner.replyText")} value={text} onChange={setText} maxLength={3000} lang={replying?.lang} />
      </FormDialog>
      <FormDialog
        open={!!reporting}
        title={t("reviews.report")}
        submit={t("reports.send")}
        busy={dialog.busy}
        onClose={() => setReporting(null)}
        onSubmit={async () => {
          if (!reporting) return;
          const ok = await dialog.run(() => api.post("/reports", { target_type: "review", target_id: reporting.id, reason, details }));
          if (ok) {
            setReporting(null);
            act.setNotice(t("reports.sent"));
          }
        }}
      >
        {dialog.error ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        <p className="hk-muted hk-small">{t("owner.reportHelp")}</p>
        <SelectField label={t("reports.reason")} value={reason} onChange={setReason}>
          <option value="">{t("reports.chooseReason")}</option>
          {(reportChoices ?? []).map((x) => (
            <option key={x.key} value={x.key}>
              {reasonText(x.key)}
            </option>
          ))}
        </SelectField>
        <TextArea label={t("reports.details")} value={details} onChange={setDetails} maxLength={1000} />
      </FormDialog>
    </>
  );
}

/* ---------- offers ---------- */

type OfferDraft = { id?: string; title_en: string; title_fa: string; description_en: string; description_fa: string; terms_en: string; terms_fa: string; code: string; starts: string; ends: string };

const local = (iso: string) => {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

export function Offers({ b, reload }: Ctx) {
  const { t, locale, date } = useI18n();
  const list = useData<{ items: Offer[] }>(`/me/businesses/${b.id}/offers`);
  const [edit, setEdit] = useState<OfferDraft | null>(null);
  const [del, setDel] = useState<Offer | null>(null);
  const act = useAction();
  const dialog = useAction();
  const blank = (): OfferDraft => ({ title_en: "", title_fa: "", description_en: "", description_fa: "", terms_en: "", terms_fa: "", code: "", starts: local(new Date().toISOString()), ends: local(new Date(Date.now() + 7 * 864e5).toISOString()) });
  const save = async () => {
    if (!edit) return;
    const { id, starts, ends, ...rest } = edit;
    const body = { ...rest, starts_at: new Date(starts).toISOString(), ends_at: new Date(ends).toISOString() };
    const ok = await dialog.run(() => (id ? api.put(`/me/businesses/${b.id}/offers/${id}`, body) : api.post(`/me/businesses/${b.id}/offers`, body)));
    if (ok) {
      setEdit(null);
      act.setNotice(t("owner.saved"));
      await Promise.all([list.reload(), reload()]);
    }
  };
  return (
    <>
      <p className="hk-muted">{t("owner.offersHelp")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {list.data && !list.data.items.length ? <Empty title={t("owner.noOffers")} tone="zafaran" /> : null}
      {(list.data?.items ?? []).map((o) => (
        <section key={o.id} className="hk-panel">
          <div className="hk-row">
            <h2>
              <bdi>{locale === "fa" ? o.title_fa || o.title_en : o.title_en || o.title_fa}</bdi>
            </h2>
            <Badge tone={o.state === "active" ? "firuzeh" : o.state === "scheduled" ? "lajvard" : "neutral"} dot>
              {t(`owner.offerState.${o.state}`)}
            </Badge>
            {o.status === "suspended" ? <StatusBadge status="suspended" /> : null}
            {o.status === "suspended" ? <AppealButton subjectType="offer" subjectId={o.id} /> : null}
          </div>
          <p className="hk-muted hk-small">
            {date(o.starts_at)} – {date(o.ends_at)}
            {o.code ? (
              <>
                {" · "}
                <span className="hk-ltr">{o.code}</span>
              </>
            ) : null}
          </p>
          {o.status !== "suspended" ? (
            <div className="hk-row">
              <Button
                size="sm"
                variant="secondary"
                icon="edit"
                onClick={() =>
                  setEdit({ id: o.id, title_en: o.title_en, title_fa: o.title_fa, description_en: o.description_en, description_fa: o.description_fa, terms_en: o.terms_en, terms_fa: o.terms_fa, code: o.code, starts: local(o.starts_at), ends: local(o.ends_at) })
                }
              >
                {t("common.edit")}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setDel(o)}>
                {t("common.delete")}
              </Button>
            </div>
          ) : null}
        </section>
      ))}
      <div className="hk-row">
        <Button icon="plus" variant="secondary" onClick={() => setEdit(blank())}>
          {t("owner.addOffer")}
        </Button>
      </div>
      <FormDialog open={!!edit} title={edit?.id ? t("owner.editOffer") : t("owner.addOffer")} submit={t("common.save")} busy={dialog.busy} onClose={() => (setEdit(null), dialog.setError(null))} onSubmit={() => void save()}>
        {dialog.error ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        {edit ? (
          <>
            <div className="hk-grid-2">
              <Field label={t("owner.offerTitleFa")} lang="fa" dir="rtl" value={edit.title_fa} maxLength={150} onChange={(e) => setEdit({ ...edit, title_fa: e.target.value })} />
              <Field label={t("owner.offerTitleEn")} lang="en" dir="ltr" value={edit.title_en} maxLength={150} onChange={(e) => setEdit({ ...edit, title_en: e.target.value })} />
              <Field type="datetime-local" label={t("owner.offerStarts")} value={edit.starts} onChange={(e) => setEdit({ ...edit, starts: e.target.value })} />
              <Field type="datetime-local" label={t("owner.offerEnds")} value={edit.ends} onChange={(e) => setEdit({ ...edit, ends: e.target.value })} error={fieldError(dialog.error, "ends_at", t)} />
            </div>
            <TextArea label={t("owner.offerDescFa")} value={edit.description_fa} onChange={(v) => setEdit({ ...edit, description_fa: v })} maxLength={2000} lang="fa" dir="rtl" />
            <TextArea label={t("owner.offerDescEn")} value={edit.description_en} onChange={(v) => setEdit({ ...edit, description_en: v })} maxLength={2000} lang="en" dir="ltr" />
            <TextArea label={t("owner.offerTermsFa")} value={edit.terms_fa} onChange={(v) => setEdit({ ...edit, terms_fa: v })} maxLength={2000} lang="fa" dir="rtl" />
            <TextArea label={t("owner.offerTermsEn")} value={edit.terms_en} onChange={(v) => setEdit({ ...edit, terms_en: v })} maxLength={2000} lang="en" dir="ltr" />
            <Field label={t("owner.offerCode")} help={t("owner.offerCodeHelp")} dir="ltr" value={edit.code} maxLength={40} onChange={(e) => setEdit({ ...edit, code: e.target.value.replace(/[^A-Za-z0-9\-_]/g, "") })} />
          </>
        ) : null}
      </FormDialog>
      <ConfirmDialog
        open={!!del}
        title={t("owner.deleteOffer")}
        confirm={t("common.delete")}
        busy={act.busy}
        onCancel={() => setDel(null)}
        onConfirm={async () => {
          if (!del) return;
          await act.run(async () => (await api.del(`/me/businesses/${b.id}/offers/${del.id}`), await list.reload(), await reload()), t("owner.saved"));
          setDel(null);
        }}
      />
    </>
  );
}

/* ---------- verification ---------- */

export function Verification({ b, reload }: Ctx) {
  const { t } = useI18n();
  const reasonText = useReasonText();
  const [docs, setDocs] = useState<Media[]>([]);
  const [picking, setPicking] = useState(false);
  const [message, setMessage] = useState("");
  const act = useAction();
  const req = b.verification_request;
  return (
    <section className="hk-panel">
      <h2>{t("owner.verification")}</h2>
      <p className="hk-panel-desc">{t("owner.verificationHelp")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {b.verification === "verified" ? (
        <Alert tone="success">{t("owner.isVerified")}</Alert>
      ) : req?.status === "pending" ? (
        <Alert tone="info">{t("owner.verificationPending")}</Alert>
      ) : b.role === "owner" ? (
        <>
          {req?.status === "rejected" ? <Alert tone="warn">{t("owner.verificationRejected", { reason: req.reason ? reasonText(req.reason) : "" })}</Alert> : null}
          {req?.status === "rejected" ? <AppealButton subjectType="claim" subjectId={req.id} /> : null}
          <div className="hk-row">
            <Button variant="secondary" icon="plus" onClick={() => setPicking(true)}>
              {t("claim.addDocuments")}
            </Button>
            {docs.length ? <span className="hk-muted">{t("claim.documentsChosen", { count: docs.length })}</span> : null}
          </div>
          <TextArea label={t("claim.message")} value={message} onChange={setMessage} maxLength={1000} />
          <div className="hk-row">
            <Button busy={act.busy} disabled={!docs.length} onClick={() => void act.run(async () => (await api.post(`/me/businesses/${b.id}/verification`, { document_ids: docs.map((d) => d.id), message }), await reload()), t("owner.verificationSent"))}>
              {t("owner.requestVerification")}
            </Button>
          </div>
          <MediaPicker open={picking} kind="document" multiple title={t("claim.addDocuments")} initial={docs.map((d) => d.id)} onClose={() => setPicking(false)} onPick={(f) => (setDocs(f), setPicking(false))} />
        </>
      ) : (
        <p className="hk-muted">{t("owner.verificationOwnerOnly")}</p>
      )}
      <p className="hk-muted hk-small">{t("owner.verificationFree")}</p>
    </section>
  );
}

/* ---------- membership (Phase 6 hook: free plan, nothing to buy) ---------- */

export function MembershipSection({ b }: Ctx) {
  const { t } = useI18n();
  return (
    <>
      <section className="hk-panel">
        <div className="hk-row">
          <h2>{t("owner.plan")}</h2>
          <Badge tone="firuzeh" dot>
            {t(`owner.planName.${b.membership.plan === "free" ? "free" : "other"}`)}
          </Badge>
        </div>
        <p>{t("owner.freePlan")}</p>
      </section>
      {[
        ["owner.paidPlans", "owner.paidPlansBody"],
        ["owner.promotion", "owner.promotionBody"],
        ["owner.invoices", "owner.invoicesBody"],
      ].map(([title, body]) => (
        <section key={title} className="hk-panel">
          <div className="hk-row">
            <h2>{t(title)}</h2>
            <Badge tone="neutral" dot>
              {t("home.soon")}
            </Badge>
          </div>
          <p className="hk-muted">{t(body)}</p>
        </section>
      ))}
    </>
  );
}

/* ---------- the dashboard frame ---------- */

export const TABS = ["overview", "profile", "locations", "media", "services", "reviews", "offers", "team", "verification", "membership"] as const;
export type Tab = (typeof TABS)[number];
const TAB_ICON: Record<Tab, Parameters<typeof Icon>[0]["name"]> = {
  overview: "chart",
  profile: "edit",
  locations: "pin",
  media: "sparkle",
  services: "briefcase",
  reviews: "star",
  offers: "ticket",
  team: "user",
  verification: "check",
  membership: "home",
};

export function BusinessDashboard({ id, tab }: { id: string; tab: Tab }) {
  const { t, locale } = useI18n();
  const reasonText = useReasonText();
  const data = useData<OwnedBusiness>(`/me/businesses/${id}`);
  const act = useAction();
  const [b, setB] = useState<OwnedBusiness | null>(null);
  useEffect(() => setB(data.data), [data.data]);
  if (data.error) return <Alert tone="danger">{errorText(data.error, t)}</Alert>;
  if (!b) return <Loading rows={4} />;
  const reload = async () => {
    await data.reload();
  };
  const ctx: Ctx = { b, setB, reload };
  const base = `/${locale}/account/businesses/${b.id}`;
  const canSubmit = ["draft", "rejected"].includes(b.status);
  return (
    <>
      <div className="hk-owner-head">
        <div className="hk-row" style={{ gap: 14 }}>
          {b.logo ? (
            <span className="hk-owner-logo">
              <ArchImage tone="firuzeh" height={64} src={b.logo.url} alt="" />
            </span>
          ) : (
            <span className="hk-arch hk-tone-firuzeh hk-result-arch" aria-hidden="true">
              <Icon name={categoryIcon(b.categories[0]?.icon)} size={24} />
            </span>
          )}
          <div>
            <span className="hk-shead-eyebrow">{t("owner.title")}</span>
            <h1 className="hk-shead-title">
              <bdi>{b.name}</bdi>
            </h1>
            <div className="hk-badges">
              <StatusBadge status={b.status} />
              {b.verification === "verified" ? (
                <Badge tone="firuzeh" icon="check">
                  {t("search.verified")}
                </Badge>
              ) : null}
              <ClosureBadge status={b.operating_status} reopensOn={b.reopens_on} />
              <Badge tone="neutral">{t(`owner.role.${b.role}`)}</Badge>
            </div>
          </div>
        </div>
        <div className="hk-row">
          {b.status === "published" ? (
            <ButtonLink href={`/${locale}/businesses/${b.slug}`} variant="secondary" icon="eye">
              {t("owner.viewPage")}
            </ButtonLink>
          ) : null}
          {canSubmit ? (
            <Button variant="firuzeh" busy={act.busy} onClick={() => void act.run(async () => setB(await api.post<OwnedBusiness>(`/me/businesses/${b.id}/submit`)))}>
              {b.needs_approval || b.status === "rejected" ? t("owner.submit") : t("owner.publish")}
            </Button>
          ) : null}
        </div>
      </div>
      {act.error ? (
        <Alert tone="danger">
          {errorText(act.error, t)}
          {act.error && typeof act.error === "object" && "data" in act.error && Array.isArray((act.error as { data: { missing?: string[] } }).data.missing)
            ? ` ${(act.error as { data: { missing: string[] } }).data.missing.map((m) => t(`owner.part.${m}`)).join(t("common.listSep"))}`
            : null}
        </Alert>
      ) : null}
      {b.status === "pending" ? <Alert tone="info">{t("owner.pendingNote")}</Alert> : null}
      {b.status === "rejected" ? <Alert tone="warn">{t("owner.rejectedNote", { reason: b.status_reason ? reasonText(b.status_reason) : "", note: b.status_note })}</Alert> : null}
      {b.status === "suspended" ? <Alert tone="danger">{t("owner.suspendedNote")}</Alert> : null}
      {(b.status === "rejected" || b.status === "suspended") && b.role === "owner" ? <AppealButton subjectType="business" subjectId={b.id} /> : null}
      {b.status === "draft" ? <Alert tone="info">{t("owner.draftNote")}</Alert> : null}
      <nav className="hk-tabs" aria-label={t("owner.sections")}>
        {TABS.map((x) => (
          <Link key={x} href={x === "overview" ? base : `${base}/${x}`} aria-current={tab === x ? "page" : undefined}>
            <Icon name={TAB_ICON[x]} size={16} />
            {t(`owner.tab.${x}`)}
          </Link>
        ))}
      </nav>
      {tab === "overview" ? <Overview {...ctx} /> : null}
      {tab === "profile" ? <Profile {...ctx} /> : null}
      {tab === "locations" ? <Locations {...ctx} /> : null}
      {tab === "media" ? <MediaSection {...ctx} /> : null}
      {tab === "services" ? <Services {...ctx} /> : null}
      {tab === "reviews" ? <ReviewsOwner {...ctx} /> : null}
      {tab === "offers" ? <Offers {...ctx} /> : null}
      {tab === "team" ? <TeamSection {...ctx} /> : null}
      {tab === "verification" ? <Verification {...ctx} /> : null}
      {tab === "membership" ? <MembershipSection {...ctx} /> : null}
      {b.role === "owner" && tab === "profile" ? (
        <section className="hk-panel">
          <h2>{b.status === "archived" ? t("owner.restore") : t("owner.archive")}</h2>
          <p className="hk-panel-desc">{b.status === "archived" ? t("owner.restoreHelp") : t("owner.archiveHelp")}</p>
          <div className="hk-row">
            <Button variant="ghost" busy={act.busy} onClick={() => void act.run(async () => setB(await api.post<OwnedBusiness>(`/me/businesses/${b.id}/${b.status === "archived" ? "restore" : "archive"}`)))}>
              {b.status === "archived" ? t("owner.restore") : t("owner.archive")}
            </Button>
          </div>
        </section>
      ) : null}
    </>
  );
}
