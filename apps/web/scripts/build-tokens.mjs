// Generates src/design/tokens.css from src/design/tokens.json (copied unchanged from the Hamkhuneh design system).
// tokens.json is the single source of truth: replace it with the design system's latest copy, then `npm run tokens`.
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const dir = join(dirname(fileURLToPath(import.meta.url)), "..", "src", "design");
const t = JSON.parse(readFileSync(join(dir, "tokens.json"), "utf8"));
const themes = t.color.themes.map((x) => x.id);
const first = themes[0];

// The fonts are self-hosted by next/font, which names each face itself; these variables carry those names.
const FONT_VARS = {
  Lalezar: "var(--nf-lalezar)",
  Vazirmatn: "var(--nf-vazirmatn)",
  Inter: "var(--nf-inter)",
  '"Bricolage Grotesque"': "var(--nf-bricolage)",
};
const fontStack = (stack) => {
  let out = stack;
  for (const [name, v] of Object.entries(FONT_VARS)) out = out.replaceAll(new RegExp(`(^|, )${name}(?=,|$)`, "g"), `$1${v}`);
  return out;
};

const resolve = (v) => (typeof v === "string" && v.startsWith("{") ? `var(--${v.slice(1, -1)})` : v);
const valueFor = (tok, theme) => resolve(typeof tok.value === "object" ? (tok.value[theme] ?? tok.value[first]) : tok.value);

function block(theme) {
  const lines = [];
  for (const tok of t.color.tokens) lines.push(`  --${tok.name}: ${valueFor(tok, theme)};`);
  for (const tok of t.shadow?.tokens ?? []) lines.push(`  --${tok.name}: ${valueFor(tok, theme)};`);
  return lines.join("\n");
}

const statics = [];
for (const [name, stack] of Object.entries(t.type.families)) statics.push(`  --font-${name}: ${fontStack(stack)};`);
for (const fam of ["spacing", "radius"]) for (const tok of t[fam].tokens) statics.push(`  --${tok.name}: ${tok.value};`);
for (const g of t.type.groups)
  for (const s of g.styles) {
    statics.push(`  --text-${s.name}-size: ${s.fontSize};`);
    statics.push(`  --text-${s.name}-line: ${s.lineHeight};`);
  }

const dark = block("dark");
const css = `/* Hamkhuneh — generated from tokens.json by scripts/build-tokens.mjs. Do not edit. Rooz = light, Shab = dark. */
:root {
  color-scheme: light;
${statics.join("\n")}
${block(first)}
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    color-scheme: dark;
${dark.replace(/^/gm, "  ")}
  }
}
:root[data-theme="dark"] {
  color-scheme: dark;
${dark}
}
`;
writeFileSync(join(dir, "tokens.css"), css);
console.log("wrote src/design/tokens.css");
