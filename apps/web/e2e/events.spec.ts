import { expect, test, type Browser, type Page } from "@playwright/test";

import { mailLink, signInAdmin, signUp, tag, unique } from "./helpers";

/* Phase 4: events and organizers in Persian and English, against the real API, worker and Redis. All data here is test
   data made by the spec itself. Times are in the test city's zone (America/Halifax), whatever the browser's. */

const CODE = "XF"; // ISO private-use code: never a real country
const TZ = "America/Halifax";

type World = { country: string; city: string; citySlug: string; catKey: string; catId: string; t: string; currency: string };

function origin(page: Page) {
  return { Origin: new URL(page.url()).origin };
}

async function api(page: Page, method: "post" | "put" | "patch" | "delete", path: string, data: object = {}, ok = [200, 201, 204]) {
  const r = await page.request[method](path, { data, headers: origin(page) });
  expect(ok, `${method} ${path}: ${r.status()} ${await r.text()}`).toContain(r.status());
  return r.status() === 204 ? null : r.json();
}

/** A date `days` from today, as an ISO day. */
function day(days: number): string {
  const d = new Date(Date.now() + days * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
}

/** Events on, with approval for new events and organizers; a city, a currency and (through the API) nothing else. */
async function world(admin: Page): Promise<World> {
  const t = tag();
  await api(admin, "put", "/api/admin/features/events", { enabled: true });
  await api(admin, "put", "/api/admin/settings", { values: { "events.event_pre_approval": true, "events.organizer_pre_approval": true } });
  const r = await admin.request.post("/api/admin/timezones", { data: { name: TZ }, headers: origin(admin) });
  expect([201, 409]).toContain(r.status());
  const countries = (await (await admin.request.get(`/api/admin/geo/countries?q=${CODE}`)).json()).items as { id: string; code: string }[];
  let country = countries.find((c) => c.code === CODE)?.id;
  if (!country) country = (await api(admin, "post", "/api/admin/geo/countries", { code: CODE, name_en: "Dirland", name_fa: "سرزمین راهنما", enabled: true })).id;
  const citySlug = `bandar-${t}`;
  const city = (await api(admin, "post", `/api/admin/geo/countries/${country}/cities`, { slug: citySlug, name_en: `Bandar ${t}`, name_fa: `بندر ${t}`, latitude: 44.65, longitude: -63.57, timezone: TZ })).id;
  const cur = await admin.request.post("/api/admin/currencies", { data: { code: "XTE", name_en: "Test currency", name_fa: "ارز آزمایشی", minor_units: 2 }, headers: origin(admin) });
  expect([201, 409]).toContain(cur.status());
  const currencies = (await (await admin.request.get("/api/currencies")).json()) as { id: string; code: string }[];
  return { country: country!, city, citySlug, catKey: `concerts-${t}`, catId: "", t, currency: currencies.find((c) => c.code === "XTE")!.id };
}

async function member(browser: Browser, locale: "fa" | "en", name: string) {
  const ctx = await browser.newContext({ locale: locale === "fa" ? "fa-IR" : "en-GB", timezoneId: "Asia/Tokyo" });
  const page = await ctx.newPage();
  const email = unique(name.toLowerCase().replace(/\W/g, ""));
  await signUp(page, locale, email, name);
  return { ctx, page, email };
}

/** Picks an ISO day in an open date picker, moving month by month. */
async function pickDay(page: Page, button: RegExp, iso: string) {
  await page.getByRole("button", { name: button }).click();
  const dialog = page.getByRole("dialog").last();
  for (let i = 0; i < 4 && !(await dialog.locator(`[data-day="${iso}"]`).isVisible()); i++) await dialog.locator("button[aria-label]").nth(1).click();
  await dialog.locator(`[data-day="${iso}"]`).click();
}

/** An organizer (published) and its event, made through the API, for the English tests. */
async function liveEvent(owner: Page, admin: Page, w: World, title: string, extra: object = {}) {
  const orgs = (await (await owner.request.get("/api/me/organizers")).json()).items as { id: string; status: string }[];
  let org = orgs[0];
  if (!org) {
    org = await api(owner, "post", "/api/me/organizers", { name: `Avaye ${w.t}`, description_en: "Persian music nights.", description_fa: "شب‌های موسیقی ایرانی." });
    await api(owner, "post", `/api/me/organizers/${org.id}/submit`);
    await api(admin, "post", `/api/admin/moderation/organizer/${org.id}/transition`, { status: "published" });
  }
  const e = await api(owner, "post", `/api/me/organizers/${org.id}/events`, {
    title,
    category_id: w.catId,
    city_id: w.city,
    starts_local: `${day(30)}T19:30`,
    ends_local: `${day(30)}T23:00`,
    venue_name: "Harbour Hall",
    address: "1 Water St",
    description_en: "Poetry, music and pomegranates.",
    description_fa: "شعر، موسیقی و انار.",
    ...extra,
  });
  await api(owner, "post", `/api/me/events/${e.id}/submit`);
  await api(admin, "post", `/api/admin/moderation/event/${e.id}/transition`, { status: "published" });
  return { org, e: (await (await owner.request.get(`/api/me/events/${e.id}`)).json()) as { id: string; slug: string; title: string } };
}

/** Opens a server-rendered page until `text` shows (the page is read fresh on each load), for up to 20 seconds; on
    failure the page's text goes into the report, since only the default page gets a snapshot. */
async function seeOnPage(page: Page, path: string, text: string) {
  try {
    await expect(async () => {
      await page.goto(path);
      await expect(page.getByText(text)).toBeVisible({ timeout: 2_000 });
    }).toPass({ timeout: 20_000 });
  } catch (err) {
    await test.info().attach("page", { body: (await page.locator("body").innerText()).slice(0, 4000), contentType: "text/plain" });
    console.log(`--- ${path}\n${(await page.locator("main, body").first().innerText()).slice(0, 2000)}`);
    throw err;
  }
}

test.describe.configure({ mode: "serial" });

// Leave the platform as the other specs expect it: events off again.
test.afterAll(async ({ browser }) => {
  const page = await (await browser.newContext()).newPage();
  await signInAdmin(page);
  await page.request.put("/api/admin/features/events", { data: { enabled: false }, headers: { Origin: new URL(page.url()).origin } });
  await page.context().close();
});

let w: World;

test("Persian: categories and an organizer, an event dated with the Solar Hijri picker, approved and found everywhere", async ({ page, browser }) => {
  await signInAdmin(page, "fa");
  w = await world(page);

  // An administrator creates a category in Persian.
  await page.goto("/fa/admin/events");
  await page.getByRole("button", { name: "دسته‌ی تازه", exact: true }).click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("نام فارسی").fill(`کنسرت ${w.t}`);
  await dlg.getByLabel("نام انگلیسی").fill(`Concerts ${w.t}`);
  await dlg.getByLabel("کلید نشانی").fill(w.catKey);
  await dlg.getByRole("button", { name: "ذخیره" }).click();
  await expect(page.getByText("دسته ذخیره شد.")).toBeVisible();
  const cats = (await (await page.request.get("/api/admin/events/categories")).json()).items as { id: string; key: string }[];
  w.catId = cats.find((c) => c.key === w.catKey)!.id;
  // A seasonal collection whose rule takes this category.
  await api(page, "post", "/api/admin/events/collections", { slug: `yalda-${w.t}`, name_en: `Yalda ${w.t}`, name_fa: `یلدا ${w.t}`, category_ids: [w.catId] });

  // A member creates an organizer profile in Persian; a moderator approves it.
  const m = await member(browser, "fa", "Organizer");
  const p = m.page;
  await p.goto("/fa/account/organizers/new");
  await p.getByLabel("اسم برگزارکننده").fill(`آوای مهر ${w.t}`);
  await p.getByLabel("توضیح (فارسی)").fill("شب‌های موسیقی و شعر ایرانی.");
  await p.getByLabel("توضیح (انگلیسی)").fill("Persian music and poetry nights.");
  await p.getByRole("button", { name: "ساختن به‌عنوان پیش‌نویس" }).click();
  await expect(p).toHaveURL(/\/fa\/account\/organizers\/[0-9a-f-]+$/);
  const orgId = p.url().split("/").pop()!;
  await p.getByRole("button", { name: "فرستادن برای بررسی" }).click();
  await expect(p.getByText("یه ناظر داره این صفحه رو بررسی می‌کنه.", { exact: false })).toBeVisible();
  await page.goto("/fa/admin/moderation?type=organizer");
  await page.getByRole("article", { name: `آوای مهر ${w.t}` }).getByRole("button", { name: "تأیید کن" }).click();
  await expect.poll(async () => (await (await p.request.get(`/api/me/organizers/${orgId}`)).json()).status).toBe("published");

  // The organizer creates an event: the start date comes from the Solar Hijri picker, the time is the city's.
  await p.goto(`/fa/account/events/new?organizer=${orgId}`);
  await p.getByLabel("عنوان رویداد").fill(`Shab-e Yalda ${w.t}`);
  await p.getByLabel("عنوان با خط دیگه").fill(`شب یلدا ${w.t}`);
  await p.getByLabel("دسته", { exact: true }).selectOption({ label: `کنسرت ${w.t}` });
  await p.getByLabel("کشور").selectOption({ label: "سرزمین راهنما" });
  await p.getByLabel("شهر", { exact: true }).selectOption({ label: `بندر ${w.t}` });
  const iso = day(40);
  await p.getByRole("button", { name: /^شروع/ }).click();
  const picker = p.getByRole("dialog");
  // The calendar is Solar Hijri with Persian digits and the week starting on Saturday.
  await expect(picker.getByRole("columnheader").first()).toHaveAttribute("aria-label", "شنبه");
  await p.keyboard.press("Escape");
  await pickDay(p, /^شروع/, iso);
  await p.getByLabel("ساعت").first().fill("19:30");
  await p.getByLabel("اسم سالن یا مکان").fill("Harbour Hall");
  await p.getByLabel("توضیح (فارسی)").fill("شعر حافظ، موسیقی زنده و انار.");
  await p.getByRole("button", { name: "ساختن پیش‌نویس" }).click();
  await expect(p).toHaveURL(/\/fa\/account\/events\/[0-9a-f-]+$/);
  const eventId = p.url().split("/").pop()!;
  const draft = await (await p.request.get(`/api/me/events/${eventId}`)).json();
  expect(draft.starts_local).toBe(`${iso}T19:30`);
  expect(draft.timezone).toBe(TZ);

  // Sent for review, then approved by a moderator.
  await p.getByRole("button", { name: "فرستادن برای بررسی" }).click();
  await expect(p.getByText("یه ناظر داره این رویداد رو بررسی می‌کنه.")).toBeVisible();
  const guest = await (await browser.newContext({ locale: "fa-IR", timezoneId: "Asia/Tokyo" })).newPage();
  await guest.goto(`/fa/events/${draft.slug}`);
  await expect(guest.getByRole("heading", { level: 1 })).not.toHaveText(`Shab-e Yalda ${w.t}`);
  await page.goto("/fa/admin/moderation?type=event");
  await page.getByRole("article", { name: `Shab-e Yalda ${w.t}` }).getByRole("button", { name: "تأیید کن" }).click();
  await expect.poll(async () => (await (await p.request.get(`/api/me/events/${eventId}`)).json()).status).toBe("published");

  // The event page, right to left: Solar Hijri with the Gregorian date beside it, at 19:30 in the city's time even
  // for a visitor in Tokyo.
  await guest.goto(`/fa/events/${draft.slug}`);
  await expect(guest.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(guest.getByRole("heading", { level: 1, name: `Shab-e Yalda ${w.t}` })).toBeVisible();
  const jalali = new Intl.DateTimeFormat("fa-IR-u-ca-persian", { day: "numeric", month: "long", timeZone: "UTC" }).format(new Date(`${iso}T12:00:00Z`));
  const facts = guest.locator(".hk-event-facts");
  await expect(facts).toContainText(jalali);
  await expect(facts).toContainText(new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }).format(new Date(`${iso}T12:00:00Z`)));
  await expect(facts).toContainText("۱۹:۳۰");
  await expect(facts).toContainText(TZ);
  await expect(guest.getByRole("link", { name: `آوای مهر ${w.t}` })).toBeVisible();

  // Found in Persian search by its Persian title, with the category and free/paid filters.
  await guest.goto(`/fa/search?kind=event&q=${encodeURIComponent(`شب یلدا ${w.t}`)}`);
  const hit = guest.getByRole("link", { name: new RegExp(`Shab-e Yalda ${w.t}`) });
  await expect(hit).toBeVisible();
  await guest.getByLabel("دسته", { exact: true }).selectOption({ label: `کنسرت ${w.t}` });
  await expect(guest).toHaveURL(new RegExp(`category=${w.catKey}`));
  await expect(hit).toBeVisible();
  await guest.getByRole("button", { name: "رایگان" }).click();
  await expect(guest).toHaveURL(/price=free/);
  await expect(hit).toHaveCount(0);

  // On the city's events page, the calendar (its Solar Hijri month) and the collection.
  await guest.goto(`/fa/places/${CODE.toLowerCase()}/${w.citySlug}/events`);
  await expect(guest.getByRole("link", { name: new RegExp(`Shab-e Yalda ${w.t}`) })).toBeVisible();
  // The address holds a Gregorian day; Persian opens the Solar Hijri month that contains it.
  await guest.goto(`/fa/events/calendar?country=${CODE}&city=${w.city}&month=${iso}`);
  await expect(guest.getByRole("heading", { level: 2, name: new RegExp(new Intl.DateTimeFormat("fa-IR-u-ca-persian", { month: "long", timeZone: "UTC" }).format(new Date(`${iso}T12:00:00Z`))) })).toBeVisible();
  await expect(guest.locator(".hk-cal-ev", { hasText: `Shab-e Yalda ${w.t}` })).toBeVisible();
  await guest.goto(`/fa/events/collections/yalda-${w.t}`);
  await expect(guest.getByRole("heading", { level: 1, name: `یلدا ${w.t}` })).toBeVisible();
  await expect(guest.getByRole("link", { name: new RegExp(`Shab-e Yalda ${w.t}`) })).toBeVisible();
  await m.ctx.close();
});

test("English: saving needs an account; followers and savers are told; cancel, reschedule and duplicate show their status", async ({ page, browser }) => {
  await signInAdmin(page);
  const owner = await member(browser, "en", "Owner");
  const o = owner.page;
  const { org, e } = await liveEvent(o, page, w, `Nowruz Gala ${w.t}`, {
    is_free: false,
  });
  await api(o, "put", `/api/me/events/${e.id}/prices`, { is_free: false, items: [{ label_en: "General", label_fa: "عمومی", amount: "45.00", currency_id: w.currency }] });
  await api(o, "put", `/api/me/events/${e.id}/links`, { items: [{ label_en: "Buy on our site", url: "https://tickets.example.com/gala" }] });

  // A guest sees the prices as the organizer entered them; Save sends them to sign in.
  const guestCtx = await browser.newContext({ locale: "en-GB" });
  const guest = await guestCtx.newPage();
  await guest.goto(`/en/events/${e.slug}`);
  await expect(guest.getByRole("heading", { level: 1, name: `Nowruz Gala ${w.t}` })).toBeVisible();
  await expect(guest.getByText("Prices as the organizer set them.")).toBeVisible();
  await expect(guest.getByText("Buying tickets on Hamkhuneh")).toBeVisible();
  await expect(guest.getByText("Coming soon").first()).toBeVisible();
  await expect(guest.getByRole("link", { name: "Save" })).toHaveAttribute("href", /\/en\/sign-in\?next=/);
  // A ticket link click is counted for the organizer.
  const popup = guest.waitForEvent("popup");
  await guest.getByRole("link", { name: "Buy on our site" }).click();
  await (await popup).close();
  await expect.poll(async () => (await (await o.request.get(`/api/me/events/${e.id}/stats`)).json()).totals.ticket_clicks).toBe(1);

  // A member saves the event and follows the organizer.
  const fan = await member(browser, "en", "Fan");
  await fan.page.goto(`/en/events/${e.slug}`);
  await fan.page.getByRole("button", { name: "Save" }).click();
  await expect(fan.page.getByText("Saved. We'll tell you if the date changes.")).toBeVisible();
  await fan.page.getByRole("button", { name: "Follow" }).click();
  await expect(fan.page.getByRole("button", { name: "Following" })).toBeVisible();
  await fan.page.goto("/en/account/saved-events");
  await expect(fan.page.getByRole("link", { name: new RegExp(`Nowruz Gala ${w.t}`) })).toBeVisible();

  // A new event by the followed organizer reaches the follower (in the app and by email).
  await liveEvent(o, page, w, `Spring Concert ${w.t}`);
  await mailLink(fan.page.request, fan.email, "/events/");
  await fan.page.goto("/en/account/notifications");
  await expect(fan.page.getByText(`New event from Avaye ${w.t}`)).toBeVisible();

  // The organizer cancels the saved event from the editor; its page says so, and the saver is told.
  await o.goto(`/en/account/events/${e.id}/schedule`);
  await o.getByRole("button", { name: "Cancel event" }).click();
  const cancel = o.getByRole("dialog");
  await cancel.getByLabel("Note (English)").fill("The hall is closed.");
  await cancel.getByRole("button", { name: "Cancel event" }).click();
  await expect(o.getByText("Marked as cancelled.")).toBeVisible();
  await seeOnPage(guest, `/en/events/${e.slug}`, "This event is cancelled.");
  await expect(guest.getByText("The hall is closed.")).toBeVisible();
  await expect.poll(async () => ((await (await fan.page.request.get("/api/me/notifications")).json()).items as { kind: string }[]).map((n) => n.kind)).toContain("event.saved_changed");

  // Back on, then a new date: the page shows the new date with the earlier one.
  await o.getByRole("button", { name: "Back on" }).click();
  await o.getByRole("dialog").getByRole("button", { name: "Back on" }).click();
  await expect(o.getByText("The event is back on.")).toBeVisible();
  await o.getByRole("button", { name: "Reschedule" }).click();
  const re = o.getByRole("dialog");
  await pickDay(o, /^New start/, day(45));
  await re.getByLabel("Time").first().fill("20:00");
  await re.getByRole("button", { name: "Reschedule" }).click();
  await expect(o.getByText("New date saved.", { exact: false })).toBeVisible();
  await seeOnPage(guest, `/en/events/${e.slug}`, "This event has a new date.");
  await expect(guest.getByText("It was planned for", { exact: false })).toBeVisible();

  // Weekly recurrence creates further dates in a series.
  await o.getByRole("button", { name: "Weekly" }).click();
  await o.getByLabel("Number of dates (with this one)").fill("3");
  await o.getByRole("button", { name: "Create the dates" }).click();
  await expect(o.getByText("2 dates created.")).toBeVisible();
  await expect(o.getByRole("heading", { name: "Dates in this series" })).toBeVisible();

  // Duplicate makes a new draft.
  await o.getByRole("button", { name: "Duplicate" }).click();
  await o.getByRole("dialog").getByRole("button", { name: "Duplicate" }).click();
  await expect(o).toHaveURL(/\/en\/account\/events\/[0-9a-f-]+$/);
  expect(o.url()).not.toContain(e.id);
  await expect(o.getByText("Draft").first()).toBeVisible();

  // Promotion: events are promoted one by one; native ticketing is honest about not being available.
  await o.goto(`/en/account/organizers/${org.id}/promotion`);
  await expect(o.getByText("Each event is promoted from its own Promotion tab.", { exact: false })).toBeVisible();
  await expect(o.getByRole("heading", { name: "Selling tickets on Hamkhuneh" })).toBeVisible();
  await owner.ctx.close();
  await fan.ctx.close();
  await guestCtx.close();
});

test("team and verification: a manager joins; documents and a phone code go to a reviewer who verifies", async ({ page, browser }) => {
  await signInAdmin(page);
  const owner = await member(browser, "en", "Owner");
  const o = owner.page;
  const { org } = await liveEvent(o, page, w, `Workshop ${w.t}`);

  // Invite a manager, who accepts from the email.
  const mgr = await member(browser, "en", "Manager");
  await o.goto(`/en/account/organizers/${org.id}/team`);
  await o.getByLabel("Email of the person to invite").fill(mgr.email);
  await o.getByRole("button", { name: "Invite" }).click();
  await expect(o.getByText("Invitation sent", { exact: false })).toBeVisible();
  await mgr.page.goto(await mailLink(mgr.page.request, mgr.email, "/organizer-invites/"));
  await mgr.page.getByRole("button", { name: "Accept and join" }).click();
  await expect(mgr.page).toHaveURL(new RegExp(`/en/account/organizers/${org.id}$`));
  // A manager can't open verification.
  await mgr.page.goto(`/en/account/organizers/${org.id}/verification`);
  await expect(mgr.page.getByText("Only the owner", { exact: false })).toBeVisible();

  // The owner sends a document and confirms the phone with the texted code.
  await o.request.post("/api/media", {
    multipart: { file: { name: "registration.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF") } },
    headers: origin(o),
  });
  await o.goto(`/en/account/organizers/${org.id}/verification`);
  await o.getByRole("button", { name: "Add documents" }).click();
  const pick = o.getByRole("dialog");
  await pick.getByRole("button", { name: /registration/ }).click();
  await pick.getByRole("button", { name: /Use/ }).click();
  // A number of this run only: the development outbox keeps earlier runs' messages.
  const phone = `+1902555${w.t.slice(-4).padStart(4, "0")}`;
  await o.getByLabel("Phone").fill(phone);
  await o.getByRole("button", { name: "Send code" }).click();
  let code = "";
  await expect
    .poll(async () => {
      const rows = (await (await o.request.get("/api/dev/sms")).json()) as { to: string; text: string }[];
      code = rows.reverse().find((r) => r.to === phone)?.text.match(/\b(\d{6})\b/)?.[1] ?? "";
      return code;
    })
    .not.toBe("");
  await o.getByLabel("6-digit code").fill(code);
  await o.getByRole("button", { name: "Confirm" }).click();
  await expect(o.getByText("Phone confirmed").first()).toBeVisible();
  await o.getByRole("button", { name: "Ask for verification" }).click();
  await expect(o.getByText("Request sent", { exact: false }).or(o.getByText("with a reviewer", { exact: false }))).toBeVisible();

  // The reviewer sees the phone was confirmed, and approves.
  await page.goto("/en/admin/events/verification");
  const card = page.locator("section.hk-panel", { hasText: `Avaye ${w.t}` });
  await expect(card.getByText("Phone confirmed by code")).toBeVisible();
  await card.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText("The organizer is verified.")).toBeVisible();
  const slug = (await (await o.request.get(`/api/me/organizers/${org.id}`)).json()).slug;
  const guest = await (await browser.newContext({ locale: "en-GB" })).newPage();
  await guest.goto(`/en/organizers/${slug}`);
  await expect(guest.getByText("Verified").first()).toBeVisible();
  await expect(guest.getByRole("heading", { name: "Upcoming events" })).toBeVisible();
  await owner.ctx.close();
  await mgr.ctx.close();
});
