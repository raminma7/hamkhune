// Unit check of the Solar Hijri arithmetic against the browser's own Persian calendar (ICU), over many years.
// Run with `npm run test:unit` (Node's built-in test runner; Node strips the TypeScript types).
import assert from "node:assert/strict";
import test from "node:test";

import { addDays, isoOf, monthLength, parseIso, toGregorian, toJalali, weekdayOf } from "../src/lib/jalali.ts";

const fmt = new Intl.DateTimeFormat("en-u-ca-persian-nu-latn", { year: "numeric", month: "numeric", day: "numeric", timeZone: "UTC" });

function icu(g) {
  const parts = fmt.formatToParts(new Date(Date.UTC(g.y, g.m - 1, g.d)));
  const n = (t) => Number(parts.find((p) => p.type === t)?.value);
  return { y: n("year"), m: n("month"), d: n("day") };
}

test("matches the browser's Persian calendar from 1990 to 2080", () => {
  let g = { y: 1990, m: 1, d: 1 };
  while (g.y < 2080) {
    const j = toJalali(g);
    assert.deepEqual(j, icu(g), isoOf(g));
    assert.deepEqual(toGregorian(j), g, isoOf(g));
    g = addDays(g, 1);
  }
});

test("known dates", () => {
  assert.deepEqual(toJalali({ y: 2026, m: 12, d: 21 }), { y: 1405, m: 9, d: 30 }); // Yalda 1405
  assert.deepEqual(toJalali({ y: 2025, m: 3, d: 21 }), { y: 1404, m: 1, d: 1 }); // Nowruz 1404
  assert.equal(monthLength(1403, 12), 30);
  assert.equal(monthLength(1404, 12), 29);
  assert.equal(weekdayOf({ y: 2026, m: 12, d: 21 }), 0); // a Monday
  assert.equal(parseIso("2026-02-30"), null);
});
