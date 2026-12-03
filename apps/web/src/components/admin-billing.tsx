"use client";

import Link from "next/link";
import { useState } from "react";

import { useI18n } from "@/i18n/client";
import {
  api,
  ApiError,
  type Campaign,
  type Currency,
  type Invoice,
  type Named,
  type Page,
  type Payment,
  type PaymentStatus,
  type PlacementKey,
  type Plan,
  type PlanPrice,
  type PromotionPackage,
  type PublicCityRow,
  type PublicCountry,
  type SubscriptionStatus,
} from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { majorToMinor, minorToMajor } from "@/lib/money";
import { localName } from "@/lib/names";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";

import { CampaignList, InvoiceDocument, PaymentBadge, planName, Price, SubscriptionBadge } from "./billing";
import { DatePicker } from "./date-picker";
import { Check, FilterTabs, FormDialog, OnOffBadge, SelectField, TextArea, useAction } from "./kit";
import { Alert, ConfirmDialog, Empty, Loading, Pager } from "./states";
import { Badge, Button, Field, SectionHead, StatCard } from "./ui";

/* ---------- shared ---------- */

type Err = unknown;

function DialogError({ error }: { error: Err }) {
  const { t } = useI18n();
  if (!error || (error instanceof ApiError && error.field)) return null;
  return <Alert tone="danger">{errorText(error, t)}</Alert>;
}

function Head({ title, desc }: { title: string; desc?: string }) {
  const { t } = useI18n();
  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.group.commerce")} title={title} />
      {desc ? <p className="hk-muted">{desc}</p> : null}
    </>
  );
}

function Notices({ act }: { act: ReturnType<typeof useAction> }) {
  const { t } = useI18n();
  return (
    <>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
    </>
  );
}

const PLACEMENTS: PlacementKey[] = ["home", "country", "city", "category", "search", "newsletter"];

function useCatalogue() {
  const currencies = useData<Currency[]>("/admin/currencies");
  const countries = useData<(PublicCountry & { id: string })[]>("/geo/countries");
  return { currencies: (currencies.data ?? []).filter((c) => c.enabled), countries: countries.data ?? [] };
}

/** Prices: an amount typed in the currency's own units, stored in minor units. */
type PriceDraft = { interval: "month" | "year"; currency_id: string; country_id: string; amount: string; enabled: boolean };

function PriceDialog({ title, withInterval, onSave, onClose, busy, error }: { title: string; withInterval: boolean; onSave: (body: Record<string, unknown>) => void; onClose: () => void; busy: boolean; error: Err }) {
  const { t, locale } = useI18n();
  const { currencies, countries } = useCatalogue();
  const [d, setD] = useState<PriceDraft>({ interval: "month", currency_id: "", country_id: "", amount: "", enabled: false });
  const cur = currencies.find((c) => c.id === d.currency_id);
  const minor = cur ? majorToMinor(d.amount, cur.minor_units) : null;
  const [bad, setBad] = useState(false);
  return (
    <FormDialog
      open
      title={title}
      submit={t("common.save")}
      busy={busy}
      onClose={onClose}
      onSubmit={() => {
        if (!cur || minor == null || minor <= 0) return setBad(true);
        onSave({ ...(withInterval ? { interval: d.interval } : {}), currency_id: d.currency_id, country_id: d.country_id || null, amount_minor: minor, enabled: d.enabled });
      }}
    >
      <DialogError error={error} />
      {withInterval ? (
        <SelectField label={t("billing.interval")} value={d.interval} onChange={(v) => setD({ ...d, interval: v as "month" | "year" })}>
          <option value="month">{t("billing.interval.month")}</option>
          <option value="year">{t("billing.interval.year")}</option>
        </SelectField>
      ) : null}
      <SelectField label={t("commerce.currency")} value={d.currency_id} onChange={(v) => setD({ ...d, currency_id: v })} error={fieldError(error, "currency_id", t)}>
        <option value="">{t("commerce.chooseCurrency")}</option>
        {currencies.map((c) => (
          <option key={c.id} value={c.id}>
            {c.code} · {localName(c, locale)}
          </option>
        ))}
      </SelectField>
      <SelectField label={t("commerce.country")} value={d.country_id} onChange={(v) => setD({ ...d, country_id: v })} error={fieldError(error, "country_id", t)}>
        <option value="">{t("commerce.allCountries")}</option>
        {countries.map((c) => (
          <option key={c.id} value={c.id}>
            {localName(c, locale)}
          </option>
        ))}
      </SelectField>
      <Field
        label={t("commerce.amount")}
        help={cur ? t("commerce.amountHelp", { code: cur.code, units: cur.minor_units }) : t("commerce.chooseCurrency")}
        dir="ltr"
        inputMode="decimal"
        value={d.amount}
        onChange={(e) => (setD({ ...d, amount: e.target.value }), setBad(false))}
        error={bad ? t("commerce.badAmount") : fieldError(error, "amount_minor", t)}
      />
      <Check label={t("commerce.priceEnabled")} hint={t("commerce.priceEnabledHelp")} checked={d.enabled} onChange={(v) => setD({ ...d, enabled: v })} />
    </FormDialog>
  );
}

/** A table of prices with switch on/off and delete; adding opens PriceDialog. */
function PriceTable({ prices, base, patchBase, withInterval, canEdit, onChange }: { prices: (PlanPrice & { enabled?: boolean })[]; base: string; patchBase: string; withInterval: boolean; canEdit: boolean; onChange: () => Promise<void> }) {
  const { t, locale } = useI18n();
  const { countries } = useCatalogue();
  const act = useAction();
  const dialog = useAction();
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<PlanPrice | null>(null);
  const countryName = (id: string | null) => (id ? localName(countries.find((c) => c.id === id) ?? null, locale) || "—" : t("commerce.allCountries"));
  return (
    <div className="hk-stack">
      <Notices act={act} />
      {prices.length ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                {withInterval ? <th scope="col">{t("billing.interval")}</th> : null}
                <th scope="col">{t("commerce.amount")}</th>
                <th scope="col">{t("commerce.country")}</th>
                <th scope="col">{t("common.status")}</th>
                {canEdit ? (
                  <th scope="col">
                    <span className="hk-sr">{t("common.actions")}</span>
                  </th>
                ) : null}
              </tr>
            </thead>
            <tbody>
              {prices.map((p) => (
                <tr key={p.id}>
                  {withInterval ? <td>{t(`billing.interval.${p.interval}`)}</td> : null}
                  <td>
                    <Price minor={p.amount_minor} currency={p.currency} units={p.minor_units} />
                  </td>
                  <td>
                    <bdi>{countryName(p.country_id)}</bdi>
                  </td>
                  <td>
                    <OnOffBadge on={!!p.enabled} />
                  </td>
                  {canEdit ? (
                    <td style={{ textAlign: "end", whiteSpace: "nowrap" }}>
                      <Button variant="ghost" size="sm" busy={act.busy} onClick={() => void act.run(async () => (await api.patch(`${patchBase}/${p.id}`, { enabled: !p.enabled }), await onChange()), t("commerce.saved"))}>
                        {p.enabled ? t("common.disable") : t("common.enable")}
                      </Button>
                      <Button variant="ghost" size="sm" icon="x" onClick={() => setRemoving(p)}>
                        {t("common.delete")}
                      </Button>
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="hk-muted">{t("commerce.noPrices")}</p>
      )}
      {canEdit ? (
        <div>
          <Button variant="secondary" size="sm" icon="plus" onClick={() => (dialog.setError(null), setAdding(true))}>
            {t("commerce.addPrice")}
          </Button>
        </div>
      ) : null}
      {adding ? (
        <PriceDialog
          title={t("commerce.addPrice")}
          withInterval={withInterval}
          busy={dialog.busy}
          error={dialog.error}
          onClose={() => setAdding(false)}
          onSave={(body) =>
            void dialog.run(() => api.post(base, body)).then(async (ok) => {
              if (ok) {
                setAdding(false);
                act.setNotice(t("commerce.saved"));
                await onChange();
              }
            })
          }
        />
      ) : null}
      <ConfirmDialog
        open={!!removing}
        title={t("commerce.deletePrice")}
        confirm={t("common.delete")}
        busy={act.busy}
        onCancel={() => setRemoving(null)}
        onConfirm={() => void act.run(async () => (await api.del(`${patchBase}/${removing!.id}`), await onChange()), t("commerce.deleted")).then(() => setRemoving(null))}
      >
        <p>{t("commerce.deletePriceBody")}</p>
      </ConfirmDialog>
    </div>
  );
}

/* ---------- overview ---------- */

type Overview = {
  provider: string;
  provider_configured: boolean;
  ready: Record<"memberships" | "advertising" | "event_promotion" | "ticketing", boolean>;
  subscriptions: Record<"trialing" | "active" | "past_due" | "paused", number>;
  payments_30d: Partial<Record<PaymentStatus, number>>;
  campaigns_pending: number;
  campaigns_live: number;
  disputes_open: number;
  reconciliation_open: number;
  plans: number;
  packages: number;
};

export function CommerceOverview() {
  const { t, locale, number } = useI18n();
  const data = useData<Overview>("/admin/billing/overview");
  const base = `/${locale}/admin/billing`;
  const o = data.data;
  return (
    <>
      <Head title={t("commerce.overview")} desc={t("commerce.overviewDesc")} />
      {data.error ? <Alert tone="danger">{errorText(data.error, t)}</Alert> : null}
      {!o && !data.error ? <Loading rows={3} /> : null}
      {o ? (
        <>
          <section className="hk-panel">
            <div className="hk-row">
              <h2>{t("commerce.provider")}</h2>
              <OnOffBadge on={o.provider_configured} onLabel={t("commerce.providerOn")} offLabel={t("commerce.providerOff")} />
              {o.provider_configured ? <Badge tone="neutral">{t(`commerce.providerName.${o.provider}`)}</Badge> : null}
            </div>
            <p className="hk-muted">{o.provider_configured ? (o.provider === "fake" ? t("commerce.providerFake") : t("commerce.providerLive")) : t("commerce.providerHelp")}</p>
            <dl className="hk-kv">
              {(["memberships", "advertising", "event_promotion", "ticketing"] as const).map((k) => (
                <div key={k} style={{ display: "contents" }}>
                  <dt>{t(`commerce.feature.${k}`)}</dt>
                  <dd>
                    <OnOffBadge on={o.ready[k]} onLabel={t("commerce.ready")} offLabel={t("commerce.notReady")} />
                  </dd>
                </div>
              ))}
            </dl>
            <p className="hk-muted hk-small">{t("commerce.readyHelp")}</p>
          </section>
          <div className="hk-stats">
            {(["active", "trialing", "past_due", "paused"] as const).map((k) => (
              <Link key={k} className="hk-stat-link" href={`${base}/subscriptions?status=${k}`}>
                <StatCard label={t(`billing.status.${k}`)} icon="user" value={number(o.subscriptions[k] ?? 0)} tone={k === "past_due" ? "brand" : "firuzeh"} />
              </Link>
            ))}
            <Link className="hk-stat-link" href={`${base}/campaigns?state=in_review`}>
              <StatCard label={t("commerce.campaignsPending")} icon="eye" value={number(o.campaigns_pending)} tone="zafaran" />
            </Link>
            <Link className="hk-stat-link" href={`${base}/campaigns?state=live`}>
              <StatCard label={t("commerce.campaignsLive")} icon="sparkle" value={number(o.campaigns_live)} tone="lajvard" />
            </Link>
            <Link className="hk-stat-link" href={`${base}/disputes`}>
              <StatCard label={t("commerce.disputesOpen")} icon="bell" value={number(o.disputes_open)} tone="brand" />
            </Link>
            <Link className="hk-stat-link" href={`${base}/disputes`}>
              <StatCard label={t("commerce.reconciliationOpen")} icon="dots" value={number(o.reconciliation_open)} tone="night" />
            </Link>
          </div>
          <section className="hk-panel">
            <h2>{t("commerce.payments30d")}</h2>
            <dl className="hk-kv">
              {(["succeeded", "failed", "refunded", "partially_refunded", "disputed", "pending"] as const).map((k) => (
                <div key={k} style={{ display: "contents" }}>
                  <dt>
                    <PaymentBadge status={k} />
                  </dt>
                  <dd>{number(o.payments_30d[k] ?? 0)}</dd>
                </div>
              ))}
            </dl>
          </section>
        </>
      ) : null}
    </>
  );
}

/* ---------- plans ---------- */

type AdminPlan = Plan & { enabled: boolean; subscriptions: number; prices: (PlanPrice & { enabled: boolean })[] };

type PlanDraft = {
  id?: string;
  key: string;
  name_en: string;
  name_fa: string;
  description_en: string;
  description_fa: string;
  is_free: boolean;
  tier: string;
  trial_days: string;
  enabled: boolean;
  limits: Record<string, string>;
  benefits: { en: string; fa: string }[];
  credits: Record<string, string>;
};

function planDraft(p?: AdminPlan): PlanDraft {
  return {
    id: p?.id,
    key: p?.key ?? "",
    name_en: p?.name_en ?? "",
    name_fa: p?.name_fa ?? "",
    description_en: p?.description_en ?? "",
    description_fa: p?.description_fa ?? "",
    is_free: p?.is_free ?? false,
    tier: String(p?.tier ?? 0),
    trial_days: String(p?.trial_days ?? 0),
    enabled: p?.enabled ?? false,
    limits: Object.fromEntries(Object.entries(p?.limits ?? {}).map(([k, v]) => [k, String(v)])),
    benefits: p?.benefits ?? [],
    credits: Object.fromEntries(Object.entries(p?.promotion_credits ?? {}).map(([k, v]) => [k, String(v)])),
  };
}

const ints = (r: Record<string, string>) => Object.fromEntries(Object.entries(r).filter(([, v]) => v.trim() !== "").map(([k, v]) => [k, Number(v)]));

export function CommercePlans() {
  const { t, locale, number } = useI18n();
  const { can } = useSession();
  const edit = can("billing.configure");
  const list = useData<{ items: AdminPlan[]; limits: string[] }>("/admin/billing/plans");
  const act = useAction();
  const dialog = useAction();
  const [draft, setDraft] = useState<PlanDraft | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [removing, setRemoving] = useState<AdminPlan | null>(null);
  const save = async () => {
    if (!draft) return;
    const body = {
      name_en: draft.name_en,
      name_fa: draft.name_fa,
      description_en: draft.description_en,
      description_fa: draft.description_fa,
      tier: Number(draft.tier) || 0,
      trial_days: Number(draft.trial_days) || 0,
      enabled: draft.enabled,
      limits: ints(draft.limits),
      benefits: draft.benefits.filter((b) => b.en.trim() || b.fa.trim()),
      promotion_credits: ints(draft.credits),
    };
    const ok = await dialog.run(() => (draft.id ? api.patch(`/admin/billing/plans/${draft.id}`, body) : api.post("/admin/billing/plans", { ...body, key: draft.key, is_free: draft.is_free })));
    if (ok) {
      act.setNotice(t("commerce.saved"));
      setDraft(null);
      await list.reload();
    }
  };
  return (
    <>
      <Head title={t("commerce.plans")} desc={t("commerce.plansDesc")} />
      <Notices act={act} />
      {edit ? (
        <div>
          <Button icon="plus" onClick={() => (dialog.setError(null), setDraft(planDraft()))}>
            {t("commerce.newPlan")}
          </Button>
        </div>
      ) : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {!list.data && !list.error ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? (
        <Empty title={t("commerce.noPlans")} tone="zafaran">
          <p>{t("commerce.noPlansHint")}</p>
        </Empty>
      ) : null}
      {list.data?.items.map((p) => (
        <section key={p.id} className="hk-panel">
          <div className="hk-row" style={{ justifyContent: "space-between" }}>
            <div className="hk-row">
              <h2>
                <bdi>{planName(p, locale)}</bdi>
              </h2>
              <span className="hk-mono hk-muted">{p.key}</span>
              {p.is_free ? <Badge tone="lajvard">{t("commerce.freePlan")}</Badge> : null}
              <OnOffBadge on={p.enabled} />
            </div>
            <div className="hk-row">
              <Button variant="ghost" size="sm" onClick={() => setOpen(open === p.id ? null : p.id)} aria-expanded={open === p.id}>
                {t("commerce.details")}
              </Button>
              {edit ? (
                <>
                  <Button variant="ghost" size="sm" icon="edit" onClick={() => (dialog.setError(null), setDraft(planDraft(p)))}>
                    {t("common.edit")}
                  </Button>
                  <Button variant="ghost" size="sm" icon="x" onClick={() => setRemoving(p)}>
                    {t("common.delete")}
                  </Button>
                </>
              ) : null}
            </div>
          </div>
          <p className="hk-muted hk-small">
            {t("commerce.planSummary", { tier: number(p.tier), subs: number(p.subscriptions), prices: number(p.prices.length) })}
          </p>
          {open === p.id ? (
            <>
              <dl className="hk-kv">
                <dt>{t("commerce.trialDays")}</dt>
                <dd>{number(p.trial_days)}</dd>
                {Object.entries(p.limits).map(([k, v]) => (
                  <div key={k} style={{ display: "contents" }}>
                    <dt>{t(`commerce.limit.${k}`)}</dt>
                    <dd>{number(v)}</dd>
                  </div>
                ))}
                {Object.entries(p.promotion_credits).map(([k, v]) => (
                  <div key={`c${k}`} style={{ display: "contents" }}>
                    <dt>{t("commerce.creditsFor", { placement: t(`promo.placement.${k}`) })}</dt>
                    <dd>{t("promo.forDays", { count: v, n: number(v) })}</dd>
                  </div>
                ))}
              </dl>
              {p.benefits.length ? (
                <ul className="hk-plan-features">
                  {p.benefits.map((b, i) => (
                    <li key={i}>{locale === "fa" ? b.fa : b.en}</li>
                  ))}
                </ul>
              ) : null}
              {p.is_free ? (
                <p className="hk-muted">{t("commerce.freePlanHelp")}</p>
              ) : (
                <>
                  <h3 className="hk-subhead">{t("commerce.prices")}</h3>
                  <PriceTable prices={p.prices} base={`/admin/billing/plans/${p.id}/prices`} patchBase="/admin/billing/prices" withInterval canEdit={edit} onChange={list.reload} />
                </>
              )}
            </>
          ) : null}
        </section>
      ))}

      <FormDialog open={!!draft} title={draft?.id ? t("commerce.editPlan") : t("commerce.newPlan")} submit={t("common.save")} busy={dialog.busy} onSubmit={() => void save()} onClose={() => setDraft(null)}>
        <DialogError error={dialog.error} />
        {draft ? (
          <>
            {!draft.id ? (
              <>
                <Field label={t("commerce.key")} help={t("commerce.keyHelp")} dir="ltr" value={draft.key} maxLength={48} onChange={(e) => setDraft({ ...draft, key: e.target.value.toLowerCase() })} error={fieldError(dialog.error, "key", t)} />
                <Check label={t("commerce.isFree")} hint={t("commerce.isFreeHelp")} checked={draft.is_free} onChange={(v) => setDraft({ ...draft, is_free: v })} />
              </>
            ) : null}
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <Field label={t("common.nameFa")} lang="fa" dir="rtl" value={draft.name_fa} maxLength={80} onChange={(e) => setDraft({ ...draft, name_fa: e.target.value })} error={fieldError(dialog.error, "name_fa", t)} />
              <Field label={t("common.nameEn")} lang="en" dir="ltr" value={draft.name_en} maxLength={80} onChange={(e) => setDraft({ ...draft, name_en: e.target.value })} error={fieldError(dialog.error, "name_en", t)} />
            </div>
            <TextArea label={t("commerce.descFa")} lang="fa" dir="rtl" value={draft.description_fa} maxLength={500} onChange={(v) => setDraft({ ...draft, description_fa: v })} />
            <TextArea label={t("commerce.descEn")} lang="en" dir="ltr" value={draft.description_en} maxLength={500} onChange={(v) => setDraft({ ...draft, description_en: v })} />
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <Field label={t("commerce.tier")} help={t("commerce.tierHelp")} type="number" min={0} max={100} dir="ltr" value={draft.tier} onChange={(e) => setDraft({ ...draft, tier: e.target.value })} />
              {!draft.is_free ? <Field label={t("commerce.trialDays")} help={t("commerce.trialHelp")} type="number" min={0} max={365} dir="ltr" value={draft.trial_days} onChange={(e) => setDraft({ ...draft, trial_days: e.target.value })} /> : null}
            </div>
            <fieldset className="hk-fieldset">
              <legend>{t("commerce.limits")}</legend>
              <p className="hk-muted hk-small">{t("commerce.limitsHelp")}</p>
              <div className="hk-grid-2">
                {(list.data?.limits ?? []).map((k) => (
                  <Field key={k} label={t(`commerce.limit.${k}`)} type="number" min={0} dir="ltr" value={draft.limits[k] ?? ""} onChange={(e) => setDraft({ ...draft, limits: { ...draft.limits, [k]: e.target.value } })} error={fieldError(dialog.error, "limits", t)} />
                ))}
              </div>
            </fieldset>
            <fieldset className="hk-fieldset">
              <legend>{t("commerce.benefits")}</legend>
              <p className="hk-muted hk-small">{t("commerce.benefitsHelp")}</p>
              {draft.benefits.map((b, i) => (
                <div key={i} className="hk-row" style={{ alignItems: "flex-end" }}>
                  <Field label={t("commerce.benefitFa")} lang="fa" dir="rtl" value={b.fa} maxLength={200} onChange={(e) => setDraft({ ...draft, benefits: draft.benefits.map((x, j) => (j === i ? { ...x, fa: e.target.value } : x)) })} />
                  <Field label={t("commerce.benefitEn")} lang="en" dir="ltr" value={b.en} maxLength={200} onChange={(e) => setDraft({ ...draft, benefits: draft.benefits.map((x, j) => (j === i ? { ...x, en: e.target.value } : x)) })} />
                  <Button variant="ghost" size="sm" icon="x" onClick={() => setDraft({ ...draft, benefits: draft.benefits.filter((_, j) => j !== i) })}>
                    {t("common.remove")}
                  </Button>
                </div>
              ))}
              {draft.benefits.length < 20 ? (
                <div>
                  <Button variant="secondary" size="sm" icon="plus" onClick={() => setDraft({ ...draft, benefits: [...draft.benefits, { en: "", fa: "" }] })}>
                    {t("commerce.addBenefit")}
                  </Button>
                </div>
              ) : null}
            </fieldset>
            {!draft.is_free ? (
              <fieldset className="hk-fieldset">
                <legend>{t("commerce.credits")}</legend>
                <p className="hk-muted hk-small">{t("commerce.creditsHelp")}</p>
                <div className="hk-grid-2">
                  {PLACEMENTS.filter((k) => k !== "newsletter").map((k) => (
                    <Field key={k} label={t("commerce.creditsFor", { placement: t(`promo.placement.${k}`) })} type="number" min={0} max={366} dir="ltr" value={draft.credits[k] ?? ""} onChange={(e) => setDraft({ ...draft, credits: { ...draft.credits, [k]: e.target.value } })} error={fieldError(dialog.error, "promotion_credits", t)} />
                  ))}
                </div>
              </fieldset>
            ) : null}
            <Check label={t("commerce.planEnabled")} hint={t("commerce.planEnabledHelp")} checked={draft.enabled} onChange={(v) => setDraft({ ...draft, enabled: v })} />
          </>
        ) : null}
      </FormDialog>
      <ConfirmDialog
        open={!!removing}
        title={t("commerce.deletePlan")}
        confirm={t("common.delete")}
        busy={act.busy}
        onCancel={() => setRemoving(null)}
        onConfirm={() => void act.run(async () => (await api.del(`/admin/billing/plans/${removing!.id}`), await list.reload()), t("commerce.deleted")).then(() => setRemoving(null))}
      >
        <p>{t("commerce.deletePlanBody")}</p>
      </ConfirmDialog>
    </>
  );
}

/* ---------- placements and packages ---------- */

type AdminPlacement = { key: PlacementKey; target: string; subjects: string[]; available: boolean; enabled: boolean; max_live: number; priority: number; live: number };
type AdminPackage = PromotionPackage & { prices: (PlanPrice & { enabled: boolean })[]; available: boolean };
type PackageDraft = { id?: string; placement: PlacementKey; subject: "business" | "event"; name_en: string; name_fa: string; description_en: string; description_fa: string; duration_days: string; sort_order: string; enabled: boolean };

export function CommercePromotions() {
  const { t, locale, number } = useI18n();
  const { can } = useSession();
  const edit = can("billing.configure");
  const placements = useData<{ items: AdminPlacement[] }>("/admin/billing/placements");
  const packages = useData<{ items: AdminPackage[] }>("/admin/billing/packages");
  const act = useAction();
  const dialog = useAction();
  const [pl, setPl] = useState<AdminPlacement | null>(null);
  const [draft, setDraft] = useState<PackageDraft | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [removing, setRemoving] = useState<AdminPackage | null>(null);
  const savePlacement = async () => {
    if (!pl) return;
    const ok = await dialog.run(() => api.put(`/admin/billing/placements/${pl.key}`, { enabled: pl.enabled, max_live: Number(pl.max_live) || 1, priority: Number(pl.priority) || 0 }));
    if (ok) {
      setPl(null);
      act.setNotice(t("commerce.saved"));
      await placements.reload();
    }
  };
  const savePackage = async () => {
    if (!draft) return;
    const body = {
      name_en: draft.name_en,
      name_fa: draft.name_fa,
      description_en: draft.description_en,
      description_fa: draft.description_fa,
      duration_days: Number(draft.duration_days) || 0,
      sort_order: Number(draft.sort_order) || 0,
      enabled: draft.enabled,
    };
    const ok = await dialog.run(() => (draft.id ? api.patch(`/admin/billing/packages/${draft.id}`, body) : api.post("/admin/billing/packages", { ...body, placement: draft.placement, subject: draft.subject })));
    if (ok) {
      setDraft(null);
      act.setNotice(t("commerce.saved"));
      await packages.reload();
    }
  };
  const placementLabel = (k: string) => t(`promo.placement.${k}`);
  return (
    <>
      <Head title={t("commerce.promotions")} desc={t("commerce.promotionsDesc")} />
      <Notices act={act} />
      <section className="hk-panel">
        <h2>{t("commerce.placements")}</h2>
        <p className="hk-muted">{t("commerce.placementsHelp")}</p>
        {placements.error ? <Alert tone="danger">{errorText(placements.error, t)}</Alert> : null}
        {!placements.data && !placements.error ? <Loading rows={3} /> : null}
        {placements.data ? (
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("commerce.placement")}</th>
                  <th scope="col">{t("commerce.target")}</th>
                  <th scope="col">{t("commerce.maxLive")}</th>
                  <th scope="col">{t("commerce.liveNow")}</th>
                  <th scope="col">{t("common.status")}</th>
                  {edit ? (
                    <th scope="col">
                      <span className="hk-sr">{t("common.actions")}</span>
                    </th>
                  ) : null}
                </tr>
              </thead>
              <tbody>
                {placements.data.items.map((p) => (
                  <tr key={p.key}>
                    <td>
                      {placementLabel(p.key)}
                      <span className="hk-cell-sub">{t(`commerce.placementHelp.${p.key}`)}</span>
                    </td>
                    <td>{t(`commerce.targetKind.${p.target}`)}</td>
                    <td>{number(p.max_live)}</td>
                    <td>{number(p.live)}</td>
                    <td>{p.available ? <OnOffBadge on={p.enabled} /> : <Badge tone="neutral">{t("commerce.laterPhase")}</Badge>}</td>
                    {edit ? (
                      <td style={{ textAlign: "end" }}>
                        <Button variant="ghost" size="sm" icon="edit" disabled={!p.available} onClick={() => (dialog.setError(null), setPl(p))}>
                          {t("common.edit")}
                        </Button>
                      </td>
                    ) : null}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>
      <section className="hk-panel">
        <div className="hk-row" style={{ justifyContent: "space-between" }}>
          <h2>{t("commerce.packages")}</h2>
          {edit ? (
            <Button
              variant="secondary"
              icon="plus"
              onClick={() => (dialog.setError(null), setDraft({ placement: "home", subject: "business", name_en: "", name_fa: "", description_en: "", description_fa: "", duration_days: "", sort_order: "0", enabled: false }))}
            >
              {t("commerce.newPackage")}
            </Button>
          ) : null}
        </div>
        <p className="hk-muted">{t("commerce.packagesHelp")}</p>
        {packages.error ? <Alert tone="danger">{errorText(packages.error, t)}</Alert> : null}
        {packages.data && !packages.data.items.length ? <Empty title={t("commerce.noPackages")} tone="zafaran" /> : null}
        {packages.data?.items.map((p) => (
          <section key={p.id} className="hk-panel">
            <div className="hk-row" style={{ justifyContent: "space-between" }}>
              <div className="hk-row">
                <h3 className="hk-subhead">
                  <bdi>{planName(p, locale)}</bdi>
                </h3>
                <Badge tone="zafaran">{placementLabel(p.placement)}</Badge>
                <Badge tone="neutral">{t(`commerce.subject.${p.subject}`)}</Badge>
                <OnOffBadge on={p.enabled} />
              </div>
              <div className="hk-row">
                <Button variant="ghost" size="sm" onClick={() => setOpen(open === p.id ? null : p.id)} aria-expanded={open === p.id}>
                  {t("commerce.prices")}
                </Button>
                {edit ? (
                  <>
                    <Button
                      variant="ghost"
                      size="sm"
                      icon="edit"
                      onClick={() =>
                        (dialog.setError(null),
                        setDraft({ id: p.id, placement: p.placement, subject: p.subject, name_en: p.name_en, name_fa: p.name_fa, description_en: p.description_en, description_fa: p.description_fa, duration_days: String(p.duration_days), sort_order: String(p.sort_order), enabled: p.enabled }))
                      }
                    >
                      {t("common.edit")}
                    </Button>
                    <Button variant="ghost" size="sm" icon="x" onClick={() => setRemoving(p)}>
                      {t("common.delete")}
                    </Button>
                  </>
                ) : null}
              </div>
            </div>
            <p className="hk-muted hk-small">{t("promo.forDays", { count: p.duration_days, n: number(p.duration_days) })}</p>
            {open === p.id ? <PriceTable prices={p.prices as (PlanPrice & { enabled: boolean })[]} base={`/admin/billing/packages/${p.id}/prices`} patchBase="/admin/billing/package-prices" withInterval={false} canEdit={edit} onChange={packages.reload} /> : null}
          </section>
        ))}
      </section>

      <FormDialog open={!!pl} title={pl ? placementLabel(pl.key) : ""} submit={t("common.save")} busy={dialog.busy} onSubmit={() => void savePlacement()} onClose={() => setPl(null)}>
        <DialogError error={dialog.error} />
        {pl ? (
          <>
            <Check label={t("commerce.placementEnabled")} hint={t("commerce.placementEnabledHelp")} checked={pl.enabled} onChange={(v) => setPl({ ...pl, enabled: v })} />
            <Field label={t("commerce.maxLive")} help={t("commerce.maxLiveHelp")} type="number" min={1} max={50} dir="ltr" value={String(pl.max_live)} onChange={(e) => setPl({ ...pl, max_live: Number(e.target.value) })} error={fieldError(dialog.error, "max_live", t)} />
            <Field label={t("commerce.priority")} help={t("commerce.priorityHelp")} type="number" min={0} max={100} dir="ltr" value={String(pl.priority)} onChange={(e) => setPl({ ...pl, priority: Number(e.target.value) })} />
          </>
        ) : null}
      </FormDialog>
      <FormDialog open={!!draft} title={draft?.id ? t("commerce.editPackage") : t("commerce.newPackage")} submit={t("common.save")} busy={dialog.busy} onSubmit={() => void savePackage()} onClose={() => setDraft(null)}>
        <DialogError error={dialog.error} />
        {draft ? (
          <>
            {!draft.id ? (
              <div className="hk-row" style={{ alignItems: "flex-start" }}>
                <SelectField label={t("commerce.placement")} value={draft.placement} onChange={(v) => setDraft({ ...draft, placement: v as PlacementKey })} error={fieldError(dialog.error, "placement", t)}>
                  {(placements.data?.items ?? []).map((p) => (
                    <option key={p.key} value={p.key} disabled={!p.available}>
                      {placementLabel(p.key)}
                    </option>
                  ))}
                </SelectField>
                <SelectField label={t("commerce.subjectLabel")} value={draft.subject} onChange={(v) => setDraft({ ...draft, subject: v as "business" | "event" })}>
                  <option value="business">{t("commerce.subject.business")}</option>
                  <option value="event">{t("commerce.subject.event")}</option>
                </SelectField>
              </div>
            ) : null}
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <Field label={t("common.nameFa")} lang="fa" dir="rtl" value={draft.name_fa} maxLength={80} onChange={(e) => setDraft({ ...draft, name_fa: e.target.value })} error={fieldError(dialog.error, "name_fa", t)} />
              <Field label={t("common.nameEn")} lang="en" dir="ltr" value={draft.name_en} maxLength={80} onChange={(e) => setDraft({ ...draft, name_en: e.target.value })} error={fieldError(dialog.error, "name_en", t)} />
            </div>
            <TextArea label={t("commerce.descFa")} lang="fa" dir="rtl" value={draft.description_fa} maxLength={500} onChange={(v) => setDraft({ ...draft, description_fa: v })} />
            <TextArea label={t("commerce.descEn")} lang="en" dir="ltr" value={draft.description_en} maxLength={500} onChange={(v) => setDraft({ ...draft, description_en: v })} />
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <Field label={t("commerce.durationDays")} type="number" min={1} max={366} dir="ltr" value={draft.duration_days} onChange={(e) => setDraft({ ...draft, duration_days: e.target.value })} error={fieldError(dialog.error, "duration_days", t)} />
              <Field label={t("commerce.sortOrder")} type="number" min={0} max={1000} dir="ltr" value={draft.sort_order} onChange={(e) => setDraft({ ...draft, sort_order: e.target.value })} />
            </div>
            <Check label={t("commerce.packageEnabled")} hint={t("commerce.priceEnabledHelp")} checked={draft.enabled} onChange={(v) => setDraft({ ...draft, enabled: v })} />
          </>
        ) : null}
      </FormDialog>
      <ConfirmDialog
        open={!!removing}
        title={t("commerce.deletePackage")}
        confirm={t("common.delete")}
        busy={act.busy}
        onCancel={() => setRemoving(null)}
        onConfirm={() => void act.run(async () => (await api.del(`/admin/billing/packages/${removing!.id}`), await packages.reload()), t("commerce.deleted")).then(() => setRemoving(null))}
      >
        <p>{t("commerce.deletePackageBody")}</p>
      </ConfirmDialog>
    </>
  );
}

/* ---------- discounts ---------- */

type Discount = {
  id: string;
  code: string;
  description: string;
  kind: "percent" | "fixed";
  percent: string | null;
  amount_minor: number | null;
  currency: string | null;
  minor_units: number | null;
  duration: "once" | "repeating" | "forever";
  duration_months: number | null;
  applies_to: "all" | "plans" | "packages";
  first_purchase_only: boolean;
  max_redemptions: number | null;
  per_customer_limit: number | null;
  trial_days: number;
  starts_at: string | null;
  ends_at: string | null;
  enabled: boolean;
  redeemed: number;
};

type DiscountDraft = {
  code: string;
  description: string;
  kind: "percent" | "fixed";
  percent: string;
  amount: string;
  currency_id: string;
  duration: "once" | "repeating" | "forever";
  duration_months: string;
  applies_to: "all" | "plans" | "packages";
  country_codes: string;
  first_purchase_only: boolean;
  max_redemptions: string;
  per_customer_limit: string;
  trial_days: string;
  starts_on: string;
  ends_on: string;
  enabled: boolean;
};

const optInt = (s: string) => (s.trim() ? Number(s) : null);
const dayIso = (d: string) => (d ? `${d}T00:00:00Z` : null);

export function CommerceDiscounts() {
  const { t, number, date } = useI18n();
  const { can } = useSession();
  const edit = can("billing.configure");
  const list = useData<{ items: Discount[] }>("/admin/billing/discounts");
  const { currencies } = useCatalogue();
  const act = useAction();
  const dialog = useAction();
  const [draft, setDraft] = useState<DiscountDraft | null>(null);
  const [removing, setRemoving] = useState<Discount | null>(null);
  const cur = currencies.find((c) => c.id === draft?.currency_id);
  const save = async () => {
    if (!draft) return;
    const amount = cur ? majorToMinor(draft.amount, cur.minor_units) : null;
    const body = {
      code: draft.code,
      description: draft.description,
      kind: draft.kind,
      percent: draft.kind === "percent" ? draft.percent : null,
      amount_minor: draft.kind === "fixed" ? amount : null,
      currency_id: draft.kind === "fixed" ? draft.currency_id || null : null,
      duration: draft.duration,
      duration_months: draft.duration === "repeating" ? optInt(draft.duration_months) : null,
      applies_to: draft.applies_to,
      country_codes: draft.country_codes
        .split(/[\s,،]+/)
        .map((x) => x.trim().toUpperCase())
        .filter(Boolean),
      first_purchase_only: draft.first_purchase_only,
      max_redemptions: optInt(draft.max_redemptions),
      per_customer_limit: optInt(draft.per_customer_limit),
      trial_days: Number(draft.trial_days) || 0,
      starts_at: dayIso(draft.starts_on),
      ends_at: dayIso(draft.ends_on),
      enabled: draft.enabled,
    };
    const ok = await dialog.run(() => api.post("/admin/billing/discounts", body));
    if (ok) {
      setDraft(null);
      act.setNotice(t("commerce.saved"));
      await list.reload();
    }
  };
  return (
    <>
      <Head title={t("commerce.discounts")} desc={t("commerce.discountsDesc")} />
      <Notices act={act} />
      {edit ? (
        <div>
          <Button
            icon="plus"
            onClick={() =>
              (dialog.setError(null),
              setDraft({
                code: "",
                description: "",
                kind: "percent",
                percent: "",
                amount: "",
                currency_id: "",
                duration: "once",
                duration_months: "",
                applies_to: "all",
                country_codes: "",
                first_purchase_only: false,
                max_redemptions: "",
                per_customer_limit: "",
                trial_days: "0",
                starts_on: "",
                ends_on: "",
                enabled: false,
              }))
            }
          >
            {t("commerce.newDiscount")}
          </Button>
        </div>
      ) : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {!list.data && !list.error ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={t("commerce.noDiscounts")} tone="zafaran" /> : null}
      {list.data && list.data.items.length ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("commerce.code")}</th>
                <th scope="col">{t("commerce.discountValue")}</th>
                <th scope="col">{t("commerce.appliesTo")}</th>
                <th scope="col">{t("commerce.redeemed")}</th>
                <th scope="col">{t("commerce.validity")}</th>
                <th scope="col">{t("common.status")}</th>
                {edit ? (
                  <th scope="col">
                    <span className="hk-sr">{t("common.actions")}</span>
                  </th>
                ) : null}
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((d) => (
                <tr key={d.id}>
                  <td>
                    <bdi className="hk-mono">{d.code}</bdi>
                    {d.description ? <span className="hk-cell-sub">{d.description}</span> : null}
                  </td>
                  <td>
                    {d.kind === "percent" ? t("commerce.percentOff", { percent: Number(d.percent) }) : d.amount_minor != null && d.currency ? <Price minor={d.amount_minor} currency={d.currency} units={d.minor_units ?? 2} /> : "—"}
                    <span className="hk-cell-sub">{d.duration === "repeating" ? t("commerce.durationMonths", { count: d.duration_months ?? 1 }) : t(`commerce.duration.${d.duration}`)}</span>
                  </td>
                  <td>{t(`commerce.applies.${d.applies_to}`)}</td>
                  <td>{d.max_redemptions ? t("commerce.redeemedOf", { n: number(d.redeemed), max: number(d.max_redemptions) }) : number(d.redeemed)}</td>
                  <td>{d.starts_at || d.ends_at ? t("billing.periodRange", { from: d.starts_at ? date(d.starts_at) : "—", to: d.ends_at ? date(d.ends_at) : "—" }) : t("commerce.always")}</td>
                  <td>
                    <OnOffBadge on={d.enabled} />
                  </td>
                  {edit ? (
                    <td style={{ textAlign: "end", whiteSpace: "nowrap" }}>
                      <Button variant="ghost" size="sm" busy={act.busy} onClick={() => void act.run(async () => (await api.patch(`/admin/billing/discounts/${d.id}`, { enabled: !d.enabled }), await list.reload()), t("commerce.saved"))}>
                        {d.enabled ? t("common.disable") : t("common.enable")}
                      </Button>
                      <Button variant="ghost" size="sm" icon="x" onClick={() => setRemoving(d)}>
                        {t("common.delete")}
                      </Button>
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <FormDialog open={!!draft} title={t("commerce.newDiscount")} submit={t("common.save")} busy={dialog.busy} onSubmit={() => void save()} onClose={() => setDraft(null)}>
        <DialogError error={dialog.error} />
        {draft ? (
          <>
            <Field label={t("commerce.code")} help={t("commerce.codeHelp")} dir="ltr" value={draft.code} maxLength={40} onChange={(e) => setDraft({ ...draft, code: e.target.value.toUpperCase() })} error={fieldError(dialog.error, "code", t)} />
            <Field label={t("commerce.internalNote")} help={t("common.optional")} value={draft.description} maxLength={300} onChange={(e) => setDraft({ ...draft, description: e.target.value })} />
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <SelectField label={t("commerce.discountKind")} value={draft.kind} onChange={(v) => setDraft({ ...draft, kind: v as "percent" | "fixed" })}>
                <option value="percent">{t("commerce.kind.percent")}</option>
                <option value="fixed">{t("commerce.kind.fixed")}</option>
              </SelectField>
              {draft.kind === "percent" ? (
                <Field label={t("commerce.percent")} dir="ltr" inputMode="decimal" value={draft.percent} onChange={(e) => setDraft({ ...draft, percent: e.target.value })} error={fieldError(dialog.error, "percent", t)} />
              ) : (
                <>
                  <SelectField label={t("commerce.currency")} value={draft.currency_id} onChange={(v) => setDraft({ ...draft, currency_id: v })} error={fieldError(dialog.error, "currency_id", t)}>
                    <option value="">{t("commerce.chooseCurrency")}</option>
                    {currencies.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.code}
                      </option>
                    ))}
                  </SelectField>
                  <Field label={t("commerce.amount")} dir="ltr" inputMode="decimal" value={draft.amount} onChange={(e) => setDraft({ ...draft, amount: e.target.value })} error={fieldError(dialog.error, "amount_minor", t)} />
                </>
              )}
            </div>
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <SelectField label={t("commerce.durationLabel")} value={draft.duration} onChange={(v) => setDraft({ ...draft, duration: v as DiscountDraft["duration"] })}>
                {(["once", "repeating", "forever"] as const).map((k) => (
                  <option key={k} value={k}>
                    {t(`commerce.duration.${k}`)}
                  </option>
                ))}
              </SelectField>
              {draft.duration === "repeating" ? (
                <Field label={t("commerce.months")} type="number" min={1} max={36} dir="ltr" value={draft.duration_months} onChange={(e) => setDraft({ ...draft, duration_months: e.target.value })} error={fieldError(dialog.error, "duration_months", t)} />
              ) : null}
            </div>
            <SelectField label={t("commerce.appliesTo")} value={draft.applies_to} onChange={(v) => setDraft({ ...draft, applies_to: v as DiscountDraft["applies_to"] })}>
              {(["all", "plans", "packages"] as const).map((k) => (
                <option key={k} value={k}>
                  {t(`commerce.applies.${k}`)}
                </option>
              ))}
            </SelectField>
            <Field label={t("commerce.countryCodes")} help={t("commerce.countryCodesHelp")} dir="ltr" value={draft.country_codes} onChange={(e) => setDraft({ ...draft, country_codes: e.target.value })} error={fieldError(dialog.error, "country_codes", t)} />
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <Field label={t("commerce.maxRedemptions")} help={t("common.optional")} type="number" min={1} dir="ltr" value={draft.max_redemptions} onChange={(e) => setDraft({ ...draft, max_redemptions: e.target.value })} />
              <Field label={t("commerce.perCustomer")} help={t("common.optional")} type="number" min={1} dir="ltr" value={draft.per_customer_limit} onChange={(e) => setDraft({ ...draft, per_customer_limit: e.target.value })} />
              <Field label={t("commerce.trialDays")} help={t("commerce.discountTrialHelp")} type="number" min={0} max={365} dir="ltr" value={draft.trial_days} onChange={(e) => setDraft({ ...draft, trial_days: e.target.value })} />
            </div>
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <DatePicker label={t("commerce.startsOn")} value={draft.starts_on} onChange={(v) => setDraft({ ...draft, starts_on: v })} />
              <DatePicker label={t("commerce.endsOn")} value={draft.ends_on} onChange={(v) => setDraft({ ...draft, ends_on: v })} error={fieldError(dialog.error, "ends_at", t)} />
            </div>
            <Check label={t("commerce.firstPurchaseOnly")} checked={draft.first_purchase_only} onChange={(v) => setDraft({ ...draft, first_purchase_only: v })} />
            <Check label={t("commerce.discountEnabled")} hint={t("commerce.discountEnabledHelp")} checked={draft.enabled} onChange={(v) => setDraft({ ...draft, enabled: v })} />
          </>
        ) : null}
      </FormDialog>
      <ConfirmDialog
        open={!!removing}
        title={t("commerce.deleteDiscount")}
        confirm={t("common.delete")}
        busy={act.busy}
        onCancel={() => setRemoving(null)}
        onConfirm={() => void act.run(async () => (await api.del(`/admin/billing/discounts/${removing!.id}`), await list.reload()), t("commerce.deleted")).then(() => setRemoving(null))}
      >
        <p>{t("commerce.deleteDiscountBody")}</p>
      </ConfirmDialog>
    </>
  );
}

/* ---------- tax ---------- */

type TaxRate = { id: string; country_id: string; region_id: string | null; name_en: string; name_fa: string; percent: string; inclusive: boolean; enabled: boolean };
type TaxDraft = { id?: string; country: string; region_id: string; name_en: string; name_fa: string; percent: string; inclusive: boolean; enabled: boolean };

export function CommerceTax() {
  const { t, locale } = useI18n();
  const { can } = useSession();
  const edit = can("billing.configure");
  const list = useData<{ items: TaxRate[] }>("/admin/billing/tax-rates");
  const { countries } = useCatalogue();
  const act = useAction();
  const dialog = useAction();
  const [draft, setDraft] = useState<TaxDraft | null>(null);
  const [removing, setRemoving] = useState<TaxRate | null>(null);
  const country = countries.find((c) => c.id === draft?.country);
  const regions = useData<(Named & { id: string })[]>(country && !draft?.id ? `/geo/countries/${country.code}/regions` : null);
  const countryName = (id: string) => localName(countries.find((c) => c.id === id) ?? null, locale);
  const save = async () => {
    if (!draft) return;
    const body = { name_en: draft.name_en, name_fa: draft.name_fa, percent: draft.percent.replace(/[٫,]/g, "."), inclusive: draft.inclusive, enabled: draft.enabled };
    const ok = await dialog.run(() =>
      draft.id ? api.patch(`/admin/billing/tax-rates/${draft.id}`, body) : api.post("/admin/billing/tax-rates", { ...body, country_id: draft.country, region_id: draft.region_id || null }),
    );
    if (ok) {
      setDraft(null);
      act.setNotice(t("commerce.saved"));
      await list.reload();
    }
  };
  return (
    <>
      <Head title={t("commerce.tax")} desc={t("commerce.taxDesc")} />
      <Notices act={act} />
      {edit ? (
        <div>
          <Button icon="plus" onClick={() => (dialog.setError(null), setDraft({ country: "", region_id: "", name_en: "", name_fa: "", percent: "", inclusive: false, enabled: false }))}>
            {t("commerce.newTax")}
          </Button>
        </div>
      ) : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {!list.data && !list.error ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={t("commerce.noTax")} tone="zafaran" /> : null}
      {list.data && list.data.items.length ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("commerce.country")}</th>
                <th scope="col">{t("commerce.taxName")}</th>
                <th scope="col">{t("commerce.percent")}</th>
                <th scope="col">{t("commerce.inclusive")}</th>
                <th scope="col">{t("common.status")}</th>
                {edit ? (
                  <th scope="col">
                    <span className="hk-sr">{t("common.actions")}</span>
                  </th>
                ) : null}
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((r) => (
                <tr key={r.id}>
                  <td>
                    <bdi>{countryName(r.country_id)}</bdi>
                    {r.region_id ? <span className="hk-cell-sub">{t("commerce.regionOnly")}</span> : null}
                  </td>
                  <td>
                    <bdi>{locale === "fa" ? r.name_fa : r.name_en}</bdi>
                  </td>
                  <td>
                    <bdi className="hk-ltr">{Number(r.percent)}%</bdi>
                  </td>
                  <td>{r.inclusive ? t("commerce.inclusiveYes") : t("commerce.inclusiveNo")}</td>
                  <td>
                    <OnOffBadge on={r.enabled} />
                  </td>
                  {edit ? (
                    <td style={{ textAlign: "end", whiteSpace: "nowrap" }}>
                      <Button variant="ghost" size="sm" icon="edit" onClick={() => (dialog.setError(null), setDraft({ id: r.id, country: r.country_id, region_id: r.region_id ?? "", name_en: r.name_en, name_fa: r.name_fa, percent: r.percent, inclusive: r.inclusive, enabled: r.enabled }))}>
                        {t("common.edit")}
                      </Button>
                      <Button variant="ghost" size="sm" icon="x" onClick={() => setRemoving(r)}>
                        {t("common.delete")}
                      </Button>
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <FormDialog open={!!draft} title={draft?.id ? t("commerce.editTax") : t("commerce.newTax")} submit={t("common.save")} busy={dialog.busy} onSubmit={() => void save()} onClose={() => setDraft(null)}>
        <DialogError error={dialog.error} />
        {draft ? (
          <>
            {!draft.id ? (
              <div className="hk-row" style={{ alignItems: "flex-start" }}>
                <SelectField label={t("commerce.country")} value={draft.country} onChange={(v) => setDraft({ ...draft, country: v, region_id: "" })} error={fieldError(dialog.error, "country_id", t)}>
                  <option value="">{t("commerce.chooseCountry")}</option>
                  {countries.map((c) => (
                    <option key={c.id} value={c.id}>
                      {localName(c, locale)}
                    </option>
                  ))}
                </SelectField>
                {regions.data && regions.data.length ? (
                  <SelectField label={t("commerce.region")} value={draft.region_id} onChange={(v) => setDraft({ ...draft, region_id: v })} error={fieldError(dialog.error, "region_id", t)}>
                    <option value="">{t("commerce.wholeCountry")}</option>
                    {regions.data.map((r) => (
                      <option key={r.id} value={r.id}>
                        {localName(r, locale)}
                      </option>
                    ))}
                  </SelectField>
                ) : null}
              </div>
            ) : null}
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <Field label={t("common.nameFa")} lang="fa" dir="rtl" value={draft.name_fa} maxLength={60} onChange={(e) => setDraft({ ...draft, name_fa: e.target.value })} error={fieldError(dialog.error, "name_fa", t)} />
              <Field label={t("common.nameEn")} lang="en" dir="ltr" value={draft.name_en} maxLength={60} onChange={(e) => setDraft({ ...draft, name_en: e.target.value })} error={fieldError(dialog.error, "name_en", t)} />
            </div>
            <Field label={t("commerce.percent")} help={t("commerce.percentHelp")} dir="ltr" inputMode="decimal" value={draft.percent} onChange={(e) => setDraft({ ...draft, percent: e.target.value })} error={fieldError(dialog.error, "percent", t)} />
            <Check label={t("commerce.inclusive")} hint={t("commerce.inclusiveHelp")} checked={draft.inclusive} onChange={(v) => setDraft({ ...draft, inclusive: v })} />
            <Check label={t("commerce.taxEnabled")} checked={draft.enabled} onChange={(v) => setDraft({ ...draft, enabled: v })} />
          </>
        ) : null}
      </FormDialog>
      <ConfirmDialog
        open={!!removing}
        title={t("commerce.deleteTax")}
        confirm={t("common.delete")}
        busy={act.busy}
        onCancel={() => setRemoving(null)}
        onConfirm={() => void act.run(async () => (await api.del(`/admin/billing/tax-rates/${removing!.id}`), await list.reload()), t("commerce.deleted")).then(() => setRemoving(null))}
      >
        <p>{t("commerce.deleteTaxBody")}</p>
      </ConfirmDialog>
    </>
  );
}

/* ---------- subscriptions ---------- */

type AdminSub = {
  id: string;
  business: { id: string; name: string; slug: string } | null;
  plan: { id: string; key: string; name_en: string; name_fa: string };
  status: SubscriptionStatus;
  interval: "month" | "year" | null;
  source: "payment" | "admin";
  current_period_end: string | null;
  cancel_at_period_end: boolean;
  grace_until: string | null;
  payer: { id: string; name: string; email: string } | null;
  note: string;
  ended_reason: string | null;
  payments?: AdminPayment[];
};

/** Find a business or an event by name (administrators). */
function SubjectSearch({ kind, value, onChange }: { kind: "business" | "event"; value: { id: string; name: string } | null; onChange: (v: { id: string; name: string } | null) => void }) {
  const { t } = useI18n();
  const [q, setQ] = useState("");
  const url = q.trim().length >= 2 ? (kind === "business" ? `/admin/directory/businesses?${new URLSearchParams({ q, size: "6" })}` : `/admin/events/list?${new URLSearchParams({ q, size: "6" })}`) : null;
  const res = useData<Page<{ id: string; name?: string; title?: string }>>(url);
  if (value)
    return (
      <div className="hk-row">
        <Badge tone="firuzeh" icon="check">
          <bdi>{value.name}</bdi>
        </Badge>
        <Button variant="ghost" size="sm" onClick={() => onChange(null)}>
          {t("commerce.change")}
        </Button>
      </div>
    );
  return (
    <div className="hk-stack">
      <Field label={kind === "business" ? t("commerce.findBusiness") : t("commerce.findEvent")} icon="search" value={q} onChange={(e) => setQ(e.target.value)} />
      {res.data?.items.length ? (
        <div className="hk-row">
          {res.data.items.map((x) => (
            <Button key={x.id} variant="secondary" size="sm" onClick={() => onChange({ id: x.id, name: x.name ?? x.title ?? "" })}>
              <bdi>{x.name ?? x.title}</bdi>
            </Button>
          ))}
        </div>
      ) : res.data ? (
        <p className="hk-muted hk-small">{t("common.noResults")}</p>
      ) : null}
    </div>
  );
}

export function CommerceSubscriptions({ initialStatus }: { initialStatus?: string }) {
  const { t, locale, date } = useI18n();
  const { can } = useSession();
  const grant = can("billing.grant");
  const [status, setStatus] = useState(initialStatus || "live");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ page: String(page) });
  if (status !== "all") params.set("status", status);
  if (q.trim()) params.set("q", q.trim());
  const list = useData<Page<AdminSub>>(`/admin/billing/subscriptions?${params}`);
  const plans = useData<{ items: AdminPlan[] }>("/admin/billing/plans");
  const act = useAction();
  const dialog = useAction();
  const [granting, setGranting] = useState<{ business: { id: string; name: string } | null; plan_id: string; days: string; note: string } | null>(null);
  const [acting, setActing] = useState<{ sub: AdminSub; kind: "extend" | "end"; days: string; note: string } | null>(null);
  const [detail, setDetail] = useState<string | null>(null);
  const shown = useData<AdminSub>(detail ? `/admin/billing/subscriptions/${detail}` : null);
  const doGrant = async () => {
    if (!granting?.business) return;
    const ok = await dialog.run(() => api.post("/admin/billing/subscriptions", { business_id: granting.business!.id, plan_id: granting.plan_id, days: Number(granting.days) || 0, note: granting.note }));
    if (ok) {
      setGranting(null);
      act.setNotice(t("commerce.granted"));
      await list.reload();
    }
  };
  const doAct = async () => {
    if (!acting) return;
    const ok = await dialog.run(() => api.post(`/admin/billing/subscriptions/${acting.sub.id}/${acting.kind}`, acting.kind === "extend" ? { days: Number(acting.days) || 0, note: acting.note } : { note: acting.note }));
    if (ok) {
      setActing(null);
      act.setNotice(acting.kind === "extend" ? t("commerce.extended") : t("commerce.ended"));
      await list.reload();
    }
  };
  return (
    <>
      <Head title={t("commerce.subscriptions")} desc={t("commerce.subscriptionsDesc")} />
      <Notices act={act} />
      <div className="hk-row" style={{ justifyContent: "space-between" }}>
        <FilterTabs
          label={t("common.filter")}
          value={status}
          onChange={(v) => (setStatus(v), setPage(1))}
          options={["live", "trialing", "active", "past_due", "paused", "canceled", "expired", "all"].map((k) => ({ key: k, label: k === "live" ? t("commerce.live") : k === "all" ? t("common.all") : t(`billing.status.${k}`) }))}
        />
        {grant ? (
          <Button icon="plus" onClick={() => (dialog.setError(null), setGranting({ business: null, plan_id: "", days: "30", note: "" }))}>
            {t("commerce.grantPlan")}
          </Button>
        ) : null}
      </div>
      <Field label={t("common.search")} icon="search" value={q} onChange={(e) => (setQ(e.target.value), setPage(1))} />
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {!list.data && !list.error ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={t("commerce.noSubscriptions")} /> : null}
      {list.data && list.data.items.length ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("commerce.business")}</th>
                <th scope="col">{t("commerce.plan")}</th>
                <th scope="col">{t("common.status")}</th>
                <th scope="col">{t("commerce.periodEnd")}</th>
                <th scope="col">{t("commerce.source")}</th>
                <th scope="col">
                  <span className="hk-sr">{t("common.actions")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((s) => (
                <tr key={s.id}>
                  <td>
                    {s.business ? (
                      <Link href={`/${locale}/account/businesses/${s.business.id}/membership`}>
                        <bdi>{s.business.name}</bdi>
                      </Link>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td>
                    <bdi>{planName(s.plan, locale)}</bdi>
                    {s.interval ? <span className="hk-cell-sub">{t(`billing.interval.${s.interval}`)}</span> : null}
                  </td>
                  <td>
                    <SubscriptionBadge status={s.status} />
                    {s.cancel_at_period_end ? <span className="hk-cell-sub">{t("commerce.cancelsAtEnd")}</span> : null}
                    {s.grace_until && s.status === "past_due" ? <span className="hk-cell-sub">{t("commerce.graceUntil", { date: date(s.grace_until) })}</span> : null}
                  </td>
                  <td>{s.current_period_end ? date(s.current_period_end) : "—"}</td>
                  <td>{t(`commerce.subSource.${s.source}`)}</td>
                  <td style={{ textAlign: "end", whiteSpace: "nowrap" }}>
                    <Button variant="ghost" size="sm" onClick={() => setDetail(s.id)}>
                      {t("commerce.details")}
                    </Button>
                    {grant && s.source === "admin" && ["active", "trialing", "past_due", "paused"].includes(s.status) ? (
                      <Button variant="ghost" size="sm" onClick={() => (dialog.setError(null), setActing({ sub: s, kind: "extend", days: "30", note: "" }))}>
                        {t("commerce.extend")}
                      </Button>
                    ) : null}
                    {grant && ["active", "trialing", "past_due", "paused"].includes(s.status) ? (
                      <Button variant="ghost" size="sm" icon="x" onClick={() => (dialog.setError(null), setActing({ sub: s, kind: "end", days: "", note: "" }))}>
                        {t("commerce.endNow")}
                      </Button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {list.data ? <Pager page={list.data.page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}

      <FormDialog open={!!granting} title={t("commerce.grantPlan")} submit={t("commerce.grant")} busy={dialog.busy} onSubmit={() => void doGrant()} onClose={() => setGranting(null)}>
        <DialogError error={dialog.error} />
        <Alert tone="info">{t("commerce.grantHelp")}</Alert>
        {granting ? (
          <>
            <SubjectSearch kind="business" value={granting.business} onChange={(v) => setGranting({ ...granting, business: v })} />
            <SelectField label={t("commerce.plan")} value={granting.plan_id} onChange={(v) => setGranting({ ...granting, plan_id: v })} error={fieldError(dialog.error, "plan_id", t)}>
              <option value="">{t("commerce.choosePlan")}</option>
              {(plans.data?.items ?? [])
                .filter((p) => !p.is_free)
                .map((p) => (
                  <option key={p.id} value={p.id}>
                    {planName(p, locale)}
                  </option>
                ))}
            </SelectField>
            <Field label={t("commerce.days")} type="number" min={1} max={3660} dir="ltr" value={granting.days} onChange={(e) => setGranting({ ...granting, days: e.target.value })} error={fieldError(dialog.error, "days", t)} />
            <TextArea label={t("commerce.reasonNote")} value={granting.note} maxLength={500} required onChange={(v) => setGranting({ ...granting, note: v })} error={fieldError(dialog.error, "note", t)} />
          </>
        ) : null}
      </FormDialog>
      <FormDialog
        open={!!acting}
        danger={acting?.kind === "end"}
        title={acting?.kind === "extend" ? t("commerce.extend") : t("commerce.endNow")}
        submit={acting?.kind === "extend" ? t("commerce.extend") : t("commerce.endNow")}
        busy={dialog.busy}
        onSubmit={() => void doAct()}
        onClose={() => setActing(null)}
      >
        <DialogError error={dialog.error} />
        {acting ? (
          <>
            <p>{acting.kind === "end" ? t("commerce.endHelp") : t("commerce.extendHelp")}</p>
            {acting.kind === "extend" ? <Field label={t("commerce.days")} type="number" min={1} dir="ltr" value={acting.days} onChange={(e) => setActing({ ...acting, days: e.target.value })} error={fieldError(dialog.error, "days", t)} /> : null}
            <TextArea label={t("commerce.reasonNote")} value={acting.note} maxLength={500} required onChange={(v) => setActing({ ...acting, note: v })} error={fieldError(dialog.error, "note", t)} />
          </>
        ) : null}
      </FormDialog>
      <FormDialog open={!!detail} title={t("commerce.subscription")} submit={t("common.close")} onSubmit={() => setDetail(null)} onClose={() => setDetail(null)}>
        {shown.error ? <Alert tone="danger">{errorText(shown.error, t)}</Alert> : null}
        {!shown.data && !shown.error ? <Loading rows={3} /> : null}
        {shown.data ? (
          <>
            <dl className="hk-kv">
              <dt>{t("commerce.business")}</dt>
              <dd>
                <bdi>{shown.data.business?.name ?? "—"}</bdi>
              </dd>
              <dt>{t("commerce.plan")}</dt>
              <dd>
                <bdi>{planName(shown.data.plan, locale)}</bdi>
              </dd>
              <dt>{t("common.status")}</dt>
              <dd>
                <SubscriptionBadge status={shown.data.status} />
              </dd>
              <dt>{t("commerce.payer")}</dt>
              <dd>{shown.data.payer ? <bdi className="hk-ltr">{shown.data.payer.email}</bdi> : "—"}</dd>
              {shown.data.note ? (
                <>
                  <dt>{t("commerce.note")}</dt>
                  <dd>{shown.data.note}</dd>
                </>
              ) : null}
              {shown.data.ended_reason ? (
                <>
                  <dt>{t("commerce.endedReason")}</dt>
                  <dd className="hk-mono">{shown.data.ended_reason}</dd>
                </>
              ) : null}
            </dl>
            <h3 className="hk-subhead">{t("billing.history")}</h3>
            <PaymentRows items={shown.data.payments ?? []} />
            <p className="hk-muted hk-small">{t("commerce.paymentsCount", { count: shown.data.payments?.length ?? 0 })}</p>
          </>
        ) : null}
      </FormDialog>
    </>
  );
}

/* ---------- payments and refunds ---------- */

type AdminPayment = Payment & {
  payer: { id: string; name: string; email: string } | null;
  business: { id: string; name: string } | null;
  provider_ref: string | null;
};
type PaymentDetail = AdminPayment & {
  refunds: { id: string; amount_minor: number; reason: string; note: string; status: string; created_at: string }[];
  disputes: Dispute[];
  invoices: { id: string; number: string; kind: "invoice" | "credit_note"; total_minor: number }[];
};

function PaymentRows({ items, onOpen }: { items: AdminPayment[]; onOpen?: (id: string) => void }) {
  const { t, date } = useI18n();
  if (!items.length) return <p className="hk-muted">{t("billing.noPayments")}</p>;
  return (
    <div className="hk-table-wrap">
      <table className="hk-table">
        <thead>
          <tr>
            <th scope="col">{t("billing.date")}</th>
            <th scope="col">{t("billing.item")}</th>
            <th scope="col">{t("billing.amount")}</th>
            <th scope="col">{t("common.status")}</th>
            {onOpen ? (
              <th scope="col">
                <span className="hk-sr">{t("common.actions")}</span>
              </th>
            ) : null}
          </tr>
        </thead>
        <tbody>
          {items.map((p) => (
            <tr key={p.id}>
              <td>{date(p.paid_at ?? p.created_at)}</td>
              <td>
                {t(`billing.kind.${p.kind}`)}
                {p.business ? (
                  <span className="hk-cell-sub">
                    <bdi>{p.business.name}</bdi>
                  </span>
                ) : null}
                {p.payer ? (
                  <span className="hk-cell-sub">
                    <bdi className="hk-ltr">{p.payer.email}</bdi>
                  </span>
                ) : null}
              </td>
              <td>
                <Price minor={p.total_minor} currency={p.currency} units={p.minor_units} />
                {p.refunded_minor ? (
                  <span className="hk-cell-sub">
                    {t("billing.refundedAmount")} <Price minor={p.refunded_minor} currency={p.currency} units={p.minor_units} />
                  </span>
                ) : null}
              </td>
              <td>
                <PaymentBadge status={p.status} />
              </td>
              {onOpen ? (
                <td style={{ textAlign: "end" }}>
                  <Button variant="ghost" size="sm" onClick={() => onOpen(p.id)}>
                    {t("commerce.details")}
                  </Button>
                </td>
              ) : null}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const REFUND_REASONS = ["requested_by_customer", "duplicate", "fraudulent", "service_problem", "other"] as const;

function PaymentDialog({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
  const { t, locale, date } = useI18n();
  const { can } = useSession();
  const data = useData<PaymentDetail>(`/admin/billing/payments/${id}`);
  const dialog = useAction();
  const [refund, setRefund] = useState<{ amount: string; reason: (typeof REFUND_REASONS)[number]; note: string; end_benefit: boolean } | null>(null);
  const p = data.data;
  const left = p ? p.total_minor - p.refunded_minor : 0;
  const canRefund = !!p && can("billing.refund") && ["succeeded", "partially_refunded"].includes(p.status) && left > 0;
  const [bad, setBad] = useState(false);
  const submit = async () => {
    if (!p || !refund) return onClose();
    const minor = majorToMinor(refund.amount, p.minor_units);
    if (minor == null || minor <= 0 || minor > left) return setBad(true);
    const ok = await dialog.run(() => api.post(`/admin/billing/payments/${p.id}/refund`, { amount_minor: minor, reason: refund.reason, note: refund.note, end_benefit: refund.end_benefit }));
    if (ok) {
      setRefund(null);
      await data.reload();
      onChanged();
    }
  };
  return (
    <FormDialog open title={t("commerce.payment")} submit={refund ? t("commerce.refund") : t("common.close")} danger={!!refund} busy={dialog.busy} onSubmit={() => void submit()} onClose={onClose}>
      {data.error ? <Alert tone="danger">{errorText(data.error, t)}</Alert> : null}
      {!p && !data.error ? <Loading rows={3} /> : null}
      {p ? (
        <>
          <dl className="hk-kv">
            <dt>{t("common.status")}</dt>
            <dd>
              <PaymentBadge status={p.status} />
            </dd>
            <dt>{t("billing.item")}</dt>
            <dd>
              <bdi>{p.item ? (locale === "fa" ? p.item.name_fa : p.item.name_en) || t(`billing.kind.${p.kind}`) : t(`billing.kind.${p.kind}`)}</bdi>
            </dd>
            <dt>{t("billing.total")}</dt>
            <dd>
              <Price minor={p.total_minor} currency={p.currency} units={p.minor_units} />
            </dd>
            {p.discount_minor ? (
              <>
                <dt>{t("billing.discount")}</dt>
                <dd>
                  <Price minor={p.discount_minor} currency={p.currency} units={p.minor_units} />
                </dd>
              </>
            ) : null}
            {p.tax_minor ? (
              <>
                <dt>{t("commerce.taxAmount")}</dt>
                <dd>
                  <Price minor={p.tax_minor} currency={p.currency} units={p.minor_units} />
                </dd>
              </>
            ) : null}
            {p.refunded_minor ? (
              <>
                <dt>{t("billing.refundedAmount")}</dt>
                <dd>
                  <Price minor={p.refunded_minor} currency={p.currency} units={p.minor_units} />
                </dd>
              </>
            ) : null}
            <dt>{t("commerce.payer")}</dt>
            <dd>{p.payer ? <bdi className="hk-ltr">{p.payer.email}</bdi> : "—"}</dd>
            <dt>{t("commerce.providerRef")}</dt>
            <dd>
              <bdi className="hk-mono">{p.provider_ref ?? "—"}</bdi>
            </dd>
            {p.failure_code ? (
              <>
                <dt>{t("commerce.failure")}</dt>
                <dd className="hk-mono">{p.failure_code}</dd>
              </>
            ) : null}
          </dl>
          {p.invoices.length ? (
            <ul className="hk-plainlist">
              {p.invoices.map((i) => (
                <li key={i.id}>
                  <Link href={`/${locale}/admin/billing/invoices/${i.id}`}>
                    {i.kind === "credit_note" ? t("billing.creditNote") : t("billing.invoice")} <bdi className="hk-mono">{i.number}</bdi>
                  </Link>
                </li>
              ))}
            </ul>
          ) : null}
          {p.refunds.length ? (
            <>
              <h3 className="hk-subhead">{t("commerce.refunds")}</h3>
              <ul className="hk-plainlist">
                {p.refunds.map((r) => (
                  <li key={r.id}>
                    {date(r.created_at)} · <Price minor={r.amount_minor} currency={p.currency} units={p.minor_units} /> · {t(`commerce.refundReason.${r.reason}`)}
                    {r.note ? ` · ${r.note}` : ""}
                  </li>
                ))}
              </ul>
            </>
          ) : null}
          {p.disputes.length ? (
            <>
              <h3 className="hk-subhead">{t("commerce.disputes")}</h3>
              <ul className="hk-plainlist">
                {p.disputes.map((d) => (
                  <li key={d.id}>
                    {date(d.opened_at)} · <DisputeBadge d={d} />
                  </li>
                ))}
              </ul>
            </>
          ) : null}
          {canRefund && !refund ? (
            <div>
              <Button variant="secondary" onClick={() => (dialog.setError(null), setBad(false), setRefund({ amount: minorToMajor(left, p.minor_units), reason: "requested_by_customer", note: "", end_benefit: false }))}>
                {t("commerce.refund")}
              </Button>
            </div>
          ) : null}
          {refund ? (
            <fieldset className="hk-fieldset">
              <legend>{t("commerce.refund")}</legend>
              <DialogError error={dialog.error} />
              <p className="hk-muted hk-small">{t("commerce.refundHelp")}</p>
              <Field
                label={t("commerce.refundAmount")}
                help={t("commerce.refundMax", { amount: minorToMajor(left, p.minor_units), code: p.currency })}
                dir="ltr"
                inputMode="decimal"
                value={refund.amount}
                onChange={(e) => (setRefund({ ...refund, amount: e.target.value }), setBad(false))}
                error={bad ? t("commerce.badAmount") : fieldError(dialog.error, "amount_minor", t)}
              />
              <SelectField label={t("commerce.refundReasonLabel")} value={refund.reason} onChange={(v) => setRefund({ ...refund, reason: v as (typeof REFUND_REASONS)[number] })}>
                {REFUND_REASONS.map((r) => (
                  <option key={r} value={r}>
                    {t(`commerce.refundReason.${r}`)}
                  </option>
                ))}
              </SelectField>
              <TextArea label={t("commerce.note")} value={refund.note} maxLength={500} onChange={(v) => setRefund({ ...refund, note: v })} error={fieldError(dialog.error, "note", t)} />
              <Check label={t("commerce.endBenefit")} hint={t("commerce.endBenefitHelp")} checked={refund.end_benefit} onChange={(v) => setRefund({ ...refund, end_benefit: v })} />
              <div>
                <Button variant="ghost" size="sm" onClick={() => setRefund(null)}>
                  {t("common.cancel")}
                </Button>
              </div>
            </fieldset>
          ) : null}
        </>
      ) : null}
    </FormDialog>
  );
}

export function CommercePayments() {
  const { t } = useI18n();
  const [status, setStatus] = useState("all");
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const params = new URLSearchParams({ page: String(page) });
  if (status !== "all") params.set("status", status);
  if (kind) params.set("kind", kind);
  if (q.trim()) params.set("q", q.trim());
  const list = useData<Page<AdminPayment>>(`/admin/billing/payments?${params}`);
  return (
    <>
      <Head title={t("commerce.payments")} desc={t("commerce.paymentsDesc")} />
      <FilterTabs
        label={t("common.filter")}
        value={status}
        onChange={(v) => (setStatus(v), setPage(1))}
        options={["all", "succeeded", "pending", "failed", "partially_refunded", "refunded", "disputed"].map((k) => ({ key: k, label: k === "all" ? t("common.all") : t(`billing.payment.${k}`) }))}
      />
      <div className="hk-row" style={{ alignItems: "flex-end" }}>
        <Field label={t("commerce.searchPayments")} icon="search" value={q} onChange={(e) => (setQ(e.target.value), setPage(1))} />
        <SelectField label={t("commerce.kindLabel")} value={kind} onChange={(v) => (setKind(v), setPage(1))}>
          <option value="">{t("common.all")}</option>
          {(["subscription", "renewal", "upgrade", "promotion"] as const).map((k) => (
            <option key={k} value={k}>
              {t(`billing.kind.${k}`)}
            </option>
          ))}
        </SelectField>
      </div>
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {!list.data && !list.error ? <Loading rows={3} /> : null}
      {list.data ? <PaymentRows items={list.data.items} onOpen={setOpen} /> : null}
      {list.data ? <Pager page={list.data.page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}
      {open ? <PaymentDialog id={open} onClose={() => setOpen(null)} onChanged={() => void list.reload()} /> : null}
    </>
  );
}

export function CommerceInvoice({ id }: { id: string }) {
  const { t, locale } = useI18n();
  const data = useData<Invoice>(`/admin/billing/invoices/${id}`);
  return (
    <>
      <div className="hk-row hk-no-print">
        <Link href={`/${locale}/admin/billing/payments`}>{t("commerce.payments")}</Link>
        {data.data ? (
          <Button variant="secondary" onClick={() => window.print()}>
            {t("billing.print")}
          </Button>
        ) : null}
      </div>
      {data.error ? <Alert tone="danger">{errorText(data.error, t)}</Alert> : null}
      {!data.data && !data.error ? <Loading rows={5} /> : null}
      {data.data ? <InvoiceDocument inv={data.data} /> : null}
    </>
  );
}

/* ---------- disputes and reconciliation ---------- */

type Dispute = { id: string; payment_id: string | null; provider_ref: string; amount_minor: number; reason: string; status: string; opened_at: string; closed_at: string | null; currency?: string | null; minor_units?: number };
type Issue = { id: string; kind: string; provider_ref: string | null; payment_id: string | null; details: Record<string, unknown>; found_at: string; resolved_at: string | null; note: string | null };

function DisputeBadge({ d }: { d: Dispute }) {
  const { t } = useI18n();
  const closed = !!d.closed_at;
  const tone = !closed ? "danger" : d.status === "won" ? "firuzeh" : "neutral";
  return (
    <Badge tone={tone} dot={tone !== "neutral"}>
      {t(`commerce.disputeStatus.${["won", "lost", "warning_closed"].includes(d.status) ? d.status : closed ? "closed" : "open"}`)}
    </Badge>
  );
}

export function CommerceDisputes() {
  const { t, date } = useI18n();
  const { can } = useSession();
  const edit = can("billing.configure");
  const [openOnly, setOpenOnly] = useState(true);
  const disputes = useData<{ items: Dispute[] }>(`/admin/billing/disputes?open_only=${openOnly}`);
  const issues = useData<{ items: Issue[] }>(`/admin/billing/reconciliation?open_only=${openOnly}`);
  const act = useAction();
  const dialog = useAction();
  const [resolving, setResolving] = useState<{ issue: Issue; note: string } | null>(null);
  const [payment, setPayment] = useState<string | null>(null);
  return (
    <>
      <Head title={t("commerce.disputes")} desc={t("commerce.disputesDesc")} />
      <Notices act={act} />
      <FilterTabs
        label={t("common.filter")}
        value={openOnly ? "open" : "all"}
        onChange={(v) => setOpenOnly(v === "open")}
        options={[
          { key: "open", label: t("commerce.openOnly") },
          { key: "all", label: t("common.all") },
        ]}
      />
      <section className="hk-panel">
        <h2>{t("commerce.disputes")}</h2>
        <p className="hk-muted">{t("commerce.disputesHelp")}</p>
        {disputes.error ? <Alert tone="danger">{errorText(disputes.error, t)}</Alert> : null}
        {disputes.data && !disputes.data.items.length ? <p className="hk-muted">{t("commerce.noDisputes")}</p> : null}
        {disputes.data && disputes.data.items.length ? (
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("billing.date")}</th>
                  <th scope="col">{t("billing.amount")}</th>
                  <th scope="col">{t("commerce.reason")}</th>
                  <th scope="col">{t("common.status")}</th>
                  <th scope="col">
                    <span className="hk-sr">{t("common.actions")}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {disputes.data.items.map((d) => (
                  <tr key={d.id}>
                    <td>{date(d.opened_at)}</td>
                    <td>{d.currency ? <Price minor={d.amount_minor} currency={d.currency} units={d.minor_units ?? 2} /> : "—"}</td>
                    <td className="hk-mono">{d.reason || "—"}</td>
                    <td>
                      <DisputeBadge d={d} />
                    </td>
                    <td style={{ textAlign: "end" }}>
                      {d.payment_id ? (
                        <Button variant="ghost" size="sm" onClick={() => setPayment(d.payment_id)}>
                          {t("commerce.payment")}
                        </Button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>
      <section className="hk-panel">
        <div className="hk-row" style={{ justifyContent: "space-between" }}>
          <h2>{t("commerce.reconciliation")}</h2>
          {edit ? (
            <Button variant="secondary" busy={act.busy} onClick={() => void act.run(async () => {
              const out = await api.post<{ found: number }>("/admin/billing/reconciliation/run");
              act.setNotice(t("commerce.reconciled", { count: out.found }));
              await issues.reload();
            })}>
              {t("commerce.runReconciliation")}
            </Button>
          ) : null}
        </div>
        <p className="hk-muted">{t("commerce.reconciliationHelp")}</p>
        {issues.error ? <Alert tone="danger">{errorText(issues.error, t)}</Alert> : null}
        {issues.data && !issues.data.items.length ? <p className="hk-muted">{t("commerce.noIssues")}</p> : null}
        {issues.data && issues.data.items.length ? (
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("billing.date")}</th>
                  <th scope="col">{t("commerce.issue")}</th>
                  <th scope="col">{t("commerce.providerRef")}</th>
                  <th scope="col">{t("common.status")}</th>
                  <th scope="col">
                    <span className="hk-sr">{t("common.actions")}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {issues.data.items.map((x) => (
                  <tr key={x.id}>
                    <td>{date(x.found_at)}</td>
                    <td>{t(`commerce.issueKind.${x.kind}`)}</td>
                    <td>
                      <bdi className="hk-mono">{x.provider_ref ?? "—"}</bdi>
                    </td>
                    <td>
                      {x.resolved_at ? (
                        <Badge tone="neutral">{t("commerce.resolved")}</Badge>
                      ) : (
                        <Badge tone="zafaran" dot>
                          {t("commerce.unresolved")}
                        </Badge>
                      )}
                      {x.note ? <span className="hk-cell-sub">{x.note}</span> : null}
                    </td>
                    <td style={{ textAlign: "end", whiteSpace: "nowrap" }}>
                      {x.payment_id ? (
                        <Button variant="ghost" size="sm" onClick={() => setPayment(x.payment_id)}>
                          {t("commerce.payment")}
                        </Button>
                      ) : null}
                      {edit && !x.resolved_at ? (
                        <Button variant="ghost" size="sm" onClick={() => (dialog.setError(null), setResolving({ issue: x, note: "" }))}>
                          {t("commerce.resolve")}
                        </Button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>
      <FormDialog
        open={!!resolving}
        title={t("commerce.resolve")}
        submit={t("commerce.resolve")}
        busy={dialog.busy}
        onClose={() => setResolving(null)}
        onSubmit={() =>
          void dialog.run(() => api.post(`/admin/billing/reconciliation/${resolving!.issue.id}/resolve`, { note: resolving!.note })).then(async (ok) => {
            if (ok) {
              setResolving(null);
              act.setNotice(t("commerce.saved"));
              await issues.reload();
            }
          })
        }
      >
        <DialogError error={dialog.error} />
        {resolving ? <TextArea label={t("commerce.note")} value={resolving.note} maxLength={500} required onChange={(v) => setResolving({ ...resolving, note: v })} error={fieldError(dialog.error, "note", t)} /> : null}
      </FormDialog>
      {payment ? <PaymentDialog id={payment} onClose={() => setPayment(null)} onChanged={() => void disputes.reload()} /> : null}
    </>
  );
}

/* ---------- campaigns ---------- */

export function CommerceCampaigns({ initialState }: { initialState?: string }) {
  const { t, locale } = useI18n();
  const { can } = useSession();
  const grant = can("billing.grant");
  const [state, setState] = useState(initialState || "all");
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ page: String(page) });
  if (state !== "all") params.set("state", state);
  const list = useData<Page<Campaign>>(`/admin/billing/campaigns?${params}`);
  const { countries } = useCatalogue();
  const act = useAction();
  const dialog = useAction();
  const [ending, setEnding] = useState<{ c: Campaign; note: string } | null>(null);
  type Draft = { placement: PlacementKey; kind: "business" | "event"; subject: { id: string; name: string } | null; country: string; city_id: string; category: string; starts_on: string; days: string; note: string };
  const [draft, setDraft] = useState<Draft | null>(null);
  const country = countries.find((c) => c.id === draft?.country);
  const cities = useData<PublicCityRow[]>(country ? `/geo/countries/${country.code}/cities` : null);
  const doGrant = async () => {
    if (!draft?.subject) return;
    const ok = await dialog.run(() =>
      api.post("/admin/billing/campaigns", {
        placement: draft.placement,
        [draft.kind === "business" ? "business_id" : "event_id"]: draft.subject!.id,
        country_id: draft.country || null,
        city_id: draft.city_id || null,
        category: draft.category.trim() || null,
        starts_on: draft.starts_on,
        days: Number(draft.days) || 0,
        note: draft.note,
      }),
    );
    if (ok) {
      setDraft(null);
      act.setNotice(t("commerce.granted"));
      await list.reload();
    }
  };
  return (
    <>
      <Head title={t("commerce.campaigns")} desc={t("commerce.campaignsDesc")} />
      <Notices act={act} />
      <div className="hk-row" style={{ justifyContent: "space-between" }}>
        <FilterTabs
          label={t("common.filter")}
          value={state}
          onChange={(v) => (setState(v), setPage(1))}
          options={["all", "in_review", "scheduled", "live", "ended"].map((k) => ({ key: k, label: k === "all" ? t("common.all") : t(`promo.state.${k}`) }))}
        />
        {grant ? (
          <Button icon="plus" onClick={() => (dialog.setError(null), setDraft({ placement: "home", kind: "business", subject: null, country: "", city_id: "", category: "", starts_on: "", days: "7", note: "" }))}>
            {t("commerce.grantCampaign")}
          </Button>
        ) : null}
      </div>
      <p className="hk-muted">
        {t("commerce.reviewInModeration")} <Link href={`/${locale}/admin/moderation`}>{t("admin.nav.moderation")}</Link>
      </p>
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {!list.data && !list.error ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={t("promo.noCampaigns")} /> : null}
      {list.data?.items.map((c) => (
        <div key={c.id} className="hk-stack">
          <CampaignList items={[c]} />
          {grant && ["live", "scheduled", "paused"].includes(c.state) ? (
            <div>
              <Button variant="ghost" size="sm" icon="x" onClick={() => (dialog.setError(null), setEnding({ c, note: "" }))}>
                {t("commerce.endCampaign")}
              </Button>
            </div>
          ) : null}
        </div>
      ))}
      {list.data ? <Pager page={list.data.page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}
      <FormDialog
        open={!!ending}
        danger
        title={t("commerce.endCampaign")}
        submit={t("commerce.endCampaign")}
        busy={dialog.busy}
        onClose={() => setEnding(null)}
        onSubmit={() =>
          void dialog.run(() => api.post(`/admin/billing/campaigns/${ending!.c.id}/end`, { note: ending!.note })).then(async (ok) => {
            if (ok) {
              setEnding(null);
              act.setNotice(t("commerce.ended"));
              await list.reload();
            }
          })
        }
      >
        <DialogError error={dialog.error} />
        <p>{t("commerce.endCampaignHelp")}</p>
        {ending ? <TextArea label={t("commerce.reasonNote")} value={ending.note} maxLength={500} required onChange={(v) => setEnding({ ...ending, note: v })} error={fieldError(dialog.error, "note", t)} /> : null}
      </FormDialog>
      <FormDialog open={!!draft} title={t("commerce.grantCampaign")} submit={t("commerce.grant")} busy={dialog.busy} onSubmit={() => void doGrant()} onClose={() => setDraft(null)}>
        <DialogError error={dialog.error} />
        <Alert tone="info">{t("commerce.grantCampaignHelp")}</Alert>
        {draft ? (
          <>
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <SelectField label={t("commerce.placement")} value={draft.placement} onChange={(v) => setDraft({ ...draft, placement: v as PlacementKey })}>
                {PLACEMENTS.filter((k) => k !== "newsletter").map((k) => (
                  <option key={k} value={k}>
                    {t(`promo.placement.${k}`)}
                  </option>
                ))}
              </SelectField>
              <SelectField label={t("commerce.subjectLabel")} value={draft.kind} onChange={(v) => setDraft({ ...draft, kind: v as "business" | "event", subject: null })}>
                <option value="business">{t("commerce.subject.business")}</option>
                <option value="event">{t("commerce.subject.event")}</option>
              </SelectField>
            </div>
            <SubjectSearch kind={draft.kind} value={draft.subject} onChange={(v) => setDraft({ ...draft, subject: v })} />
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <SelectField label={t("commerce.country")} value={draft.country} onChange={(v) => setDraft({ ...draft, country: v, city_id: "" })} error={fieldError(dialog.error, "country_id", t)}>
                <option value="">{t("commerce.allCountries")}</option>
                {countries.map((c) => (
                  <option key={c.id} value={c.id}>
                    {localName(c, locale)}
                  </option>
                ))}
              </SelectField>
              {cities.data?.length ? (
                <SelectField label={t("promo.city")} value={draft.city_id} onChange={(v) => setDraft({ ...draft, city_id: v })} error={fieldError(dialog.error, "city_id", t)}>
                  <option value="">{t("commerce.wholeCountry")}</option>
                  {cities.data.map((c) => (
                    <option key={c.id} value={c.id}>
                      {localName(c, locale)}
                    </option>
                  ))}
                </SelectField>
              ) : null}
            </div>
            {draft.placement === "category" ? (
              <Field label={t("commerce.categoryKey")} help={t("commerce.categoryKeyHelp")} dir="ltr" value={draft.category} onChange={(e) => setDraft({ ...draft, category: e.target.value })} error={fieldError(dialog.error, "category", t)} />
            ) : null}
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <DatePicker label={t("promo.startsOn")} value={draft.starts_on} onChange={(v) => setDraft({ ...draft, starts_on: v })} error={fieldError(dialog.error, "starts_on", t)} clearable={false} />
              <Field label={t("commerce.days")} type="number" min={1} max={366} dir="ltr" value={draft.days} onChange={(e) => setDraft({ ...draft, days: e.target.value })} error={fieldError(dialog.error, "days", t)} />
            </div>
            <TextArea label={t("commerce.reasonNote")} value={draft.note} maxLength={500} required onChange={(v) => setDraft({ ...draft, note: v })} error={fieldError(dialog.error, "note", t)} />
          </>
        ) : null}
      </FormDialog>
    </>
  );
}
