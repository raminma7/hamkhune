import type { Metadata, Viewport } from "next";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { themeScript } from "@/components/switches";
import { I18nProvider } from "@/i18n/client";
import { dirOf, isLocale, LOCALES } from "@/i18n/config";
import { loadOverrides } from "@/i18n/overrides";
import { makeT } from "@/i18n/translate";

import "@/design/fonts.css";
import "@/design/tokens.css";
import "@/design/hamkhuneh.css";
import "@/design/app.css";

const PRELOAD = { fa: "/fonts/vazirmatn/vazirmatn-arabic-v16.woff2", en: "/fonts/inter/inter-latin-v20.woff2" } as const;

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  if (!isLocale(locale)) return {};
  const t = makeT(locale, await loadOverrides(locale));
  const site = process.env.HK_SITE_URL ?? "http://localhost:3000";
  return {
    metadataBase: new URL(site),
    title: { default: t("meta.title"), template: `%s · ${t("meta.name")}` },
    description: t("meta.description"),
    alternates: { languages: { fa: "/fa", en: "/en", "x-default": "/en" } },
    openGraph: { siteName: t("meta.name"), locale: locale === "fa" ? "fa_IR" : "en_GB" },
  };
}

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#1b1530" },
    { media: "(prefers-color-scheme: dark)", color: "#110d1c" },
  ],
};

export default async function RootLayout({ children, params }: { children: ReactNode; params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const overrides = await loadOverrides(locale);
  const t = makeT(locale, overrides);
  return (
    <html lang={locale} dir={dirOf(locale)} suppressHydrationWarning>
      <head>
        {/* The face each language's text starts with; the others load as they're needed (see design/fonts.css). */}
        <link rel="preload" as="font" type="font/woff2" crossOrigin="" href={PRELOAD[locale]} />
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body>
        <a className="hk-skip" href="#main">
          {t("chrome.skip")}
        </a>
        <I18nProvider locale={locale} overrides={overrides}>
          {children}
        </I18nProvider>
      </body>
    </html>
  );
}
