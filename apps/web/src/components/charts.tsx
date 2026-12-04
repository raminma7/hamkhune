"use client";

import { useId, useMemo, useState, type PointerEvent, type ReactNode } from "react";

import { useI18n } from "@/i18n/client";
import { niceScale, tickIndexes, xAt, type Point } from "@/lib/analytics";

/* Charts of the analytics screens (Phase 9). Hand-made SVG with design tokens only: the current period is a solid
   firuzeh line, the comparison period a dashed lajvard line, and the legend names both in words, so colour is never
   the only cue. Every chart has its data table beside it (a disclosure under the chart) and a summary label for
   screen readers. In right-to-left the time axis is mirrored (time reads from the right), digits are Persian and day
   labels are Solar Hijri. */

const W = 640;
const H = 220;
const PAD = { top: 12, bottom: 28, side: 48, end: 12 };

/** A day ("2026-12-04"), week or month start as an axis label in the interface language. */
export function useDayLabel() {
  const { locale } = useI18n();
  return useMemo(() => {
    const tag = locale === "fa" ? "fa-IR-u-ca-persian" : "en-GB";
    const day = new Intl.DateTimeFormat(tag, { day: "numeric", month: "short", timeZone: "UTC" });
    const month = new Intl.DateTimeFormat(tag, { month: "short", year: "numeric", timeZone: "UTC" });
    const full = new Intl.DateTimeFormat(tag, { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
    const at = (iso: string) => new Date(`${iso}T12:00:00Z`);
    return {
      short: (iso: string, g: "day" | "week" | "month") => (g === "month" ? month : day).format(at(iso)),
      full: (iso: string) => full.format(at(iso)),
    };
  }, [locale]);
}

type ChartProps = {
  title: string;
  points: Point[];
  granularity: "day" | "week" | "month";
  compare: boolean;
  format: (v: number) => string;
  hidden: string;
};

/** A time series: line with point markers, a crosshair tooltip on hover or focus, the table beside it. */
export function TimeChart({ title, points, granularity, compare, format, hidden }: ChartProps) {
  const { t, dir } = useI18n();
  const label = useDayLabel();
  const rtl = dir === "rtl";
  const [hover, setHover] = useState<number | null>(null);
  const id = useId();
  const n = points.length;
  const max = Math.max(0, ...points.map((p) => p.v ?? 0), ...(compare ? points.map((p) => p.pv ?? 0) : []));
  const ticks = niceScale(max);
  const top = ticks[ticks.length - 1] || 1;
  const plotW = W - PAD.side - PAD.end;
  const plotH = H - PAD.top - PAD.bottom;
  const x0 = rtl ? PAD.end : PAD.side;
  const x = (i: number) => x0 + xAt(i, n, plotW, rtl);
  const y = (v: number) => PAD.top + plotH - (v / top) * plotH;
  const path = (get: (p: Point) => number | null) => {
    let d = "";
    let open = false;
    points.forEach((p, i) => {
      const v = get(p);
      if (v == null) {
        open = false;
        return;
      }
      d += `${open ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      open = true;
    });
    return d;
  };
  const marks = n <= 31;
  const pick = (e: PointerEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - box.left) / box.width) * W;
    let best = 0;
    for (let i = 1; i < n; i++) if (Math.abs(x(i) - px) < Math.abs(x(best) - px)) best = i;
    setHover(best);
  };
  const value = (v: number | null, sup?: boolean) => (v == null ? (sup ? hidden : t("analytics.none")) : format(v));
  const total = points.reduce((s, p) => s + (p.v ?? 0), 0);
  const summary = t("analytics.chartSummary", { title, n: n, total: format(total) });
  const tip = hover != null ? points[hover] : null;
  const axisX = rtl ? W - PAD.side + 8 : PAD.side - 8;
  return (
    <figure className="hk-chart">
      <figcaption className="hk-chart-head">
        <strong>{title}</strong>
        <span className="hk-chart-legend">
          <span className="hk-chart-key is-current">
            <svg width="22" height="8" aria-hidden="true">
              <line x1="0" y1="4" x2="22" y2="4" />
            </svg>
            {t("analytics.current")}
          </span>
          {compare ? (
            <span className="hk-chart-key is-compare">
              <svg width="22" height="8" aria-hidden="true">
                <line x1="0" y1="4" x2="22" y2="4" />
              </svg>
              {t("analytics.previous")}
            </span>
          ) : null}
        </span>
      </figcaption>
      {n === 0 ? (
        <p className="hk-muted hk-small">{t("analytics.noData")}</p>
      ) : (
        <div className="hk-chart-plot">
          <svg
            viewBox={`0 0 ${W} ${H}`}
            role="img"
            aria-label={summary}
            aria-describedby={`${id}-t`}
            onPointerMove={pick}
            onPointerDown={pick}
            onPointerLeave={() => setHover(null)}
          >
            {ticks.map((v) => (
              <g key={v}>
                <line className="hk-chart-grid" x1={PAD.side - (rtl ? PAD.side - PAD.end : 0)} x2={W - (rtl ? PAD.side : PAD.end)} y1={y(v)} y2={y(v)} />
                <text className="hk-chart-tick" x={axisX} y={y(v) + 4} textAnchor="end" direction={dir}>
                  {format(v)}
                </text>
              </g>
            ))}
            {tickIndexes(n).map((i) => (
              <text key={i} className="hk-chart-tick" x={x(i)} y={H - 8} textAnchor={i === 0 && n > 1 ? "start" : i === n - 1 && n > 1 ? "end" : "middle"} direction={dir}>
                {label.short(points[i].d, granularity)}
              </text>
            ))}
            {compare ? <path className="hk-chart-line is-compare" d={path((p) => p.pv)} /> : null}
            <path className="hk-chart-line is-current" d={path((p) => p.v)} />
            {marks
              ? points.map((p, i) =>
                  p.v == null ? null : <circle key={i} className="hk-chart-dot" cx={x(i)} cy={y(p.v)} r={hover === i ? 5 : 3.5} />,
                )
              : null}
            {tip ? <line className="hk-chart-cross" x1={x(hover!)} x2={x(hover!)} y1={PAD.top} y2={PAD.top + plotH} /> : null}
          </svg>
          {tip ? (
            <div className="hk-chart-tip" style={{ insetInlineStart: `${Math.min(80, Math.max(0, ((rtl ? W - x(hover!) : x(hover!)) / W) * 100 - 10))}%` }} aria-hidden="true">
              <strong>{label.full(tip.d)}</strong>
              <span>
                {t("analytics.current")}: {value(tip.v, tip.suppressed)}
              </span>
              {compare ? (
                <span>
                  {t("analytics.previous")}: {value(tip.pv, tip.suppressed)}
                </span>
              ) : null}
            </div>
          ) : null}
        </div>
      )}
      <DataTable id={`${id}-t`} caption={title}>
        <thead>
          <tr>
            <th scope="col">{t(`analytics.period.${granularity}`)}</th>
            <th scope="col">{t("analytics.current")}</th>
            {compare ? <th scope="col">{t("analytics.previous")}</th> : null}
          </tr>
        </thead>
        <tbody>
          {points.map((p) => (
            <tr key={p.d}>
              <td>{label.full(p.d)}</td>
              <td>{value(p.v, p.suppressed)}</td>
              {compare ? <td>{value(p.pv, p.suppressed)}</td> : null}
            </tr>
          ))}
        </tbody>
      </DataTable>
    </figure>
  );
}

/** The table beside a chart, folded by default so the page stays short; screen readers reach it from the chart. */
export function DataTable({ id, caption, children }: { id?: string; caption: string; children: ReactNode }) {
  const { t } = useI18n();
  return (
    <details className="hk-chart-table" id={id}>
      <summary>{t("analytics.showTable")}</summary>
      <div className="hk-table-wrap">
        <table className="hk-table">
          <caption className="hk-sr">{caption}</caption>
          {children}
        </table>
      </div>
    </details>
  );
}

export type BarRow = { id: string; label: ReactNode; value: number | null; note?: string };

/** A breakdown as horizontal bars: a table whose last column draws the bar, so the numbers are the table. */
export function BarList({ title, sub, rows, format }: { title: string; sub?: string; rows: BarRow[]; format: (v: number) => string }) {
  const { t } = useI18n();
  const max = Math.max(1, ...rows.map((r) => r.value ?? 0));
  return (
    <figure className="hk-chart">
      <figcaption className="hk-chart-head">
        <strong>{title}</strong>
        {sub ? <span className="hk-muted hk-small">{sub}</span> : null}
      </figcaption>
      {rows.length ? (
        <table className="hk-barlist">
          <caption className="hk-sr">{title}</caption>
          <thead className="hk-sr">
            <tr>
              <th scope="col">{t("analytics.head.label")}</th>
              <th scope="col">{t("analytics.head.value")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <th scope="row">{r.label}</th>
                <td>
                  <span className="hk-barlist-bar" aria-hidden="true">
                    <i style={{ inlineSize: `${Math.max(2, Math.round(((r.value ?? 0) / max) * 100))}%` }} />
                  </span>
                  <span className="hk-barlist-v">{r.value == null ? r.note : format(r.value)}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="hk-muted hk-small">{t("analytics.noData")}</p>
      )}
    </figure>
  );
}

export type CohortRow = { cohort: string; size: number | null; suppressed: boolean; months: (number | null)[] };

/** Monthly sign-up cohorts: the share of each cohort active k months later, one hue from light to dark, the percentage
    always written in the cell. */
export function CohortTable({ rows, hidden }: { rows: CohortRow[]; hidden: string }) {
  const { t, number, locale } = useI18n();
  const month = useMemo(
    () => new Intl.DateTimeFormat(locale === "fa" ? "fa-IR-u-ca-persian" : "en-GB", { month: "short", year: "numeric", timeZone: "UTC" }),
    [locale],
  );
  const cols = Math.max(1, ...rows.map((r) => r.months.length));
  const pct = (v: number) => new Intl.NumberFormat(locale === "fa" ? "fa-IR" : "en-GB", { style: "percent", maximumFractionDigits: 0 }).format(v);
  if (!rows.length) return <p className="hk-muted hk-small">{t("analytics.noData")}</p>;
  return (
    <div className="hk-table-wrap">
      <table className="hk-table hk-cohort">
        <caption className="hk-sr">{t("analytics.retention")}</caption>
        <thead>
          <tr>
            <th scope="col">{t("analytics.cohort")}</th>
            <th scope="col">{t("analytics.cohortSize")}</th>
            {Array.from({ length: cols }, (_, k) => (
              <th scope="col" key={k}>
                {t("analytics.monthN", { n: number(k) })}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.cohort}>
              <th scope="row">{month.format(new Date(`${r.cohort}T12:00:00Z`))}</th>
              <td>{r.suppressed ? hidden : number(r.size ?? 0)}</td>
              {Array.from({ length: cols }, (_, k) => {
                const v = r.months[k];
                if (k >= r.months.length) return <td key={k} />;
                const share = v == null ? 0 : Math.round(v * 100);
                return (
                  <td key={k} className={share >= 50 ? "is-strong" : undefined} style={v == null ? undefined : { background: `color-mix(in oklab, var(--firuzeh) ${Math.max(6, share)}%, var(--surface))` }}>
                    {v == null ? (r.suppressed ? hidden : t("analytics.none")) : pct(v)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
