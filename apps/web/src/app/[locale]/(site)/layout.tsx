import { cookies } from "next/headers";
import type { ReactNode } from "react";

import { SiteFooter, SiteHeader } from "@/components/chrome";
import { isLocale, SESSION_COOKIE, type Locale } from "@/i18n/config";

export default async function SiteLayout({ children, params }: { children: ReactNode; params: Promise<{ locale: string }> }) {
  const { locale: l } = await params;
  const locale: Locale = isLocale(l) ? l : "en";
  // Only a hint for the header; whether the session is valid is the API's call.
  const signedIn = (await cookies()).has(SESSION_COOKIE);
  return (
    <>
      <SiteHeader locale={locale} signedIn={signedIn} />
      <main id="main">{children}</main>
      <SiteFooter locale={locale} />
    </>
  );
}
