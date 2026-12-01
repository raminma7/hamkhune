"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { useI18n } from "@/i18n/client";
import { LANG_COOKIE, withLocale, type Locale } from "@/i18n/config";

export function rememberLocale(l: Locale) {
  document.cookie = `${LANG_COOKIE}=${l}; Path=/; Max-Age=${60 * 60 * 24 * 365}; SameSite=Lax`;
}

/** فارسی | English. Moves to the same page in the other language, remembers the choice on this device and, when
 *  signed in, on the account (so email follows it too). Always visible: language is never guessed from a place. */
export function LanguageSwitch({ onNight }: { onNight?: boolean }) {
  const { locale, t } = useI18n();
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const pick = async (l: Locale) => {
    if (l === locale) return;
    rememberLocale(l);
    // Saves the choice on the account when signed in; a guest just gets 401, which is fine.
    fetch("/api/me", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ locale: l }), credentials: "same-origin" }).catch(() => {});
    const qs = search.toString();
    router.push(withLocale(pathname, l) + (qs ? `?${qs}` : ""));
    router.refresh();
  };
  return (
    <div className={`hk-lang${onNight ? " is-night" : ""}`} role="group" aria-label={t("chrome.language")}>
      <button type="button" lang="fa" className={locale === "fa" ? "is-on" : ""} aria-pressed={locale === "fa"} onClick={() => pick("fa")}>
        فارسی
      </button>
      <button type="button" lang="en" className={locale === "en" ? "is-on" : ""} aria-pressed={locale === "en"} onClick={() => pick("en")}>
        English
      </button>
    </div>
  );
}

type Theme = "system" | "light" | "dark";
const THEME_KEY = "hk_theme";

/** Rooz (light), Shab (dark) or the device's setting. A per-device convenience, kept in localStorage. */
export function ThemeSwitch({ onNight }: { onNight?: boolean }) {
  const { t } = useI18n();
  const [theme, setTheme] = useState<Theme>("system");
  useEffect(() => {
    try {
      const v = localStorage.getItem(THEME_KEY);
      if (v === "light" || v === "dark") setTheme(v);
    } catch {
      /* storage blocked */
    }
  }, []);
  const pick = (v: Theme) => {
    setTheme(v);
    try {
      if (v === "system") localStorage.removeItem(THEME_KEY);
      else localStorage.setItem(THEME_KEY, v);
    } catch {
      /* storage blocked */
    }
    if (v === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = v;
  };
  const opts: Theme[] = ["light", "dark", "system"];
  return (
    <div className={`hk-lang${onNight ? " is-night" : ""}`} role="group" aria-label={t("chrome.theme")}>
      {opts.map((o) => (
        <button key={o} type="button" className={theme === o ? "is-on" : ""} aria-pressed={theme === o} onClick={() => pick(o)}>
          {t(`chrome.theme.${o}`)}
        </button>
      ))}
    </div>
  );
}

export const themeScript = `try{var t=localStorage.getItem("${THEME_KEY}");if(t==="light"||t==="dark")document.documentElement.dataset.theme=t}catch(e){}`;
