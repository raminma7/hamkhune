import { cookies } from "next/headers";
import type { ReactNode } from "react";

import { SiteFooter, SiteHeader } from "@/components/chrome";
import { PlaceSync } from "@/components/discovery";
import { isLocale, SESSION_COOKIE, type Locale } from "@/i18n/config";
import { type PublicConfig } from "@/lib/api";
import { localName } from "@/lib/names";
import { parsePlace, PLACE_COOKIE, placeValue } from "@/lib/place";
import { resolvePlace, serverTry } from "@/lib/server-api";

export default async function SiteLayout({ children, params }: { children: ReactNode; params: Promise<{ locale: string }> }) {
  const { locale: l } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const jar = await cookies();
  const saved = parsePlace(jar.get(PLACE_COOKIE)?.value);
  // Only a hint for the header; whether the session is valid is the API's call.
  const signedIn = jar.has(SESSION_COOKIE);
  const [place, config] = await Promise.all([resolvePlace(saved), serverTry<PublicConfig>("/config")]);
  const placeLabel = place ? localName(place.city ?? place.country, locale) : null;
  return (
    <>
      <SiteHeader locale={locale} signedIn={signedIn} placeLabel={placeLabel} features={config.data?.features ?? []} />
      <PlaceSync signedIn={signedIn} rendered={placeValue(saved)} />
      <main id="main">{children}</main>
      <SiteFooter locale={locale} geoip={!!config.data?.ip_location} />
    </>
  );
}
