import type { ReactNode } from "react";

import { SiteHeader } from "@/components/chrome";
import { isLocale } from "@/i18n/config";

export default async function AppLayout({ children, params }: { children: ReactNode; params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  return (
    <>
      <SiteHeader locale={isLocale(locale) ? locale : "en"} signedIn />
      {children}
    </>
  );
}
