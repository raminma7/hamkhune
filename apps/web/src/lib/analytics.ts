/* Analytics reports (Phase 9): the shape the API returns, and pure helpers for the screens and the CSV export. No
   imports from the app here, so the unit tests can load this file directly. */

export type Metric = {
  key: string;
  value: number | null;
  previous: number | null;
  change: number | null;
  direction: "up" | "down" | "same" | null;
  suppressed: boolean;
  previous_suppressed: boolean;
  currency: string | null;
};
export type Point = { d: string; v: number | null; pv: number | null; suppressed?: boolean };
export type Series = { key: string; currency: string | null; granularity: "day" | "week" | "month"; points: Point[]; level?: boolean };
export type Row = { id: string; label_en?: string; label_fa?: string; label_key?: string; value: number; level?: string; kind?: string };
export type Breakdown = { key: string; currency: string | null; rows: Row[]; other: number | null; other_suppressed: boolean; level?: string };
export type Range = { from: string; to: string; days: number };
export type Report = {
  range: Range;
  compare: Range | null;
  granularity: "day" | "week" | "month";
  min_count: number;
  currencies: Record<string, number>;
  metrics: Metric[];
  series: Series[];
  breakdowns: Breakdown[];
  notes: string[];
  retention?: { cohort: string; size: number | null; suppressed: boolean; months: (number | null)[] }[];
  terms?: { term: string; searches: number; zero: number; clicks: number }[];
  zero_terms?: { term: string; searches: number }[];
  subject?: { kind: string; id: string; name: string; name_fa?: string; timezone?: string };
  days_max?: number | null;
  city?: { id: string; name_en: string; name_fa: string };
  country?: { id: string; name_en: string; name_fa: string };
};

export type Filters = { from: string; to: string; compare: "none" | "previous" | "year"; country_id: string; city_id: string };

export const MONEY_KINDS = new Set(["money"]);

/** "2026-12-04" n days before or after. */
export function shiftIso(iso: string, days: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  const t = new Date(Date.UTC(y, m - 1, d + days));
  return t.toISOString().slice(0, 10);
}

/** Query string of the filters (empty values left out). */
export function filterQuery(f: Partial<Filters>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(f)) if (v && !(k === "compare" && v === "none")) p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}

/** A metric key's kind, from the key's shape (the registry is on the server; these are the display rules). */
export function kindOf(key: string, currency: string | null): "money" | "ratio" | "rating" | "count" {
  if (currency) return "money";
  if (/(conversion|_rate|ctr|retention|click_rate)$/.test(key)) return "ratio";
  if (key.endsWith(".rating")) return "rating";
  return "count";
}

/** Minor units as an exact decimal string ("1205" with 2 → "12.05"). */
export function minorText(minor: number, units: number): string {
  if (units <= 0) return String(minor);
  const neg = minor < 0;
  const s = String(Math.abs(minor)).padStart(units + 1, "0");
  const out = `${s.slice(0, -units)}.${s.slice(-units)}`;
  return neg ? `-${out}` : out;
}

/** One CSV cell: quoted, and text that a spreadsheet would run as a formula is made inert. */
export function csvCell(v: unknown): string {
  let s = v == null ? "" : String(v);
  if (/^[=+\-@\t\r]/.test(s) && !/^-?\d+(\.\d+)?$/.test(s)) s = `'${s}`;
  return /[",\n\r;]/.test(s) || s !== s.trim() ? `"${s.replace(/"/g, '""')}"` : s;
}

type Labels = {
  metric: (key: string) => string;
  row: (r: Row) => string;
  head: { section: string; metric: string; period: string; value: string; previous: string; currency: string; label: string; other: string; suppressed: string };
  sections: { totals: string; series: string; breakdown: string };
};

/** The report as CSV rows: totals, then each series by period, then each breakdown. Numbers keep ASCII digits and a
    dot (spreadsheets read them in any language); money is in major units with its currency code; hidden small counts
    say so in words. A byte-order mark lets spreadsheets read Persian text. */
export function reportCsv(r: Report, L: Labels): string {
  const rows: unknown[][] = [];
  const val = (v: number | null, suppressed: boolean, currency: string | null) =>
    suppressed ? L.head.suppressed : v == null ? "" : currency ? minorText(v, r.currencies[currency] ?? 2) : String(v);
  rows.push([L.head.section, L.head.metric, L.head.period, L.head.label, L.head.value, L.head.previous, L.head.currency]);
  for (const m of r.metrics) {
    rows.push([L.sections.totals, L.metric(m.key), `${r.range.from}..${r.range.to}`, "", val(m.value, m.suppressed, m.currency), val(m.previous, m.previous_suppressed, m.currency), m.currency ?? ""]);
  }
  for (const s of r.series) {
    for (const p of s.points) {
      rows.push([L.sections.series, L.metric(s.key), p.d, s.granularity, val(p.v, !!p.suppressed && p.v == null, s.currency), val(p.pv, !!p.suppressed && p.pv == null, s.currency), s.currency ?? ""]);
    }
  }
  for (const b of r.breakdowns) {
    for (const x of b.rows) rows.push([L.sections.breakdown, L.metric(b.key), "", L.row(x), val(x.value, false, b.currency), "", b.currency ?? ""]);
    if (b.other || b.other_suppressed) rows.push([L.sections.breakdown, L.metric(b.key), "", L.head.other, val(b.other, b.other_suppressed, b.currency), "", b.currency ?? ""]);
  }
  return "﻿" + rows.map((x) => x.map(csvCell).join(",")).join("\r\n") + "\r\n";
}

/** Nice upper bound and ticks for a y axis from 0. */
export function niceScale(max: number, ticks = 4): number[] {
  if (!(max > 0)) return [0, 1];
  const raw = max / ticks;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((f) => f * mag).find((s) => s >= raw) ?? raw;
  const top = Math.ceil(max / step) * step;
  const out: number[] = [];
  for (let v = 0; v <= top + step / 2; v += step) out.push(Math.round(v * 1e6) / 1e6);
  return out;
}

/** Which of n points get an axis label: about `want` of them, always the first and the last. */
export function tickIndexes(n: number, want = 5): number[] {
  if (n <= want) return Array.from({ length: n }, (_, i) => i);
  const step = Math.ceil((n - 1) / (want - 1));
  const out: number[] = [];
  for (let i = 0; i < n - 1; i += step) out.push(i);
  if (out[out.length - 1] !== n - 1) {
    if (n - 1 - out[out.length - 1] < step / 2) out.pop();
    out.push(n - 1);
  }
  return out;
}

/** x position of point i of n inside [0, width], mirrored for right-to-left (time reads from the right). */
export function xAt(i: number, n: number, width: number, rtl: boolean): number {
  const x = n <= 1 ? width / 2 : (i / (n - 1)) * width;
  return rtl ? width - x : x;
}
