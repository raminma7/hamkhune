import { expect, test, type Browser, type Page } from "@playwright/test";

import { signInAdmin, signUp, tag, unique } from "./helpers";

/* Phase 6: plans, promotions, payments and refunds, against the real API with the test payment provider
   (HK_PAYMENT_BACKEND=fake: a stand-in checkout page and signed, provider-shaped webhooks). Every plan, package and
   price here is test data made by this spec and switched off again at the end. */

const CODE = "XP"; // ISO private-use code: never a real country
const CURRENCY = "XHB"; // a made-up code for test data (geography.spec.ts adds "XTS" itself)

type World = { t: string; country: string; city: string; cat: string; currency: string };

function origin(page: Page) {
  return { Origin: new URL(page.url()).origin };
}

async function api(page: Page, method: "get" | "post" | "put" | "patch", path: string, data?: object, ok = [200, 201]) {
  const r = method === "get" ? await page.request.get(path) : await page.request[method](path, { data, headers: origin(page) });
  expect(ok, `${method} ${path}: ${r.status()} ${await r.text()}`).toContain(r.status());
  return r.json();
}

async function world(admin: Page): Promise<World> {
  const t = tag();
  await api(admin, "put", "/api/admin/features/directory", { enabled: true });
  await api(admin, "put", "/api/admin/settings", { values: { "directory.business_pre_approval": false } });
  const r = await admin.request.post("/api/admin/timezones", { data: { name: "America/Halifax" }, headers: origin(admin) });
  expect([201, 409]).toContain(r.status());
  const countries = (await api(admin, "get", `/api/admin/geo/countries?q=${CODE}`)).items as { id: string; code: string }[];
  let country = countries.find((c) => c.code === CODE)?.id;
  if (!country) country = (await api(admin, "post", "/api/admin/geo/countries", { code: CODE, name_en: "Payland", name_fa: "سرزمین پرداخت", enabled: true })).id as string;
  const city = (await api(admin, "post", `/api/admin/geo/countries/${country}/cities`, { slug: `bazar-${t}`, name_en: `Bazar ${t}`, name_fa: `بازار ${t}`, latitude: 44.6, longitude: -63.5, timezone: "America/Halifax" })).id;
  const cat = (await api(admin, "post", "/api/admin/directory/categories", { key: `shop-${t}`, name_en: `Shops ${t}`, name_fa: `مغازه ${t}` })).id;
  const cr = await admin.request.post("/api/admin/currencies", { data: { code: CURRENCY, name_en: "Test currency", name_fa: "ارز آزمایشی", minor_units: 2, enabled: true }, headers: origin(admin) });
  expect([201, 409]).toContain(cr.status());
  const currency = ((await api(admin, "get", "/api/admin/currencies")) as { id: string; code: string }[]).find((c) => c.code === CURRENCY)!.id;
  await api(admin, "patch", `/api/admin/currencies/${currency}`, { enabled: true });
  return { t, country: country!, city, cat, currency };
}

async function owner(browser: Browser, admin: Page, locale: "fa" | "en", name: string, w: World) {
  const ctx = await browser.newContext({ locale: locale === "fa" ? "fa-IR" : "en-GB" });
  const page = await ctx.newPage();
  await signUp(page, locale, unique(name.toLowerCase()), name);
  const b = await api(page, "post", "/api/me/businesses", {
    name: `${name} Shop ${w.t}`,
    description_en: "A small test shop.",
    description_fa: "یه مغازه‌ی کوچیک آزمایشی.",
    languages: ["fa", "en"],
    location: { city_id: w.city, address: "1 Test St" },
    category_ids: [w.cat],
  });
  const out = await api(page, "post", `/api/me/businesses/${b.id}/submit`);
  // Published at once, or after a moderator's approval when pre-approval applies to new accounts.
  if (out.status === "pending") await api(admin, "post", `/api/admin/moderation/business/${b.id}/transition`, { status: "published" });
  return { ctx, page, id: b.id as string, name: `${name} Shop ${w.t}` };
}

test.describe.configure({ mode: "serial" });

let w: World;
const made: { plans: string[]; packages: string[] } = { plans: [], packages: [] };

test("Persian: an administrator offers a plan, an owner subscribes through the provider's page and gets an invoice", async ({ page, browser }) => {
  await signInAdmin(page, "fa");
  w = await world(page);

  // The plan is created switched on, with a test price, in the admin screens.
  await page.goto("/fa/admin/billing/plans");
  await page.getByRole("button", { name: "اشتراک تازه" }).click();
  let dlg = page.getByRole("dialog");
  await dlg.getByLabel("کلید", { exact: true }).fill(`pro-${w.t}`);
  await dlg.getByLabel("اسم فارسی").fill(`حرفه‌ای ${w.t}`);
  await dlg.getByLabel("اسم انگلیسی").fill(`Pro ${w.t}`);
  await dlg.getByRole("button", { name: "افزودن مزیت" }).click();
  await dlg.getByLabel("مزیت به فارسی").fill("نشان اشتراک روی صفحه");
  await dlg.getByLabel("مزیت به انگلیسی").fill("A plan badge on the page");
  await dlg.getByLabel("این اشتراک ارائه بشه").check();
  await dlg.getByRole("button", { name: "ذخیره" }).click();
  await expect(page.getByText("ذخیره شد.")).toBeVisible();
  const plan = page.locator("section.hk-panel", { has: page.getByRole("heading", { name: `حرفه‌ای ${w.t}` }) });
  await plan.getByRole("button", { name: "جزئیات" }).click();
  await plan.getByRole("button", { name: "افزودن قیمت" }).click();
  dlg = page.getByRole("dialog");
  await dlg.getByLabel("ارز").selectOption({ value: w.currency });
  await dlg.getByRole("textbox", { name: "مبلغ" }).fill("۱۲٫۵");
  await dlg.getByLabel("با این قیمت فروخته بشه").check();
  await dlg.getByRole("button", { name: "ذخیره" }).click();
  await expect(plan.getByRole("cell", { name: "فعال", exact: true })).toBeVisible();
  const plans = (await api(page, "get", "/api/admin/billing/plans")).items as { id: string; key: string; prices: { amount_minor: number }[] }[];
  const mine = plans.find((p) => p.key === `pro-${w.t}`)!;
  made.plans.push(mine.id);
  expect(mine.prices[0].amount_minor).toBe(1250);
  await api(page, "put", "/api/admin/features/memberships", { enabled: true });

  // The owner sees the plan, the amount first, then pays on the provider's page.
  const o = await owner(browser, page, "fa", "Parisa", w);
  await o.page.goto(`/fa/account/businesses/${o.id}/membership`);
  const card = o.page.locator("section.hk-plan", { hasText: `حرفه‌ای ${w.t}` });
  await expect(card.getByText("نشان اشتراک روی صفحه")).toBeVisible();
  await card.getByRole("button", { name: "انتخاب" }).click();
  dlg = o.page.getByRole("dialog");
  await expect(dlg.getByText("جمع در ماه")).toBeVisible();
  await dlg.getByRole("button", { name: "ادامه و پرداخت" }).click();
  await expect(o.page.getByRole("heading", { name: "Test checkout" })).toBeVisible();
  await o.page.getByTestId("fake-pay").click();

  // Back on Hamkhuneh, the page waits for the signed confirmation, never activating anything itself.
  await expect(o.page).toHaveURL(/\/fa\/account\/billing\/return/);
  await expect(o.page.getByText("ممنون! اشتراکت فعال شد.")).toBeVisible();
  await o.page.goto(`/fa/account/businesses/${o.id}/membership`);
  await expect(o.page.getByText("اشتراک فعلیت")).toBeVisible();
  await expect(o.page.locator(".hk-badge", { hasText: "فعال" }).first()).toBeVisible();

  // Payments and a printable invoice in Persian.
  await o.page.goto("/fa/account/billing");
  const row = o.page.getByRole("row", { name: /پرداخت‌شده/ });
  await expect(row).toBeVisible();
  await row.getByRole("link").first().click();
  await expect(o.page.getByRole("heading", { name: "فاکتور", exact: true })).toBeVisible();
  await expect(o.page.getByText(`حرفه‌ای ${w.t}`)).toBeVisible();
  await expect(o.page.getByRole("button", { name: "چاپ" })).toBeVisible();
  await o.ctx.close();
});

test("English: a promotion is bought, reviewed and shown labelled; a failed payment; an administrator refunds", async ({ page, browser }) => {
  await signInAdmin(page, "en");

  // A placement and a package with a test price, in the admin screens.
  await page.goto("/en/admin/billing/promotions");
  await page.getByRole("row", { name: /Home page/ }).getByRole("button", { name: "Edit" }).click();
  let dlg = page.getByRole("dialog");
  await dlg.getByLabel("Placement on").check();
  await dlg.getByLabel("Most at once").fill("3");
  await dlg.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Saved.")).toBeVisible();
  await page.getByRole("button", { name: "New package" }).click();
  dlg = page.getByRole("dialog");
  await dlg.getByLabel("Name in Persian").fill(`ویترین ${w.t}`);
  await dlg.getByLabel("Name in English").fill(`Showcase ${w.t}`);
  await dlg.getByLabel("Days").fill("7");
  await dlg.getByLabel("Offer this package").check();
  await dlg.getByRole("button", { name: "Save" }).click();
  const pkg = page.locator("section.hk-panel section.hk-panel", { has: page.getByRole("heading", { name: `Showcase ${w.t}` }) });
  await pkg.getByRole("button", { name: "Prices" }).click();
  await pkg.getByRole("button", { name: "Add a price" }).click();
  dlg = page.getByRole("dialog");
  await dlg.getByLabel("Currency").selectOption({ value: w.currency });
  await dlg.getByRole("textbox", { name: "Amount" }).fill("20");
  await dlg.getByLabel("Sell at this price").check();
  await dlg.getByRole("button", { name: "Save" }).click();
  await expect(pkg.getByRole("cell", { name: "Enabled", exact: true })).toBeVisible();
  const pkgs = (await api(page, "get", "/api/admin/billing/packages")).items as { id: string; name_en: string }[];
  made.packages.push(pkgs.find((p) => p.name_en === `Showcase ${w.t}`)!.id);
  await api(page, "put", "/api/admin/features/advertising", { enabled: true });

  // The owner buys it: where, from which day, the amount, the provider's page.
  const o = await owner(browser, page, "en", "Darius", w);
  await o.page.goto(`/en/account/businesses/${o.id}/promotion`);
  const offer = o.page.locator("section.hk-plan", { hasText: `Showcase ${w.t}` });
  await offer.getByRole("button", { name: "Buy" }).click();
  dlg = o.page.getByRole("dialog");
  await expect(dlg.getByLabel("Starts on")).toBeVisible();
  await dlg.getByRole("button", { name: "Next" }).click();
  await expect(dlg.getByText("Total", { exact: true })).toBeVisible();
  await dlg.getByRole("button", { name: "Continue to payment" }).click();
  await o.page.getByTestId("fake-pay").click();
  await expect(o.page.getByText("Your promotion is paid and now goes to review")).toBeVisible();

  // A moderator approves it; it shows now, labelled, with its statistics.
  const review = (await api(page, "get", "/api/admin/billing/campaigns?state=in_review")).items as { id: string; subject_name: string }[];
  const camp = review.find((c) => c.subject_name === o.name)!;
  await api(page, "post", `/api/admin/moderation/campaign/${camp.id}/transition`, { status: "published" });
  await o.page.goto(`/en/account/businesses/${o.id}/promotion`);
  await expect(o.page.getByText("Showing now")).toBeVisible();
  await expect(o.page.getByText("Times shown")).toBeVisible();
  const home = (await api(o.page, "get", "/api/discover/home")).sections as { key: string; items: { id: string; sponsored: boolean }[] }[];
  const featured = home.find((s) => s.key === "featured_businesses")!.items.find((x) => x.id === o.id);
  expect(featured?.sponsored).toBe(true);

  // A failed payment is recorded as failed; nothing changes.
  await o.page.goto(`/en/account/businesses/${o.id}/membership`);
  await o.page.locator("section.hk-plan", { hasText: `Pro ${w.t}` }).getByRole("button", { name: "Choose" }).click();
  await o.page.getByRole("dialog").getByRole("button", { name: "Continue to payment" }).click();
  await o.page.getByTestId("fake-fail").click();
  await expect(o.page).toHaveURL(new RegExp(`/en/account/businesses/${o.id}/membership`));
  await o.page.goto("/en/account/billing");
  await expect(o.page.getByRole("row", { name: /Failed/ })).toBeVisible();
  await expect(o.page.getByRole("row", { name: /Paid/ })).toBeVisible();

  // The administrator refunds the promotion in full (a fresh code was just confirmed at sign-in).
  await page.goto("/en/admin/billing/payments");
  await page.getByRole("row", { name: new RegExp(o.name) }).filter({ hasText: "Paid" }).getByRole("button", { name: "Details" }).click();
  dlg = page.getByRole("dialog");
  await dlg.getByRole("button", { name: "Refund" }).click();
  await dlg.getByLabel("Also end what was bought").check();
  await dlg.getByRole("button", { name: "Refund" }).last().click();
  await expect(dlg.locator(".hk-badge", { hasText: "Refunded" })).toBeVisible();
  await expect(dlg.getByRole("link", { name: /Credit note/ })).toBeVisible();
  await o.ctx.close();
});

test.afterAll(async ({ browser }) => {
  // Switch the paid features and the test offers off again so other specs see the platform as before.
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  await signInAdmin(page, "en");
  await page.request.put("/api/admin/features/memberships", { data: { enabled: false }, headers: origin(page) });
  await page.request.put("/api/admin/features/advertising", { data: { enabled: false }, headers: origin(page) });
  for (const id of made.plans) await page.request.patch(`/api/admin/billing/plans/${id}`, { data: { enabled: false }, headers: origin(page) });
  for (const id of made.packages) await page.request.patch(`/api/admin/billing/packages/${id}`, { data: { enabled: false }, headers: origin(page) });
  await ctx.close();
});
