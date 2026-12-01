import { NextResponse, type NextRequest } from "next/server";

import { DEFAULT_LOCALE, fromAcceptLanguage, isLocale, LANG_COOKIE, SESSION_COOKIE } from "@/i18n/config";

/**
 * Every page lives under /fa/… or /en/…, so each language has its own address (and its own search results).
 * A path without a language goes to the visitor's language: the one they chose before (cookie), else the first one
 * their browser asks for that we have, else English. Never their country.
 * Account and admin pages need a session cookie; without one the visitor goes to sign-in and comes back after.
 * (The API checks the session and the permissions itself; this only saves a round trip.)
 */
export function middleware(req: NextRequest) {
  const { pathname, search } = req.nextUrl;
  const first = pathname.split("/")[1];

  if (!isLocale(first)) {
    const saved = req.cookies.get(LANG_COOKIE)?.value;
    const locale = isLocale(saved) ? saved : (fromAcceptLanguage(req.headers.get("accept-language")) ?? DEFAULT_LOCALE);
    const url = req.nextUrl.clone();
    url.pathname = `/${locale}${pathname === "/" ? "" : pathname}`;
    return NextResponse.redirect(url);
  }

  const section = pathname.split("/")[2];
  if ((section === "account" || section === "admin") && !req.cookies.has(SESSION_COOKIE)) {
    const url = req.nextUrl.clone();
    url.pathname = `/${first}/sign-in`;
    url.search = `?next=${encodeURIComponent(pathname + search)}`;
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!api/|_next/|favicon|icon|apple-icon|robots.txt|sitemap.xml|.*\\.[a-z0-9]+$).*)"],
};
