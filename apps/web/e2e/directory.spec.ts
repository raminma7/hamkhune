import { expect, test, type Browser, type Page } from "@playwright/test";

import { signInAdmin, signUp, tag, unique } from "./helpers";

/* Phase 3: the business directory in Persian and English, against the real API, worker and Redis. All data here is
   test data made by the spec itself. */

const CODE = "XF"; // ISO private-use code: never a real country

type World = { country: string; city: string; citySlug: string; cat: string; catKey: string; t: string };

function origin(page: Page) {
  return { Origin: new URL(page.url()).origin };
}

async function api(page: Page, method: "post" | "put" | "patch", path: string, data: object, ok = [200, 201]) {
  const r = await page.request[method](path, { data, headers: origin(page) });
  expect(ok, `${method} ${path}: ${r.status()} ${await r.text()}`).toContain(r.status());
  return r.json();
}

/** Directory and reviews on, reviews without waiting for account age, and a place and category of this run. */
async function world(admin: Page): Promise<World> {
  const t = tag();
  await api(admin, "put", "/api/admin/features/directory", { enabled: true });
  await api(admin, "put", "/api/admin/features/reviews", { enabled: true });
  await api(admin, "put", "/api/admin/settings", {
    values: { "directory.review_min_account_hours": 0, "directory.business_pre_approval": true, "directory.review_pre_approval": true, "directory.rating_min_reviews": 1 },
  });
  const r = await admin.request.post("/api/admin/timezones", { data: { name: "America/Halifax" }, headers: origin(admin) });
  expect([201, 409]).toContain(r.status());
  const countries = (await (await admin.request.get(`/api/admin/geo/countries?q=${CODE}`)).json()).items as { id: string; code: string }[];
  let country = countries.find((c) => c.code === CODE)?.id;
  if (!country) country = (await api(admin, "post", "/api/admin/geo/countries", { code: CODE, name_en: "Dirland", name_fa: "سرزمین راهنما", enabled: true })).id;
  const citySlug = `kuche-${t}`;
  const city = (await api(admin, "post", `/api/admin/geo/countries/${country}/cities`, { slug: citySlug, name_en: `Kuche ${t}`, name_fa: `کوچه ${t}`, latitude: 43.65, longitude: -79.38, timezone: "America/Halifax" })).id;
  return { country: country!, city, citySlug, cat: "", catKey: `bakery-${t}`, t };
}

async function member(browser: Browser, locale: "fa" | "en", name: string) {
  const ctx = await browser.newContext({ locale: locale === "fa" ? "fa-IR" : "en-GB" });
  const page = await ctx.newPage();
  const email = unique(name.toLowerCase().replace(/\W/g, ""));
  await signUp(page, locale, email, name);
  return { ctx, page, email };
}

test.describe.configure({ mode: "serial" });

let w: World;

test("Persian: an administrator adds a category, a member lists a business, it is approved and found", async ({ page, browser }) => {
  await signInAdmin(page, "fa");
  w = await world(page);

  // Categories are created in the admin screen, in both languages.
  await page.goto("/fa/admin/directory");
  await page.getByRole("button", { name: "دسته‌ی تازه", exact: true }).click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("نام فارسی").fill(`نانوایی ${w.t}`);
  await dlg.getByLabel("نام انگلیسی").fill(`Bakeries ${w.t}`);
  await dlg.getByLabel("کلید نشانی").fill(w.catKey);
  await dlg.getByRole("button", { name: "ذخیره" }).click();
  await expect(page.getByText("دسته ذخیره شد.")).toBeVisible();
  await expect(page.getByText(`نانوایی ${w.t}`).first()).toBeVisible();

  // A member lists a business in Persian.
  const m = await member(browser, "fa", "Shirin");
  const p = m.page;
  await p.goto("/fa/account/businesses/new");
  await expect(p.getByRole("heading", { name: "کسب‌وکارت رو ثبت کن" })).toBeVisible();
  await p.getByLabel("نام کسب‌وکار، همون‌طور که نوشته می‌شه").fill(`Golestan Bakery ${w.t}`);
  await p.getByLabel("نام به خط دیگه (اختیاری)").fill(`نان گلستان ${w.t}`);
  await p.getByLabel("کشور").selectOption({ label: "سرزمین راهنما" });
  await p.getByLabel("شهر", { exact: true }).selectOption({ label: `کوچه ${w.t}` });
  await p.getByLabel("نشانی", { exact: true }).fill("12 Yonge St");
  await p.getByLabel("توضیح (فارسی)").fill("نان بربری و سنگک تازه هر روز صبح.");
  await p.getByLabel("توضیح (انگلیسی)").fill("Fresh barbari and sangak bread every morning.");
  await p.getByText(`نانوایی ${w.t}`).click();
  await p.getByRole("button", { name: "ساختن پیش‌نویس" }).click();
  await expect(p).toHaveURL(/\/fa\/account\/businesses\/[0-9a-f-]+$/);
  await expect(p.getByText("این پیش‌نویسه و فقط خودت می‌بینیش.", { exact: false })).toBeVisible();
  const id = p.url().split("/").pop()!;

  // Opening hours: open every day from just before now until just after, in Toronto time.
  await p.getByRole("link", { name: "نشانی و ساعت" }).click();
  await p.getByRole("button", { name: "ساعت کاری" }).click();
  const hours = p.getByRole("dialog");
  for (let i = 0; i < 7; i++) await hours.getByRole("button", { name: "این روز بازه" }).first().click();
  const now = new Intl.DateTimeFormat("en-GB", { timeZone: "America/Halifax", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date());
  const h = Number(now.slice(0, 2));
  const opens = `${String((h + 23) % 24).padStart(2, "0")}:00`;
  const closes = `${String((h + 2) % 24).padStart(2, "0")}:00`;
  for (const input of await hours.getByLabel("باز می‌شه").all()) await input.fill(opens);
  for (const input of await hours.getByLabel("بسته می‌شه").all()) await input.fill(closes);
  await hours.getByRole("button", { name: "ذخیره" }).click();
  await expect(p.getByText("ذخیره شد.")).toBeVisible();

  await p.getByRole("link", { name: "خلاصه" }).click();
  await p.getByRole("button", { name: "فرستادن برای بررسی" }).click();
  await expect(p.getByText("در انتظار بررسی. وقتی منتشر شد خبرت می‌کنیم.")).toBeVisible();

  // Not public until a moderator approves it in the businesses queue.
  const guest = await (await browser.newContext({ locale: "fa-IR" })).newPage();
  await guest.goto(`/fa/search?kind=business&q=${encodeURIComponent(`گلستان ${w.t}`)}`);
  await expect(guest.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(guest.getByRole("link", { name: new RegExp(`Golestan Bakery ${w.t}`) })).toHaveCount(0);
  await page.goto("/fa/admin/moderation?type=business");
  const card = page.getByRole("article", { name: `Golestan Bakery ${w.t}` });
  await card.getByRole("button", { name: "تأیید کن" }).click();
  await expect.poll(async () => (await (await page.request.get(`/api/me/businesses/${id}`)).json()).status).toBe("published");

  // Found in Persian by its other-script name, with the Persian-speaking and open-now filters.
  await guest.goto(`/fa/search?kind=business&q=${encodeURIComponent(`نان گلستان ${w.t}`)}`);
  const hit = guest.getByRole("link", { name: new RegExp(`Golestan Bakery ${w.t}`) });
  await expect(hit).toBeVisible();
  await expect(hit.getByText("فارسی‌زبان")).toBeVisible();
  await guest.getByRole("button", { name: "الان باز است" }).click();
  await expect(guest).toHaveURL(/open_now=true/);
  await expect(hit).toBeVisible();
  await guest.getByRole("button", { name: "آنلاین" }).click();
  await expect(guest).toHaveURL(/mode=online/);
  await expect(hit).toHaveCount(0);

  // The business page, right to left, with its category and the city's page listing it.
  await guest.goto(`/fa/businesses/${(await (await page.request.get(`/api/me/businesses/${id}`)).json()).slug}`);
  await expect(guest.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(guest.getByRole("heading", { level: 1, name: `Golestan Bakery ${w.t}` })).toBeVisible();
  await expect(guest.getByText("نان بربری و سنگک تازه هر روز صبح.")).toBeVisible();
  await expect(guest.getByText("الان باز است").first()).toBeVisible();
  await guest.goto(`/fa/places/${CODE.toLowerCase()}/${w.citySlug}`);
  await expect(guest.getByRole("link", { name: new RegExp(`Golestan Bakery ${w.t}`) })).toBeVisible();
  await guest.goto(`/fa/businesses/category/${w.catKey}`);
  await expect(guest.getByRole("link", { name: new RegExp(`Golestan Bakery ${w.t}`) })).toBeVisible();
  await m.ctx.close();
});

test("English: a review is approved, the owner replies but can't delete it, and an offer with a code shows", async ({ page, browser }) => {
  await signInAdmin(page);
  const owner = await member(browser, "en", "Owner");
  const o = owner.page;
  // The owner lists a business through the API (the form is covered above) and an administrator publishes it.
  const b = await api(o, "post", "/api/me/businesses", {
    name: `Caspian Cafe ${w.t}`,
    description_en: "Tea and pastries.",
    description_fa: "چای و شیرینی.",
    languages: ["fa", "en"],
    location: { city_id: w.city, address: "3 King St" },
  });
  const cats = (await (await o.request.get("/api/directory/categories")).json()).items as { id: string; key: string }[];
  await api(o, "put", `/api/me/businesses/${b.id}/categories`, { ids: [cats.find((c) => c.key === w.catKey)!.id] });
  await api(o, "post", `/api/me/businesses/${b.id}/submit`, {});
  await api(page, "post", `/api/admin/moderation/business/${b.id}/transition`, { status: "published" });

  // An offer with a code.
  await o.goto(`/en/account/businesses/${b.id}/offers`);
  await o.getByRole("button", { name: "Add an offer" }).click();
  const od = o.getByRole("dialog");
  await od.getByLabel("Title (English)").fill("Nowruz tea");
  await od.getByLabel("Title (Persian)").fill("چای نوروزی");
  await od.getByLabel("Terms (English)").fill("One per table.");
  await od.getByLabel("Discount code (optional)").fill("NOWRUZ-1");
  await od.getByRole("button", { name: "Save" }).click();
  await expect(o.getByText("Showing now")).toBeVisible();

  // A member reviews it; it waits for a moderator, then shows.
  const rv = await member(browser, "en", "Reviewer");
  const r = rv.page;
  await r.goto(`/en/businesses/${b.slug}`);
  await expect(r.locator("html")).toHaveAttribute("dir", "ltr");
  // The code shows after "Show code" (counted as a code reveal for the owner's analytics).
  await r.getByRole("button", { name: "Show code" }).click();
  await expect(r.getByText("NOWRUZ-1")).toBeVisible();
  await r.getByRole("button", { name: "Write a review" }).click();
  await r.locator(".hk-stars-input label").nth(1).click(); // two stars: a negative review
  await r.getByRole("textbox", { name: "Your review" }).fill("Slow service and cold tea, sadly.");
  await r.getByRole("button", { name: "Send review" }).click();
  await expect(r.getByText("A moderator will check it before it appears.")).toBeVisible();
  const reviewId = (await (await r.request.get("/api/me/reviews")).json()).items[0].id;
  await api(page, "post", `/api/admin/moderation/review/${reviewId}/transition`, { status: "published" });

  // The owner answers from the dashboard; there is no way to delete the review.
  await o.goto(`/en/account/businesses/${b.id}/reviews`);
  await expect(o.getByText("Slow service and cold tea, sadly.")).toBeVisible();
  await expect(o.getByRole("button", { name: /delete/i })).toHaveCount(0);
  await o.getByRole("button", { name: "Reply" }).click();
  await o.getByRole("dialog").getByLabel("Your reply").fill("Sorry! We've fixed the kettle.");
  await o.getByRole("dialog").getByRole("button", { name: "Publish reply" }).click();
  await expect(o.getByText("Reply published.")).toBeVisible();
  const del = await o.request.delete(`/api/reviews/${reviewId}`, { headers: origin(o) });
  expect(del.status()).toBe(404);

  // Everyone sees the review, the reply and the rating; the share button copies the link.
  const ctx = await browser.newContext({ locale: "en-GB", permissions: ["clipboard-read", "clipboard-write"] });
  const g = await ctx.newPage();
  await g.goto(`/en/businesses/${b.slug}`);
  await expect(g.getByText("Slow service and cold tea, sadly.")).toBeVisible();
  await expect(g.getByText("Sorry! We've fixed the kettle.")).toBeVisible();
  await expect(g.locator(".hk-biz-intro .hk-rating")).toContainText("2.0");
  await g.evaluate(() => Object.defineProperty(navigator, "share", { value: undefined }));
  await g.getByRole("button", { name: "Share" }).click();
  await expect(g.getByText("Link copied.")).toBeVisible();
  // Business filters in English: offers and verification.
  await g.goto(`/en/search?kind=business&offers=true&q=${encodeURIComponent(`Caspian ${w.t}`)}`);
  await expect(g.getByRole("link", { name: new RegExp(`Caspian Cafe ${w.t}`) })).toBeVisible();
  await g.getByRole("button", { name: "Verified" }).click();
  await expect(g.getByRole("link", { name: new RegExp(`Caspian Cafe ${w.t}`) })).toHaveCount(0);
  await owner.ctx.close();
  await rv.ctx.close();
  await ctx.close();
});

test("claims: by a code sent to the listed phone, and with documents checked by an administrator", async ({ page, browser }) => {
  await signInAdmin(page);
  const phone = `+1416555${String(Number(w.t) % 10000).padStart(4, "0")}`;
  const cats = (await (await page.request.get("/api/directory/categories")).json()).items as { id: string; key: string }[];
  const category_ids = [cats.find((c) => c.key === w.catKey)!.id];
  const a = await api(page, "post", "/api/admin/directory/businesses", { name: `Ferdowsi Books ${w.t}`, phone, description_en: "Books.", category_ids, location: { city_id: w.city } });
  await api(page, "post", `/api/me/businesses/${a.id}/submit`, {});

  const c = await member(browser, "fa", "Claimant");
  const p = c.page;
  await p.goto(`/fa/businesses/${a.slug}`);
  const panel = p.locator(".hk-claim");
  await panel.getByRole("button", { name: "با کد پیامکی" }).click();
  await panel.getByText("این کسب‌وکار مال منه", { exact: false }).click();
  await panel.getByRole("button", { name: "کد رو بفرست" }).click();
  let code = "";
  await expect
    .poll(async () => {
      const rows = (await (await p.request.get(`/api/dev/sms?to=${encodeURIComponent(phone)}`)).json()) as { text: string }[];
      code = rows.at(-1)?.text.match(/\b(\d{6})\b/)?.[1] ?? "";
      return code;
    })
    .not.toBe("");
  await panel.getByLabel("کد ۶ رقمی").fill(code);
  await panel.getByRole("button", { name: "تأیید" }).click();
  await expect(p).toHaveURL(new RegExp(`/fa/account/businesses/${a.id}$`));
  await expect(p.getByText("تأیید شده").first()).toBeVisible();

  // Documents: a second listing, claimed with a private PDF, approved in the claims screen.
  const d = await api(page, "post", "/api/admin/directory/businesses", { name: `Hafez Tailor ${w.t}`, description_en: "Tailor.", category_ids, location: { city_id: w.city } });
  await api(page, "post", `/api/me/businesses/${d.id}/submit`, {});
  await p.goto(`/fa/businesses/${d.slug}`);
  await p.locator(".hk-claim").getByRole("button", { name: "با مدرک" }).click();
  await p.locator(".hk-claim").getByRole("button", { name: "افزودن مدرک" }).click();
  const picker = p.getByRole("dialog");
  await picker.locator('input[type="file"]').setInputFiles({ name: "licence.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF") });
  await expect(picker.getByText("licence.pdf")).toBeVisible();
  await picker.getByRole("button", { name: "همین‌ها رو استفاده کن" }).click();
  await p.locator(".hk-claim").getByText("این کسب‌وکار مال منه", { exact: false }).click();
  await p.locator(".hk-claim").getByRole("button", { name: "فرستادن درخواست" }).click();
  await expect(p.getByText("درخواستت رسید.", { exact: false })).toBeVisible();

  await page.goto("/en/admin/businesses/claims");
  const item = page.locator(".hk-panel", { hasText: `Hafez Tailor ${w.t}` });
  await expect(item.getByRole("link", { name: "licence.pdf" })).toBeVisible();
  await item.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText("Approved. The person is told.")).toBeVisible();
  await p.goto("/fa/account/businesses");
  await expect(p.getByRole("link", { name: new RegExp(`Hafez Tailor ${w.t}`) })).toBeVisible();
  await c.ctx.close();
});

test("team: an owner invites a manager and hands the business over", async ({ browser }) => {
  const owner = await member(browser, "en", "Boss");
  const o = owner.page;
  const b = await api(o, "post", "/api/me/businesses", { name: `Simorgh Garage ${w.t}`, location: { city_id: w.city } });
  const mgr = await member(browser, "en", "Helper");

  await o.goto(`/en/account/businesses/${b.id}/team`);
  await o.getByLabel("Email of the person to invite").fill(mgr.email);
  await o.getByRole("button", { name: "Invite" }).click();
  await expect(o.getByText("Invitation sent.")).toBeVisible();
  const rows = (await (await mgr.page.request.get(`/api/dev/outbox?to=${encodeURIComponent(mgr.email)}`)).json()) as { links: string[] }[];
  const link = rows.flatMap((r) => r.links).reverse().find((l) => l.includes("/business-invites/"))!;
  await mgr.page.goto(new URL(link).pathname);
  await mgr.page.getByRole("button", { name: "Accept and join" }).click();
  await expect(mgr.page).toHaveURL(new RegExp(`/en/account/businesses/${b.id}$`));
  await expect(mgr.page.getByText("Manager").first()).toBeVisible();

  // Transfer: the manager becomes the owner, the old owner stays as a manager.
  await o.goto(`/en/account/businesses/${b.id}/team`);
  await o.getByLabel("Email of the new owner's account").fill(mgr.email);
  await o.getByRole("button", { name: "Offer the business" }).click();
  await expect(o.getByText("Transfer offered.", { exact: false })).toBeVisible();
  const rows2 = (await (await mgr.page.request.get(`/api/dev/outbox?to=${encodeURIComponent(mgr.email)}`)).json()) as { links: string[] }[];
  const tlink = rows2.flatMap((r) => r.links).reverse().find((l) => l.includes("/business-transfers/"))!;
  await mgr.page.goto(new URL(tlink).pathname);
  await mgr.page.getByRole("button", { name: "Accept ownership" }).click();
  await expect(mgr.page).toHaveURL(new RegExp(`/en/account/businesses/${b.id}$`));
  await expect.poll(async () => (await (await o.request.get(`/api/me/businesses/${b.id}`)).json()).role).toBe("manager");
  await owner.ctx.close();
  await mgr.ctx.close();
});
