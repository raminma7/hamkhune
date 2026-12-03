// Unit check of the exact minor-unit conversions used for prices, discounts and invoices.
import assert from "node:assert/strict";
import test from "node:test";

import { majorToMinor, minorToMajor } from "../src/lib/money.ts";

test("minor units become decimal text exactly", () => {
  assert.equal(minorToMajor(1500, 2), "15");
  assert.equal(minorToMajor(1505, 2), "15.05");
  assert.equal(minorToMajor(5, 2), "0.05");
  assert.equal(minorToMajor(1234, 0), "1234");
  assert.equal(minorToMajor(1, 3), "0.001");
  assert.equal(minorToMajor(-250, 2), "-2.50");
});

test("typed amounts become minor units, in any digits", () => {
  assert.equal(majorToMinor("15", 2), 1500);
  assert.equal(majorToMinor("15.5", 2), 1550);
  assert.equal(majorToMinor("0.07", 2), 7);
  assert.equal(majorToMinor("۱۲٫۵", 2), 1250);
  assert.equal(majorToMinor("1000", 0), 1000);
});

test("bad amounts are refused", () => {
  assert.equal(majorToMinor("1.005", 2), null);
  assert.equal(majorToMinor("-1", 2), null);
  assert.equal(majorToMinor("1e3", 2), null);
  assert.equal(majorToMinor("", 2), null);
  assert.equal(majorToMinor("1.5", 0), null);
});
