import Link from "next/link";
import { Suspense } from "react";

import { type Locale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";

import { PlaceChip } from "./discovery";
import { NotificationBell } from "./notifications";
import { LanguageSwitch, ThemeSwitch } from "./switches";
import { ButtonLink, GirihPattern, Logo } from "./ui";

/** The night bar on every page: logo, discovery links, the chosen place, language switch, and the way in (or to the
 *  account). Links to businesses and events appear only when their features are on. */
export function SiteHeader({ locale, signedIn, placeLabel, features = [] }: { locale: Locale; signedIn: boolean; placeLabel?: string | null; features?: string[] }) {
  const t = makeT(locale);
  const links = [
    { href: `/${locale}/search`, label: t("nav.discover") },
    ...(features.includes("directory") ? [{ href: `/${locale}/businesses`, label: t("nav.businesses") }] : []),
    ...(features.includes("events") ? [{ href: `/${locale}/events`, label: t("nav.events") }] : []),
    ...(features.includes("community") ? [{ href: `/${locale}/groups`, label: t("nav.groups") }] : []),
    { href: `/${locale}/places`, label: t("nav.places") },
    { href: `/${locale}/map`, label: t("nav.map") },
  ];
  return (
    <header className="hk-topbar">
      <GirihPattern opacity={0.08} />
      <div className="hk-wrap hk-nav">
        <Link href={`/${locale}`} aria-label={t("chrome.home")}>
          <Logo onNight size={36} lang={locale === "fa" ? "both" : "en"} />
        </Link>
        <nav className="hk-nav-links" aria-label={t("nav.label")}>
          {links.map((l) => (
            <Link key={l.href} href={l.href}>
              {l.label}
            </Link>
          ))}
        </nav>
        <div className="hk-nav-end" role="group" aria-label={t("chrome.account")}>
          <PlaceChip label={placeLabel ?? null} />
          <Suspense>
            <LanguageSwitch onNight />
          </Suspense>
          {signedIn ? <NotificationBell /> : null}
          {signedIn ? (
            <ButtonLink href={`/${locale}/account`} variant="light" size="sm" icon="user">
              {t("chrome.myAccount")}
            </ButtonLink>
          ) : (
            <>
              <ButtonLink href={`/${locale}/sign-in`} variant="ghost" size="sm" className="hk-on-night">
                {t("chrome.signIn")}
              </ButtonLink>
              <ButtonLink href={`/${locale}/sign-up`} variant="primary" size="sm">
                {t("chrome.join")}
              </ButtonLink>
            </>
          )}
        </div>
      </div>
    </header>
  );
}

/** Night footer: the mark, the promise and the theme switch. The slogan itself appears once, on the home page. */
export function SiteFooter({ locale, geoip }: { locale: Locale; geoip?: boolean }) {
  const t = makeT(locale);
  return (
    <footer className="hk-footer">
      <GirihPattern opacity={0.06} />
      <div className="hk-wrap hk-footer-row">
        <div className="hk-row">
          <Logo onNight size={30} markOnly />
          <span>{t("chrome.tagline")}</span>
        </div>
        <ThemeSwitch onNight />
      </div>
      {geoip ? (
        // Required by the GeoLite2 licence while "find my city from my internet address" is on.
        <p className="hk-wrap hk-footer-note">{t("chrome.geoipAttribution")}</p>
      ) : null}
    </footer>
  );
}
