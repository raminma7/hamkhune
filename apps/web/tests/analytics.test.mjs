// Unit checks of the analytics helpers: the CSV export (formula guard, hidden small counts, money in major units,
// byte-order mark), the chart scales, the axis labels and the right-to-left time axis.
import assert from "node:assert/strict";
import test from "node:test";

import { csvCell, filterQuery, minorText, niceScale, reportCsv, shiftIso, tickIndexes, xAt } from "../src/lib/analytics.ts";

test("CSV cells are quoted and formulas made inert", () => {
  assert.equal(csvCell("plain"), "plain");
  assert.equal(csvCell('say "hi"'), '"say ""hi"""');
  assert.equal(csvCell("=HYPERLINK(1)"), "'=HYPERLINK(1)");
  assert.equal(csvCell("+1"), "'+1");
  assert.equal(csvCell("-12.5"), "-12.5");
  assert.equal(csvCell("a,b"), '"a,b"');
  assert.equal(csvCell(null), "");
});

test("minor units keep their exact decimals", () => {
  assert.equal(minorText(1205, 2), "12.05");
  assert.equal(minorText(5, 2), "0.05");
  assert.equal(minorText(-250, 2), "-2.50");
  assert.equal(minorText(1234, 0), "1234");
});

test("the report becomes CSV with every section and hidden counts in words", () => {
  const report = {
    range: { from: "2026-11-05", to: "2026-12-04", days: 30 },
    compare: null,
    granularity: "day",
    min_count: 5,
    currencies: { CAD: 2 },
    metrics: [
      { key: "finance.revenue", value: 1205, previous: null, change: null, direction: null, suppressed: false, previous_suppressed: false, currency: "CAD" },
      { key: "business.followers", value: null, previous: null, change: null, direction: null, suppressed: true, previous_suppressed: false, currency: null },
    ],
    series: [{ key: "business.views", currency: null, granularity: "day", points: [{ d: "2026-12-04", v: 3, pv: null }] }],
    breakdowns: [{ key: "categories.views", currency: null, rows: [{ id: "x", label_en: "=Food", value: 9 }], other: 2, other_suppressed: false }],
    notes: [],
  };
  const csv = reportCsv(report, {
    metric: (k) => k,
    row: (r) => r.label_en,
    head: { section: "Section", metric: "Metric", period: "Period", value: "Value", previous: "Previous", currency: "Currency", label: "Label", other: "Other", suppressed: "fewer than 5" },
    sections: { totals: "Totals", series: "By period", breakdown: "Breakdown" },
  });
  assert.ok(csv.startsWith("﻿Section,Metric"));
  assert.ok(csv.includes("Totals,finance.revenue,2026-11-05..2026-12-04,,12.05,,CAD"));
  assert.ok(csv.includes("Totals,business.followers,2026-11-05..2026-12-04,,fewer than 5,,"));
  assert.ok(csv.includes("By period,business.views,2026-12-04,day,3,,"));
  assert.ok(csv.includes("Breakdown,categories.views,,'=Food,9,,"));
  assert.ok(csv.includes("Breakdown,categories.views,,Other,2,,"));
});

test("scales, ticks and the right-to-left axis", () => {
  assert.deepEqual(niceScale(0), [0, 1]);
  assert.deepEqual(niceScale(7), [0, 2, 4, 6, 8]);
  assert.deepEqual(niceScale(100), [0, 25, 50, 75, 100]);
  assert.deepEqual(tickIndexes(3), [0, 1, 2]);
  const t = tickIndexes(30);
  assert.equal(t[0], 0);
  assert.equal(t[t.length - 1], 29);
  assert.ok(t.length <= 6);
  assert.equal(xAt(0, 10, 900, false), 0);
  assert.equal(xAt(0, 10, 900, true), 900);
  assert.equal(xAt(9, 10, 900, true), 0);
  assert.equal(xAt(0, 1, 900, true), 450);
});

test("dates and filters", () => {
  assert.equal(shiftIso("2026-03-01", -1), "2026-02-28");
  assert.equal(shiftIso("2026-12-31", 1), "2027-01-01");
  assert.equal(filterQuery({ from: "2026-01-01", to: "", compare: "none", city_id: "c1" }), "?from=2026-01-01&city_id=c1");
  assert.equal(filterQuery({ compare: "year" }), "?compare=year");
});
