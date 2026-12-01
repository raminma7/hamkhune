/* The visitor's chosen place, kept on the device in the `hk_place` cookie ("ca" or "ca/toronto") so server pages can
   use it, and on the account when signed in (the account wins). It is only ever set by the visitor: choosing a city,
   "Make this my city", or "Use my location" after they agree. Exploring another city's page never changes it. */

export const PLACE_COOKIE = "hk_place";
const CODE = /^[a-z]{2}$/;
const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;

export type SavedPlace = { country: string; city: string | null };

export function parsePlace(raw: string | undefined | null): SavedPlace | null {
  if (!raw) return null;
  const [country, city] = decodeURIComponent(raw).toLowerCase().split("/");
  if (!CODE.test(country ?? "")) return null;
  return { country, city: city && SLUG.test(city) ? city : null };
}

export function placeValue(p: SavedPlace | null): string {
  return p ? (p.city ? `${p.country}/${p.city}` : p.country) : "";
}
