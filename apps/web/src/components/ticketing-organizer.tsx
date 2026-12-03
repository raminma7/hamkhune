"use client";

/* Native ticketing for organizers (Phase 7): selling settings, ticket types and discount codes with the sales
   dashboard; attendees, orders and refund requests; check-in at the door (camera or typed code); and the organizer's
   payout account, payouts and statement. Money actions need the organizer's owner and a fresh emailed code (the
   account area's step-up dialog asks for it). */

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { useI18n } from "@/i18n/client";
import { formatEventDate } from "@/i18n/format";
import {
  api,
  type Attendee,
  type CheckInResult,
  type Currency,
  type EventTicketingAdmin,
  type OrganizerPayouts,
  type OrganizerTicketEvent,
  type OwnedEvent,
  type OwnedOrganizer,
  type PayoutStatus,
  type ScanOut,
  type ScanRow,
  type Statement,
  type TicketBadge,
  type TicketDiscountOut,
  type TicketOrder,
  type TicketRequestOut,
  type TicketSales,
  type TicketTypeOut,
} from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { majorToMinor, minorToMajor } from "@/lib/money";
import { localName } from "@/lib/names";
import { useData } from "@/lib/use-data";

import { Check, FormDialog, OnOffBadge, SelectField, TextArea, useAction } from "./kit";
import { Alert, ConfirmDialog, Empty, Loading } from "./states";
import { Money, OrderBadge, TicketBadgeStatus, TypeBadge, typeName } from "./tickets";
import { Badge, Button, ButtonLink, Chip, Field, Icon, StatCard, type Tone } from "./ui";

const toLocal = (iso: string | null) => {
  if (!iso) return "";
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
};
const fromLocal = (v: string) => (v ? new Date(v).toISOString() : null);

/** Why paid tickets can't be sold yet, honestly, with where to fix it. */
function PaidBlock({ code, organizerId }: { code: string | null; organizerId: string }) {
  const { t, locale } = useI18n();
  if (!code) return null;
  const fix = ["payout_account_missing", "payout_account_unverified"].includes(code);
  return (
    <Alert tone="info">
      {t(`errors.${code}`)}{" "}
      {fix ? (
        <Link className="hk-textlink" href={`/${locale}/account/organizers/${organizerId}/payouts`}>
          {t("tk.org.toPayouts")}
        </Link>
      ) : null}
      <span className="hk-cell-sub">{t("tk.org.freeStillOk")}</span>
    </Alert>
  );
}

/* ---------- selling: settings, types, codes and the dashboard ---------- */

type TypeForm = {
  id?: string;
  name_en: string;
  name_fa: string;
  description_en: string;
  description_fa: string;
  badge: TicketBadge;
  price: string;
  quantity: string;
  sales_start: string;
  sales_end: string;
  min_per_order: string;
  max_per_order: string;
  max_per_buyer: string;
  enabled: boolean;
};

const blankType = (): TypeForm => ({
  name_en: "",
  name_fa: "",
  description_en: "",
  description_fa: "",
  badge: "none",
  price: "0",
  quantity: "100",
  sales_start: "",
  sales_end: "",
  min_per_order: "1",
  max_per_order: "10",
  max_per_buyer: "",
  enabled: true,
});

function SalesDashboard({ s }: { s: TicketSales }) {
  const { t, number, locale } = useI18n();
  const pct = s.capacity ? Math.min(100, Math.round(((s.sold + s.reserved) / s.capacity) * 100)) : null;
  return (
    <section className="hk-panel" aria-labelledby="tk-dash">
      <h2 id="tk-dash">{t("tk.org.dashboard")}</h2>
      <div className="hk-stats">
        <StatCard label={t("tk.org.sold")} icon="ticket" value={number(s.sold)} delta={s.capacity ? t("tk.org.ofCapacity", { n: number(s.capacity) }) : t("tk.org.noCapacity")} tone="firuzeh" />
        <StatCard label={t("tk.org.checkedIn")} icon="check" value={number(s.checked_in)} delta={t("tk.org.held", { n: number(s.reserved) })} tone="lajvard" />
        <StatCard label={t("tk.org.gross")} icon="chart" value={<Money minor={s.gross_minor} currency={s.currency} units={s.minor_units} />} delta={t("tk.org.orders", { count: s.orders })} tone="zafaran" />
        <StatCard label={t("tk.org.net")} icon="briefcase" value={<Money minor={s.net_minor} currency={s.currency} units={s.minor_units} />} delta={t("tk.org.afterFees")} tone="brand" />
      </div>
      {pct != null ? (
        <div className="hk-stack" style={{ gap: 6 }}>
          <span className="hk-small">{t("tk.org.capacityUse", { pct: number(pct) })}</span>
          <div className="hk-meter" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label={t("tk.org.capacityUse", { pct: number(pct) })}>
            <span style={{ inlineSize: `${pct}%` }} />
          </div>
        </div>
      ) : null}
      {s.open_requests ? <Alert tone="warn">{t("tk.org.openRequests", { count: s.open_requests })}</Alert> : null}
      <dl className="hk-kv">
        <dt>{t("tk.fee")}</dt>
        <dd>
          <Money minor={s.fees_minor} currency={s.currency} units={s.minor_units} />
        </dd>
        <dt>{t("tk.org.tax")}</dt>
        <dd>
          <Money minor={s.tax_minor} currency={s.currency} units={s.minor_units} />
        </dd>
        <dt>{t("tk.org.commission")}</dt>
        <dd>
          <Money minor={s.commission_minor} currency={s.currency} units={s.minor_units} />
        </dd>
        <dt>{t("tk.org.refunded")}</dt>
        <dd>
          <Money minor={s.refunded_minor} currency={s.currency} units={s.minor_units} />
        </dd>
      </dl>
      {s.by_day.length ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <caption className="hk-sr">{t("tk.org.byDay")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("billing.date")}</th>
                <th scope="col">{t("tk.org.ordersCol")}</th>
                <th scope="col">{t("billing.amount")}</th>
              </tr>
            </thead>
            <tbody>
              {s.by_day.slice(-14).map((d) => (
                <tr key={d.day}>
                  <td>{formatEventDate(`${d.day}T12:00:00Z`, "UTC", locale)}</td>
                  <td>{number(d.orders)}</td>
                  <td>
                    <Money minor={d.total_minor} currency={s.currency} units={s.minor_units} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}

export function SellingTab({ e }: { e: OwnedEvent }) {
  const { t, locale, number, dateTime } = useI18n();
  const data = useData<EventTicketingAdmin>(`/me/events/${e.id}/ticketing`);
  const sales = useData<TicketSales>(`/me/events/${e.id}/ticketing/sales`);
  const currencies = useData<Currency[]>("/currencies");
  const act = useAction();
  const [form, setForm] = useState<EventTicketingAdmin["settings"] | null>(null);
  const [capacity, setCapacity] = useState("");
  const [editing, setEditing] = useState<TypeForm | null>(null);
  const [code, setCode] = useState<{ code: string; kind: "percent" | "fixed"; value: string; types: string[]; max_uses: string; ends_at: string } | null>(null);
  const [removing, setRemoving] = useState<{ kind: "type" | "code"; id: string } | null>(null);
  useEffect(() => {
    if (!data.data) return;
    setForm(data.data.settings);
    setCapacity(data.data.settings.capacity != null ? String(data.data.settings.capacity) : "");
  }, [data.data]);
  if (data.error) return <Alert tone="danger">{errorText(data.error, t)}</Alert>;
  if (!data.data || !form) return <Loading rows={4} />;
  const d = data.data;
  const cur = d.settings.currency;
  const units = cur?.minor_units ?? 2;
  const update = (x: EventTicketingAdmin) => {
    data.setData(x);
    void sales.reload();
  };
  const save = (extra: Record<string, unknown> = {}) =>
    act.run(async () => {
      const cap = capacity.trim();
      update(
        await api.put<EventTicketingAdmin>(`/me/events/${e.id}/ticketing`, {
          currency_id: form.currency?.id ?? undefined,
          fee_payer: form.fee_payer,
          refund_policy: form.refund_policy,
          refund_days: form.refund_days,
          attendee_names: form.attendee_names,
          ...(cap ? { capacity: Number(cap) } : { clear_capacity: true }),
          ...extra,
        }),
      );
    }, t("owner.saved"));
  const typeBody = (f: TypeForm) => {
    const price = majorToMinor(f.price || "0", units);
    return {
      name_en: f.name_en,
      name_fa: f.name_fa,
      description_en: f.description_en,
      description_fa: f.description_fa,
      badge: f.badge,
      price_minor: price ?? -1,
      quantity: Number(f.quantity) || 0,
      sales_start: fromLocal(f.sales_start),
      sales_end: fromLocal(f.sales_end),
      min_per_order: Number(f.min_per_order) || 1,
      max_per_order: Number(f.max_per_order) || 1,
      max_per_buyer: f.max_per_buyer ? Number(f.max_per_buyer) : null,
      enabled: f.enabled,
    };
  };
  const saveType = () =>
    act.run(async () => {
      if (!editing) return;
      const body = typeBody(editing);
      update(editing.id ? await api.patch<EventTicketingAdmin>(`/me/ticket-types/${editing.id}`, body) : await api.post<EventTicketingAdmin>(`/me/events/${e.id}/ticket-types`, body));
      setEditing(null);
    }, t("owner.saved"));
  const saveCode = () =>
    act.run(async () => {
      if (!code) return;
      const amount = code.kind === "fixed" ? majorToMinor(code.value, units) : null;
      update(
        await api.post<EventTicketingAdmin>(`/me/events/${e.id}/ticket-discounts`, {
          code: code.code,
          kind: code.kind,
          percent: code.kind === "percent" ? code.value : null,
          amount_minor: amount,
          ticket_type_ids: code.types,
          max_uses: code.max_uses ? Number(code.max_uses) : null,
          ends_at: fromLocal(code.ends_at),
          enabled: true,
        }),
      );
      setCode(null);
    }, t("owner.saved"));
  const typeForm = (x: TicketTypeOut): TypeForm => ({
    id: x.id,
    name_en: x.name_en,
    name_fa: x.name_fa,
    description_en: x.description_en,
    description_fa: x.description_fa,
    badge: x.badge,
    price: minorToMajor(x.price.amount_minor, units),
    quantity: String(x.quantity ?? 0),
    sales_start: toLocal(x.sales_start),
    sales_end: toLocal(x.sales_end),
    min_per_order: String(x.min_per_order),
    max_per_order: String(x.max_per_order),
    max_per_buyer: x.max_per_buyer != null ? String(x.max_per_buyer) : "",
    enabled: x.enabled ?? true,
  });
  return (
    <>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {!d.available ? <Alert tone="info">{t("tk.org.unavailable")}</Alert> : <PaidBlock code={d.paid_unavailable} organizerId={e.organizer.id} />}
      {sales.data && (sales.data.sold || sales.data.reserved || d.settings.on_sale) ? <SalesDashboard s={sales.data} /> : null}

      <section className="hk-panel" aria-labelledby="tk-sell">
        <div className="hk-row" style={{ justifyContent: "space-between" }}>
          <h2 id="tk-sell">{t("tk.org.selling")}</h2>
          <OnOffBadge on={d.settings.on_sale} onLabel={t("tk.org.onSale")} offLabel={t("tk.org.offSale")} />
        </div>
        <p className="hk-panel-desc">{t("tk.org.sellingHelp")}</p>
        <div className="hk-grid-2">
          <SelectField label={t("ev.currency")} value={form.currency?.id ?? ""} onChange={(v) => setForm({ ...form, currency: v ? { id: v, code: "", minor_units: 2 } : null })} error={fieldError(act.error, "currency_id", t)}>
            <option value="">{t("tk.org.chooseCurrency")}</option>
            {(currencies.data ?? []).map((c) => (
              <option key={c.id} value={c.id}>
                {c.code} · {localName(c, locale)}
              </option>
            ))}
          </SelectField>
          <Field label={t("tk.org.capacity")} help={e.capacity ? t("tk.org.eventCapacity", { n: number(e.capacity) }) : t("tk.org.capacityHelp")} inputMode="numeric" dir="ltr" value={capacity} onChange={(x) => setCapacity(x.target.value.replace(/\D/g, ""))} error={fieldError(act.error, "capacity", t)} />
        </div>
        <fieldset className="hk-fieldset">
          <legend className="hk-field-label">{t("tk.org.feePayer")}</legend>
          <div className="hk-row" role="group">
            {(["buyer", "organizer"] as const).map((k) => (
              <Chip key={k} active={form.fee_payer === k} onClick={() => setForm({ ...form, fee_payer: k })}>
                {t(`tk.org.feePayer.${k}`)}
              </Chip>
            ))}
          </div>
          {d.commission ? (
            <span className="hk-help">{t("tk.org.commissionIs", { percent: number(Number(d.commission.percent)), fixed: cur ? minorToMajor(d.commission.fixed_minor, units) : "0" })}</span>
          ) : null}
        </fieldset>
        <fieldset className="hk-fieldset">
          <legend className="hk-field-label">{t("tk.refundPolicy")}</legend>
          <div className="hk-row" role="group">
            {(["none", "until"] as const).map((k) => (
              <Chip key={k} active={form.refund_policy === k} onClick={() => setForm({ ...form, refund_policy: k })}>
                {t(`tk.org.policy.${k}`)}
              </Chip>
            ))}
          </div>
          {form.refund_policy === "until" ? (
            <Field label={t("tk.org.refundDays")} inputMode="numeric" dir="ltr" value={String(form.refund_days)} onChange={(x) => setForm({ ...form, refund_days: Number(x.target.value.replace(/\D/g, "") || 0) })} />
          ) : null}
          <span className="hk-help">{t("tk.org.cancelledRefunds")}</span>
        </fieldset>
        <Check label={t("tk.org.attendeeNames")} hint={t("tk.org.attendeeNamesHelp")} checked={form.attendee_names} onChange={(v) => setForm({ ...form, attendee_names: v })} />
        <div className="hk-row">
          <Button variant="secondary" busy={act.busy} onClick={() => void save()}>
            {t("common.save")}
          </Button>
          {d.settings.on_sale ? (
            <Button variant="ghost" busy={act.busy} onClick={() => void save({ on_sale: false })}>
              {t("tk.org.stopSelling")}
            </Button>
          ) : (
            <Button busy={act.busy} icon="ticket" disabled={!d.available} onClick={() => void save({ on_sale: true })}>
              {t("tk.org.startSelling")}
            </Button>
          )}
        </div>
      </section>

      <section className="hk-panel" aria-labelledby="tk-types">
        <div className="hk-row" style={{ justifyContent: "space-between" }}>
          <h2 id="tk-types">{t("tk.org.types")}</h2>
          <Button size="sm" variant="secondary" icon="plus" onClick={() => setEditing(blankType())}>
            {t("tk.org.addType")}
          </Button>
        </div>
        {!d.types.length ? (
          <p className="hk-muted">{t("tk.org.noTypes")}</p>
        ) : (
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("tk.org.type")}</th>
                  <th scope="col">{t("tk.org.price")}</th>
                  <th scope="col">{t("tk.org.soldOf")}</th>
                  <th scope="col">{t("common.status")}</th>
                  <th scope="col">
                    <span className="hk-sr">{t("common.actions")}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {d.types.map((x) => (
                  <tr key={x.id}>
                    <td>
                      <bdi>{typeName(x, locale)}</bdi> <TypeBadge badge={x.badge} />
                      {x.sales_start || x.sales_end ? (
                        <span className="hk-cell-sub">
                          {x.sales_start ? t("tk.org.from", { date: dateTime(x.sales_start) }) : null} {x.sales_end ? t("tk.org.until", { date: dateTime(x.sales_end) }) : null}
                        </span>
                      ) : null}
                    </td>
                    <td>{x.free ? t("event.free") : <Money minor={x.price.amount_minor} currency={x.price.currency} units={x.price.minor_units} />}</td>
                    <td>
                      {t("tk.org.soldOfN", { sold: number(x.sold ?? 0), n: number(x.quantity ?? 0) })}
                      {x.reserved ? <span className="hk-cell-sub">{t("tk.org.held", { n: number(x.reserved) })}</span> : null}
                    </td>
                    <td>
                      <Badge tone={x.state === "on_sale" ? "firuzeh" : x.state === "sold_out" ? "danger" : "neutral"} dot={x.state === "on_sale"}>
                        {t(`tk.state.${x.state}`)}
                      </Badge>
                    </td>
                    <td>
                      <div className="hk-row">
                        <Button size="sm" variant="ghost" onClick={() => setEditing(typeForm(x))}>
                          {t("common.edit")}
                        </Button>
                        {!x.sold && !x.reserved ? (
                          <Button size="sm" variant="ghost" onClick={() => setRemoving({ kind: "type", id: x.id })}>
                            {t("common.remove")}
                          </Button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="hk-panel" aria-labelledby="tk-codes">
        <div className="hk-row" style={{ justifyContent: "space-between" }}>
          <h2 id="tk-codes">{t("tk.org.codes")}</h2>
          <Button size="sm" variant="secondary" icon="plus" disabled={!d.types.length} onClick={() => setCode({ code: "", kind: "percent", value: "", types: [], max_uses: "", ends_at: "" })}>
            {t("tk.org.addCode")}
          </Button>
        </div>
        <p className="hk-panel-desc">{t("tk.org.codesHelp")}</p>
        {d.discounts.length ? (
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("tk.discountCode")}</th>
                  <th scope="col">{t("tk.discount")}</th>
                  <th scope="col">{t("tk.org.uses")}</th>
                  <th scope="col">{t("common.status")}</th>
                  <th scope="col">
                    <span className="hk-sr">{t("common.actions")}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {d.discounts.map((c: TicketDiscountOut) => (
                  <tr key={c.id}>
                    <td>
                      <bdi className="hk-mono hk-ltr">{c.code}</bdi>
                      {c.ends_at ? <span className="hk-cell-sub">{t("tk.org.until", { date: dateTime(c.ends_at) })}</span> : null}
                    </td>
                    <td>{c.kind === "percent" ? t("tk.org.percentOff", { n: number(Number(c.percent)) }) : <Money minor={c.amount_minor ?? 0} currency={cur?.code} units={units} />}</td>
                    <td>{c.max_uses ? t("tk.org.usesOf", { used: number(c.used), n: number(c.max_uses) }) : number(c.used)}</td>
                    <td>
                      <OnOffBadge on={c.enabled} />
                    </td>
                    <td>
                      <div className="hk-row">
                        <Button size="sm" variant="ghost" busy={act.busy} onClick={() => void act.run(async () => update(await api.patch<EventTicketingAdmin>(`/me/ticket-discounts/${c.id}`, { enabled: !c.enabled })))}>
                          {c.enabled ? t("common.disable") : t("common.enable")}
                        </Button>
                        {!c.used ? (
                          <Button size="sm" variant="ghost" onClick={() => setRemoving({ kind: "code", id: c.id })}>
                            {t("common.remove")}
                          </Button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>

      <FormDialog open={!!editing} title={editing?.id ? t("tk.org.editType") : t("tk.org.addType")} submit={t("common.save")} busy={act.busy} onClose={() => setEditing(null)} onSubmit={() => void saveType()}>
        {editing ? (
          <>
            {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
            <div className="hk-grid-2">
              <Field label={t("tk.org.nameFa")} lang="fa" dir="rtl" value={editing.name_fa} maxLength={120} onChange={(x) => setEditing({ ...editing, name_fa: x.target.value })} error={fieldError(act.error, "name_en", t)} />
              <Field label={t("tk.org.nameEn")} lang="en" dir="ltr" value={editing.name_en} maxLength={120} onChange={(x) => setEditing({ ...editing, name_en: x.target.value })} />
              <Field label={t("tk.org.descFa")} lang="fa" dir="rtl" value={editing.description_fa} maxLength={500} onChange={(x) => setEditing({ ...editing, description_fa: x.target.value })} />
              <Field label={t("tk.org.descEn")} lang="en" dir="ltr" value={editing.description_en} maxLength={500} onChange={(x) => setEditing({ ...editing, description_en: x.target.value })} />
              <Field
                label={cur ? t("tk.org.priceIn", { currency: cur.code }) : t("tk.org.price")}
                help={cur ? t("tk.org.priceHelp") : t("tk.org.currencyFirst")}
                inputMode="decimal"
                dir="ltr"
                value={editing.price}
                onChange={(x) => setEditing({ ...editing, price: x.target.value })}
                error={fieldError(act.error, "price_minor", t)}
              />
              <Field label={t("tk.org.quantity")} inputMode="numeric" dir="ltr" value={editing.quantity} onChange={(x) => setEditing({ ...editing, quantity: x.target.value.replace(/\D/g, "") })} error={fieldError(act.error, "quantity", t)} />
              <Field label={t("tk.org.salesStart")} type="datetime-local" dir="ltr" value={editing.sales_start} onChange={(x) => setEditing({ ...editing, sales_start: x.target.value })} />
              <Field label={t("tk.org.salesEnd")} type="datetime-local" dir="ltr" value={editing.sales_end} onChange={(x) => setEditing({ ...editing, sales_end: x.target.value })} error={fieldError(act.error, "sales_end", t)} />
              <Field label={t("tk.org.minPerOrder")} inputMode="numeric" dir="ltr" value={editing.min_per_order} onChange={(x) => setEditing({ ...editing, min_per_order: x.target.value.replace(/\D/g, "") })} error={fieldError(act.error, "min_per_order", t)} />
              <Field label={t("tk.org.maxPerOrder")} inputMode="numeric" dir="ltr" value={editing.max_per_order} onChange={(x) => setEditing({ ...editing, max_per_order: x.target.value.replace(/\D/g, "") })} />
              <Field label={t("tk.org.maxPerBuyer")} help={t("tk.org.optional")} inputMode="numeric" dir="ltr" value={editing.max_per_buyer} onChange={(x) => setEditing({ ...editing, max_per_buyer: x.target.value.replace(/\D/g, "") })} />
              <SelectField label={t("tk.org.badge")} value={editing.badge} onChange={(v) => setEditing({ ...editing, badge: v as TicketBadge })}>
                {(["none", "early_bird", "vip"] as const).map((b) => (
                  <option key={b} value={b}>
                    {t(`tk.badge.${b}`)}
                  </option>
                ))}
              </SelectField>
            </div>
            <Check label={t("tk.org.typeOn")} checked={editing.enabled} onChange={(v) => setEditing({ ...editing, enabled: v })} />
          </>
        ) : null}
      </FormDialog>

      <FormDialog open={!!code} title={t("tk.org.addCode")} submit={t("common.save")} busy={act.busy} onClose={() => setCode(null)} onSubmit={() => void saveCode()}>
        {code ? (
          <>
            {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
            <div className="hk-grid-2">
              <Field label={t("tk.discountCode")} dir="ltr" maxLength={40} value={code.code} onChange={(x) => setCode({ ...code, code: x.target.value.toUpperCase() })} error={fieldError(act.error, "code", t)} />
              <SelectField label={t("tk.org.codeKind")} value={code.kind} onChange={(v) => setCode({ ...code, kind: v as "percent" | "fixed" })}>
                <option value="percent">{t("tk.org.codeKind.percent")}</option>
                <option value="fixed">{t("tk.org.codeKind.fixed")}</option>
              </SelectField>
              <Field label={code.kind === "percent" ? t("tk.org.percent") : t("tk.org.amount")} inputMode="decimal" dir="ltr" value={code.value} onChange={(x) => setCode({ ...code, value: x.target.value })} error={fieldError(act.error, code.kind === "percent" ? "percent" : "amount_minor", t)} />
              <Field label={t("tk.org.maxUses")} help={t("tk.org.optional")} inputMode="numeric" dir="ltr" value={code.max_uses} onChange={(x) => setCode({ ...code, max_uses: x.target.value.replace(/\D/g, "") })} />
              <Field label={t("tk.org.codeEnds")} help={t("tk.org.optional")} type="datetime-local" dir="ltr" value={code.ends_at} onChange={(x) => setCode({ ...code, ends_at: x.target.value })} />
            </div>
            <fieldset className="hk-fieldset">
              <legend className="hk-field-label">{t("tk.org.codeTypes")}</legend>
              {d.types.map((x) => (
                <Check key={x.id} label={<bdi>{typeName(x, locale)}</bdi>} checked={code.types.includes(x.id)} onChange={(v) => setCode({ ...code, types: v ? [...code.types, x.id] : code.types.filter((y) => y !== x.id) })} />
              ))}
              <span className="hk-help">{t("tk.org.codeAllTypes")}</span>
            </fieldset>
          </>
        ) : null}
      </FormDialog>

      <ConfirmDialog
        open={!!removing}
        title={removing?.kind === "type" ? t("tk.org.removeType") : t("tk.org.removeCode")}
        confirm={t("common.remove")}
        busy={act.busy}
        onCancel={() => setRemoving(null)}
        onConfirm={() =>
          void act.run(async () => {
            if (!removing) return;
            update(await api.del<EventTicketingAdmin>(removing.kind === "type" ? `/me/ticket-types/${removing.id}` : `/me/ticket-discounts/${removing.id}`));
            setRemoving(null);
          })
        }
      />
    </>
  );
}

/* ---------- attendees, orders and requests ---------- */

export function AttendeesTab({ e }: { e: OwnedEvent }) {
  const { t, locale, dateTime } = useI18n();
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const list = useData<{ items: Attendee[]; total: number }>(`/me/events/${e.id}/attendees?q=${encodeURIComponent(query)}`);
  const orders = useData<{ items: (TicketOrder & { buyer: { name: string; email: string } | null })[]; requests: TicketRequestOut[] }>(`/me/events/${e.id}/ticket-orders`);
  const act = useAction();
  const [refunding, setRefunding] = useState<(TicketOrder & { buyer: { name: string; email: string } | null }) | null>(null);
  const [pick, setPick] = useState<string[]>([]);
  const [deciding, setDeciding] = useState<{ r: TicketRequestOut; approve: boolean } | null>(null);
  const [note, setNote] = useState("");
  const reloadAll = () => {
    void list.reload();
    void orders.reload();
  };
  const open = orders.data?.requests.filter((r) => r.status === "open") ?? [];
  const money = (o: TicketOrder, v: number) => <Money minor={v} currency={o.currency} units={o.minor_units} />;
  return (
    <>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {open.length ? (
        <section className="hk-panel" aria-labelledby="tk-req">
          <h2 id="tk-req">{t("tk.org.requests")}</h2>
          <ul className="hk-plainlist">
            {open.map((r) => (
              <li key={r.id} className="hk-note">
                <Icon name="bell" />
                <div className="hk-note-body">
                  <strong>
                    {t("tk.org.requestFrom", { name: r.buyer || "—" })} · <bdi className="hk-ltr">{r.order}</bdi>
                  </strong>
                  {r.reason ? (
                    <p>
                      <bdi>{r.reason}</bdi>
                    </p>
                  ) : null}
                  <span className="hk-small hk-muted">
                    {dateTime(r.created_at)} · {t("tk.org.wouldRefund")} {orders.data?.items.find((o) => o.id === r.order_id) ? money(orders.data.items.find((o) => o.id === r.order_id)!, r.amount_minor) : null}
                  </span>
                  <div className="hk-row">
                    <Button size="sm" onClick={() => setDeciding({ r, approve: true })}>
                      {t("tk.org.approve")}
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setDeciding({ r, approve: false })}>
                      {t("tk.org.decline")}
                    </Button>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <section className="hk-panel" aria-labelledby="tk-att">
        <div className="hk-row" style={{ justifyContent: "space-between" }}>
          <h2 id="tk-att">{t("tk.org.attendees")}</h2>
          <a className="hk-btn hk-btn-secondary hk-btn-sm" href={`/api/me/events/${e.id}/attendees.csv`} download>
            <Icon name="down" />
            <span>{t("tk.org.exportCsv")}</span>
          </a>
        </div>
        <form
          className="hk-row"
          role="search"
          onSubmit={(ev) => {
            ev.preventDefault();
            setQuery(q.trim());
          }}
        >
          <Field label={t("tk.org.searchAttendees")} value={q} maxLength={100} onChange={(x) => setQ(x.target.value)} icon="search" />
          <Button type="submit" variant="secondary">
            {t("common.search")}
          </Button>
        </form>
        {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
        {!list.data ? (
          <Loading rows={2} />
        ) : !list.data.items.length ? (
          <p className="hk-muted">{t("tk.org.noAttendees")}</p>
        ) : (
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("tk.attendee")}</th>
                  <th scope="col">{t("tk.org.type")}</th>
                  <th scope="col">{t("tk.code")}</th>
                  <th scope="col">{t("common.status")}</th>
                </tr>
              </thead>
              <tbody>
                {list.data.items.map((a) => (
                  <tr key={a.ticket_id}>
                    <td>
                      <bdi>{a.attendee_name || a.buyer_name}</bdi>
                      <span className="hk-cell-sub">
                        <bdi className="hk-ltr">{a.buyer_email}</bdi>
                      </span>
                    </td>
                    <td>
                      <bdi>{typeName(a.type, locale)}</bdi>
                    </td>
                    <td>
                      <bdi className="hk-mono hk-ltr">{a.code}</bdi>
                      <span className="hk-cell-sub">
                        <bdi className="hk-ltr">{a.order}</bdi>
                      </span>
                    </td>
                    <td>
                      <TicketBadgeStatus tk={a} />
                      {a.checked_in_at ? <span className="hk-cell-sub">{dateTime(a.checked_in_at)}</span> : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {list.data ? <p className="hk-small hk-muted">{t("tk.org.attendeeCount", { count: list.data.total })}</p> : null}
      </section>

      <section className="hk-panel" aria-labelledby="tk-orders">
        <h2 id="tk-orders">{t("tk.org.ordersTitle")}</h2>
        {!orders.data ? (
          <Loading rows={2} />
        ) : !orders.data.items.length ? (
          <p className="hk-muted">{t("tk.org.noOrders")}</p>
        ) : (
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("tk.org.order")}</th>
                  <th scope="col">{t("tk.org.buyer")}</th>
                  <th scope="col">{t("billing.total")}</th>
                  <th scope="col">{t("common.status")}</th>
                  <th scope="col">
                    <span className="hk-sr">{t("common.actions")}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {orders.data.items.map((o) => (
                  <tr key={o.id}>
                    <td>
                      <bdi className="hk-mono hk-ltr">{o.number}</bdi>
                      <span className="hk-cell-sub">{o.paid_at ? dateTime(o.paid_at) : dateTime(o.created_at)}</span>
                    </td>
                    <td>
                      <bdi>{o.buyer?.name ?? "—"}</bdi>
                      {o.buyer?.email ? (
                        <span className="hk-cell-sub">
                          <bdi className="hk-ltr">{o.buyer.email}</bdi>
                        </span>
                      ) : null}
                    </td>
                    <td>
                      {money(o, o.total_minor)}
                      {o.refunded_minor ? <span className="hk-cell-sub">{t("tk.refundedTotal")} {money(o, o.refunded_minor)}</span> : null}
                    </td>
                    <td>
                      <OrderBadge status={o.status} />
                    </td>
                    <td>
                      {["paid", "partially_refunded"].includes(o.status) && (o.tickets ?? []).some((x) => x.status === "valid") ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => {
                            setPick([]);
                            setNote("");
                            setRefunding(o);
                          }}
                        >
                          {o.total_minor > 0 ? t("tk.org.refund") : t("tk.cancelTickets")}
                        </Button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {e.role === "manager" ? <p className="hk-small hk-muted">{t("tk.org.ownerOnly")}</p> : null}
      </section>

      <FormDialog
        open={!!refunding}
        title={t("tk.org.refundTitle", { n: refunding?.number ?? "" })}
        submit={refunding && refunding.total_minor > 0 ? t("tk.org.refund") : t("tk.cancelTickets")}
        danger
        busy={act.busy}
        onClose={() => setRefunding(null)}
        onSubmit={() =>
          void act.run(async () => {
            if (!refunding) return;
            await api.post(`/me/ticket-orders/${refunding.id}/refund`, { ticket_ids: pick, note: note.trim() });
            setRefunding(null);
            reloadAll();
          }, t("tk.org.refundDone"))
        }
      >
        {refunding ? (
          <>
            <p className="hk-muted">{t("tk.org.refundHelp")}</p>
            <fieldset className="hk-fieldset">
              <legend className="hk-field-label">{t("tk.whichTickets")}</legend>
              {(refunding.tickets ?? [])
                .filter((x) => x.status === "valid")
                .map((x) => (
                  <Check
                    key={x.id}
                    label={
                      <>
                        <bdi>{typeName(x.type, locale)}</bdi> · <span className="hk-ltr">{x.code}</span>
                      </>
                    }
                    checked={pick.includes(x.id)}
                    onChange={(v) => setPick((a) => (v ? [...a, x.id] : a.filter((y) => y !== x.id)))}
                  />
                ))}
              <span className="hk-help">{t("tk.allIfNone")}</span>
            </fieldset>
            <TextArea label={t("tk.org.noteToBuyer")} value={note} maxLength={500} onChange={setNote} />
          </>
        ) : null}
      </FormDialog>

      <FormDialog
        open={!!deciding}
        title={deciding?.approve ? t("tk.org.approveTitle") : t("tk.org.declineTitle")}
        submit={deciding?.approve ? t("tk.org.approve") : t("tk.org.decline")}
        danger={!deciding?.approve}
        busy={act.busy}
        onClose={() => setDeciding(null)}
        onSubmit={() =>
          void act.run(async () => {
            if (!deciding) return;
            await api.post(`/me/ticket-requests/${deciding.r.id}/decide`, { approve: deciding.approve, note: note.trim() });
            setDeciding(null);
            setNote("");
            reloadAll();
          }, t("tk.org.decided"))
        }
      >
        <p className="hk-muted">{deciding?.approve ? t("tk.org.approveHelp") : t("tk.org.declineHelp")}</p>
        <TextArea label={t("tk.org.noteToBuyer")} value={note} maxLength={1000} onChange={setNote} />
      </FormDialog>
    </>
  );
}

/* ---------- check-in at the door ---------- */

const RESULT_TONE: Record<CheckInResult, Tone> = { ok: "firuzeh", duplicate: "zafaran", invalid: "danger", wrong_event: "danger", canceled: "danger", undone: "neutral" };

type Detector = { detect: (src: CanvasImageSource) => Promise<{ rawValue: string }[]> };

/** Reads QR codes from the phone's camera: the browser's BarcodeDetector where there is one, otherwise jsQR. */
function useScanner(onCode: (code: string) => void) {
  const video = useRef<HTMLVideoElement>(null);
  const [on, setOn] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const last = useRef<{ code: string; at: number }>({ code: "", at: 0 });
  const stop = useCallback(() => {
    stream.current?.getTracks().forEach((x) => x.stop());
    stream.current = null;
    setOn(false);
  }, []);
  useEffect(() => stop, [stop]);
  useEffect(() => {
    if (!on) return;
    let alive = true;
    let detector: Detector | null = null;
    const W = window as unknown as { BarcodeDetector?: new (o: { formats: string[] }) => Detector };
    if (W.BarcodeDetector) detector = new W.BarcodeDetector({ formats: ["qr_code"] });
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    const tick = async () => {
      if (!alive) return;
      const v = video.current;
      if (v && v.readyState >= 2) {
        let found = "";
        try {
          if (detector) {
            const codes = await detector.detect(v);
            found = codes[0]?.rawValue ?? "";
          } else if (ctx) {
            canvas.width = v.videoWidth;
            canvas.height = v.videoHeight;
            ctx.drawImage(v, 0, 0);
            const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
            const { default: jsQR } = await import("jsqr");
            found = jsQR(img.data, img.width, img.height)?.data ?? "";
          }
        } catch {
          found = "";
        }
        const now = Date.now();
        if (found && (found !== last.current.code || now - last.current.at > 4000)) {
          last.current = { code: found, at: now };
          onCode(found);
        }
      }
      setTimeout(() => void tick(), 300);
    };
    void tick();
    return () => {
      alive = false;
    };
  }, [on, onCode]);
  const start = async () => {
    setError(null);
    try {
      const s = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
      stream.current = s;
      if (video.current) {
        video.current.srcObject = s;
        await video.current.play();
      }
      setOn(true);
    } catch {
      setError("camera");
    }
  };
  return { video, on, error, start, stop };
}

export function CheckInTab({ e }: { e: OwnedEvent }) {
  const { t, locale, number, dateTime } = useI18n();
  const [typed, setTyped] = useState("");
  const [result, setResult] = useState<ScanOut | null>(null);
  const history = useData<{ items: ScanRow[] }>(`/me/events/${e.id}/checkins`);
  const act = useAction();
  const { reload } = history;
  const scan = useCallback(
    async (code: string, method: "camera" | "typed") => {
      try {
        const r = await api.post<ScanOut>(`/me/events/${e.id}/checkin`, { code, method });
        setResult(r);
        if (typeof navigator !== "undefined" && "vibrate" in navigator) navigator.vibrate(r.result === "ok" ? 80 : [60, 60, 60]);
        void reload();
      } catch (err) {
        act.setError(err);
      }
    },
    [e.id, reload, act],
  );
  const onCode = useCallback((c: string) => void scan(c, "camera"), [scan]);
  const cam = useScanner(onCode);
  return (
    <>
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <section className="hk-panel hk-checkin" aria-labelledby="tk-scan">
        <h2 id="tk-scan">{t("tk.org.checkin")}</h2>
        <p className="hk-panel-desc">{t("tk.org.checkinHelp")}</p>
        <div className="hk-scanner" data-on={cam.on || undefined}>
          <video ref={cam.video} playsInline muted aria-label={t("tk.org.camera")} />
          {!cam.on ? (
            <Button icon="qr" onClick={() => void cam.start()}>
              {t("tk.org.startCamera")}
            </Button>
          ) : (
            <Button variant="secondary" size="sm" onClick={cam.stop}>
              {t("tk.org.stopCamera")}
            </Button>
          )}
        </div>
        {cam.error ? <Alert tone="warn">{t("tk.org.cameraError")}</Alert> : null}
        <form
          className="hk-row"
          onSubmit={(ev) => {
            ev.preventDefault();
            if (typed.trim()) void scan(typed.trim(), "typed").then(() => setTyped(""));
          }}
        >
          <Field label={t("tk.org.typeCode")} placeholder="ABCDE-FGHJK" dir="ltr" autoCapitalize="characters" autoComplete="off" value={typed} maxLength={40} onChange={(x) => setTyped(x.target.value)} />
          <Button type="submit" variant="secondary">
            {t("tk.org.check")}
          </Button>
        </form>
        {result ? (
          <div className="hk-scan-result" role="status" aria-live="assertive" data-testid="scan-result" data-result={result.result}>
            <Icon name={result.result === "ok" ? "check" : result.result === "duplicate" ? "bell" : "x"} size={28} />
            <div className="hk-stack" style={{ gap: 4 }}>
              <strong>{t(`tk.scan.${result.result}`)}</strong>
              {result.ticket ? (
                <span>
                  <bdi>{typeName(result.ticket.type, locale)}</bdi>
                  {result.ticket.attendee_name ? (
                    <>
                      {" · "}
                      <bdi>{result.ticket.attendee_name}</bdi>
                    </>
                  ) : null}
                </span>
              ) : null}
              {result.previous ? <span className="hk-small">{t("tk.scan.previous", { time: dateTime(result.previous.at) })}</span> : null}
              {result.code ? <bdi className="hk-mono hk-ltr hk-small">{result.code}</bdi> : null}
            </div>
          </div>
        ) : null}
        {result ? <p className="hk-small">{t("tk.org.counter", { n: number(result.checked_in), of: number(result.sold) })}</p> : null}
      </section>
      <section className="hk-panel" aria-labelledby="tk-hist">
        <h2 id="tk-hist">{t("tk.org.history")}</h2>
        {!history.data ? (
          <Loading rows={2} />
        ) : !history.data.items.length ? (
          <p className="hk-muted">{t("tk.org.noScans")}</p>
        ) : (
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("tk.org.when")}</th>
                  <th scope="col">{t("tk.code")}</th>
                  <th scope="col">{t("tk.org.result")}</th>
                  <th scope="col">
                    <span className="hk-sr">{t("common.actions")}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {history.data.items.map((h, i) => (
                  <tr key={h.id}>
                    <td>
                      {dateTime(h.at)}
                      <span className="hk-cell-sub">
                        <bdi>{h.by}</bdi> · {t(`tk.org.method.${h.method}`)}
                      </span>
                    </td>
                    <td>
                      <bdi className="hk-mono hk-ltr">{h.code || "—"}</bdi>
                    </td>
                    <td>
                      <Badge tone={RESULT_TONE[h.result]} dot={h.result === "ok"}>
                        {t(`tk.scan.${h.result}`)}
                      </Badge>
                    </td>
                    <td>
                      {h.result === "ok" && h.ticket_id && !history.data!.items.slice(0, i).some((x) => x.ticket_id === h.ticket_id) ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          busy={act.busy}
                          onClick={() =>
                            void act.run(async () => {
                              await api.post(`/me/events/${e.id}/checkin/${h.ticket_id}/undo`);
                              await reload();
                            })
                          }
                        >
                          {t("tk.org.undo")}
                        </Button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

/* ---------- organizer: payouts and statement ---------- */

const PAYOUT_TONE: Record<PayoutStatus, Tone> = { scheduled: "lajvard", held: "zafaran", in_transit: "lajvard", paid: "firuzeh", failed: "danger", canceled: "neutral" };

export function PayoutBadge({ status }: { status: PayoutStatus }) {
  const { t } = useI18n();
  return (
    <Badge tone={PAYOUT_TONE[status]} dot={PAYOUT_TONE[status] !== "neutral"}>
      {t(`tk.payout.${status}`)}
    </Badge>
  );
}

function accountTone(s: string): Tone {
  return s === "verified" ? "firuzeh" : s === "pending" ? "zafaran" : "neutral";
}

export function PayoutsTab({ o }: { o: OwnedOrganizer }) {
  const { t, locale, number, date } = useI18n();
  const data = useData<OrganizerPayouts>(`/me/organizers/${o.id}/payouts`);
  const events = useData<{ items: OrganizerTicketEvent[] }>(`/me/organizers/${o.id}/ticket-events`);
  const owner = o.role !== "manager";
  const [range, setRange] = useState({ start: "", end: "" });
  const qs = new URLSearchParams(Object.entries(range).filter(([, v]) => v)).toString();
  const statement = useData<Statement>(owner ? `/me/organizers/${o.id}/statement${qs ? `?${qs}` : ""}` : null);
  const act = useAction();
  const [country, setCountry] = useState("");
  if (data.error) return <Alert tone="danger">{errorText(data.error, t)}</Alert>;
  if (!data.data) return <Loading rows={3} />;
  const p = data.data;
  const a = p.account;
  return (
    <>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <section className="hk-panel" aria-labelledby="po-acct">
        <div className="hk-row" style={{ justifyContent: "space-between" }}>
          <h2 id="po-acct">{t("tk.po.account")}</h2>
          {a ? (
            <Badge tone={accountTone(a.status)} dot={a.status === "verified"}>
              {t(`tk.po.status.${a.status}`)}
            </Badge>
          ) : null}
        </div>
        <p className="hk-panel-desc">{t("tk.po.accountHelp")}</p>
        {!p.configured ? (
          <Alert tone="info">{t("tk.po.notConfigured")}</Alert>
        ) : !a ? (
          owner ? (
            <div className="hk-stack">
              <SelectField label={t("tk.po.country")} value={country} onChange={setCountry} error={fieldError(act.error, "country", t)}>
                <option value="">{t("tk.po.chooseCountry")}</option>
                {p.countries.map((c) => (
                  <option key={c} value={c}>
                    {regionName(c, locale)}
                  </option>
                ))}
              </SelectField>
              <span className="hk-help">{t("tk.po.countryHelp")}</span>
              <div className="hk-row">
                <Button
                  icon="briefcase"
                  busy={act.busy}
                  disabled={!country}
                  onClick={() =>
                    void act.run(async () => {
                      const r = await api.post<OrganizerPayouts>(`/me/organizers/${o.id}/payout-account`, { country });
                      data.setData(r);
                      if (r.onboarding_url) window.location.assign(r.onboarding_url);
                    })
                  }
                >
                  {t("tk.po.open")}
                </Button>
              </div>
            </div>
          ) : (
            <p className="hk-muted">{t("tk.po.ownerOnly")}</p>
          )
        ) : (
          <>
            <dl className="hk-kv">
              <dt>{t("tk.po.country")}</dt>
              <dd>{regionName(a.country, locale)}</dd>
              <dt>{t("tk.po.charges")}</dt>
              <dd>
                <OnOffBadge on={a.charges_enabled} onLabel={t("tk.po.yes")} offLabel={t("tk.po.notYet")} />
              </dd>
              <dt>{t("tk.po.payoutsOn")}</dt>
              <dd>
                <OnOffBadge on={a.payouts_enabled} onLabel={t("tk.po.yes")} offLabel={t("tk.po.notYet")} />
              </dd>
            </dl>
            {a.requirements.length ? <Alert tone="warn">{t("tk.po.requirements", { count: a.requirements.length })}</Alert> : null}
            <div className="hk-row">
              {owner ? (
                <Button
                  variant={a.status === "verified" ? "secondary" : undefined}
                  busy={act.busy}
                  onClick={() =>
                    void act.run(async () => {
                      const r = await api.post<{ url: string }>(`/me/organizers/${o.id}/payout-account/link`);
                      window.location.assign(r.url);
                    })
                  }
                >
                  {a.status === "verified" ? t("tk.po.dashboard") : t("tk.po.continue")}
                </Button>
              ) : null}
              <Button variant="ghost" busy={act.busy} onClick={() => void act.run(async () => data.setData(await api.post<OrganizerPayouts>(`/me/organizers/${o.id}/payout-account/refresh`)))}>
                {t("tk.po.refresh")}
              </Button>
            </div>
          </>
        )}
      </section>

      {events.data?.items.length ? (
        <section className="hk-panel" aria-labelledby="po-events">
          <h2 id="po-events">{t("tk.po.events")}</h2>
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("tk.po.event")}</th>
                  <th scope="col">{t("tk.org.sold")}</th>
                  <th scope="col">{t("tk.org.gross")}</th>
                  <th scope="col">{t("common.status")}</th>
                </tr>
              </thead>
              <tbody>
                {events.data.items.map((x) => (
                  <tr key={x.id}>
                    <td>
                      <Link className="hk-textlink" href={`/${locale}/account/events/${x.id}/selling`}>
                        <bdi>{x.title}</bdi>
                      </Link>
                      {x.starts_at ? <span className="hk-cell-sub">{formatEventDate(x.starts_at, x.timezone, locale, { year: true })}</span> : null}
                    </td>
                    <td>{x.capacity ? t("tk.org.soldOfN", { sold: number(x.sold), n: number(x.capacity) }) : number(x.sold)}</td>
                    <td>
                      <Money minor={x.gross_minor} currency={x.currency} units={x.minor_units} />
                    </td>
                    <td>
                      <OnOffBadge on={x.on_sale} onLabel={t("tk.org.onSale")} offLabel={t("tk.org.offSale")} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      <section className="hk-panel" aria-labelledby="po-list">
        <h2 id="po-list">{t("tk.po.payouts")}</h2>
        <p className="hk-panel-desc">{t("tk.po.payoutsHelp")}</p>
        {!p.payouts.length ? (
          <p className="hk-muted">{t("tk.po.none")}</p>
        ) : (
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("tk.po.event")}</th>
                  <th scope="col">{t("billing.amount")}</th>
                  <th scope="col">{t("tk.po.on")}</th>
                  <th scope="col">{t("common.status")}</th>
                </tr>
              </thead>
              <tbody>
                {p.payouts.map((x) => (
                  <tr key={x.id}>
                    <td>
                      <bdi>{x.event ?? "—"}</bdi>
                    </td>
                    <td>
                      <Money minor={x.amount_minor} currency={x.currency} units={x.minor_units} />
                    </td>
                    <td>{date(x.paid_at ?? x.available_on)}</td>
                    <td>
                      <PayoutBadge status={x.status} />
                      {x.status === "held" ? <span className="hk-cell-sub">{t(`tk.po.held.${x.held_reason === "dispute" ? "dispute" : "review"}`)}</span> : null}
                      {x.status === "failed" ? <span className="hk-cell-sub">{t("tk.po.failedHelp")}</span> : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {owner ? (
        <section className="hk-panel" aria-labelledby="po-st">
          <div className="hk-row" style={{ justifyContent: "space-between" }}>
            <h2 id="po-st">{t("tk.po.statement")}</h2>
            <a className="hk-btn hk-btn-secondary hk-btn-sm" href={`/api/me/organizers/${o.id}/statement.csv${qs ? `?${qs}` : ""}`} download>
              <Icon name="down" />
              <span>{t("tk.org.exportCsv")}</span>
            </a>
          </div>
          <div className="hk-grid-2">
            <Field label={t("tk.po.from")} type="date" dir="ltr" value={range.start} onChange={(x) => setRange({ ...range, start: x.target.value })} />
            <Field label={t("tk.po.to")} type="date" dir="ltr" value={range.end} onChange={(x) => setRange({ ...range, end: x.target.value })} />
          </div>
          {!statement.data ? (
            <Loading rows={2} />
          ) : !statement.data.rows.length ? (
            <Empty title={t("tk.po.noStatement")} />
          ) : (
            <>
              <div className="hk-table-wrap">
                <table className="hk-table">
                  <thead>
                    <tr>
                      <th scope="col">{t("tk.po.event")}</th>
                      <th scope="col">{t("tk.org.gross")}</th>
                      <th scope="col">{t("tk.org.commission")}</th>
                      <th scope="col">{t("tk.org.refunded")}</th>
                      <th scope="col">{t("tk.org.net")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {statement.data.rows.map((r) => (
                      <tr key={`${r.event_id}-${r.currency}`}>
                        <td>
                          <bdi>{r.event}</bdi>
                          <span className="hk-cell-sub">{t("tk.org.orders", { count: r.orders })}</span>
                        </td>
                        <td>
                          <Money minor={r.gross_minor} currency={r.currency} units={r.minor_units} />
                        </td>
                        <td>
                          <Money minor={r.commission_minor} currency={r.currency} units={r.minor_units} />
                        </td>
                        <td>
                          <Money minor={r.refunded_minor} currency={r.currency} units={r.minor_units} />
                        </td>
                        <td>
                          <Money minor={r.net_minor} currency={r.currency} units={r.minor_units} />
                          {r.payout ? <PayoutBadge status={r.payout.status} /> : null}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <dl className="hk-kv">
                {statement.data.totals.map((x) => (
                  <div key={x.currency} style={{ display: "contents" }}>
                    <dt>{t("tk.po.totalIn", { currency: x.currency })}</dt>
                    <dd>
                      <Money minor={x.net_minor} currency={x.currency} units={x.minor_units} />
                      <span className="hk-cell-sub">
                        {t("tk.po.paidOut")} <Money minor={x.paid_out_minor} currency={x.currency} units={x.minor_units} />
                      </span>
                    </dd>
                  </div>
                ))}
              </dl>
            </>
          )}
          <p className="hk-small hk-muted">{t("tk.po.statementNote")}</p>
        </section>
      ) : null}
    </>
  );
}

function regionName(code: string, locale: string): string {
  try {
    return new Intl.DisplayNames([locale === "fa" ? "fa-IR" : "en"], { type: "region" }).of(code) ?? code;
  } catch {
    return code;
  }
}

/** For screens that only need the link to an event's ticket sales. */
export function SellingLink({ id }: { id: string }) {
  const { t, locale } = useI18n();
  return (
    <ButtonLink variant="secondary" href={`/${locale}/account/events/${id}/selling`} icon="ticket">
      {t("tk.org.selling")}
    </ButtonLink>
  );
}
