import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

import { signInAdmin, signUp, unique } from "./helpers";

// ISO keeps XA–XZ for private use, so these never clash with real places.
const CODE = "XD";
const OTHER = "XE";

type Made = { country: string; aram: string; mihan: string };

function origin(page: Page) {
  return { Origin: new URL(page.url()).origin };
}

/** Removes what this spec creates (also left-overs of an interrupted run). */
async function cleanup(request: APIRequestContext, headers: Record<string, string>) {
  for (const code of [CODE, OTHER]) {
    const countries = (await (await request.get(`/api/admin/geo/countries?q=${code}`)).json()).items ?? [];
    for (const c of countries.filter((x: { code: string }) => x.code === code)) {
      const cities = (await (await request.get(`/api/admin/geo/countries/${c.id}/cities`)).json()).items;
      for (const x of cities) await request.delete(`/api/admin/geo/cities/${x.id}`, { headers });
      await request.delete(`/api/admin/geo/countries/${c.id}`, { headers });
    }
  }
}

/** Two countries; Testland has Aram‌shahr (a Persian name with a zero-width non-joiner) and Mihan. */
async function makePlaces(page: Page): Promise<Made> {
  const headers = origin(page);
  await cleanup(page.request, headers);
  const post = async (path: string, data: object) => {
    const r = await page.request.post(path, { data, headers });
    expect(r.status(), await r.text()).toBe(201);
    return (await r.json()) as { id: string };
  };
  const country = await post("/api/admin/geo/countries", { code: CODE, name_en: "Testland", name_fa: "سرزمین آزمایشی", enabled: true });
  await post("/api/admin/geo/countries", { code: OTHER, name_en: "Otherland", name_fa: "سرزمین دیگر", enabled: true });
  const aram = await post(`/api/admin/geo/countries/${country.id}/cities`, { slug: "aramshahr", name_en: "Aramshahr", name_fa: "آرام‌شهر", latitude: 45.5, longitude: -73.6 });
  const mihan = await post(`/api/admin/geo/countries/${country.id}/cities`, { slug: "mihan", name_en: "Mihan Town", name_fa: "میهن", latitude: 45.4, longitude: -75.7 });
  return { country: country.id, aram: aram.id, mihan: mihan.id };
}

async function resetSections(page: Page) {
  const state = (await (await page.request.get("/api/admin/homepage")).json()) as { sections: { key: string; fixed: boolean }[] };
  const order = ["categories", "featured_businesses", "recent_businesses", "upcoming_events", "featured_events", "popular_cities", "register_business", "publish_event"];
  const keys = state.sections.filter((s) => !s.fixed).map((s) => s.key);
  const sections = [...order.filter((k) => keys.includes(k)), ...keys.filter((k) => !order.includes(k))].map((key) => ({ key, enabled: true }));
  await page.request.put("/api/admin/homepage/sections", { data: { sections }, headers: origin(page) });
  await page.request.put("/api/admin/homepage/cities", { data: { city_ids: [] }, headers: origin(page) });
}

test.describe.configure({ mode: "serial" });

test("Persian: search finds a city whatever the spelling, and exploring never changes the saved city", async ({ page, browser }) => {
  await signInAdmin(page);
  await makePlaces(page);
  await resetSections(page);

  const ctx = await browser.newContext({ locale: "fa-IR" });
  const guest = await ctx.newPage();
  await guest.goto("/fa");
  await expect(guest.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(guest.getByRole("heading", { level: 1 })).toContainText("هر جای دنیا");
  // Nothing is invented: content sections say they're coming, with a word.
  await expect(guest.getByRole("heading", { name: "رویدادهای پیش رو" })).toBeVisible();
  await expect(guest.getByText("رویدادها با تقویم رویدادها میان.")).toBeVisible();
  await expect(guest.getByText("به‌زودی").first()).toBeVisible();

  // Typed without the zero-width non-joiner and with a plain alef: the suggestion still finds «آرام‌شهر».
  const box = guest.getByRole("combobox");
  await box.fill("ارامشهر");
  const option = guest.getByRole("option", { name: /آرام‌شهر/ });
  await expect(option).toBeVisible();
  await box.press("ArrowDown");
  await expect(option).toHaveAttribute("aria-selected", "true");
  await box.press("Enter");
  await expect(guest).toHaveURL(/\/fa\/places\/xd\/aramshahr$/);
  await expect(guest.getByRole("heading", { level: 1 })).toHaveText("آرام‌شهر");
  await expect(guest.getByText("داری می‌گردی")).toBeVisible();
  await expect(guest.getByText("هنوز کسب‌وکاری در آرام‌شهر نیست.").or(guest.getByText("کسب‌وکارها با فهرست کسب‌وکارها میان."))).toBeVisible();

  // Search engines: canonical address and both languages.
  await expect(guest.locator('link[rel="canonical"]')).toHaveAttribute("href", /\/fa\/places\/xd\/aramshahr$/);
  await expect(guest.locator('link[rel="alternate"][hreflang="en"]')).toHaveAttribute("href", /\/en\/places\/xd\/aramshahr$/);
  await expect(guest.locator('link[rel="alternate"][hreflang="x-default"]')).toHaveAttribute("href", /\/en\/places\/xd\/aramshahr$/);

  // Save it; the header now shows it, and it survives a reload.
  await guest.getByRole("button", { name: "این شهر منه" }).click();
  await expect(guest.getByRole("status").filter({ hasText: "شهر تو" })).toBeVisible();
  await guest.goto("/fa");
  await expect(guest.getByRole("button", { name: /تغییر شهر \(الان آرام‌شهر\)/ }).first()).toBeVisible();
  await expect(guest.getByRole("link", { name: "شهر تو: آرام‌شهر" })).toBeVisible();

  // Exploring another city doesn't change it.
  await guest.goto("/fa/places/xd/mihan");
  await expect(guest.getByRole("heading", { level: 1 })).toHaveText("میهن");
  await expect(guest.getByText("داری می‌گردی")).toBeVisible();
  await guest.goto("/fa");
  await expect(guest.getByRole("link", { name: "شهر تو: آرام‌شهر" })).toBeVisible();

  // The home search is limited to the saved city, so «میهن» (typed with an Arabic ي) isn't there; clearing the
  // place filter finds it.
  await box.fill("ميهن");
  await guest.getByRole("button", { name: "جستجو", exact: true }).click();
  await expect(guest).toHaveURL(/\/fa\/search\?q=.*city=/);
  await expect(guest.getByText("برای «ميهن» چیزی پیدا نشد")).toBeVisible();
  await guest.getByRole("button", { name: "پاک کردن فیلترها" }).last().click();
  await expect(guest.getByRole("link", { name: /میهن/ }).first()).toBeVisible();

  // Nothing found: a helpful empty state.
  await guest.goto("/fa/search?q=zzqqxx");
  await expect(guest.getByText("برای «zzqqxx» چیزی پیدا نشد")).toBeVisible();

  // The map is off until an administrator sets a style, and says so; the places are still listed.
  await guest.goto("/fa/map?country=XD");
  await expect(guest.getByText("نقشه هنوز در دسترس نیست")).toBeVisible();
  await expect(guest.getByRole("link", { name: /میهن/ })).toBeVisible();
  await ctx.close();

  // The sitemap lists the public cities in both languages.
  const xml = await (await page.request.get("/sitemap.xml")).text();
  expect(xml).toContain("/fa/places/xd/aramshahr");
  expect(xml).toContain('hreflang="en" href="http://localhost:3000/en/places/xd/aramshahr"');
});

test("English: filters, the place picker and a disabled city", async ({ page, browser }) => {
  await signInAdmin(page);
  const made = await makePlaces(page);

  const ctx = await browser.newContext();
  const guest = await ctx.newPage();
  await guest.goto("/en/search?q=Mihan");
  await expect(guest.locator("html")).toHaveAttribute("dir", "ltr");
  await expect(guest.getByRole("heading", { level: 1 })).toHaveText("Results for “Mihan”");
  await expect(guest.getByRole("link", { name: /Mihan Town/ })).toBeVisible();

  // The type and place filters narrow the list and live in the address.
  await guest.getByRole("button", { name: /^Country/ }).click();
  await expect(guest).toHaveURL(/kind=country/);
  await expect(guest.getByText("Nothing found for “Mihan”")).toBeVisible();
  await guest.getByRole("button", { name: "Clear filters" }).first().click();
  await guest.goto("/en/search");
  const filters = guest.getByRole("complementary", { name: "Filters" });
  await filters.getByLabel("Country", { exact: true }).selectOption({ label: "Testland" });
  await expect(guest).toHaveURL(/country=XD/);
  await filters.getByLabel("City", { exact: true }).selectOption({ label: "Aramshahr" });
  await expect(guest.getByRole("heading", { level: 1 })).toHaveText("Everything in Aramshahr");

  // Choosing a city from the header.
  await guest.goto("/en");
  await guest.getByRole("button", { name: "Choose your city" }).first().click();
  const dlg = guest.getByRole("dialog");
  await dlg.getByLabel("Country", { exact: true }).selectOption({ label: "Testland" });
  await dlg.getByLabel("City", { exact: true }).selectOption({ label: "Mihan Town" });
  await dlg.getByRole("button", { name: "Save" }).click();
  await expect(guest.getByRole("link", { name: "Your city: Mihan Town" })).toBeVisible();

  // When the city is disabled, its page is gone and search no longer finds it.
  const r = await page.request.patch(`/api/admin/geo/cities/${made.mihan}`, { data: { enabled: false }, headers: origin(page) });
  expect(r.status()).toBe(200);
  expect((await guest.goto("/en/places/xd/mihan"))?.status()).toBe(404);
  await guest.goto("/en/search?q=Mihan");
  await expect(guest.getByText("Nothing found for “Mihan”")).toBeVisible();
  // The saved city is no longer shown; its country, still public, is.
  await guest.goto("/en");
  await expect(guest.getByRole("link", { name: /Your city/ })).toHaveCount(0);
  await expect(guest.getByRole("link", { name: "Your country: Testland" })).toBeVisible();
  await ctx.close();
});

test("an administrator hides and reorders home page sections and picks popular cities", async ({ page, browser }) => {
  await signInAdmin(page);
  const made = await makePlaces(page);
  await resetSections(page);

  await page.goto("/en/admin/homepage");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Home page and search");
  const row = page.locator('tr[data-section="upcoming_events"]');
  await row.getByRole("button", { name: "Hide: Upcoming events" }).click();
  await expect(row.getByText("Hidden")).toBeVisible();
  // Popular cities to the top.
  for (let i = 0; i < 5; i++) await page.getByRole("button", { name: "Move Popular cities up" }).first().click();
  await expect(page.locator("tr[data-section]").first()).toHaveAttribute("data-section", "popular_cities");
  await page.getByRole("button", { name: "Save sections" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Sections saved." })).toBeVisible();

  const panel = page.getByRole("region", { name: "Popular cities" }).or(page.locator("section", { has: page.locator("#hp-cities") }));
  await panel.getByLabel("Country", { exact: true }).selectOption({ label: "Testland" });
  await panel.getByLabel("City", { exact: true }).selectOption({ label: "Aramshahr" });
  await panel.getByRole("button", { name: "Add city" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Popular cities saved." })).toBeVisible();

  const ctx = await browser.newContext();
  const guest = await ctx.newPage();
  await guest.goto("/en");
  await expect(guest.getByRole("heading", { name: "Upcoming events" })).toHaveCount(0);
  const headings = await guest.locator("main h2").allTextContents();
  expect(headings[0]).toContain("Popular cities");
  await expect(guest.getByRole("link", { name: /Aramshahr/ }).first()).toBeVisible();
  await ctx.close();

  await page.goto("/en/admin/audit");
  await expect(page.getByRole("cell", { name: /Changed the home page sections/ }).first()).toBeVisible();
  await resetSections(page);
  expect(made.aram).toBeTruthy();
});

test("a member's city is kept on the account and follows them to a new device", async ({ page, browser }) => {
  await signInAdmin(page);
  await makePlaces(page);
  await page.context().clearCookies();

  const email = unique("place");
  await signUp(page, "fa", email, "سارا");
  await page.getByRole("button", { name: "انتخاب شهرم" }).click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("کشور", { exact: true }).selectOption({ label: "سرزمین آزمایشی" });
  await dlg.getByLabel("شهر", { exact: true }).selectOption({ label: "آرام‌شهر" });
  await dlg.getByRole("button", { name: "ذخیره" }).click();
  await expect(page.getByText("آرام‌شهر، سرزمین آزمایشی")).toBeVisible();

  const other = await browser.newContext();
  const phone = await other.newPage();
  await phone.goto("/fa/sign-in");
  await phone.locator('input[name="email"]').fill(email);
  await phone.locator('input[name="password"]').fill("Correct-horse-42");
  await phone.locator('form button[type="submit"]').click();
  await expect(phone).toHaveURL(/\/fa\/account$/);
  await phone.goto("/fa");
  // The device adopts the account's city after the page loads (then refreshes), which can take a moment on CI.
  await expect(phone.getByRole("link", { name: "شهر تو: آرام‌شهر" })).toBeVisible({ timeout: 20_000 });
  await other.close();
});

test("'Use my location' asks the browser only when pressed and saves the nearest city", async ({ page, browser }) => {
  await signInAdmin(page);
  await makePlaces(page);
  const ctx = await browser.newContext({ geolocation: { latitude: 45.45, longitude: -75.6 }, permissions: ["geolocation"] });
  const guest = await ctx.newPage();
  await guest.goto("/en");
  await expect(guest.getByRole("link", { name: /Your city/ })).toHaveCount(0);
  await guest.getByRole("button", { name: "Choose your city" }).first().click();
  await expect(guest.getByRole("dialog").getByText(/isn't stored/)).toBeVisible();
  await guest.getByRole("dialog").getByRole("button", { name: "Use my location" }).click();
  await expect(guest.getByRole("link", { name: "Your city: Mihan Town" })).toBeVisible();
  await ctx.close();
});

test.afterAll(async ({ browser }) => {
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  await signInAdmin(page);
  await resetSections(page);
  await cleanup(page.request, origin(page));
  await ctx.close();
});
