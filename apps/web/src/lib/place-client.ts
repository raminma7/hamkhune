"use client";

import { api, ApiError } from "./api";
import { parsePlace, PLACE_COOKIE, placeValue, type SavedPlace } from "./place";

export function readPlace(): SavedPlace | null {
  if (typeof document === "undefined") return null;
  const m = document.cookie.split("; ").find((c) => c.startsWith(`${PLACE_COOKIE}=`));
  return parsePlace(m ? m.slice(PLACE_COOKIE.length + 1) : null);
}

export function writePlace(p: SavedPlace | null) {
  const v = placeValue(p);
  document.cookie = v
    ? `${PLACE_COOKIE}=${encodeURIComponent(v)}; Path=/; Max-Age=${60 * 60 * 24 * 365}; SameSite=Lax`
    : `${PLACE_COOKIE}=; Path=/; Max-Age=0; SameSite=Lax`;
}

/** Saves the place on this device and, when signed in, on the account. A guest's 401 is expected and ignored. */
export async function savePlace(p: SavedPlace | null, cityId?: string | null): Promise<void> {
  writePlace(p);
  try {
    await api.put("/me/location", { country: p ? p.country.toUpperCase() : null, city_id: p?.city ? (cityId ?? null) : null });
  } catch (e) {
    if (!(e instanceof ApiError && e.status === 401)) throw e;
  }
}
