"use client";

import { useEffect, useMemo, useState } from "react";

import { BarList, CohortTable, TimeChart, useDayLabel, type BarRow } from "@/components/charts";
import { SelectField } from "@/components/kit";
import { DateRange } from "@/components/date-picker";
import { Alert, Loading } from "@/components/states";
import { Badge, Button, Chip } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { formatMinor } from "@/i18n/format";
import { filterQuery, kindOf, reportCsv, shiftIso, type Breakdown, type Filters, type Metric, type Report, type Row } from "@/lib/analytics";
import { api, type PublicCityRow, type PublicCountry } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

/* The analytics report screen (Phase 9), the same for a business's owners, an organizer's team, an event's team and
   the administration: filters (dates, presets, comparison, and for administrators country and city) kept in the
   address bar, metric cards that say how each number is calculated, charts with their tables, breakdowns, notes, and
   a CSV export built in the browser from the same report the server returns (the export request is audited). */

const EMPTY: Filters = { from: "", to: "", compare: "none", country_id: "", city_id: "" };
const PRESETS = [7, 30, 90, 365] as const;

function todayIso(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Filters kept in the query string (so a report can be bookmarked or shared with a colleague who has access). */
function useFilters(): [Filters, (f: Filters) => void, boolean] {
  const [f, setF] = useState<Filters>(EMPTY);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const p = new URLSearchParams(window.location.search);
    const c = p.get("compare");
    setF({
      from: p.get("from") ?? "",
      to: p.get("to") ?? "",
      compare: c === "previous" || c === "year" ? c : "none",
      country_id: p.get("country_id") ?? "",
      city_id: p.get("city_id") ?? "",
    });
    setReady(true);
  }, []);
  const set = (next: Filters) => {
    setF(next);
    const keep = new URLSearchParams(window.location.search);
    for (const k of Object.keys(EMPTY)) keep.delete(k);
    const q = new URLSearchParams(filterQuery(next).slice(1));
    keep.forEach((v, k) => q.set(k, v));
    const s = q.toString();
    window.history.replaceState(null, "", `${window.location.pathname}${s ? `?${s}` : ""}`);
  };
  return [f, set, ready];
}

/** Value formatting by kind: money per currency in its own minor units, ratios as percentages, counts as numbers. */
export function useMetricFormat(report: Report | null) {
  const { locale, number } = useI18n();
  return useMemo(() => {
    const pct = new Intl.NumberFormat(locale === "fa" ? "fa-IR" : "en-GB", { style: "percent", maximumFractionDigits: 1 });
    const one = new Intl.NumberFormat(locale === "fa" ? "fa-IR" : "en-GB", { maximumFractionDigits: 1 });
    return (key: string, currency: string | null) => (v: number) => {
      const kind = kindOf(key, currency);
      if (kind === "money" && currency) return formatMinor(v, currency, locale, report?.currencies[currency] ?? 2);
      if (kind === "ratio") return pct.format(v);
      if (kind === "rating") return one.format(v);
      return number(v);
    };
  }, [locale, number, report]);
}

function rowLabel(r: Row, t: (k: string) => string, locale: string): string {
  if (r.label_key) return t(r.label_key);
  return (locale === "fa" ? r.label_fa || r.label_en : r.label_en || r.label_fa) ?? r.id;
}

export function MetricCard({ m, format, hidden }: { m: Metric; format: (v: number) => string; hidden: string }) {
  const { t, locale } = useI18n();
  const pct = new Intl.NumberFormat(locale === "fa" ? "fa-IR" : "en-GB", { style: "percent", maximumFractionDigits: 1 });
  return (
    <div className="hk-metric" data-metric={m.key}>
      <span className="hk-metric-label">
        {t(`metric.${m.key}`)}
        {m.currency ? (
          <>
            {" · "}
            <bdi className="hk-ltr">{m.currency}</bdi>
          </>
        ) : null}
      </span>
      <span className={m.suppressed ? "hk-metric-value is-hidden" : "hk-metric-value"}>{m.suppressed ? hidden : m.value == null ? t("analytics.none") : format(m.value)}</span>
      {m.direction || m.previous_suppressed || m.previous != null ? (
        <span className="hk-metric-change">
          {m.direction ? (
            <Badge tone="neutral">
              {t(`analytics.dir.${m.direction}`)}
              {m.change != null && m.direction !== "same" ? ` ${pct.format(Math.abs(m.change))}` : ""}
            </Badge>
          ) : null}
          <span>{t("analytics.prevValue", { v: m.previous_suppressed ? hidden : m.previous == null ? t("analytics.none") : format(m.previous) })}</span>
        </span>
      ) : null}
      <details>
        <summary>{t("analytics.how")}</summary>
        <p>{t(`metric.${m.key}.desc`)}</p>
      </details>
    </div>
  );
}

type Props = {
  /** GET path of the report, without the query string. */
  path: string;
  /** POST path of the export (audited); null hides the button. */
  exportPath: string | null;
  /** Extra fields of the export body and query (administrators: the report name and item ids). */
  extra?: Record<string, string>;
  /** Country and city filters (administrators). */
  places?: boolean;
  /** Part of the CSV file name. */
  name: string;
};

export function ReportView({ path, exportPath, extra = {}, places = false, name }: Props) {
  const { t, locale } = useI18n();
  // Nothing is fetched until the address bar's filters are read, so a first report without them can't arrive last.
  const [f, setF, ready] = useFilters();
  const query = filterQuery({ ...(places ? f : { ...f, country_id: "", city_id: "" }), ...extra });
  const data = useData<Report>(ready ? `${path}${query}` : null);
  const r = data.data;
  const fmt = useMetricFormat(r);
  const hidden = t("analytics.fewer", { n: r ? r.min_count : 5 });
  const label = useDayLabel();
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<unknown>(null);

  const preset = (n: number) => {
    const to = todayIso();
    setF({ ...f, from: shiftIso(to, -(n - 1)), to });
  };
  const activePreset = r && !f.from && !f.to ? 30 : f.to && f.from ? PRESETS.find((n) => f.to === todayIso() && f.from === shiftIso(f.to, -(n - 1))) : undefined;

  const doExport = async () => {
    if (!exportPath) return;
    setExporting(true);
    setExportError(null);
    try {
      const body: Record<string, string> = { compare: f.compare, ...extra };
      if (f.from) body.from = f.from;
      if (f.to) body.to = f.to;
      if (places && f.country_id) body.country_id = f.country_id;
      if (places && f.city_id) body.city_id = f.city_id;
      const rep = await api.post<Report>(exportPath, body);
      const csv = reportCsv(rep, {
        metric: (k) => t(`metric.${k}`),
        row: (x) => rowLabel(x, t, locale),
        head: {
          section: t("analytics.head.section"),
          metric: t("analytics.head.metric"),
          period: t("analytics.head.period"),
          value: t("analytics.head.value"),
          previous: t("analytics.head.previous"),
          currency: t("analytics.head.currency"),
          label: t("analytics.head.label"),
          other: t("analytics.other"),
          suppressed: t("analytics.fewer", { n: rep.min_count }),
        },
        sections: { totals: t("analytics.section.totals"), series: t("analytics.section.series"), breakdown: t("analytics.section.breakdown") },
      });
      const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `hamkhuneh-${name}-${rep.range.from}-${rep.range.to}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e) {
      setExportError(e);
    } finally {
      setExporting(false);
    }
  };

  const breakdownRows = (b: Breakdown): BarRow[] => {
    const rows: BarRow[] = b.rows.map((x) => ({
      id: x.id,
      label: (
        <>
          <bdi>{rowLabel(x, t, locale)}</bdi>
          {x.kind ? <span className="hk-cell-sub">{t(`analytics.kind.${x.kind}`)}</span> : null}
        </>
      ),
      value: x.value,
    }));
    if (b.other || b.other_suppressed) rows.push({ id: "__other", label: t("analytics.other"), value: b.other, note: hidden });
    return rows;
  };

  return (
    <div className="hk-stack" data-report={name}>
      <section className="hk-panel" aria-label={t("analytics.filters")}>
        <div className="hk-an-presets" role="group" aria-label={t("analytics.presets")}>
          {PRESETS.map((n) => (
            <Chip key={n} active={activePreset === n} onClick={() => preset(n)}>
              {t("analytics.lastDays", { n: new Intl.NumberFormat(locale === "fa" ? "fa-IR" : "en-GB").format(n) })}
            </Chip>
          ))}
        </div>
        <div className="hk-an-filters">
          <DateRange
            from={f.from || r?.range.from || ""}
            to={f.to || r?.range.to || ""}
            onChange={(from, to) => setF({ ...f, from, to })}
            labels={{ from: t("analytics.from"), to: t("analytics.to") }}
          />
          <SelectField label={t("analytics.compare")} value={f.compare} onChange={(v) => setF({ ...f, compare: v as Filters["compare"] })}>
            <option value="none">{t("analytics.compare.none")}</option>
            <option value="previous">{t("analytics.compare.previous")}</option>
            <option value="year">{t("analytics.compare.year")}</option>
          </SelectField>
          {places ? <PlaceFilters f={f} setF={setF} /> : null}
        </div>
        {exportPath ? (
          <div className="hk-row">
            <Button variant="secondary" icon="down" busy={exporting} onClick={() => void doExport()} disabled={!r}>
              {t("analytics.export")}
            </Button>
            <span className="hk-help">{t("analytics.exportHelp")}</span>
          </div>
        ) : null}
        {exportError ? <Alert tone="danger">{errorText(exportError, t)}</Alert> : null}
      </section>

      {data.error ? <Alert tone="danger">{errorText(data.error, t)}</Alert> : null}
      {!r && !data.error ? <Loading rows={4} /> : null}
      {r ? (
        <>
          <p className="hk-muted hk-small" aria-live="polite">
            {t("analytics.rangeLine", { from: label.full(r.range.from), to: label.full(r.range.to) })}
            {r.compare ? ` · ${t("analytics.compareLine", { from: label.full(r.compare.from), to: label.full(r.compare.to) })}` : ""}
            {r.city ? ` · ${locale === "fa" ? r.city.name_fa : r.city.name_en}` : r.country ? ` · ${locale === "fa" ? r.country.name_fa : r.country.name_en}` : ""}
          </p>
          {r.notes.length || r.days_max ? (
            <div className="hk-an-notes">
              {r.notes.map((n) => (
                <Alert key={n} tone={n === "no_data" ? "info" : "warn"}>
                  {t(`analytics.note.${n}`)}
                </Alert>
              ))}
              {r.days_max ? <Alert tone="info">{t("analytics.daysMax", { n: new Intl.NumberFormat(locale === "fa" ? "fa-IR" : "en-GB").format(r.days_max) })}</Alert> : null}
            </div>
          ) : null}
          <div className="hk-an-grid">
            {r.metrics.map((m) => (
              <MetricCard key={`${m.key}-${m.currency ?? ""}`} m={m} format={fmt(m.key, m.currency)} hidden={hidden} />
            ))}
          </div>
          {r.series.length ? (
            <div className="hk-an-charts">
              {r.series.map((s) => (
                <TimeChart
                  key={`${s.key}-${s.currency ?? ""}`}
                  title={s.currency ? `${t(`metric.${s.key}`)} · ⁦${s.currency}⁩` : t(`metric.${s.key}`)}
                  points={s.points}
                  granularity={s.granularity}
                  compare={!!r.compare}
                  format={fmt(s.key, s.currency)}
                  hidden={hidden}
                />
              ))}
            </div>
          ) : null}
          {r.breakdowns.length ? (
            <div className="hk-an-charts">
              {r.breakdowns.map((b, i) => (
                <BarList
                  key={`${b.key}-${b.currency ?? ""}-${i}`}
                  title={b.currency ? `${t(`metric.${b.key}`)} · ⁦${b.currency}⁩` : t(`metric.${b.key}`)}
                  sub={t(`analytics.level.${b.level ?? "item"}`)}
                  rows={breakdownRows(b)}
                  format={fmt(b.key, b.currency)}
                />
              ))}
            </div>
          ) : null}
          {r.retention ? (
            <section className="hk-panel">
              <h2>{t("analytics.retention")}</h2>
              <p className="hk-help">{t("analytics.retentionHelp")}</p>
              <CohortTable rows={r.retention} hidden={hidden} />
            </section>
          ) : null}
          {r.terms ? <Terms r={r} /> : null}
        </>
      ) : null}
    </div>
  );
}

function Terms({ r }: { r: Report }) {
  const { t, number } = useI18n();
  return (
    <div className="hk-an-charts">
      <section className="hk-panel">
        <h2>{t("analytics.topTerms")}</h2>
        <p className="hk-help">{t("analytics.termsHelp", { n: number(r.min_count) })}</p>
        {r.terms?.length ? (
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("analytics.term")}</th>
                  <th scope="col">{t("metric.search.searches")}</th>
                  <th scope="col">{t("metric.search.zero")}</th>
                  <th scope="col">{t("metric.search.clicks")}</th>
                </tr>
              </thead>
              <tbody>
                {r.terms.map((x) => (
                  <tr key={x.term}>
                    <td>
                      <bdi>{x.term}</bdi>
                    </td>
                    <td>{number(x.searches)}</td>
                    <td>{number(x.zero)}</td>
                    <td>{number(x.clicks)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="hk-muted hk-small">{t("analytics.noData")}</p>
        )}
      </section>
      <section className="hk-panel">
        <h2>{t("analytics.zeroTerms")}</h2>
        {r.zero_terms?.length ? (
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("analytics.term")}</th>
                  <th scope="col">{t("metric.search.searches")}</th>
                </tr>
              </thead>
              <tbody>
                {r.zero_terms.map((x) => (
                  <tr key={x.term}>
                    <td>
                      <bdi>{x.term}</bdi>
                    </td>
                    <td>{number(x.searches)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="hk-muted hk-small">{t("analytics.noData")}</p>
        )}
      </section>
    </div>
  );
}

function PlaceFilters({ f, setF }: { f: Filters; setF: (f: Filters) => void }) {
  const { t, locale } = useI18n();
  const countries = useData<(PublicCountry & { id: string })[]>("/geo/countries");
  const code = countries.data?.find((c) => c.id === f.country_id)?.code;
  const cities = useData<PublicCityRow[]>(code ? `/geo/countries/${code}/cities` : null);
  const name = (x: { name_en: string; name_fa: string }) => (locale === "fa" ? x.name_fa : x.name_en);
  return (
    <>
      <SelectField label={t("analytics.country")} value={f.country_id} onChange={(v) => setF({ ...f, country_id: v, city_id: "" })}>
        <option value="">{t("analytics.allCountries")}</option>
        {(countries.data ?? []).map((c) => (
          <option key={c.id} value={c.id}>
            {name(c)}
          </option>
        ))}
      </SelectField>
      <SelectField label={t("analytics.city")} value={f.city_id} onChange={(v) => setF({ ...f, city_id: v })}>
        <option value="">{t("analytics.allCities")}</option>
        {code
          ? (cities.data ?? []).map((c) => (
              <option key={c.id} value={c.id}>
                {name(c)}
              </option>
            ))
          : null}
      </SelectField>
    </>
  );
}
