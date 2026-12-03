"use client";

/* Native ticketing for buyers (Phase 7): choosing tickets on the event page with the price, fee and tax shown before
   paying; the account's ticket history; one order with its tickets, QR codes, receipt and refund request; and a
   printable ticket. Built from the design system's tier, stepper and ticket. */

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import QRCode from "qrcode";
import { useEffect, useMemo, useRef, useState } from "react";

import { useI18n } from "@/i18n/client";
import { formatEventDate, formatEventTime, formatMinor } from "@/i18n/format";
import { api, type TicketBadge, type TicketOffer, type TicketOrder, type TicketOrderStatus, type TicketOut, type TicketQuote, type TicketTypeOut, type User } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

import { Check, FormDialog, TextArea, useAction } from "./kit";
import { Alert, Empty, Loading } from "./states";
import { Badge, Button, ButtonLink, Field, Icon, Stepper, TicketStub, TicketTierPick, type Tone } from "./ui";

/* ---------- small pieces ---------- */

/** The ticket type's name in the interface language (the other one when only it was given). */
export function typeName(x: { name_en: string; name_fa: string }, locale: string): string {
  return (locale === "fa" ? x.name_fa || x.name_en : x.name_en || x.name_fa) || "";
}

export function Money({ minor, currency, units }: { minor: number; currency: string | null | undefined; units: number }) {
  const { locale } = useI18n();
  return <bdi className="hk-price">{currency ? formatMinor(minor, currency, locale, units) : "—"}</bdi>;
}

const BADGE_TONE: Record<TicketBadge, Tone> = { none: "neutral", early_bird: "zafaran", vip: "lajvard" };

export function TypeBadge({ badge }: { badge: TicketBadge }) {
  const { t } = useI18n();
  if (badge === "none") return null;
  return <Badge tone={BADGE_TONE[badge]}>{t(`tk.badge.${badge}`)}</Badge>;
}

const ORDER_TONE: Record<TicketOrderStatus, Tone> = {
  reserved: "zafaran",
  paid: "firuzeh",
  expired: "neutral",
  canceled: "neutral",
  refunded: "neutral",
  partially_refunded: "lajvard",
  disputed: "danger",
};

export function OrderBadge({ status }: { status: TicketOrderStatus }) {
  const { t } = useI18n();
  return (
    <Badge tone={ORDER_TONE[status]} dot={ORDER_TONE[status] !== "neutral"}>
      {t(`tk.order.${status}`)}
    </Badge>
  );
}

export function TicketBadgeStatus({ tk }: { tk: Pick<TicketOut, "status" | "checked_in_at"> }) {
  const { t } = useI18n();
  if (tk.status !== "valid") return <Badge tone="neutral">{t(`tk.ticket.${tk.status}`)}</Badge>;
  if (tk.checked_in_at)
    return (
      <Badge tone="lajvard" dot>
        {t("tk.ticket.checkedIn")}
      </Badge>
    );
  return (
    <Badge tone="firuzeh" dot>
      {t("tk.ticket.valid")}
    </Badge>
  );
}

/** A QR code drawn as SVG from the encoder's modules (no HTML injection; prints sharp). */
export function QrCode({ value, size = 180, label }: { value: string; size?: number; label: string }) {
  const path = useMemo(() => {
    const qr = QRCode.create(value, { errorCorrectionLevel: "M" });
    const n = qr.modules.size;
    const d: string[] = [];
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if (qr.modules.data[y * n + x]) d.push(`M${x + 4} ${y + 4}h1v1h-1z`);
    return { n: n + 8, d: d.join("") };
  }, [value]);
  return (
    <svg className="hk-qr" width={size} height={size} viewBox={`0 0 ${path.n} ${path.n}`} role="img" aria-label={label} shapeRendering="crispEdges">
      <rect width={path.n} height={path.n} fill="#fff" />
      <path d={path.d} fill="#1b1530" />
    </svg>
  );
}

function newKey(): string {
  const c = typeof crypto !== "undefined" ? crypto : null;
  if (c && "randomUUID" in c) return c.randomUUID().replace(/-/g, "");
  return `${Date.now().toString(36)}${Math.random().toString(36).slice(2)}${Math.random().toString(36).slice(2)}`;
}

/** The price lines every buyer sees before paying: tickets, discount, tax, service fee and the total. */
export function Breakdown({ q }: { q: Pick<TicketQuote, "subtotal_minor" | "discount_minor" | "tax_minor" | "fee_minor" | "total_minor" | "tax"> & { currency: string | null; minor_units: number } }) {
  const { t, locale } = useI18n();
  const m = (v: number) => <Money minor={v} currency={q.currency} units={q.minor_units} />;
  return (
    <dl className="hk-dl hk-breakdown">
      <dt>{t("tk.tickets")}</dt>
      <dd>{m(q.subtotal_minor)}</dd>
      {q.discount_minor ? (
        <>
          <dt>{t("tk.discount")}</dt>
          <dd>
            {"−"}
            {m(q.discount_minor)}
          </dd>
        </>
      ) : null}
      {q.tax && q.tax_minor ? (
        <>
          <dt>{t(q.tax.inclusive ? "billing.taxIncluded" : "billing.taxLine", { name: locale === "fa" ? q.tax.name_fa : q.tax.name_en, percent: Number(q.tax.percent) })}</dt>
          <dd>{m(q.tax_minor)}</dd>
        </>
      ) : null}
      <dt>{t("tk.fee")}</dt>
      <dd>{q.fee_minor ? m(q.fee_minor) : t("tk.feeNone")}</dd>
      <dt>
        <strong>{t("billing.total")}</strong>
      </dt>
      <dd>
        <strong>{m(q.total_minor)}</strong>
      </dd>
    </dl>
  );
}

/* ---------- the event page ---------- */

function stateText(tt: TicketTypeOut, t: (k: string, p?: Record<string, string | number>) => string, date: (v: string) => string): string | null {
  if (tt.state === "not_started" && tt.sales_start) return t("tk.state.startsOn", { date: date(tt.sales_start) });
  if (tt.state === "on_sale") return null;
  return t(`tk.state.${tt.state}`);
}

/** The ticket box on the event page: ticket types with steppers, an optional discount code, then the breakdown and
    the checkout. Signing in is required to buy. */
export function EventTicketBox({ eventId }: { eventId: string }) {
  const { t, locale, number, dateTime } = useI18n();
  const router = useRouter();
  const offer = useData<TicketOffer>(`/events/${eventId}/tickets`);
  const [me, setMe] = useState<User | null | undefined>(undefined);
  const [qty, setQty] = useState<Record<string, number>>({});
  const [names, setNames] = useState<Record<string, string[]>>({});
  const [code, setCode] = useState("");
  const [quote, setQuote] = useState<TicketQuote | null>(null);
  const key = useRef<string>("");
  const act = useAction();
  useEffect(() => {
    api.get<User>("/me").then(
      (u) => setMe(u.is_verified ? u : null),
      () => setMe(null),
    );
  }, []);
  // A changed choice is a new purchase attempt (and a new key); the same attempt sent twice is one order.
  useEffect(() => {
    key.current = newKey();
    setQuote(null);
  }, [qty, code, names]);
  if (offer.loading && !offer.data) return <Loading rows={2} />;
  if (offer.error || !offer.data) return null;
  const o = offer.data;
  if (!o.types.length) return null;
  const items = o.types.filter((x) => (qty[x.id] ?? 0) > 0).map((x) => ({ ticket_type_id: x.id, quantity: qty[x.id], names: (names[x.id] ?? []).slice(0, qty[x.id]) }));
  const count = items.reduce((a, i) => a + i.quantity, 0);
  const maxTotal = o.max_per_order ?? 20;
  const next = `/${locale}/events/${eventId}`;
  const signIn = `/${locale}/sign-in?next=${encodeURIComponent(typeof window !== "undefined" ? window.location.pathname : next)}`;
  const body = () => ({ items, discount_code: code.trim() || null });
  const getQuote = () => act.run(async () => setQuote(await api.post<TicketQuote>(`/events/${eventId}/tickets/quote`, body())));
  const buy = () =>
    act.run(async () => {
      const r = await api.post<{ order: TicketOrder; checkout_url: string | null }>(`/events/${eventId}/tickets/orders`, { ...body(), idempotency_key: key.current });
      if (r.checkout_url) window.location.assign(r.checkout_url);
      else router.push(`/${locale}/account/tickets/orders/${r.order.id}`);
    });
  return (
    <div className="hk-ticketbox" data-testid="ticket-box">
      {!o.available ? <Alert tone="info">{t(o.reason ? `tk.reason.${o.reason}` : "tk.reason.not_on_sale")}</Alert> : null}
      <div className="hk-tier-list">
        {o.types.map((x) => {
          const n = qty[x.id] ?? 0;
          const room = Math.min(x.remaining, x.max_per_order, maxTotal - count + n, x.max_per_buyer ?? Infinity);
          const note = stateText(x, t, dateTime);
          const desc = (locale === "fa" ? x.description_fa || x.description_en : x.description_en || x.description_fa) || undefined;
          return (
            <TicketTierPick
              key={x.id}
              on={n > 0}
              out={x.state !== "on_sale"}
              name={<bdi>{typeName(x, locale)}</bdi>}
              desc={
                <>
                  {desc ? <span>{desc}</span> : null}
                  {note ? <span className="hk-tier-note">{note}</span> : null}
                  {x.state === "on_sale" && x.remaining <= 10 ? <span className="hk-tier-note">{t("tk.left", { n: number(x.remaining) })}</span> : null}
                </>
              }
              price={x.free ? t("event.free") : <Money minor={x.price.amount_minor} currency={x.price.currency} units={x.price.minor_units} />}
              badge={<TypeBadge badge={x.badge} />}
            >
              {o.available && x.state === "on_sale" ? (
                <Stepper
                  value={n}
                  display={number(n)}
                  max={Math.max(room, n)}
                  label={t("tk.quantityFor", { name: typeName(x, locale) })}
                  less={t("tk.less")}
                  more={t("tk.more")}
                  onChange={(v) => setQty((a) => ({ ...a, [x.id]: v === 0 ? 0 : Math.max(v, Math.min(x.min_per_order, room)) }))}
                />
              ) : null}
            </TicketTierPick>
          );
        })}
      </div>
      {o.available ? (
        <>
          {o.attendee_names && count ? (
            <fieldset className="hk-fieldset">
              <legend className="hk-field-label">{t("tk.attendeeNames")}</legend>
              {items.flatMap((i) =>
                Array.from({ length: i.quantity }, (_, k) => {
                  const tt = o.types.find((x) => x.id === i.ticket_type_id)!;
                  return (
                    <Field
                      key={`${i.ticket_type_id}-${k}`}
                      label={t("tk.attendeeN", { type: typeName(tt, locale), n: number(k + 1) })}
                      value={names[i.ticket_type_id]?.[k] ?? ""}
                      maxLength={120}
                      dir="auto"
                      onChange={(e) =>
                        setNames((a) => {
                          const list = [...(a[i.ticket_type_id] ?? [])];
                          list[k] = e.target.value;
                          return { ...a, [i.ticket_type_id]: list };
                        })
                      }
                    />
                  );
                }),
              )}
            </fieldset>
          ) : null}
          <Field label={t("tk.discountCode")} value={code} maxLength={40} dir="ltr" autoCapitalize="characters" onChange={(e) => setCode(e.target.value)} />
          {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
          {quote ? (
            <div className="hk-stack" data-testid="ticket-breakdown">
              <Breakdown q={quote} />
              <p className="hk-small hk-muted">
                {t(quote.fee_payer === "buyer" ? "tk.feeByBuyer" : "tk.feeByOrganizer")} {quote.total_minor > 0 ? t("tk.holdNote", { minutes: number(o.hold_minutes ?? 30) }) : null}
              </p>
              <div className="hk-row">
                <Button variant="secondary" onClick={() => setQuote(null)}>
                  {t("tk.change")}
                </Button>
                <Button busy={act.busy} icon={quote.total_minor > 0 ? "ticket" : "check"} onClick={() => void buy()}>
                  {quote.total_minor > 0 ? t("tk.pay") : t("tk.getFree")}
                </Button>
              </div>
            </div>
          ) : me === null ? (
            <ButtonLink href={signIn} block icon="user">
              {t("tk.signInToBuy")}
            </ButtonLink>
          ) : (
            <Button block busy={act.busy} disabled={!count || me === undefined} icon="ticket" onClick={() => void getQuote()}>
              {count ? t("tk.continue", { n: number(count) }) : t("tk.choose")}
            </Button>
          )}
          <p className="hk-small hk-muted">{o.refund_policy === "until" ? t("tk.policyUntil", { days: number(o.refund_days ?? 0) }) : t("tk.policyNone")}</p>
          {o.paid_unavailable ? <p className="hk-small hk-muted">{t("tk.paidUnavailable")}</p> : null}
        </>
      ) : null}
    </div>
  );
}

/* ---------- the account: ticket history ---------- */

export function MyTickets() {
  const { t, locale, number } = useI18n();
  const data = useData<{ items: TicketOrder[] }>("/me/tickets");
  if (data.error) return <Alert tone="danger">{errorText(data.error, t)}</Alert>;
  if (!data.data) return <Loading rows={3} />;
  const now = Date.now();
  const items = data.data.items;
  const upcoming = items.filter((o) => !o.event.starts_at || new Date(o.event.starts_at).getTime() > now - 6 * 3600_000);
  const past = items.filter((o) => !upcoming.includes(o));
  const row = (o: TicketOrder) => {
    const valid = (o.tickets ?? []).filter((x) => x.status === "valid").length;
    return (
      <li key={o.id}>
        <Link className="hk-result" href={`/${locale}/account/tickets/orders/${o.id}`}>
          <span className="hk-arch hk-tone-night hk-result-arch" aria-hidden="true">
            <Icon name="ticket" size={22} />
          </span>
          <span className="hk-stack" style={{ gap: 4, minWidth: 0 }}>
            <strong>
              <bdi>{o.event.title}</bdi>
            </strong>
            <span className="hk-small hk-muted">
              {o.event.starts_at ? formatEventDate(o.event.starts_at, o.event.timezone, locale, { weekday: true, year: true }) : t("tk.dateTba")}
              {" · "}
              {t("tk.ticketCount", { n: number(valid) })}
            </span>
            <span className="hk-badges">
              <OrderBadge status={o.status} />
              {o.event.schedule_status === "cancelled" ? <Badge tone="danger">{t("event.schedule.cancelled")}</Badge> : null}
            </span>
          </span>
        </Link>
      </li>
    );
  };
  return (
    <>
      <div className="hk-owner-head">
        <div>
          <span className="hk-shead-eyebrow">{t("account.title")}</span>
          <h1 className="hk-shead-title">{t("tk.myTickets")}</h1>
        </div>
      </div>
      {!items.length ? (
        <Empty title={t("tk.noTickets")}>
          <ButtonLink href={`/${locale}/events`} variant="secondary">
            {t("tk.findEvents")}
          </ButtonLink>
        </Empty>
      ) : (
        <>
          {upcoming.length ? (
            <section className="hk-panel">
              <h2>{t("tk.upcoming")}</h2>
              <ul className="hk-result-list">{upcoming.map(row)}</ul>
            </section>
          ) : null}
          {past.length ? (
            <section className="hk-panel">
              <h2>{t("tk.past")}</h2>
              <ul className="hk-result-list">{past.map(row)}</ul>
            </section>
          ) : null}
        </>
      )}
    </>
  );
}

/* ---------- one order ---------- */

function eventFacts(o: TicketOrder, locale: "fa" | "en", t: (k: string) => string) {
  const e = o.event;
  return [
    { label: t("tk.date"), value: e.starts_at ? formatEventDate(e.starts_at, e.timezone, locale, { year: true }) : t("tk.dateTba") },
    { label: t("tk.time"), value: e.starts_at ? formatEventTime(e.starts_at, e.timezone, locale) : "—" },
  ];
}

export function TicketCard({ o, tk, locale }: { o: TicketOrder; tk: TicketOut; locale: "fa" | "en" }) {
  const { t } = useI18n();
  return (
    <div className="hk-ticket-wrap">
      <TicketStub
        kind={<bdi>{typeName(tk.type, locale)}</bdi>}
        title={<bdi>{o.event.title}</bdi>}
        facts={[...eventFacts(o, locale, t), ...(tk.attendee_name ? [{ label: t("tk.attendee"), value: <bdi>{tk.attendee_name}</bdi> }] : [])]}
        qr={tk.qr ? <QrCode value={tk.qr} size={96} label={t("tk.qrLabel", { code: tk.code })} /> : <Icon name="x" size={32} />}
        codeLabel={t("tk.code")}
        code={<span className="hk-ltr">{tk.code}</span>}
        footer={<TicketBadgeStatus tk={tk} />}
      />
    </div>
  );
}

export function OrderView({ id }: { id: string }) {
  const { t, locale, number, dateTime } = useI18n();
  const params = useSearchParams();
  const justPaid = params.get("paid") === "1";
  const data = useData<TicketOrder>(`/me/tickets/orders/${id}`);
  const act = useAction();
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState("");
  const [pick, setPick] = useState<string[]>([]);
  const tries = useRef(0);
  const { reload } = data;
  const status = data.data?.status;
  // After the provider's page the confirmation may take a moment to arrive: ask again a few times.
  useEffect(() => {
    if (!justPaid || status !== "reserved" || tries.current >= 10) return;
    const h = setTimeout(() => {
      tries.current += 1;
      void reload();
    }, 1500);
    return () => clearTimeout(h);
  }, [justPaid, status, reload]);
  if (data.error) return <Alert tone="danger">{errorText(data.error, t)}</Alert>;
  if (!data.data) return <Loading rows={4} />;
  const o = data.data;
  const tickets = o.tickets ?? [];
  const valid = tickets.filter((x) => x.status === "valid" && !x.checked_in_at);
  const paidValid = valid.filter((x) => x.price_minor > 0);
  const freeOnly = valid.length > 0 && paidValid.length === 0;
  const started = !!o.event.starts_at && new Date(o.event.starts_at).getTime() <= Date.now();
  const canAsk = ["paid", "partially_refunded"].includes(o.status) && !started && valid.length > 0 && (freeOnly || (o.refund_policy.open && o.request?.status !== "open"));
  const send = () =>
    act.run(async () => {
      data.setData(await api.post<TicketOrder>(`/me/tickets/orders/${o.id}/requests`, { ticket_ids: pick, reason: reason.trim() }));
      setAsking(false);
    }, t(freeOnly ? "tk.canceledDone" : "tk.requestSent"));
  return (
    <>
      <div className="hk-row hk-no-print">
        <ButtonLink href={`/${locale}/account/tickets`} variant="ghost" icon="back">
          {t("tk.myTickets")}
        </ButtonLink>
        {tickets.some((x) => x.qr) ? (
          <Button variant="secondary" icon="ticket" onClick={() => window.print()}>
            {t("tk.print")}
          </Button>
        ) : null}
      </div>
      <div className="hk-owner-head">
        <div>
          <span className="hk-shead-eyebrow">{t("tk.orderN", { n: o.number })}</span>
          <h1 className="hk-shead-title">
            <bdi>{o.event.title}</bdi>
          </h1>
          <div className="hk-badges">
            <OrderBadge status={o.status} />
            {o.event.schedule_status !== "scheduled" ? <Badge tone={o.event.schedule_status === "cancelled" ? "danger" : "zafaran"}>{t(`event.schedule.${o.event.schedule_status}`)}</Badge> : null}
          </div>
        </div>
      </div>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {justPaid && o.status === "paid" ? <Alert tone="success">{t("tk.paidDone")}</Alert> : null}
      {justPaid && o.status === "reserved" ? <Alert tone="info">{t("tk.paidWaiting")}</Alert> : null}
      {o.status === "reserved" ? (
        <section className="hk-panel hk-no-print">
          <h2>{t("tk.awaitingPayment")}</h2>
          {o.expires_at ? <p className="hk-panel-desc">{t("tk.heldUntil", { time: dateTime(o.expires_at) })}</p> : null}
          <div className="hk-row">
            <Button
              icon="ticket"
              busy={act.busy}
              onClick={() =>
                void act.run(async () => {
                  const r = await api.post<{ checkout_url: string }>(`/me/tickets/orders/${o.id}/checkout`);
                  window.location.assign(r.checkout_url);
                })
              }
            >
              {t("tk.payNow")}
            </Button>
            <Button variant="ghost" busy={act.busy} onClick={() => void act.run(async () => data.setData(await api.post<TicketOrder>(`/me/tickets/orders/${o.id}/release`)))}>
              {t("tk.release")}
            </Button>
          </div>
        </section>
      ) : null}
      {o.status === "expired" || o.status === "canceled" ? <Alert tone="info">{t(`tk.orderNote.${o.status}`)}</Alert> : null}
      {o.request ? (
        <Alert tone={o.request.status === "declined" ? "warn" : "info"}>
          {t(`tk.requestStatus.${o.request.status}`)}
          {o.request.note ? (
            <>
              {" "}
              <bdi>{o.request.note}</bdi>
            </>
          ) : null}
        </Alert>
      ) : null}
      {tickets.length ? (
        <section className="hk-ticket-list" aria-label={t("tk.tickets")}>
          {tickets.map((x) => (
            <div key={x.id} className="hk-stack" style={{ alignItems: "center" }}>
              <TicketCard o={o} tk={x} locale={locale} />
              {x.qr ? (
                <Link className="hk-textlink hk-small hk-no-print" href={`/${locale}/account/tickets/${x.id}`}>
                  {t("tk.openTicket")}
                </Link>
              ) : null}
            </div>
          ))}
        </section>
      ) : null}
      <section className="hk-panel">
        <h2>{t("tk.summary")}</h2>
        <ul className="hk-plainlist">
          {o.items.map((i) => (
            <li key={i.ticket_type_id} className="hk-row" style={{ justifyContent: "space-between" }}>
              <span>
                <bdi>{typeName(i, locale)}</bdi> × {number(i.quantity)} <TypeBadge badge={i.badge} />
              </span>
              <Money minor={i.unit_price_minor * i.quantity} currency={o.currency} units={o.minor_units} />
            </li>
          ))}
        </ul>
        <Breakdown q={o} />
        {o.refunded_minor ? (
          <p>
            {t("tk.refundedTotal")} <Money minor={o.refunded_minor} currency={o.currency} units={o.minor_units} />
          </p>
        ) : null}
        <dl className="hk-kv">
          <dt>{t("tk.seller")}</dt>
          <dd>
            <bdi>{o.organizer.name}</bdi>
            <span className="hk-cell-sub">{t("tk.sellerNote")}</span>
          </dd>
          {o.event.venue_name ? (
            <>
              <dt>{t("tk.venue")}</dt>
              <dd>
                <bdi>{o.event.venue_name}</bdi>
                {o.event.address ? <span className="hk-cell-sub">{o.event.address}</span> : null}
              </dd>
            </>
          ) : null}
          <dt>{t("tk.refundPolicy")}</dt>
          <dd>{o.refund_policy.policy === "until" ? t("tk.policyUntil", { days: number(o.refund_policy.days) }) : t("tk.policyNone")}</dd>
        </dl>
        <div className="hk-row hk-no-print">
          {o.receipt_id ? (
            <ButtonLink variant="secondary" href={`/${locale}/account/billing/invoices/${o.receipt_id}`}>
              {t("tk.receipt")}
            </ButtonLink>
          ) : null}
          {o.credit_notes.map((n) => (
            <ButtonLink key={n.id} variant="ghost" href={`/${locale}/account/billing/invoices/${n.id}`}>
              {t("tk.creditNote", { n: n.number })}
            </ButtonLink>
          ))}
          <ButtonLink variant="ghost" href={`/${locale}/events/${o.event.slug}`}>
            {t("tk.eventPage")}
          </ButtonLink>
          {canAsk ? (
            <Button
              variant="ghost"
              onClick={() => {
                setPick([]);
                setReason("");
                setAsking(true);
              }}
            >
              {freeOnly ? t("tk.cancelTickets") : t("tk.askRefund")}
            </Button>
          ) : null}
        </div>
      </section>
      <FormDialog open={asking} title={freeOnly ? t("tk.cancelTickets") : t("tk.askRefund")} submit={freeOnly ? t("tk.cancelTickets") : t("tk.sendRequest")} busy={act.busy} onClose={() => setAsking(false)} onSubmit={() => void send()} danger={freeOnly}>
        <p className="hk-muted">{freeOnly ? t("tk.cancelHelp") : t("tk.refundHelp")}</p>
        {valid.length > 1 ? (
          <fieldset className="hk-fieldset">
            <legend className="hk-field-label">{t("tk.whichTickets")}</legend>
            {valid.map((x) => (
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
        ) : null}
        <TextArea label={t("tk.reason")} value={reason} maxLength={1000} onChange={setReason} />
      </FormDialog>
    </>
  );
}

/* ---------- one printable ticket ---------- */

export function TicketPage({ id }: { id: string }) {
  const { t, locale } = useI18n();
  const data = useData<TicketOut & { order: TicketOrder }>(`/me/tickets/${id}`);
  if (data.error) return <Alert tone="danger">{errorText(data.error, t)}</Alert>;
  if (!data.data) return <Loading rows={3} />;
  const tk = data.data;
  const o = tk.order;
  return (
    <>
      <div className="hk-row hk-no-print">
        <ButtonLink href={`/${locale}/account/tickets/orders/${o.id}`} variant="ghost" icon="back">
          {t("tk.orderN", { n: o.number })}
        </ButtonLink>
        <Button variant="secondary" onClick={() => window.print()}>
          {t("tk.print")}
        </Button>
      </div>
      <article className="hk-ticket-print">
        <TicketCard o={o} tk={tk} locale={locale} />
        {tk.qr ? <QrCode value={tk.qr} size={240} label={t("tk.qrLabel", { code: tk.code })} /> : null}
        <p className="hk-small hk-muted">{t("tk.showAtDoor")}</p>
        <dl className="hk-kv">
          <dt>{t("tk.code")}</dt>
          <dd>
            <bdi className="hk-mono hk-ltr">{tk.code}</bdi>
          </dd>
          <dt>{t("tk.seller")}</dt>
          <dd>
            <bdi>{o.organizer.name}</bdi>
          </dd>
          {o.event.venue_name ? (
            <>
              <dt>{t("tk.venue")}</dt>
              <dd>
                <bdi>{o.event.venue_name}</bdi>
                {o.event.address ? <span className="hk-cell-sub">{o.event.address}</span> : null}
              </dd>
            </>
          ) : null}
        </dl>
      </article>
    </>
  );
}
