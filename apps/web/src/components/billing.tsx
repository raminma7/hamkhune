"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { useI18n } from "@/i18n/client";
import { formatMinor } from "@/i18n/format";
import {
  api,
  ApiError,
  type Campaign,
  type CampaignState,
  type Invoice,
  type InvoiceLine,
  type MembershipDetail,
  type Payment,
  type PaymentStatus,
  type PlacementKey,
  type Plan,
  type PlanPrice,
  type PromotionOffers,
  type PromotionPackage,
  type Quote,
  type SubscriptionStatus,
} from "@/lib/api";
import { errorText } from "@/lib/errors";
import { localName } from "@/lib/names";
import { useData } from "@/lib/use-data";

import { FilterTabs, FormDialog, SelectField, useAction } from "./kit";
import { Alert, ConfirmDialog, Empty, Loading } from "./states";
import { Badge, Button, Field, StatCard, type Tone } from "./ui";

/* ---------- small pieces ---------- */

/** An amount in minor units, formatted for the interface language and isolated from the text around it. */
export function Price({ minor, currency, units }: { minor: number; currency: string; units: number }) {
  const { locale } = useI18n();
  return <bdi className="hk-price">{formatMinor(minor, currency, locale, units)}</bdi>;
}

const SUB_TONE: Record<SubscriptionStatus, Tone> = {
  trialing: "lajvard",
  active: "firuzeh",
  past_due: "danger",
  paused: "zafaran",
  canceled: "neutral",
  expired: "neutral",
};

export function SubscriptionBadge({ status }: { status: SubscriptionStatus }) {
  const { t } = useI18n();
  return (
    <Badge tone={SUB_TONE[status]} dot={SUB_TONE[status] !== "neutral"}>
      {t(`billing.status.${status}`)}
    </Badge>
  );
}

const PAY_TONE: Record<PaymentStatus, Tone> = {
  pending: "zafaran",
  succeeded: "firuzeh",
  failed: "danger",
  refunded: "neutral",
  partially_refunded: "lajvard",
  disputed: "danger",
  canceled: "neutral",
};

export function PaymentBadge({ status }: { status: PaymentStatus }) {
  const { t } = useI18n();
  return (
    <Badge tone={PAY_TONE[status]} dot={PAY_TONE[status] !== "neutral"}>
      {t(`billing.payment.${status}`)}
    </Badge>
  );
}

const CAMPAIGN_TONE: Record<CampaignState, Tone> = {
  awaiting_payment: "zafaran",
  in_review: "zafaran",
  scheduled: "lajvard",
  live: "firuzeh",
  ended: "neutral",
  rejected: "danger",
  suspended: "danger",
  archived: "neutral",
  paused: "zafaran",
};

export function CampaignBadge({ state }: { state: CampaignState }) {
  const { t } = useI18n();
  return (
    <Badge tone={CAMPAIGN_TONE[state]} dot={CAMPAIGN_TONE[state] !== "neutral"}>
      {t(`promo.state.${state}`)}
    </Badge>
  );
}

export function planName(p: { name_en: string; name_fa: string } | null | undefined, locale: string): string {
  if (!p) return "";
  return (locale === "fa" ? p.name_fa : p.name_en) || p.name_en || p.name_fa;
}

/** An invoice line's name; ticket receipts (Phase 7) carry a key, the event and the quantity instead of a name. */
function lineName(l: InvoiceLine, locale: string, t: (k: string, p?: Record<string, string | number>) => string, number: (n: number) => string): string {
  const name = (locale === "fa" ? l.name_fa || l.name_en : l.name_en || l.name_fa) || "";
  if (l.key === "ticket") return t("billing.line.ticket", { event: l.event ?? "", type: name || t("tk.ticketWord"), n: number(l.quantity ?? 1) });
  if (l.key === "ticket_fee") return t("billing.line.ticket_fee");
  if (l.key === "ticket_refund") return t("billing.line.ticket_refund", { event: l.event ?? "" });
  return name;
}

function itemName(p: Payment, locale: string, t: (k: string) => string): string {
  const name = p.item ? (locale === "fa" ? p.item.name_fa : p.item.name_en) || p.item.name_en : "";
  return name || t(`billing.kind.${p.kind}`);
}

/* ---------- payment history ---------- */

export function PaymentsTable({ items, invoiceBase }: { items: Payment[]; invoiceBase: string }) {
  const { t, locale, date } = useI18n();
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
            <th scope="col">{t("billing.invoice")}</th>
          </tr>
        </thead>
        <tbody>
          {items.map((p) => (
            <tr key={p.id}>
              <td>{date(p.paid_at ?? p.created_at)}</td>
              <td>
                <bdi>{itemName(p, locale, t)}</bdi>
                <span className="hk-cell-sub">{t(`billing.kind.${p.kind}`)}</span>
              </td>
              <td>
                <Price minor={p.total_minor} currency={p.currency} units={p.minor_units} />
                {p.refunded_minor > 0 ? (
                  <span className="hk-cell-sub">
                    {t("billing.refundedAmount")} <Price minor={p.refunded_minor} currency={p.currency} units={p.minor_units} />
                  </span>
                ) : null}
              </td>
              <td>
                <PaymentBadge status={p.status} />
                {p.status === "failed" && p.failure_code ? <span className="hk-cell-sub hk-mono">{p.failure_code}</span> : null}
              </td>
              <td>
                {p.invoice_id ? (
                  <Link href={`${invoiceBase}/${p.invoice_id}`}>
                    <bdi className="hk-mono">{p.invoice_number}</bdi>
                  </Link>
                ) : (
                  <span className="hk-muted">—</span>
                )}
                {(p.credit_notes ?? []).map((n) => (
                  <span key={n.id} className="hk-cell-sub">
                    <Link href={`${invoiceBase}/${n.id}`}>
                      {t("billing.creditNote")} <bdi className="hk-mono">{n.number}</bdi>
                    </Link>
                  </span>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function PaymentsPanel({ url, title }: { url: string; title?: string }) {
  const { t, locale } = useI18n();
  const data = useData<{ items: Payment[] }>(url);
  return (
    <section className="hk-panel">
      <h2>{title ?? t("billing.history")}</h2>
      {data.error ? <Alert tone="danger">{errorText(data.error, t)}</Alert> : null}
      {!data.data && !data.error ? <Loading rows={2} /> : null}
      {data.data ? <PaymentsTable items={data.data.items} invoiceBase={`/${locale}/account/billing/invoices`} /> : null}
    </section>
  );
}

/* ---------- invoices ---------- */

export function InvoiceDocument({ inv }: { inv: Invoice }) {
  const { t, locale, date, number } = useI18n();
  const money = (n: number) => <Price minor={n} currency={inv.currency} units={inv.minor_units} />;
  const tax = inv.tax;
  return (
    <article className="hk-invoice" aria-labelledby="hk-invoice-title">
      <header className="hk-invoice-head">
        <div>
          <h1 id="hk-invoice-title">{inv.kind === "credit_note" ? t("billing.creditNote") : t("billing.invoice")}</h1>
          <dl className="hk-kv">
            <dt>{t("billing.number")}</dt>
            <dd>
              <bdi className="hk-mono">{inv.number}</bdi>
            </dd>
            <dt>{t("billing.issued")}</dt>
            <dd>{date(inv.issued_at)}</dd>
          </dl>
        </div>
        <div className="hk-invoice-party">
          <h2 className="hk-subhead">{t("billing.seller")}</h2>
          {inv.seller.name ? <bdi>{inv.seller.name}</bdi> : <span className="hk-muted">{t("billing.sellerMissing")}</span>}
          {inv.seller.address ? <span className="hk-invoice-address">{inv.seller.address}</span> : null}
          {inv.seller.tax_id ? (
            <span>
              {t("billing.taxId")} <bdi className="hk-mono">{inv.seller.tax_id}</bdi>
            </span>
          ) : null}
          {inv.seller.email ? <bdi className="hk-ltr">{inv.seller.email}</bdi> : null}
          {inv.seller.platform ? <span className="hk-small hk-muted">{t("billing.soldVia", { platform: inv.seller.platform })}</span> : null}
        </div>
      </header>
      <section className="hk-invoice-party">
        <h2 className="hk-subhead">{t("billing.buyer")}</h2>
        {inv.buyer.business ? <bdi>{inv.buyer.business}</bdi> : null}
        {inv.buyer.name ? <bdi>{inv.buyer.name}</bdi> : null}
        {inv.buyer.email ? <bdi className="hk-ltr">{inv.buyer.email}</bdi> : null}
        {inv.buyer.order ? (
          <span>
            {t("billing.order")} <bdi className="hk-mono hk-ltr">{inv.buyer.order}</bdi>
          </span>
        ) : null}
      </section>
      <div className="hk-table-wrap">
        <table className="hk-table">
          <thead>
            <tr>
              <th scope="col">{t("billing.item")}</th>
              <th scope="col">{t("billing.period")}</th>
              <th scope="col" style={{ textAlign: "end" }}>
                {t("billing.amount")}
              </th>
            </tr>
          </thead>
          <tbody>
            {inv.lines.map((l, i) => (
              <tr key={i}>
                <td>
                  <bdi>{lineName(l, locale, t, number)}</bdi>
                </td>
                <td>{l.period_start && l.period_end ? t("billing.periodRange", { from: date(l.period_start), to: date(l.period_end) }) : "—"}</td>
                <td style={{ textAlign: "end" }}>{money(l.amount_minor)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <dl className="hk-dl hk-invoice-totals">
        <dt>{t("billing.subtotal")}</dt>
        <dd>{money(inv.subtotal_minor)}</dd>
        {inv.discount_minor ? (
          <>
            <dt>{t("billing.discount")}</dt>
            <dd>
              {"−"}
              {money(inv.discount_minor)}
            </dd>
          </>
        ) : null}
        {tax ? (
          <>
            <dt>
              {t(tax.inclusive ? "billing.taxIncluded" : "billing.taxLine", { name: locale === "fa" ? tax.name_fa : tax.name_en, percent: Number(tax.percent) })}
            </dt>
            <dd>{money(inv.tax_minor)}</dd>
          </>
        ) : null}
        <dt>
          <strong>{t("billing.total")}</strong>
        </dt>
        <dd>
          <strong>{money(inv.total_minor)}</strong>
        </dd>
      </dl>
      <p className="hk-muted hk-small">{t("billing.invoiceNote")}</p>
    </article>
  );
}

/* ---------- the business's plan ---------- */

type Choice = { plan: Plan; price: PlanPrice };

function PlanCard({ plan, interval, current, onChoose, chooseLabel, trialHidden }: { plan: Plan; interval: "month" | "year"; current: boolean; onChoose?: (p: PlanPrice) => void; chooseLabel: string; trialHidden: boolean }) {
  const { t, locale, number } = useI18n();
  const prices = (plan.prices ?? []).filter((p) => p.interval === interval);
  const description = locale === "fa" ? plan.description_fa : plan.description_en;
  return (
    <section className="hk-panel hk-plan" aria-label={planName(plan, locale)}>
      <div className="hk-row">
        <h3 className="hk-subhead">
          <bdi>{planName(plan, locale)}</bdi>
        </h3>
        {current ? (
          <Badge tone="firuzeh" dot>
            {t("billing.currentPlan")}
          </Badge>
        ) : null}
        {plan.trial_days > 0 && !trialHidden ? <Badge tone="lajvard">{t("billing.trialDays", { count: plan.trial_days })}</Badge> : null}
      </div>
      {description ? <p className="hk-muted">{description}</p> : null}
      {prices.length ? (
        <ul className="hk-plainlist">
          {prices.map((p) => (
            <li key={p.id}>
              <strong>
                <Price minor={p.amount_minor} currency={p.currency} units={p.minor_units} />
              </strong>{" "}
              <span className="hk-muted">{t(`billing.per.${p.interval}`)}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="hk-muted">{t("billing.noPriceForInterval")}</p>
      )}
      {plan.benefits.length || Object.keys(plan.limits).length || Object.keys(plan.promotion_credits).length ? (
        <ul className="hk-plan-features">
          {plan.benefits.map((b, i) => (
            <li key={`b${i}`}>{locale === "fa" ? b.fa : b.en}</li>
          ))}
          {Object.entries(plan.limits).map(([k, n]) => (
            <li key={k}>{t(`billing.limit.${k}`, { count: n, n: number(n) })}</li>
          ))}
          {Object.entries(plan.promotion_credits).map(([k, n]) => (
            <li key={`c${k}`}>{t("billing.creditLine", { count: n, placement: t(`promo.placement.${k}`) })}</li>
          ))}
        </ul>
      ) : null}
      {onChoose && !current
        ? prices.map((p) => (
            <Button key={p.id} variant="secondary" onClick={() => onChoose(p)}>
              {prices.length > 1 ? `${chooseLabel} · ${p.currency}` : chooseLabel}
            </Button>
          ))
        : null}
    </section>
  );
}

function QuoteLines({ q }: { q: Quote }) {
  const { t, locale } = useI18n();
  const money = (n: number) => <Price minor={n} currency={q.currency} units={q.minor_units} />;
  return (
    <dl className="hk-dl">
      <dt>{t("billing.subtotal")}</dt>
      <dd>{money(q.subtotal_minor)}</dd>
      {q.discount_minor ? (
        <>
          <dt>{t("billing.discount")}</dt>
          <dd>
            {"−"}
            {money(q.discount_minor)}
          </dd>
        </>
      ) : null}
      {q.tax ? (
        <>
          <dt>{t(q.tax.inclusive ? "billing.taxIncluded" : "billing.taxLine", { name: locale === "fa" ? q.tax.name_fa : q.tax.name_en, percent: Number(q.tax.percent) })}</dt>
          <dd>{money(q.tax_minor)}</dd>
        </>
      ) : null}
      <dt>
        <strong>{q.interval ? t(`billing.totalPer.${q.interval}`) : t("billing.total")}</strong>
      </dt>
      <dd>
        <strong>{money(q.total_minor)}</strong>
      </dd>
    </dl>
  );
}

/** The checkout dialog: amounts first (discount and tax), then the provider's hosted page. */
function CheckoutDialog({ title, quoteUrl, checkoutUrl, body, onClose }: { title: string; quoteUrl: string; checkoutUrl: string; body: Record<string, unknown>; onClose: () => void }) {
  const { t } = useI18n();
  const [code, setCode] = useState("");
  const [applied, setApplied] = useState("");
  const [q, setQ] = useState<Quote | null>(null);
  const quote = useAction();
  const go = useAction();
  const bodyKey = JSON.stringify(body);
  const runQuote = quote.run;
  useEffect(() => {
    void runQuote(async () => setQ(await api.post<Quote>(quoteUrl, { ...JSON.parse(bodyKey), discount_code: applied || null })));
  }, [quoteUrl, bodyKey, applied, runQuote]);
  const submit = () =>
    void go.run(async () => {
      const out = await api.post<{ checkout_url: string | null }>(checkoutUrl, { ...body, discount_code: applied || null });
      if (out.checkout_url) window.location.assign(out.checkout_url);
    });
  return (
    <FormDialog open title={title} submit={t("billing.continueToPayment")} busy={go.busy} onSubmit={submit} onClose={onClose}>
      {quote.error ? <Alert tone="danger">{errorText(quote.error, t)}</Alert> : null}
      {go.error ? <Alert tone="danger">{errorText(go.error, t)}</Alert> : null}
      {q ? <QuoteLines q={q} /> : !quote.error ? <Loading rows={2} /> : null}
      {q?.trial_days ? <Alert tone="info">{t("billing.trialNote", { count: q.trial_days })}</Alert> : null}
      <div className="hk-row" style={{ alignItems: "flex-end" }}>
        <Field label={t("billing.discountCode")} help={t("common.optional")} dir="ltr" value={code} maxLength={40} onChange={(e) => setCode(e.target.value.toUpperCase())} />
        <Button variant="secondary" disabled={!code.trim() || code.trim() === applied} busy={quote.busy} onClick={() => setApplied(code.trim())}>
          {t("billing.apply")}
        </Button>
        {applied ? (
          <Button variant="ghost" icon="x" onClick={() => (setApplied(""), setCode(""))}>
            {t("billing.removeCode")}
          </Button>
        ) : null}
      </div>
      <p className="hk-muted hk-small">{t("billing.securePayment")}</p>
    </FormDialog>
  );
}

export function MembershipPanel({ businessId }: { businessId: string }) {
  const { t, locale, date, number } = useI18n();
  const url = `/me/businesses/${businessId}/membership`;
  const data = useData<MembershipDetail>(url);
  const act = useAction();
  const [m, setM] = useState<MembershipDetail | null>(null);
  const [interval, setPeriod] = useState<"month" | "year">("month");
  const [buying, setBuying] = useState<Choice | null>(null);
  const [switching, setSwitching] = useState<Choice | null>(null);
  const [canceling, setCanceling] = useState(false);
  useEffect(() => setM(data.data), [data.data]);
  const intervals = useMemo(() => {
    const set = new Set((m?.offers ?? []).flatMap((p) => (p.prices ?? []).map((x) => x.interval)));
    return (["month", "year"] as const).filter((x) => set.has(x));
  }, [m]);
  useEffect(() => {
    if (intervals.length && !intervals.includes(interval)) setPeriod(intervals[0]);
  }, [intervals, interval]);
  if (data.error) return <Alert tone="danger">{errorText(data.error, t)}</Alert>;
  if (!m) return <Loading rows={3} />;
  const sub = m.subscription;
  const owner = m.role === "owner";
  const paidByCard = sub?.source === "payment";
  const choose = (plan: Plan) => (price: PlanPrice) => (sub && paidByCard ? setSwitching({ plan, price }) : setBuying({ plan, price }));
  const update = (next: MembershipDetail, notice?: string) => {
    setM(next);
    if (notice) act.setNotice(notice);
  };
  const portal = () => void act.run(async () => window.location.assign((await api.post<{ url: string }>(`${url}/portal`)).url));
  const credits = Object.entries(m.credits).filter(([, n]) => n > 0);
  return (
    <>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <section className="hk-panel">
        <div className="hk-row">
          <h2>{t("owner.plan")}</h2>
          <Badge tone="firuzeh" dot>
            {m.plan_detail ? planName(m.plan_detail, locale) : t("owner.planName.free")}
          </Badge>
          {sub ? <SubscriptionBadge status={sub.status} /> : null}
          {sub?.source === "admin" ? <Badge tone="neutral">{t("billing.grantedByAdmin")}</Badge> : null}
        </div>
        {!sub ? <p>{m.paid_available ? t("billing.onFreePlan") : t("owner.freePlan")}</p> : null}
        {sub ? (
          <dl className="hk-kv">
            {sub.price && sub.interval ? (
              <>
                <dt>{t("billing.price")}</dt>
                <dd>
                  <Price minor={sub.price.amount_minor} currency={sub.price.currency} units={sub.price.minor_units} /> <span className="hk-muted">{t(`billing.per.${sub.interval}`)}</span>
                </dd>
              </>
            ) : null}
            {sub.trial_end && sub.status === "trialing" ? (
              <>
                <dt>{t("billing.trialEnds")}</dt>
                <dd>{date(sub.trial_end)}</dd>
              </>
            ) : null}
            {sub.current_period_end ? (
              <>
                <dt>{sub.cancel_at_period_end || !paidByCard ? t("billing.endsOn") : t("billing.renewsOn")}</dt>
                <dd>{date(sub.current_period_end)}</dd>
              </>
            ) : null}
          </dl>
        ) : null}
        {sub?.status === "past_due" ? (
          <Alert tone="danger">{sub.grace_until ? t("billing.pastDue", { date: date(sub.grace_until) }) : t("billing.pastDueNoDate")}</Alert>
        ) : null}
        {sub?.status === "paused" ? <Alert tone="warn">{t("billing.pausedNote")}</Alert> : null}
        {sub?.cancel_at_period_end && sub.current_period_end ? <Alert tone="info">{t("billing.cancelScheduled", { date: date(sub.current_period_end) })}</Alert> : null}
        {sub?.pending && sub.current_period_end ? (
          <Alert tone="info">{t("billing.pendingChange", { plan: planName(sub.pending.plan, locale), date: date(sub.current_period_end) })}</Alert>
        ) : null}
        {owner && sub && paidByCard ? (
          <div className="hk-row">
            {sub.status === "past_due" ? (
              <Button busy={act.busy} onClick={portal}>
                {t("billing.updatePayment")}
              </Button>
            ) : (
              <Button variant="secondary" busy={act.busy} onClick={portal}>
                {t("billing.manageCard")}
              </Button>
            )}
            {sub.cancel_at_period_end ? (
              <Button variant="secondary" busy={act.busy} onClick={() => void act.run(async () => update(await api.post<MembershipDetail>(`${url}/resume`), t("billing.resumed")))}>
                {t("billing.resume")}
              </Button>
            ) : sub.status !== "paused" ? (
              <Button variant="ghost" onClick={() => setCanceling(true)}>
                {t("billing.cancelPlan")}
              </Button>
            ) : null}
          </div>
        ) : null}
        {!owner && sub ? <p className="hk-muted hk-small">{t("billing.ownerOnly")}</p> : null}
      </section>

      {m.paid_available && m.offers.length ? (
        <section className="hk-panel">
          <div className="hk-row" style={{ justifyContent: "space-between" }}>
            <h2>{t("billing.plans")}</h2>
            {intervals.length > 1 ? (
              <FilterTabs label={t("billing.interval")} value={interval} onChange={setPeriod} options={intervals.map((k) => ({ key: k, label: t(`billing.interval.${k}`) }))} />
            ) : null}
          </div>
          {sub?.source === "admin" ? <p className="hk-muted">{t("billing.adminManaged")}</p> : null}
          <div className="hk-grid-2">
            {m.offers.map((p) => (
              <PlanCard
                key={p.id}
                plan={p}
                interval={interval}
                current={sub?.price_id ? (p.prices ?? []).some((x) => x.id === sub.price_id) : false}
                trialHidden={m.had_trial || !!sub}
                onChoose={owner && sub?.source !== "admin" && sub?.status !== "paused" ? choose(p) : undefined}
                chooseLabel={sub ? t("billing.switch") : t("billing.choose")}
              />
            ))}
          </div>
          {!owner ? <p className="hk-muted hk-small">{t("billing.ownerOnly")}</p> : null}
        </section>
      ) : (
        <section className="hk-panel">
          <div className="hk-row">
            <h2>{t("owner.paidPlans")}</h2>
            <Badge tone="neutral" dot>
              {t("billing.notOffered")}
            </Badge>
          </div>
          <p className="hk-muted">{m.paid_available ? t("billing.noOffersHere") : t("owner.paidPlansBody")}</p>
        </section>
      )}

      {credits.length ? (
        <section className="hk-panel">
          <h2>{t("billing.credits")}</h2>
          <ul className="hk-plainlist">
            {credits.map(([k, n]) => (
              <li key={k}>{t("billing.creditBalance", { placement: t(`promo.placement.${k}`), count: n, n: number(n) })}</li>
            ))}
          </ul>
          <Link href={`/${locale}/account/businesses/${businessId}/promotion`}>{t("billing.useCredits")}</Link>
        </section>
      ) : null}

      <PaymentsPanel url={`/me/businesses/${businessId}/payments`} />

      {buying ? (
        <CheckoutDialog
          title={t("billing.subscribeTo", { plan: planName(buying.plan, locale) })}
          quoteUrl={`${url}/quote`}
          checkoutUrl={`${url}/checkout`}
          body={{ price_id: buying.price.id }}
          onClose={() => setBuying(null)}
        />
      ) : null}
      <ConfirmDialog
        open={!!switching}
        title={switching ? t("billing.switchTo", { plan: planName(switching.plan, locale) }) : ""}
        confirm={t("billing.switch")}
        busy={act.busy}
        onCancel={() => setSwitching(null)}
        onConfirm={() =>
          void act
            .run(async () => {
              const next = await api.post<MembershipDetail>(`${url}/change`, { price_id: switching!.price.id });
              update(next, next.change === "upgrade" ? t("billing.upgraded") : t("billing.downgradeScheduled"));
            })
            .then(() => setSwitching(null))
        }
      >
        <p>{t("billing.switchBody")}</p>
      </ConfirmDialog>
      <ConfirmDialog
        open={canceling}
        title={t("billing.cancelTitle")}
        confirm={t("billing.cancelPlan")}
        busy={act.busy}
        onCancel={() => setCanceling(false)}
        onConfirm={() => void act.run(async () => update(await api.post<MembershipDetail>(`${url}/cancel`), t("billing.canceled"))).then(() => setCanceling(false))}
      >
        <p>{sub?.current_period_end ? t("billing.cancelBody", { date: date(sub.current_period_end) }) : t("billing.cancelBodyNoDate")}</p>
      </ConfirmDialog>
    </>
  );
}

/* ---------- promotions ---------- */

type Subject = { business_id: string } | { event_id: string };

function placementTarget(pkg: { placement: PlacementKey; target: string }): "none" | "country" | "city" | "category" {
  return (pkg.target as "none" | "country" | "city" | "category") ?? "none";
}

export function CampaignList({ items }: { items: Campaign[] }) {
  const { t, locale, date, number } = useI18n();
  if (!items.length) return <p className="hk-muted">{t("promo.noCampaigns")}</p>;
  return (
    <div className="hk-stack">
      {items.map((c) => (
        <section key={c.id} className="hk-panel">
          <div className="hk-row">
            <h3 className="hk-subhead">
              <bdi>{c.package ? planName(c.package, locale) : t(`promo.placement.${c.placement}`)}</bdi>
            </h3>
            <CampaignBadge state={c.state} />
            {c.source !== "purchase" ? <Badge tone="neutral">{t(`promo.source.${c.source}`)}</Badge> : null}
          </div>
          <dl className="hk-kv">
            <dt>{t("promo.subject")}</dt>
            <dd>
              <bdi>{c.subject_name}</bdi>
            </dd>
            <dt>{t("promo.where")}</dt>
            <dd>{targetText(c, locale, t)}</dd>
            <dt>{t("promo.when")}</dt>
            <dd>{t("billing.periodRange", { from: date(c.starts_at), to: date(c.ends_at) })}</dd>
          </dl>
          {c.stats ? (
            <div className="hk-stats">
              <StatCard label={t("promo.impressions")} icon="eye" value={number(c.stats.impressions)} tone="lajvard" />
              <StatCard label={t("promo.clicks")} icon="chevron" value={number(c.stats.clicks)} tone="firuzeh" />
            </div>
          ) : null}
        </section>
      ))}
    </div>
  );
}

function targetText(c: Campaign, locale: string, t: (k: string, p?: Record<string, string | number>) => string): string {
  const parts = [t(`promo.placement.${c.placement}`)];
  if (c.target.city) parts.push(localName(c.target.city, locale as "fa" | "en"));
  else if (c.target.country) parts.push(localName(c.target.country, locale as "fa" | "en"));
  if (c.target.category) parts.push(c.target.category);
  return parts.join(t("common.listSep"));
}

type Targets = NonNullable<PromotionOffers["targets"]>;

/** Where, from which day: the placement's target (the subject's own country, city or category) and a free start day. */
function BookForm({ placement, target, days, targets, value, onChange }: { placement: PlacementKey; target: "none" | "country" | "city" | "category"; days: number; targets: Targets; value: Booking; onChange: (b: Booking) => void }) {
  const { t, locale, date } = useI18n();
  const starts = useData<{ starts: string[] }>(
    `/me/promotions/availability?${new URLSearchParams({
      placement,
      days: String(days),
      ...(value.country_id ? { country_id: value.country_id } : {}),
      ...(value.city_id ? { city_id: value.city_id } : {}),
      ...(value.category ? { category: value.category } : {}),
    })}`,
  );
  useEffect(() => {
    const first = starts.data?.starts[0];
    if (starts.data && (!value.starts_on || !starts.data.starts.includes(value.starts_on))) onChange({ ...value, starts_on: first ?? "" });
  }, [starts.data, value, onChange]);
  const scope = value.city_id ? `city:${value.city_id}` : value.country_id ? "country" : "all";
  return (
    <>
      {target === "none" || target === "category" ? (
        <SelectField
          label={t("promo.scope")}
          value={scope}
          onChange={(v) =>
            onChange({
              ...value,
              country_id: v === "all" ? null : (targets.country?.id ?? null),
              city_id: v.startsWith("city:") ? v.slice(5) : null,
            })
          }
        >
          {target === "none" ? <option value="all">{t("promo.scopeAll")}</option> : <option value="all">{t("promo.scopeAllCategory")}</option>}
          {targets.country ? <option value="country">{localName(targets.country, locale)}</option> : null}
          {targets.cities.map((c) => (
            <option key={c.id} value={`city:${c.id}`}>
              {localName(c, locale)}
            </option>
          ))}
        </SelectField>
      ) : null}
      {target === "city" ? (
        <SelectField label={t("promo.city")} value={value.city_id ?? ""} onChange={(v) => onChange({ ...value, city_id: v || null, country_id: targets.country?.id ?? null })}>
          <option value="">{t("promo.chooseCity")}</option>
          {targets.cities.map((c) => (
            <option key={c.id} value={c.id}>
              {localName(c, locale)}
            </option>
          ))}
        </SelectField>
      ) : null}
      {target === "category" ? (
        <SelectField label={t("promo.category")} value={value.category ?? ""} onChange={(v) => onChange({ ...value, category: v || null })}>
          <option value="">{t("promo.chooseCategory")}</option>
          {targets.categories.map((c) => (
            <option key={c.key} value={c.key}>
              {localName(c, locale)}
            </option>
          ))}
        </SelectField>
      ) : null}
      {starts.error ? <Alert tone="danger">{errorText(starts.error, t)}</Alert> : null}
      {starts.data && !starts.data.starts.length ? <Alert tone="warn">{t("promo.noSlots")}</Alert> : null}
      {starts.data && starts.data.starts.length ? (
        <SelectField label={t("promo.startsOn")} value={value.starts_on} onChange={(v) => onChange({ ...value, starts_on: v })}>
          {starts.data.starts.map((d) => (
            <option key={d} value={d}>
              {date(`${d}T12:00:00Z`)}
            </option>
          ))}
        </SelectField>
      ) : null}
      <p className="hk-muted hk-small">{t("promo.reviewNote")}</p>
    </>
  );
}

type Booking = { country_id: string | null; city_id: string | null; category: string | null; starts_on: string };

function initialBooking(target: string, targets: Targets): Booking {
  return {
    country_id: target === "country" || target === "city" ? (targets.country?.id ?? null) : null,
    city_id: target === "city" ? (targets.cities[0]?.id ?? null) : null,
    category: target === "category" ? (targets.categories[0]?.key ?? null) : null,
    starts_on: "",
  };
}

function bookingReady(target: string, b: Booking): boolean {
  if (!b.starts_on) return false;
  if (target === "country") return !!b.country_id;
  if (target === "city") return !!b.city_id;
  if (target === "category") return !!b.category;
  return true;
}

function BuyDialog({ pkg, subject, targets, onClose }: { pkg: PromotionPackage; subject: Subject; targets: Targets; onClose: () => void }) {
  const { t, locale } = useI18n();
  const target = placementTarget(pkg);
  const [b, setB] = useState<Booking>(() => initialBooking(target, targets));
  const [step, setStep] = useState<"where" | "pay">("where");
  if (step === "pay")
    return (
      <CheckoutDialog
        title={t("promo.buyTitle", { name: planName(pkg, locale) })}
        quoteUrl="/me/promotions/quote"
        checkoutUrl="/me/promotions/checkout"
        body={{ package_id: pkg.id, ...subject, target: { country_id: b.country_id, city_id: b.city_id, category: b.category }, starts_on: b.starts_on }}
        onClose={onClose}
      />
    );
  return (
    <FormDialog open title={t("promo.buyTitle", { name: planName(pkg, locale) })} submit={t("common.next")} onSubmit={() => bookingReady(target, b) && setStep("pay")} onClose={onClose}>
      <BookForm placement={pkg.placement} target={target} days={pkg.duration_days} targets={targets} value={b} onChange={setB} />
    </FormDialog>
  );
}

function CreditDialog({ placement, target, available, businessId, targets, onClose, onDone }: { placement: PlacementKey; target: "none" | "country" | "city" | "category"; available: number; businessId: string; targets: Targets; onClose: () => void; onDone: () => void }) {
  const { t } = useI18n();
  const [days, setDays] = useState(String(Math.min(7, available)));
  const [b, setB] = useState<Booking>(() => initialBooking(target, targets));
  const act = useAction();
  const n = Math.max(1, Math.min(available, Number(days) || 1));
  return (
    <FormDialog
      open
      title={t("promo.useCreditTitle", { placement: t(`promo.placement.${placement}`) })}
      submit={t("promo.book")}
      busy={act.busy}
      onClose={onClose}
      onSubmit={() =>
        bookingReady(target, b) &&
        void act
          .run(() => api.post("/me/promotions/credit", { business_id: businessId, placement, days: n, target: { country_id: b.country_id, city_id: b.city_id, category: b.category }, starts_on: b.starts_on }))
          .then((ok) => ok && onDone())
      }
    >
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <Field label={t("promo.days")} help={t("promo.daysAvailable", { count: available })} type="number" min={1} max={available} dir="ltr" value={days} onChange={(e) => setDays(e.target.value)} />
      <BookForm placement={placement} target={target} days={n} targets={targets} value={b} onChange={setB} />
    </FormDialog>
  );
}

/** Buying and following promotions for a business (`businessId`) or an event (`eventId`). */
export function PromotionPanel({ businessId, eventId, canBuy }: { businessId?: string; eventId?: string; canBuy: boolean }) {
  const { t, locale, number } = useI18n();
  const subject: Subject = businessId ? { business_id: businessId } : { event_id: eventId! };
  const offers = useData<PromotionOffers>(`/me/promotions/offers?${new URLSearchParams(subject as Record<string, string>)}`);
  const campaigns = useData<{ items: Campaign[] }>(businessId ? `/me/promotions?business_id=${businessId}` : `/me/promotions?event_id=${eventId}`);
  const [buying, setBuying] = useState<PromotionPackage | null>(null);
  const [crediting, setCrediting] = useState<PlacementKey | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const o = offers.data;
  const mine = campaigns.data?.items ?? [];
  const targets: Targets = o?.targets ?? { country: null, cities: [], categories: [] };
  const credits = Object.entries(o?.credits ?? {}).filter(([, n]) => n > 0) as [PlacementKey, number][];
  const placementOf = (k: PlacementKey) => o?.placements.find((p) => p.key === k);
  return (
    <>
      {notice ? <Alert tone="success">{notice}</Alert> : null}
      {offers.error ? <Alert tone="danger">{errorText(offers.error, t)}</Alert> : null}
      {!o && !offers.error ? <Loading rows={3} /> : null}
      {o && !o.available ? (
        <section className="hk-panel">
          <div className="hk-row">
            <h2>{t("org.promote")}</h2>
            <Badge tone="neutral" dot>
              {t("billing.notOffered")}
            </Badge>
          </div>
          <p className="hk-muted">{businessId ? t("owner.promotionBody") : t("org.promoteBody")}</p>
        </section>
      ) : null}
      {o && o.available ? (
        <section className="hk-panel">
          <h2>{t("promo.packages")}</h2>
          <p className="hk-muted">{t("promo.packagesHelp")}</p>
          {!o.items.length ? (
            <Empty title={t("promo.noPackagesHere")} tone="zafaran" />
          ) : (
            <div className="hk-grid-2">
              {o.items.map((pkg) => (
                <section key={pkg.id} className="hk-panel hk-plan">
                  <div className="hk-row">
                    <h3 className="hk-subhead">
                      <bdi>{planName(pkg, locale)}</bdi>
                    </h3>
                    <Badge tone="zafaran">{t(`promo.placement.${pkg.placement}`)}</Badge>
                  </div>
                  {(locale === "fa" ? pkg.description_fa : pkg.description_en) ? <p className="hk-muted">{locale === "fa" ? pkg.description_fa : pkg.description_en}</p> : null}
                  <p>
                    {pkg.price ? (
                      <strong>
                        <Price minor={pkg.price.amount_minor} currency={pkg.price.currency} units={pkg.price.minor_units} />
                      </strong>
                    ) : null}{" "}
                    <span className="hk-muted">{t("promo.forDays", { count: pkg.duration_days, n: number(pkg.duration_days) })}</span>
                  </p>
                  {canBuy ? (
                    <Button variant="secondary" onClick={() => setBuying(pkg)}>
                      {t("promo.buy")}
                    </Button>
                  ) : null}
                </section>
              ))}
            </div>
          )}
          {!canBuy ? <p className="hk-muted hk-small">{t("billing.ownerOnly")}</p> : null}
        </section>
      ) : null}
      {o && businessId && credits.length ? (
        <section className="hk-panel">
          <h2>{t("billing.credits")}</h2>
          <ul className="hk-plainlist">
            {credits.map(([k, n]) => (
              <li key={k} className="hk-row" style={{ justifyContent: "space-between" }}>
                <span>{t("billing.creditBalance", { placement: t(`promo.placement.${k}`), count: n, n: number(n) })}</span>
                {canBuy && placementOf(k)?.enabled ? (
                  <Button variant="secondary" size="sm" onClick={() => setCrediting(k)}>
                    {t("promo.useCredit")}
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <section className="hk-panel">
        <h2>{t("promo.campaigns")}</h2>
        {campaigns.error ? <Alert tone="danger">{errorText(campaigns.error, t)}</Alert> : null}
        {!campaigns.data && !campaigns.error ? <Loading rows={2} /> : null}
        {campaigns.data ? <CampaignList items={mine} /> : null}
      </section>
      {buying ? <BuyDialog pkg={buying} subject={subject} targets={targets} onClose={() => setBuying(null)} /> : null}
      {crediting && businessId ? (
        <CreditDialog
          placement={crediting}
          target={(placementOf(crediting)?.target ?? "none") as "none" | "country" | "city" | "category"}
          available={o?.credits[crediting] ?? 0}
          businessId={businessId}
          targets={targets}
          onClose={() => setCrediting(null)}
          onDone={() => {
            setCrediting(null);
            setNotice(t("promo.creditBooked"));
            void campaigns.reload();
            void offers.reload();
          }}
        />
      ) : null}
    </>
  );
}

/** Whether an error is the provider not being set up (shown as "not offered yet" rather than an error). */
export function isNotConfigured(e: unknown): boolean {
  return e instanceof ApiError && (e.code === "payments_not_configured" || e.code === "memberships_unavailable" || e.code === "promotion_unavailable");
}
