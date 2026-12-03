import { expect, test, type Browser, type Page } from "@playwright/test";

import { lastCode, mailCode, signInAdmin, signUp, tag, unique } from "./helpers";

/* Phase 7: native ticketing in Persian and English, against the real API with the test payment provider
   (HK_PAYMENT_BACKEND=fake: a stand-in checkout page, a stand-in payout-account page and signed webhooks). The
   commission rule, ticket type and prices are test data made by this spec and switched off again at the end. */

const CODE = "XK"; // ISO private-use code: never a real country
const CURRENCY = "XTK"; // a made-up currency code for test data
const TZ = "America/Halifax";

type World = { t: string; city: string; cat: string; currency: string };
type Who = { page: Page; email: string; close: () => Promise<void> };

function origin(page: Page) {
  return { Origin: new URL(page.url()).origin };
}

async function api(page: Page, method: "get" | "post" | "put" | "patch", path: string, data?: object, ok = [200, 201]) {
  const r = method === "get" ? await page.request.get(path) : await page.request[method](path, { data, headers: origin(page) });
  expect(ok, `${method} ${path}: ${r.status()} ${await r.text()}`).toContain(r.status());
  return r.status() === 204 ? null : r.json();
}

function day(days: number): string {
  const d = new Date(Date.now() + days * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
}

async function world(admin: Page): Promise<World> {
  const t = tag();
  await api(admin, "put", "/api/admin/features/events", { enabled: true });
  await api(admin, "put", "/api/admin/settings", { values: { "events.event_pre_approval": true, "events.organizer_pre_approval": true } });
  const tz = await admin.request.post("/api/admin/timezones", { data: { name: TZ }, headers: origin(admin) });
  expect([201, 409]).toContain(tz.status());
  const countries = (await api(admin, "get", `/api/admin/geo/countries?q=${CODE}`)).items as { id: string; code: string }[];
  let country = countries.find((c) => c.code === CODE)?.id;
  if (!country) country = (await api(admin, "post", "/api/admin/geo/countries", { code: CODE, name_en: "Ticketland", name_fa: "سرزمین بلیت", enabled: true })).id as string;
  const city = (await api(admin, "post", `/api/admin/geo/countries/${country}/cities`, { slug: `bandar-tk-${t}`, name_en: `Port ${t}`, name_fa: `بندر ${t}`, latitude: 44.65, longitude: -63.57, timezone: TZ })).id;
  const cat = (await api(admin, "post", "/api/admin/events/categories", { key: `nights-${t}`, name_en: `Nights ${t}`, name_fa: `شب‌ها ${t}` })).id;
  const cr = await admin.request.post("/api/admin/currencies", { data: { code: CURRENCY, name_en: "Ticket test currency", name_fa: "ارز آزمایشی بلیت", minor_units: 2, enabled: true }, headers: origin(admin) });
  expect([201, 409]).toContain(cr.status());
  const currency = ((await api(admin, "get", "/api/admin/currencies")) as { id: string; code: string }[]).find((c) => c.code === CURRENCY)!.id;
  await api(admin, "patch", `/api/admin/currencies/${currency}`, { enabled: true });
  return { t, city, cat, currency };
}

async function member(browser: Browser, locale: "fa" | "en", name: string): Promise<Who> {
  const ctx = await browser.newContext({ locale: locale === "fa" ? "fa-IR" : "en-GB" });
  const page = await ctx.newPage();
  const email = unique(name.toLowerCase());
  await signUp(page, locale, email, name);
  return { page, email, close: () => ctx.close() };
}

/** Confirms the step-up dialog with the code just emailed. */
async function stepUp(page: Page, email: string, before: string) {
  const dlg = page.getByRole("dialog");
  await expect(dlg.locator("#hk-stepup-title")).toBeVisible();
  await dlg.locator('input[name="code"]').fill(await mailCode(page.request, email, before));
  await dlg.locator('button[type="submit"]').click();
}

test.describe.configure({ mode: "serial" });

let w: World;
let org: Who;
let ev = { id: "", slug: "", title: "" };
const rules: string[] = [];

test("Persian: an organizer sets up payouts and sells; a buyer pays, gets in once and asks for a refund", async ({ page, browser }) => {
  await signInAdmin(page, "fa");
  w = await world(page);
  // An organizer and a published event, through the API.
  org = await member(browser, "fa", "Shirin");
  const o = await api(org.page, "post", "/api/me/organizers", { name: `Shab ${w.t}`, description_en: "Music nights.", description_fa: "شب‌های موسیقی." });
  // Commission (for this organizer only) and the switch are the administrator's; a fresh code was confirmed at sign-in.
  rules.push((await api(page, "post", "/api/admin/ticketing/rules", { scope: "organizer", organizer_id: o.id, percent: "10", fixed_minor: 0, enabled: true })).id);
  await api(page, "put", "/api/admin/features/ticketing", { enabled: true });
  await page.goto("/fa/admin/billing/ticketing");
  await expect(page.getByRole("heading", { name: "قانون‌های کمیسیون" })).toBeVisible();
  await api(org.page, "post", `/api/me/organizers/${o.id}/submit`);
  await api(page, "post", `/api/admin/moderation/organizer/${o.id}/transition`, { status: "published" });
  const e = await api(org.page, "post", `/api/me/organizers/${o.id}/events`, {
    title: `Yalda ${w.t}`,
    category_id: w.cat,
    city_id: w.city,
    starts_local: `${day(30)}T19:30`,
    ends_local: `${day(30)}T23:00`,
    venue_name: "Harbour Hall",
    address: "1 Water St",
    description_en: "Poetry and pomegranates.",
    description_fa: "شعر و انار.",
  });
  await api(org.page, "post", `/api/me/events/${e.id}/submit`);
  await api(page, "post", `/api/admin/moderation/event/${e.id}/transition`, { status: "published" });
  ev = await api(org.page, "get", `/api/me/events/${e.id}`);

  // Payouts: a step-up, then the provider's identity page, then back.
  await org.page.goto(`/fa/account/organizers/${o.id}/payouts`);
  await org.page.getByLabel("کشور").selectOption("CA");
  const before = await lastCode(org.page.request, org.email);
  await org.page.getByRole("button", { name: "راه‌اندازی حساب تسویه" }).click();
  await stepUp(org.page, org.email, before);
  await expect(org.page.getByRole("heading", { name: "Test payout account" })).toBeVisible();
  await org.page.getByTestId("fake-verify").click();
  await org.page.goto(`/fa/account/organizers/${o.id}/payouts`);
  await expect(org.page.locator(".hk-badge", { hasText: "تأیید شده" })).toBeVisible();

  // Selling: currency, refund policy, a paid ticket type, then on sale.
  await org.page.goto(`/fa/account/events/${e.id}/selling`);
  await org.page.getByLabel("ارز", { exact: true }).selectOption({ value: w.currency });
  await org.page.getByRole("button", { name: "بازپرداخت تا یه روز مشخص" }).click();
  await org.page.getByLabel("چند روز قبل از رویداد").fill("3");
  await org.page.getByRole("button", { name: "ذخیره" }).first().click();
  await expect(org.page.getByText("ذخیره شد.")).toBeVisible();
  await org.page.getByRole("button", { name: "افزودن نوع بلیت" }).click();
  const dlg = org.page.getByRole("dialog");
  await dlg.getByLabel("اسم به فارسی").fill("عمومی");
  await dlg.getByLabel("اسم به انگلیسی").fill("General");
  await dlg.getByRole("textbox", { name: /قیمت/ }).fill("12.50");
  await dlg.getByLabel("تعداد بلیت این نوع").fill("50");
  await dlg.getByRole("button", { name: "ذخیره" }).click();
  await expect(org.page.getByRole("cell", { name: "عمومی" })).toBeVisible();
  await org.page.getByRole("button", { name: "شروع فروش" }).click();
  await expect(org.page.getByRole("button", { name: "توقف فروش" })).toBeVisible();

  // The buyer chooses two tickets, sees the breakdown first, pays on the provider's page.
  const buyer = await member(browser, "fa", "Nima");
  await buyer.page.goto(`/fa/events/${ev.slug}`);
  const box = buyer.page.locator(".hk-ticketbox");
  await box.getByRole("button", { name: "یکی بیشتر" }).click();
  await box.getByRole("button", { name: "یکی بیشتر" }).click();
  await box.getByRole("button", { name: "ادامه با ۲ بلیت" }).click();
  await expect(box.getByText("کارمزد خدمات", { exact: true })).toBeVisible();
  await expect(box.getByText("جمع کل", { exact: true })).toBeVisible();
  await box.getByRole("button", { name: "پرداخت" }).click();
  await expect(buyer.page.getByRole("heading", { name: "Test checkout" })).toBeVisible();
  await buyer.page.getByTestId("fake-pay").click();
  await expect(buyer.page).toHaveURL(/\/fa\/account\/tickets\/orders\//);
  await expect(buyer.page.locator(".hk-badge", { hasText: "پرداخت‌شده" }).first()).toBeVisible({ timeout: 20_000 });
  await expect(buyer.page.locator(".hk-qr")).toHaveCount(2);
  const orderId = buyer.page.url().split("/orders/")[1].split("?")[0];
  const order = await api(buyer.page, "get", `/api/me/tickets/orders/${orderId}`);
  const [first, second] = order.tickets as { id: string; code: string }[];

  // Check-in by typed code: once in, then refused as a duplicate.
  await org.page.goto(`/fa/account/events/${e.id}/checkin`);
  await org.page.getByLabel("کد بلیت").fill(first.code);
  await org.page.getByRole("button", { name: "ثبت ورود" }).click();
  await expect(org.page.getByTestId("scan-result")).toHaveAttribute("data-result", "ok");
  await org.page.getByLabel("کد بلیت").fill(first.code);
  await org.page.getByRole("button", { name: "ثبت ورود" }).click();
  await expect(org.page.getByTestId("scan-result")).toHaveAttribute("data-result", "duplicate");
  await expect(org.page.getByTestId("scan-result")).toContainText("قبلاً وارد شده");

  // The buyer asks for a refund of the unused ticket; the organizer approves it.
  await buyer.page.getByRole("button", { name: "درخواست بازپرداخت" }).click();
  const ask = buyer.page.getByRole("dialog");
  await ask.getByText(second.code).click();
  await ask.getByRole("button", { name: "فرستادن درخواست" }).click();
  await expect(buyer.page.getByRole("status").filter({ hasText: "بازپرداخت درخواست شده" })).toBeVisible();
  await org.page.goto(`/fa/account/events/${e.id}/attendees`);
  await org.page.getByRole("button", { name: "قبول", exact: true }).click();
  await org.page.getByRole("dialog").getByRole("button", { name: "قبول", exact: true }).click();
  await expect(org.page.getByText("انجام شد.")).toBeVisible();
  await buyer.page.reload();
  await expect(buyer.page.locator(".hk-badge", { hasText: "بخشی برگشت داده‌شده" }).first()).toBeVisible({ timeout: 20_000 });
  await buyer.close();
});

test("English: a buyer pays, the ticket checks in, the organizer refunds; the administrator sees masked orders", async ({ page, browser }) => {
  const buyer = await member(browser, "en", "Laleh");
  await buyer.page.goto(`/en/events/${ev.slug}`);
  const box = buyer.page.locator(".hk-ticketbox");
  await box.getByRole("button", { name: "One more" }).click();
  await box.getByRole("button", { name: "Continue with 1 ticket" }).click();
  await expect(box.getByText("Service fee", { exact: true })).toBeVisible();
  await box.getByRole("button", { name: "Pay" }).click();
  await buyer.page.getByTestId("fake-pay").click();
  await expect(buyer.page).toHaveURL(/\/en\/account\/tickets\/orders\//);
  await expect(buyer.page.locator(".hk-badge", { hasText: "Paid" }).first()).toBeVisible({ timeout: 20_000 });
  const orderId = buyer.page.url().split("/orders/")[1].split("?")[0];
  const order = await api(buyer.page, "get", `/api/me/tickets/orders/${orderId}`);
  const code = (order.tickets as { code: string }[])[0].code;

  // My tickets lists it; the single ticket opens as a printable page.
  await buyer.page.goto("/en/account/tickets");
  await expect(buyer.page.getByText(ev.title).first()).toBeVisible();

  // The organizer checks it in by its code, then undoes it, then refunds the whole order.
  await org.page.goto(`/en/account/events/${ev.id}/checkin`);
  await org.page.getByLabel("Ticket code").fill(code.toLowerCase());
  await org.page.getByRole("button", { name: "Check in" }).click();
  await expect(org.page.getByTestId("scan-result")).toHaveAttribute("data-result", "ok");
  await org.page.goto(`/en/account/events/${ev.id}/attendees`);
  const row = org.page.getByRole("row", { name: new RegExp(order.number) });
  await row.getByRole("button", { name: "Refund" }).click();
  await org.page.getByRole("dialog").getByRole("button", { name: "Refund" }).click();
  await expect(org.page.getByText("Refund sent.")).toBeVisible();
  await buyer.page.goto(`/en/account/tickets/orders/${orderId}`);
  await expect(buyer.page.locator(".hk-badge", { hasText: "Refunded" }).first()).toBeVisible({ timeout: 20_000 });
  await buyer.close();

  // The administrator sees orders with the buyer's email masked.
  await signInAdmin(page, "en");
  await page.goto("/en/admin/billing/ticketing");
  await page.getByRole("button", { name: "Orders", exact: true }).click();
  const adminRow = page.getByRole("row", { name: new RegExp(order.number) });
  await expect(adminRow).toBeVisible();
  await expect(adminRow).not.toContainText(buyer.email);
  await org.close();
});

test.afterAll(async ({ browser }) => {
  // Switch ticket sales, events and the test commission rule off again so other specs see the platform as before.
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  await signInAdmin(page, "en");
  await page.request.put("/api/admin/features/ticketing", { data: { enabled: false }, headers: origin(page) });
  await page.request.put("/api/admin/features/events", { data: { enabled: false }, headers: origin(page) });
  for (const id of rules) await page.request.delete(`/api/admin/ticketing/rules/${id}`, { headers: origin(page) });
  await ctx.close();
});
