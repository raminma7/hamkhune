import type { CountryRef, PublicCity, PublicCountryPage } from "./api";
import type { SavedPlace } from "./place";

/* Server-side reads of public API data, for pages that are rendered on the server (home, places, sitemap) so search
   engines and first paint get real content. Only public routes: no cookies are forwarded. */

const API = process.env.HK_API_URL ?? "http://localhost:8000";

/** GET a public API path; null when it isn't found (an unknown or disabled place). Other failures throw.
 *  `revalidate` seconds of caching; 0 reads fresh every time (pages administrators change and expect to see). */
export async function serverGet<T>(path: string, revalidate = 60): Promise<T | null> {
  const init: RequestInit & { next?: { revalidate: number } } =
    revalidate > 0 ? { next: { revalidate } } : { cache: "no-store" };
  const res = await fetch(`${API}/api${path}`, { ...init, headers: { Accept: "application/json" } });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`API ${res.status} for ${path}`);
  return (await res.json()) as T;
}

/** Like serverGet, but never throws: a page can still render (with an error state) when the API is down. */
export async function serverTry<T>(path: string, revalidate = 60): Promise<{ data: T | null; failed: boolean }> {
  try {
    return { data: await serverGet<T>(path, revalidate), failed: false };
  } catch {
    return { data: null, failed: true };
  }
}

export type ResolvedPlace = { country: CountryRef; city: PublicCity | null };

/** The saved place as public rows, or null when it is no longer available (then it is simply ignored). */
export async function resolvePlace(p: SavedPlace | null): Promise<ResolvedPlace | null> {
  if (!p) return null;
  try {
    if (p.city) {
      const city = await serverGet<PublicCity>(`/geo/countries/${p.country}/cities/${p.city}`, 0);
      if (city) return { country: city.country, city };
    }
    const c = await serverGet<PublicCountryPage>(`/geo/countries/${p.country}`, 0);
    return c ? { country: { code: c.code, name_en: c.name_en, name_fa: c.name_fa }, city: null } : null;
  } catch {
    return null;
  }
}
