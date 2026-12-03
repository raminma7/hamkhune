import { cookies } from "next/headers";
import type { ReactNode } from "react";

import { SiteHeader } from "@/components/chrome";
import { PlaceSync } from "@/components/discovery";
import { isLocale, type Locale } from "@/i18n/config";
import { type PublicConfig } from "@/lib/api";
import { localName } from "@/lib/names";
import { parsePlace, PLACE_COOKIE, placeValue } from "@/lib/place";
import { resolvePlace, serverTry } from "@/lib/server-api";

export default async function AppLayout({ children, params }: { children: ReactNode; params: Promise<{ locale: string }> }) {
  const { locale: l } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  const saved = parsePlace((await cookies()).get(PLACE_COOKIE)?.value);
  const [place, config] = await Promise.all([resolvePlace(saved), serverTry<PublicConfig>("/config")]);
  return (
    <>
      <SiteHeader locale={locale} signedIn placeLabel={place ? localName(place.city ?? place.country, locale) : null} features={config.data?.features ?? []} />
      <PlaceSync signedIn rendered={placeValue(saved)} />
      {children}
    </>
  );
}
