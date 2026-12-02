import { type Locale } from "./config";
import { setOverrides, type Dict } from "./translate";

const API = process.env.HK_API_URL ?? "http://localhost:8000";

/** Loads the administrators' text overrides for one language (cached for a minute) and makes server-side `makeT`
 *  use them. Never fails: without the API the bundled texts are used. */
export async function loadOverrides(locale: Locale): Promise<Dict> {
  try {
    const res = await fetch(`${API}/api/i18n/${locale}/overrides`, { next: { revalidate: 60 }, headers: { Accept: "application/json" } });
    if (!res.ok) return {};
    const data = (await res.json()) as Dict;
    setOverrides(locale, data);
    return data;
  } catch {
    return {};
  }
}
