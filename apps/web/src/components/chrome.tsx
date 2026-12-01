import Link from "next/link";
import { Suspense } from "react";

import { type Locale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";

import { NotificationBell } from "./notifications";
import { LanguageSwitch, ThemeSwitch } from "./switches";
import { ButtonLink, GirihPattern, Logo } from "./ui";

/** The night bar on every page: logo, language switch, and the way in (or to the account). */
export function SiteHeader({ locale, signedIn }: { locale: Locale; signedIn: boolean }) {
  const t = makeT(locale);
  return (
    <header className="hk-topbar">
      <GirihPattern opacity={0.08} />
      <div className="hk-wrap hk-nav">
        <Link href={`/${locale}`} aria-label={t("chrome.home")}>
          <Logo onNight size={36} lang={locale === "fa" ? "both" : "en"} />
        </Link>
        <nav className="hk-nav-end" aria-label={t("chrome.account")}>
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
        </nav>
      </div>
    </header>
  );
}

/** Night footer: the mark, the promise and the theme switch. The slogan itself appears once, on the home page. */
export function SiteFooter({ locale }: { locale: Locale }) {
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
    </footer>
  );
}
