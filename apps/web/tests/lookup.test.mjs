// Unit check of how administrators' text overrides are merged over the bundled dictionaries.
import assert from "node:assert/strict";
import test from "node:test";

import { lookup } from "../src/i18n/lookup.ts";

const bundledFa = { hello: "سلام", only_fa: "فقط فارسی" };
const bundledEn = { hello: "Hello", only_en: "Only English" };

test("an override wins over the bundled text", () => {
  assert.equal(lookup("hello", [{ hello: "درود" }, bundledFa, {}, bundledEn]), "درود");
});

test("without an override, the bundled text of the language is used", () => {
  assert.equal(lookup("hello", [{}, bundledFa, {}, bundledEn]), "سلام");
});

test("a missing Persian text falls back to the English override, then to English", () => {
  assert.equal(lookup("only_en", [{}, bundledFa, { only_en: "Changed" }, bundledEn]), "Changed");
  assert.equal(lookup("only_en", [{}, bundledFa, {}, bundledEn]), "Only English");
});

test("empty overrides are ignored and unknown keys give undefined", () => {
  assert.equal(lookup("hello", [{ hello: "" }, bundledFa, {}, bundledEn]), "سلام");
  assert.equal(lookup("nope", [{}, bundledFa, {}, bundledEn]), undefined);
});

test("plural overrides are returned whole", () => {
  const plural = { one: "{count} نفر", other: "{count} نفر" };
  assert.deepEqual(lookup("people", [{ people: plural }, {}, {}, {}]), plural);
});
