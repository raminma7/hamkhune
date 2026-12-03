"use client";

/* Administration of native ticketing (Phase 7): readiness, the platform's commission rules, every ticket order (buyer
   emails and attendee names masked, revealed one at a time with pii.reveal), refunds over the organizer's head,
   payouts (hold, release, retry) and organizers' payout accounts. The server checks every permission and asks for a
   fresh code on money actions; nothing here is created by default. */

import Link from "next/link";
import { useState } from "react";

import { useI18n } from "@/i18n/client";
import { api, type CommissionRuleOut, type Currency, type Page, type PayoutAccountOut, type PayoutOut, type PublicCountry, type TicketOrder, type TicketingOverview } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { majorToMinor, minorToMajor } from "@/lib/money";
import { localName } from "@/lib/names";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";

import { Check, FilterTabs, FormDialog, OnOffBadge, SelectField, TextArea, useAction } from "./kit";
import { MaskedValue } from "./security";
import { Alert, ConfirmDialog, Empty, Loading, Pager } from "./states";
import { PayoutBadge } from "./ticketing-organizer";
import { Money, OrderBadge, TicketBadgeStatus, typeName } from "./tickets";
import { Badge, Button, Field, SectionHead, StatCard } from "./ui";

type Section = "rules" | "orders" | "payouts" | "accounts";
type AdminOrder = TicketOrder & { buyer: { id: string; name: string; email: string | null } | null };
type AdminAccount = PayoutAccountOut & { organizer: { id: string; name: string } | null };
type RuleDraft = { id?: string; scope: "global" | "country" | "organizer"; country_id: string; organizer_id: string; currency_id: string; percent: string; fixed: string; enabled: boolean; note: string };

export function CommerceTicketing() {
  const { t, number } = useI18n();
  const { can } = useSession();
  const [section, setSection] = useState<Section>("rules");
  const ov = useData<TicketingOverview>("/admin/ticketing/overview");
  const o = ov.data;
  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.group.commerce")} title={t("tk.admin.title")} />
      <p className="hk-muted">{t("tk.admin.desc")}</p>
      {ov.error ? <Alert tone="danger">{errorText(ov.error, t)}</Alert> : null}
      {o ? (
        <>
          <section className="hk-panel">
            <div className="hk-row">
              <h2>{t("tk.admin.readiness")}</h2>
              <OnOffBadge on={o.ready} onLabel={t("commerce.ready")} offLabel={t("commerce.notReady")} />
            </div>
            <dl className="hk-kv">
              <dt>{t("commerce.provider")}</dt>
              <dd>
                <OnOffBadge on={o.provider_configured} onLabel={t("commerce.providerOn")} offLabel={t("commerce.providerOff")} />
              </dd>
              <dt>{t("tk.admin.connect")}</dt>
              <dd>
                <OnOffBadge on={o.connect_ready} onLabel={t("commerce.ready")} offLabel={t("commerce.notReady")} />
              </dd>
              <dt>{t("tk.admin.rulesOn")}</dt>
              <dd>{number(o.rules_enabled)}</dd>
              <dt>{t("tk.admin.feature")}</dt>
              <dd>
                <OnOffBadge on={o.feature_enabled} />
              </dd>
            </dl>
            <p className="hk-small hk-muted">{t("tk.admin.readyHelp")}</p>
          </section>
          <div className="hk-stats">
            <StatCard label={t("tk.admin.orders30")} icon="ticket" value={number(o.orders_30d)} tone="firuzeh" />
            <StatCard label={t("tk.admin.tickets30")} icon="qr" value={number(o.tickets_30d)} tone="lajvard" />
            <StatCard label={t("tk.admin.requestsOpen")} icon="bell" value={number(o.requests_open)} tone="zafaran" />
            <StatCard label={t("tk.admin.disputed")} icon="x" value={number(o.disputed)} tone="brand" />
          </div>
        </>
      ) : !ov.error ? (
        <Loading rows={2} />
      ) : null}
      <FilterTabs
        label={t("owner.sections")}
        value={section}
        onChange={setSection}
        options={(["rules", "orders", "payouts", "accounts"] as const).map((k) => ({ key: k, label: t(`tk.admin.section.${k}`) }))}
      />
      {section === "rules" ? <Rules canEdit={can("ticketing.configure")} onChanged={() => void ov.reload()} /> : null}
      {section === "orders" ? <Orders canRefund={can("billing.refund")} /> : null}
      {section === "payouts" ? <Payouts canManage={can("payouts.manage")} /> : null}
      {section === "accounts" ? <Accounts /> : null}
    </>
  );
}

/* ---------- commission rules ---------- */

function Rules({ canEdit, onChanged }: { canEdit: boolean; onChanged: () => void }) {
  const { t, locale, number } = useI18n();
  const list = useData<{ items: CommissionRuleOut[] }>("/admin/ticketing/rules");
  const currencies = useData<Currency[]>("/admin/currencies");
  const countries = useData<(PublicCountry & { id: string })[]>("/geo/countries");
  const act = useAction();
  const [draft, setDraft] = useState<RuleDraft | null>(null);
  const [removing, setRemoving] = useState<CommissionRuleOut | null>(null);
  const curOf = (id: string) => (currencies.data ?? []).find((c) => c.id === id);
  const reload = () => {
    void list.reload();
    onChanged();
  };
  const save = () =>
    act.run(async () => {
      if (!draft) return;
      const cur = curOf(draft.currency_id);
      const fixed = draft.fixed.trim() ? majorToMinor(draft.fixed, cur?.minor_units ?? 2) : 0;
      if (draft.id) {
        await api.patch(`/admin/ticketing/rules/${draft.id}`, { percent: draft.percent || "0", fixed_minor: fixed ?? -1, enabled: draft.enabled, note: draft.note });
      } else {
        await api.post("/admin/ticketing/rules", {
          scope: draft.scope,
          country_id: draft.scope === "country" ? draft.country_id || null : null,
          organizer_id: draft.scope === "organizer" ? draft.organizer_id.trim() || null : null,
          currency_id: draft.currency_id || null,
          percent: draft.percent || "0",
          fixed_minor: fixed ?? -1,
          enabled: draft.enabled,
          note: draft.note,
        });
      }
      setDraft(null);
      reload();
    }, t("owner.saved"));
  return (
    <section className="hk-panel" aria-labelledby="tk-rules">
      <div className="hk-row" style={{ justifyContent: "space-between" }}>
        <h2 id="tk-rules">{t("tk.admin.rules")}</h2>
        {canEdit ? (
          <Button size="sm" variant="secondary" icon="plus" onClick={() => setDraft({ scope: "global", country_id: "", organizer_id: "", currency_id: "", percent: "", fixed: "", enabled: false, note: "" })}>
            {t("tk.admin.addRule")}
          </Button>
        ) : null}
      </div>
      <p className="hk-panel-desc">{t("tk.admin.rulesHelp")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error && !draft ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {!list.data ? (
        <Loading rows={2} />
      ) : !list.data.items.length ? (
        <Empty title={t("tk.admin.noRules")}>
          <p className="hk-small hk-muted">{t("tk.admin.noRulesHelp")}</p>
        </Empty>
      ) : (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("tk.admin.scope")}</th>
                <th scope="col">{t("tk.admin.rate")}</th>
                <th scope="col">{t("common.status")}</th>
                <th scope="col">
                  <span className="hk-sr">{t("common.actions")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((r) => (
                <tr key={r.id}>
                  <td>
                    {t(`tk.admin.scope.${r.scope}`)}
                    <span className="hk-cell-sub">
                      {r.country ? <bdi>{localName(r.country, locale)}</bdi> : null}
                      {r.organizer ? <bdi>{r.organizer.name}</bdi> : null}
                      {r.country || r.organizer ? " · " : null}
                      {r.currency ? <bdi className="hk-ltr">{r.currency.code}</bdi> : t("tk.admin.anyCurrency")}
                    </span>
                  </td>
                  <td>
                    {t("tk.admin.rateText", { percent: number(Number(r.percent)), fixed: r.currency ? minorToMajor(r.fixed_minor, r.currency.minor_units) : "0", currency: r.currency?.code ?? "" })}
                    {r.note ? (
                      <span className="hk-cell-sub">
                        <bdi>{r.note}</bdi>
                      </span>
                    ) : null}
                  </td>
                  <td>
                    <OnOffBadge on={r.enabled} />
                  </td>
                  <td>
                    {canEdit ? (
                      <div className="hk-row">
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() =>
                            setDraft({
                              id: r.id,
                              scope: r.scope,
                              country_id: r.country?.id ?? "",
                              organizer_id: r.organizer?.id ?? "",
                              currency_id: r.currency?.id ?? "",
                              percent: r.percent,
                              fixed: r.currency ? minorToMajor(r.fixed_minor, r.currency.minor_units) : "",
                              enabled: r.enabled,
                              note: r.note,
                            })
                          }
                        >
                          {t("common.edit")}
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => setRemoving(r)}>
                          {t("common.remove")}
                        </Button>
                      </div>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <FormDialog open={!!draft} title={draft?.id ? t("tk.admin.editRule") : t("tk.admin.addRule")} submit={t("common.save")} busy={act.busy} onClose={() => setDraft(null)} onSubmit={() => void save()}>
        {draft ? (
          <>
            {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
            <div className="hk-grid-2">
              <SelectField label={t("tk.admin.scope")} value={draft.scope} onChange={(v) => !draft.id && setDraft({ ...draft, scope: v as RuleDraft["scope"] })}>
                {(["global", "country", "organizer"] as const).map((k) => (
                  <option key={k} value={k} disabled={!!draft.id && k !== draft.scope}>
                    {t(`tk.admin.scope.${k}`)}
                  </option>
                ))}
              </SelectField>
              {draft.scope === "country" ? (
                <SelectField label={t("tk.admin.country")} value={draft.country_id} onChange={(v) => !draft.id && setDraft({ ...draft, country_id: v })} error={fieldError(act.error, "country_id", t)}>
                  <option value="">—</option>
                  {(countries.data ?? []).map((c) => (
                    <option key={c.id} value={c.id}>
                      {localName(c, locale)}
                    </option>
                  ))}
                </SelectField>
              ) : null}
              {draft.scope === "organizer" ? (
                <Field label={t("tk.admin.organizerId")} dir="ltr" value={draft.organizer_id} disabled={!!draft.id} onChange={(e) => setDraft({ ...draft, organizer_id: e.target.value })} error={fieldError(act.error, "organizer_id", t)} />
              ) : null}
              <SelectField label={t("ev.currency")} value={draft.currency_id} onChange={(v) => !draft.id && setDraft({ ...draft, currency_id: v })} error={fieldError(act.error, "currency_id", t)}>
                <option value="">{t("tk.admin.anyCurrency")}</option>
                {(currencies.data ?? [])
                  .filter((c) => c.enabled)
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.code}
                    </option>
                  ))}
              </SelectField>
              <Field label={t("tk.admin.percent")} inputMode="decimal" dir="ltr" value={draft.percent} onChange={(e) => setDraft({ ...draft, percent: e.target.value })} error={fieldError(act.error, "percent", t)} />
              <Field label={t("tk.admin.fixed")} help={t("tk.admin.fixedHelp")} inputMode="decimal" dir="ltr" value={draft.fixed} disabled={!draft.currency_id} onChange={(e) => setDraft({ ...draft, fixed: e.target.value })} error={fieldError(act.error, "fixed_minor", t)} />
            </div>
            <TextArea label={t("tk.admin.note")} value={draft.note} maxLength={500} onChange={(v) => setDraft({ ...draft, note: v })} />
            <Check label={t("tk.admin.ruleOn")} hint={t("tk.admin.ruleOnHelp")} checked={draft.enabled} onChange={(v) => setDraft({ ...draft, enabled: v })} />
          </>
        ) : null}
      </FormDialog>
      <ConfirmDialog
        open={!!removing}
        title={t("tk.admin.removeRule")}
        confirm={t("common.remove")}
        busy={act.busy}
        onCancel={() => setRemoving(null)}
        onConfirm={() =>
          void act.run(async () => {
            if (!removing) return;
            await api.del(`/admin/ticketing/rules/${removing.id}`);
            setRemoving(null);
            reload();
          })
        }
      />
    </section>
  );
}

/* ---------- orders ---------- */

function Orders({ canRefund }: { canRefund: boolean }) {
  const { t, locale, dateTime } = useI18n();
  const [status, setStatus] = useState("all");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ page: String(page) });
  if (status !== "all") params.set("status", status);
  if (q.trim()) params.set("q", q.trim());
  const list = useData<Page<AdminOrder>>(`/admin/ticketing/orders?${params}`);
  const act = useAction();
  const [refunding, setRefunding] = useState<AdminOrder | null>(null);
  const [note, setNote] = useState("");
  const [fee, setFee] = useState(true);
  return (
    <section className="hk-panel" aria-labelledby="tk-aorders">
      <h2 id="tk-aorders">{t("tk.admin.orders")}</h2>
      <p className="hk-panel-desc">{t("tk.admin.ordersHelp")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error && !refunding ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <FilterTabs
        label={t("common.filter")}
        value={status}
        onChange={(v) => (setStatus(v), setPage(1))}
        options={["all", "paid", "reserved", "partially_refunded", "refunded", "disputed"].map((k) => ({ key: k, label: k === "all" ? t("common.all") : t(`tk.order.${k}`) }))}
      />
      <Field label={t("tk.admin.searchOrders")} icon="search" value={q} maxLength={100} onChange={(e) => (setQ(e.target.value), setPage(1))} />
      {!list.data ? (
        <Loading rows={2} />
      ) : !list.data.items.length ? (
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
              {list.data.items.map((o) => (
                <tr key={o.id}>
                  <td>
                    <bdi className="hk-mono hk-ltr">{o.number}</bdi>
                    <span className="hk-cell-sub">
                      <Link className="hk-textlink" href={`/${locale}/events/${o.event.slug}`}>
                        <bdi>{o.event.title}</bdi>
                      </Link>{" "}
                      · <bdi>{o.organizer.name}</bdi>
                    </span>
                    <span className="hk-cell-sub">{dateTime(o.paid_at ?? o.created_at)}</span>
                  </td>
                  <td>
                    <bdi>{o.buyer?.name ?? "—"}</bdi>
                    <span className="hk-cell-sub">
                      <MaskedValue value={o.buyer?.email} target={{ type: "ticket_order", id: o.id, field: "email" }} />
                    </span>
                    {(o.tickets ?? [])
                      .filter((x) => x.attendee_name)
                      .map((x) => (
                        <span key={x.id} className="hk-cell-sub">
                          <bdi>{typeName(x.type, locale)}</bdi>: <MaskedValue value={x.attendee_name} target={{ type: "ticket", id: x.id, field: "name" }} /> <TicketBadgeStatus tk={x} />
                        </span>
                      ))}
                  </td>
                  <td>
                    <Money minor={o.total_minor} currency={o.currency} units={o.minor_units} />
                    {o.refunded_minor ? (
                      <span className="hk-cell-sub">
                        {t("tk.refundedTotal")} <Money minor={o.refunded_minor} currency={o.currency} units={o.minor_units} />
                      </span>
                    ) : null}
                  </td>
                  <td>
                    <OrderBadge status={o.status} />
                  </td>
                  <td>
                    {canRefund && ["paid", "partially_refunded", "disputed"].includes(o.status) ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => {
                          setNote("");
                          setFee(true);
                          setRefunding(o);
                        }}
                      >
                        {t("tk.org.refund")}
                      </Button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {list.data ? <Pager page={list.data.page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}
      <FormDialog
        open={!!refunding}
        title={t("tk.org.refundTitle", { n: refunding?.number ?? "" })}
        submit={t("tk.org.refund")}
        danger
        busy={act.busy}
        onClose={() => setRefunding(null)}
        onSubmit={() =>
          void act.run(async () => {
            if (!refunding) return;
            await api.post(`/admin/ticketing/orders/${refunding.id}/refund`, { include_fee: fee, note: note.trim() });
            setRefunding(null);
            void list.reload();
          }, t("tk.org.refundDone"))
        }
      >
        {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
        <p className="hk-muted">{t("tk.admin.refundHelp")}</p>
        <Check label={t("tk.admin.includeFee")} checked={fee} onChange={setFee} />
        <TextArea label={t("tk.org.noteToBuyer")} value={note} maxLength={500} onChange={setNote} />
      </FormDialog>
    </section>
  );
}

/* ---------- payouts and accounts ---------- */

function Payouts({ canManage }: { canManage: boolean }) {
  const { t, date } = useI18n();
  const [status, setStatus] = useState("all");
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ page: String(page) });
  if (status !== "all") params.set("status", status);
  const list = useData<Page<PayoutOut>>(`/admin/ticketing/payouts?${params}`);
  const act = useAction();
  const run = (po: PayoutOut, action: "hold" | "release" | "retry") =>
    act.run(async () => {
      await api.post(`/admin/ticketing/payouts/${po.id}`, { action, reason: action === "hold" ? "review" : "" });
      void list.reload();
    }, t("owner.saved"));
  return (
    <section className="hk-panel" aria-labelledby="tk-apay">
      <h2 id="tk-apay">{t("tk.po.payouts")}</h2>
      <p className="hk-panel-desc">{t("tk.admin.payoutsHelp")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <FilterTabs
        label={t("common.filter")}
        value={status}
        onChange={(v) => (setStatus(v), setPage(1))}
        options={["all", "scheduled", "held", "in_transit", "paid", "failed"].map((k) => ({ key: k, label: k === "all" ? t("common.all") : t(`tk.payout.${k}`) }))}
      />
      {!list.data ? (
        <Loading rows={2} />
      ) : !list.data.items.length ? (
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
                <th scope="col">
                  <span className="hk-sr">{t("common.actions")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((po) => (
                <tr key={po.id}>
                  <td>
                    <bdi>{po.event ?? "—"}</bdi>
                    <span className="hk-cell-sub">
                      <bdi>{po.organizer ?? ""}</bdi>
                    </span>
                  </td>
                  <td>
                    <Money minor={po.amount_minor} currency={po.currency} units={po.minor_units} />
                  </td>
                  <td>{date(po.paid_at ?? po.available_on)}</td>
                  <td>
                    <PayoutBadge status={po.status} />
                    {po.failure_code ? <span className="hk-cell-sub hk-mono">{po.failure_code}</span> : null}
                    {po.held_reason ? <span className="hk-cell-sub">{t(`tk.po.held.${po.held_reason === "dispute" ? "dispute" : "review"}`)}</span> : null}
                  </td>
                  <td>
                    {canManage ? (
                      <div className="hk-row">
                        {["scheduled", "failed"].includes(po.status) ? (
                          <Button size="sm" variant="ghost" busy={act.busy} onClick={() => void run(po, "hold")}>
                            {t("tk.admin.hold")}
                          </Button>
                        ) : null}
                        {po.status === "held" ? (
                          <Button size="sm" variant="ghost" busy={act.busy} onClick={() => void run(po, "release")}>
                            {t("tk.admin.release")}
                          </Button>
                        ) : null}
                        {po.status === "failed" ? (
                          <Button size="sm" variant="ghost" busy={act.busy} onClick={() => void run(po, "retry")}>
                            {t("tk.admin.retry")}
                          </Button>
                        ) : null}
                      </div>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {list.data ? <Pager page={list.data.page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}
    </section>
  );
}

function Accounts() {
  const { t } = useI18n();
  const list = useData<{ items: AdminAccount[] }>("/admin/ticketing/accounts");
  return (
    <section className="hk-panel" aria-labelledby="tk-acc">
      <h2 id="tk-acc">{t("tk.admin.accounts")}</h2>
      <p className="hk-panel-desc">{t("tk.admin.accountsHelp")}</p>
      {!list.data ? (
        <Loading rows={2} />
      ) : !list.data.items.length ? (
        <p className="hk-muted">{t("tk.admin.noAccounts")}</p>
      ) : (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th scope="col">{t("tk.admin.organizer")}</th>
                <th scope="col">{t("tk.po.country")}</th>
                <th scope="col">{t("common.status")}</th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((a, i) => (
                <tr key={a.organizer?.id ?? i}>
                  <td>
                    <bdi>{a.organizer?.name ?? "—"}</bdi>
                  </td>
                  <td>
                    <bdi className="hk-ltr">{a.country}</bdi>
                  </td>
                  <td>
                    <Badge tone={a.status === "verified" ? "firuzeh" : a.status === "pending" ? "zafaran" : "neutral"} dot={a.status === "verified"}>
                      {t(`tk.po.status.${a.status}`)}
                    </Badge>
                    {a.requirements.length ? <span className="hk-cell-sub">{t("tk.po.requirements", { count: a.requirements.length })}</span> : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
