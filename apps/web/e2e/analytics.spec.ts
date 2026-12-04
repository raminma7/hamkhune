import { expect, test, type Browser, type Page } from "@playwright/test";

import { signInAdmin, signUp, tag, unique } from "./helpers";

/* Phase 9: analytics in Persian and English, against the real API, worker and Redis. Counts come only from visits made
   here; the buffered counters are flushed and the platform facts rolled up through the development job endpoint (the
   same idempotent jobs the scheduler runs). All data is made by the spec itself. */

const CODE = "XF"; // ISO private-use code: never a real country
const TZ = "America/Halifax";

type World = { country: string; city: string; cityFa: string; cityEn: string; t: string; bizCat: string; evCat: string };

function origin(page: Page) {
  return { Origin: new URL(page.url()).origin };
}

async function api(page: Page, method: "post" | "put" | "patch" | "delete", path: string, data: object = {}, ok = [200, 201, 202, 204]) {
  const r = await page.request[method](path, { data, headers: origin(page) });
  expect(ok, `${method} ${path}: ${r.status()} ${await r.text()}`).toContain(r.status());
  return r.status() === 204 ? null : r.json();
}

async function member(browser: Browser, locale: "fa" | "en", name: string) {
  const ctx = await browser.newContext({ locale: locale === "fa" ? "fa-IR" : "en-GB" });
  const page = await ctx.newPage();
  const email = unique(name.toLowerCase().replace(/\W/g, ""));
  await signUp(page, locale, email, name);
  return { ctx, page, email };
}

function day(days: number): string {
  const d = new Date(Date.now() + days * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
}

/** Directory and events on; a city and a category of each kind for this run. */
async function world(admin: Page): Promise<World> {
  const t = tag();
  await api(admin, "put", "/api/admin/features/directory", { enabled: true });
  await api(admin, "put", "/api/admin/features/events", { enabled: true });
  await api(admin, "put", "/api/admin/settings", { values: { "directory.business_pre_approval": true, "events.event_pre_approval": true, "events.organizer_pre_approval": true } });
  const tz = await admin.request.post("/api/admin/timezones", { data: { name: TZ }, headers: origin(admin) });
  expect([201, 409]).toContain(tz.status());
  const countries = (await (await admin.request.get(`/api/admin/geo/countries?q=${CODE}`)).json()).items as { id: string; code: string }[];
  let country = countries.find((c) => c.code === CODE)?.id;
  if (!country) country = (await api(admin, "post", "/api/admin/geo/countries", { code: CODE, name_en: "Dirland", name_fa: "سرزمین راهنما", enabled: true })).id;
  const city = (await api(admin, "post", `/api/admin/geo/countries/${country}/cities`, { slug: `amar-${t}`, name_en: `Amar ${t}`, name_fa: `آمار ${t}`, latitude: 44.65, longitude: -63.57, timezone: TZ })).id;
  const bizCat = (await api(admin, "post", "/api/admin/directory/categories", { key: `cafes-${t}`, name_en: `Cafes ${t}`, name_fa: `کافه ${t}` })).id;
  const evCat = (await api(admin, "post", "/api/admin/events/categories", { key: `nights-${t}`, name_en: `Nights ${t}`, name_fa: `شب‌ها ${t}` })).id;
  return { country: country!, city, cityFa: `آمار ${t}`, cityEn: `Amar ${t}`, t, bizCat, evCat };
}

/** Moves the buffered counts into the daily tables and recomputes today's platform facts. */
async function settle(admin: Page) {
  await api(admin, "post", "/api/dev/jobs/analytics_flush");
  await api(admin, "post", "/api/dev/jobs/analytics_rollup");
}

/** The value written on a metric card. */
function card(page: Page, key: string) {
  return page.locator(`[data-metric="${key}"] .hk-metric-value`).first();
}

test.describe.configure({ mode: "serial" });

test.afterAll(async ({ browser }) => {
  const page = await (await browser.newContext()).newPage();
  await signInAdmin(page);
  await page.request.put("/api/admin/features/events", { data: { enabled: false }, headers: origin(page) });
  await page.context().close();
});

let w: World;
let bizId = "";

test("Persian: an owner sees their business's analytics; visits with Do Not Track or a second look aren't counted; another member gets 404", async ({ page, browser }) => {
  await signInAdmin(page, "fa");
  w = await world(page);
  const owner = await member(browser, "fa", "Shirin");
  const o = owner.page;
  const b = await api(o, "post", "/api/me/businesses", {
    name: `Amar Cafe ${w.t}`,
    name_alt: `کافه آمار ${w.t}`,
    description_en: "Tea and pastries.",
    description_fa: "چای و شیرینی.",
    languages: ["fa", "en"],
    location: { city_id: w.city, address: "3 King St" },
  });
  bizId = b.id;
  await api(o, "put", `/api/me/businesses/${b.id}/categories`, { ids: [w.bizCat] });
  await api(o, "post", `/api/me/businesses/${b.id}/submit`);
  await api(page, "post", `/api/admin/moderation/business/${b.id}/transition`, { status: "published" });
  const slug = (await (await o.request.get(`/api/me/businesses/${b.id}`)).json()).slug as string;

  // A visitor with Do Not Track: nothing counted. Then one without: one view; the same visitor again: still one.
  const dnt = await browser.newContext({ locale: "fa-IR", extraHTTPHeaders: { DNT: "1" } });
  await (await dnt.newPage()).goto(`/fa/businesses/${slug}`);
  await dnt.close();
  const guestCtx = await browser.newContext({ locale: "fa-IR" });
  const guest = await guestCtx.newPage();
  await guest.goto(`/fa/businesses/${slug}`);
  await expect(guest.getByRole("heading", { level: 1 })).toBeVisible();
  await guest.reload();
  await expect(guest.getByRole("heading", { level: 1 })).toBeVisible();
  // The owner's own visits never count.
  await o.goto(`/fa/businesses/${slug}`);
  await settle(page);

  await o.goto(`/fa/account/businesses/${b.id}/analytics`);
  await expect(o.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(o.getByRole("link", { name: "آمار", exact: true })).toHaveAttribute("aria-current", "page");
  await expect(card(o, "business.views")).toHaveText("۱");
  // Followers below the minimum are never a number.
  await expect(card(o, "business.followers")).toHaveText(/کمتر از ۵|هیچ|۰/);
  // Each number says how it is calculated; each chart has its table.
  await o.locator('[data-metric="business.views"] summary').click();
  await expect(o.locator('[data-metric="business.views"]')).toContainText("۳۰ دقیقه");
  await expect(o.getByRole("img", { name: /بازدید صفحه/ }).first()).toBeVisible();
  await o.getByText("نمایش عددها در جدول").first().click();
  await expect(o.locator(".hk-chart-table table").first()).toBeVisible();

  // Compare with the previous period: the line and the word for the change appear.
  await o.getByLabel("مقایسه با").selectOption("previous");
  await expect(o).toHaveURL(/compare=previous/);
  await expect(o.getByText(/در مقایسه با/)).toBeVisible();
  await expect(o.locator('[data-metric="business.views"] .hk-metric-change')).toContainText("بیشتر");

  // The owner's export: a CSV with a byte-order mark and the totals.
  const download = o.waitForEvent("download");
  await o.getByRole("button", { name: /CSV/ }).click();
  const file = await (await download).path();
  const text = (await import("node:fs")).readFileSync(file!, "utf8");
  expect(text.charCodeAt(0)).toBe(0xfeff);
  expect(text).toContain("جمع‌ها");

  // Another member: 404 on the page's data, and no numbers on the page.
  const other = await member(browser, "fa", "Dariush");
  expect((await other.page.request.get(`/api/me/businesses/${b.id}/analytics`)).status()).toBe(404);
  expect((await other.page.request.post(`/api/me/businesses/${b.id}/analytics/export`, { data: {}, headers: origin(other.page) })).status()).toBe(404);
  await other.page.goto(`/fa/account/businesses/${b.id}/analytics`);
  await expect(other.page.locator('[data-metric="business.views"]')).toHaveCount(0);
  for (const c of [owner.ctx, other.ctx, guestCtx]) await c.close();
});

test("English: an organizer sees an event's and the organizer's analytics; another organizer gets 404", async ({ page, browser }) => {
  await signInAdmin(page);
  const owner = await member(browser, "en", "Organizer");
  const o = owner.page;
  const org = await api(o, "post", "/api/me/organizers", { name: `Avaye ${w.t}`, description_en: "Music nights.", description_fa: "شب‌های موسیقی." });
  await api(o, "post", `/api/me/organizers/${org.id}/submit`);
  await api(page, "post", `/api/admin/moderation/organizer/${org.id}/transition`, { status: "published" });
  const e = await api(o, "post", `/api/me/organizers/${org.id}/events`, {
    title: `Yalda Night ${w.t}`,
    category_id: w.evCat,
    city_id: w.city,
    starts_local: `${day(20)}T19:30`,
    ends_local: `${day(20)}T23:00`,
    venue_name: "Harbour Hall",
    address: "1 Water St",
    description_en: "Poetry and pomegranates.",
    description_fa: "شعر و انار.",
  });
  await api(o, "put", `/api/me/events/${e.id}/links`, { items: [{ label_en: "Tickets", url: "https://tickets.example.com/yalda" }] });
  await api(o, "post", `/api/me/events/${e.id}/submit`);
  await api(page, "post", `/api/admin/moderation/event/${e.id}/transition`, { status: "published" });
  const slug = (await (await o.request.get(`/api/me/events/${e.id}`)).json()).slug as string;

  const guestCtx = await browser.newContext({ locale: "en-GB" });
  const guest = await guestCtx.newPage();
  await guest.goto(`/en/events/${slug}`);
  await expect(guest.getByRole("heading", { level: 1, name: `Yalda Night ${w.t}` })).toBeVisible();
  const popup = guest.waitForEvent("popup");
  await guest.getByRole("link", { name: "Tickets" }).click();
  await (await popup).close();
  await settle(page);

  await o.goto(`/en/account/events/${e.id}/stats`);
  await expect(o.locator("html")).toHaveAttribute("dir", "ltr");
  await expect(card(o, "event.views")).toHaveText("1");
  await expect(card(o, "event.ticket_clicks")).toHaveText("1");
  await expect(card(o, "event.click_rate")).toHaveText("100%");
  await o.locator('[data-metric="event.click_rate"] summary').click();
  await expect(o.locator('[data-metric="event.click_rate"]')).toContainText("Ticket link clicks divided by page views.");

  await o.goto(`/en/account/organizers/${org.id}/analytics`);
  await expect(card(o, "event.views")).toHaveText("1");
  await expect(o.getByText(`Yalda Night ${w.t}`).first()).toBeVisible();

  // Another organizer's team can't read either.
  const other = await member(browser, "en", "Rival");
  for (const path of [`/api/me/events/${e.id}/analytics`, `/api/me/organizers/${org.id}/analytics`]) expect((await other.page.request.get(path)).status()).toBe(404);
  for (const c of [owner.ctx, other.ctx, guestCtx]) await c.close();
});

test("Persian: an administrator filters by dates and city, compares two periods and exports a CSV (recorded in the log)", async ({ page }) => {
  await signInAdmin(page, "fa");
  await settle(page);
  await page.goto("/fa/admin/analytics/places");
  await expect(page.getByRole("heading", { level: 1, name: "مکان‌ها و دسته‌ها" })).toBeVisible();
  await page.getByRole("button", { name: "۷ روز اخیر" }).click();
  await expect(page).toHaveURL(new RegExp(`from=${day(-6).slice(0, 4)}`));
  await page.getByLabel("کشور").selectOption({ label: "سرزمین راهنما" });
  await page.getByLabel("شهر", { exact: true }).selectOption({ label: w.cityFa });
  await page.getByLabel("مقایسه با").selectOption("year");
  await expect(page).toHaveURL(/city_id=.*compare=year|compare=year.*city_id=/);
  await expect(page.getByText(/در مقایسه با/)).toBeVisible();
  await expect(page.locator("p[aria-live]")).toContainText(w.cityFa);
  // This run's business and event pages were seen in this city.
  await expect(page.locator(".hk-barlist").filter({ hasText: w.cityFa }).first()).toBeVisible();

  const before = (await (await page.request.get("/api/admin/audit?action=analytics.exported")).json()).items.length as number;
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: /CSV/ }).click();
  const file = await (await download).path();
  const text = (await import("node:fs")).readFileSync(file!, "utf8");
  expect(text.charCodeAt(0)).toBe(0xfeff);
  expect(text).toContain("جمع‌ها");
  const log = (await (await page.request.get("/api/admin/audit?action=analytics.exported")).json()).items as { data: { report: string; filters: Record<string, string> } }[];
  expect(log.length).toBe(before + 1);
  expect(log[0].data.report).toBe("places");
  expect(log[0].data.filters.city_id).toBe(w.city);

  // Finance shows each currency on its own and says why there is no total.
  await page.goto("/fa/admin/analytics/finance");
  await expect(page.getByText("جمع به یه ارز در دسترس نیست", { exact: false })).toBeVisible();
  // Any business's analytics, found by name.
  await page.goto("/fa/admin/analytics/items");
  await page.getByLabel("اسم کسب‌وکار، برگزارکننده یا رویداد").fill(`Amar Cafe ${w.t}`);
  await page.getByRole("button", { name: "پیدا کن" }).click();
  await page.getByRole("button", { name: `Amar Cafe ${w.t}` }).click();
  await expect(card(page, "business.views")).toHaveText("۱");
});

test("English: a member gets 403 on the administration's analytics; a business owner can't open another business's", async ({ browser }) => {
  const m = await member(browser, "en", "Curious");
  for (const r of ["overview", "finance", "search"]) expect((await m.page.request.get(`/api/admin/analytics/${r}`)).status()).toBe(403);
  expect((await m.page.request.post("/api/admin/analytics/export", { data: { report: "overview" }, headers: origin(m.page) })).status()).toBe(403);
  expect((await m.page.request.get(`/api/me/businesses/${bizId}/analytics`)).status()).toBe(404);
  await m.page.goto("/en/admin/analytics");
  await expect(m.page.locator("[data-metric]")).toHaveCount(0);
  await m.ctx.close();
});
