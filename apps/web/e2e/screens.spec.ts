import { mkdirSync } from "node:fs";

import { expect, test, type Page } from "@playwright/test";

import { signInAdmin, signUp, tag, unique } from "./helpers";

/* Phase 4 screens in Persian and English, Rooz and Shab, at desktop and phone width: none may scroll sideways. With
   HK_SCREENSHOTS=<folder> the screens are also saved there for a person to look at. Test data only. */

const OUT = process.env.HK_SCREENSHOTS;
const TZ = "America/Halifax";

function origin(page: Page) {
  return { Origin: new URL(page.url()).origin };
}

async function api(page: Page, method: "post" | "put", path: string, data: object = {}) {
  const r = await page.request[method](path, { data, headers: origin(page) });
  expect([200, 201, 204], `${method} ${path}: ${r.status()} ${await r.text()}`).toContain(r.status());
  return r.status() === 204 ? null : r.json();
}

function day(days: number): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(Date.now() + days * 86_400_000));
}

test.describe.configure({ mode: "serial" });

// Leave the platform as the other specs expect it: events off again.
test.afterAll(async ({ browser }) => {
  const page = await (await browser.newContext()).newPage();
  await signInAdmin(page);
  await page.request.put("/api/admin/features/events", { data: { enabled: false }, headers: { Origin: new URL(page.url()).origin } });
  await page.context().close();
});

test("event screens fit phones and desktops in both directions and both themes", async ({ page, browser }) => {
  test.setTimeout(240_000);
  await signInAdmin(page);
  const t = tag();
  await api(page, "put", "/api/admin/features/events", { enabled: true });
  await api(page, "put", "/api/admin/settings", { values: { "events.event_pre_approval": false, "events.organizer_pre_approval": false } });
  await page.request.post("/api/admin/timezones", { data: { name: TZ }, headers: origin(page) });
  const countries = (await (await page.request.get("/api/admin/geo/countries?q=XF")).json()).items as { id: string; code: string }[];
  const country = countries.find((c) => c.code === "XF")?.id ?? (await api(page, "post", "/api/admin/geo/countries", { code: "XF", name_en: "Dirland", name_fa: "سرزمین راهنما", enabled: true })).id;
  const city = await api(page, "post", `/api/admin/geo/countries/${country}/cities`, { slug: `shahr-${t}`, name_en: `Shahr ${t}`, name_fa: `شهر ${t}`, latitude: 44.6, longitude: -63.6, timezone: TZ });
  const cat = await api(page, "post", "/api/admin/events/categories", { key: `music-${t}`, name_en: `Music ${t}`, name_fa: `موسیقی ${t}`, icon: "music" });
  await api(page, "post", "/api/admin/events/collections", { slug: `nowruz-${t}`, name_en: `Nowruz ${t}`, name_fa: `نوروز ${t}`, category_ids: [cat.id] });
  await page.request.post("/api/admin/currencies", { data: { code: "XTE", name_en: "Test currency", name_fa: "ارز آزمایشی" }, headers: origin(page) });
  const cur = ((await (await page.request.get("/api/currencies")).json()) as { id: string; code: string }[]).find((c) => c.code === "XTE")!;

  // An organizer with a published event (a long title in both scripts, prices, a performer), and one cancelled event.
  const ctx = await browser.newContext({ locale: "en-GB" });
  const o = await ctx.newPage();
  await signUp(o, "en", unique("screens"), "Screens");
  const org = await api(o, "post", "/api/me/organizers", { name: `Kanoon-e Honar ${t}`, name_alt: `کانون هنر ${t}`, description_en: "Music and poetry nights.", description_fa: "شب‌های موسیقی و شعر." });
  await api(o, "post", `/api/me/organizers/${org.id}/submit`);
  const mk = async (title: string, alt: string, offset: number) => {
    const e = await api(o, "post", `/api/me/organizers/${org.id}/events`, {
      title,
      title_alt: alt,
      category_id: cat.id,
      city_id: city.id,
      starts_local: `${day(offset)}T19:30`,
      ends_local: `${day(offset)}T23:00`,
      venue_name: "Harbourfront Centre Concert Stage",
      address: "235 Queens Quay West",
      description_en: "An evening of Persian classical music, Hafez readings and pomegranates for everyone.",
      description_fa: "یه شب موسیقی اصیل ایرانی، فال حافظ و انار برای همه.",
      accessibility_en: "Step-free entrance and seating.",
      accessibility_fa: "ورودی و صندلی بدون پله.",
      age_min: 12,
      capacity: 400,
      languages: ["fa", "en"],
    });
    await api(o, "put", `/api/me/events/${e.id}/prices`, { is_free: false, items: [{ label_en: "General", label_fa: "عمومی", amount: "45.00", currency_id: cur.id }, { label_en: "Family table", label_fa: "میز خانوادگی", amount: "160.00", currency_id: cur.id }] });
    await api(o, "put", `/api/me/events/${e.id}/performers`, { items: [{ name: "Ensemble Shahnaz", role_en: "Music", role_fa: "موسیقی" }] });
    await api(o, "put", `/api/me/events/${e.id}/links`, { items: [{ label_en: "Buy tickets", url: "https://tickets.example.com/x" }] });
    await api(o, "post", `/api/me/events/${e.id}/submit`);
    return e;
  };
  const e = await mk(`Shab-e Yalda: a night of music and poetry ${t}`, `شب یلدا: شبی با موسیقی و شعر ${t}`, 20);
  const c = await mk(`Chaharshanbe Suri ${t}`, `چهارشنبه‌سوری ${t}`, 25);
  await api(o, "post", `/api/me/events/${c.id}/schedule`, { action: "cancel", note_en: "Weather", note_fa: "به‌خاطر هوا" });

  const screens: [string, string][] = [
    ["events", "/events"],
    ["event", `/events/${e.slug}`],
    ["event-cancelled", `/events/${c.slug}`],
    ["organizer", `/organizers/${org.slug}`],
    ["calendar", `/events/calendar?country=XF&city=${city.id}&month=${day(20)}`],
    ["collection", `/events/collections/nowruz-${t}`],
    ["city-events", `/places/xf/shahr-${t}/events`],
    ["search", `/search?kind=event&city=${city.id}&country=XF`],
    ["dashboard", `/account/organizers/${org.id}`],
    ["editor", `/account/events/${e.id}`],
    ["editor-schedule", `/account/events/${e.id}/schedule`],
    ["editor-tickets", `/account/events/${e.id}/tickets`],
    ["new-event", `/account/events/new?organizer=${org.id}`],
  ];
  if (OUT) mkdirSync(OUT, { recursive: true });
  for (const locale of ["fa", "en"] as const) {
    for (const theme of ["light", "dark"] as const) {
      for (const width of [1280, 390]) {
        await o.setViewportSize({ width, height: 900 });
        await o.addInitScript((th) => localStorage.setItem("hk_theme", th), theme);
        for (const [name, path] of screens) {
          await o.goto(`/${locale}${path}`);
          await expect(o.locator("main, #main").first()).toBeVisible();
          await o.waitForLoadState("networkidle");
          const overflow = await o.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
          expect(overflow, `${locale} ${theme} ${width} ${name} scrolls sideways by ${overflow}px`).toBeLessThanOrEqual(0);
          if (OUT) await o.screenshot({ path: `${OUT}/${name}-${locale}-${theme}-${width}.png`, fullPage: true });
        }
      }
    }
  }
  // The date picker, open, in Persian on a phone.
  await o.setViewportSize({ width: 390, height: 900 });
  await o.goto(`/fa/account/events/${e.id}/schedule`);
  await o.getByRole("button", { name: /^تغییر تاریخ/ }).click();
  await o.getByRole("button", { name: /^شروع تازه/ }).click();
  await expect(o.locator(".hk-dp-pop")).toBeVisible();
  if (OUT) await o.screenshot({ path: `${OUT}/datepicker-fa-390.png` });
  await ctx.close();
});
