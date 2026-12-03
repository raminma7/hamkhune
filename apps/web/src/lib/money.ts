/** Exact conversions between minor units (what the API stores and charges) and the decimal text people read and type.
    No floating-point arithmetic: amounts are integers of the currency's smallest unit. */

export function minorToMajor(minor: number, units: number): string {
  const neg = minor < 0;
  const digits = String(Math.abs(Math.trunc(minor))).padStart(units + 1, "0");
  const whole = units ? digits.slice(0, -units) : digits;
  const frac = units ? digits.slice(-units) : "";
  return `${neg ? "-" : ""}${whole}${frac && /[1-9]/.test(frac) ? `.${frac}` : ""}`;
}

/** "12.5" with 2 decimals → 1250; null when the text isn't a non-negative amount with at most `units` decimals.
    Persian and Arabic digits and the Persian decimal separator are accepted. */
export function majorToMinor(text: string, units: number): number | null {
  const s = text
    .trim()
    .replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x06f0))
    .replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x0660))
    .replace(/[٫,]/g, ".");
  const m = /^(\d+)(?:\.(\d*))?$/.exec(s);
  if (!m) return null;
  const frac = m[2] ?? "";
  if (frac.length > units) return null;
  const n = Number(m[1] + frac.padEnd(units, "0"));
  return Number.isSafeInteger(n) ? n : null;
}
