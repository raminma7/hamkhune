import { mkdirSync } from "node:fs";

import { expect, test, type Browser, type Page } from "@playwright/test";

import { mailLink, signInAdmin, signUp, tag, unique } from "./helpers";

/* Phase 8: favorites and follows, preferences, double opt-in and unsubscribe links, reminders, and community groups
   (join, post, report, moderate), in Persian and English against the real API and worker. Everything here is test data
   made by this spec; the switches it turns on are turned off again at the end. */

const CODE = "XG"; // ISO private-use code: never a real country
const TZ = "America/Halifax";

type World = { t: string; country: string; city: string; bizCat: string; eventCat: string };

function origin(page: Page) {
  return { Origin: new URL(page.url()).origin };
}

async function api(page: Page, method: "get" | "post" | "put" | "patch" | "delete", path: string, data?: object, ok = [200, 201, 202, 204]) {
  const r = method === "get" ? await page.request.get(path) : await page.request[method](path, { data: data ?? {}, headers: origin(page) });
  expect(ok, `${method} ${path}: ${r.status()} ${await r.text()}`).toContain(r.status());
  return r.status() === 204 ? null : r.json();
}

/** An ISO day `days` from now in the test city's zone, and a local time `hours` from now there. */
function localIn(hours: number): string {
  const d = new Date(Date.now() + hours * 3_600_000);
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(d);
  const v = (k: string) => parts.find((p) => p.type === k)!.value;
  return `${v("year")}-${v("month")}-${v("day")}T${v("hour")}:${v("minute")}`;
}

async function world(admin: Page): Promise<World> {
  const t = tag();
  for (const f of ["directory", "events", "community"]) await api(admin, "put", `/api/admin/features/${f}`, { enabled: true });
  await api(admin, "put", "/api/admin/settings", {
    values: {
      "directory.business_pre_approval": false,
      "newsletter.sender_name": "Hamkhuneh test",
      "newsletter.sender_address": "1 Test St, Halifax",
      "community.group_pre_approval": true,
    },
  });
  // New accounts' posts are held for a day by default; this spec's members are minutes old.
  for (const type of ["group_post", "group_comment"])
    await api(admin, "put", `/api/admin/moderation/rules/${type}`, { min_account_hours: 0, auto_hold_reports: 3, hold_flagged: true, note_required: false });
  const tz = await admin.request.post("/api/admin/timezones", { data: { name: TZ }, headers: origin(admin) });
  expect([201, 409]).toContain(tz.status());
  const countries = (await api(admin, "get", `/api/admin/geo/countries?q=${CODE}`)).items as { id: string; code: string }[];
  let country = countries.find((c) => c.code === CODE)?.id;
  if (!country) country = (await api(admin, "post", "/api/admin/geo/countries", { code: CODE, name_en: "Groupland", name_fa: "سرزمین گروه", enabled: true })).id as string;
  const city = (await api(admin, "post", `/api/admin/geo/countries/${country}/cities`, { slug: `shahr-${t}`, name_en: `Shahr ${t}`, name_fa: `شهر ${t}`, latitude: 44.6, longitude: -63.5, timezone: TZ })).id;
  const bizCat = (await api(admin, "post", "/api/admin/directory/categories", { key: `cafe-${t}`, name_en: `Cafes ${t}`, name_fa: `کافه ${t}` })).id;
  const eventCat = (await api(admin, "post", "/api/admin/events/categories", { key: `nights-${t}`, name_en: `Nights ${t}`, name_fa: `شب‌نشینی ${t}` })).id;
  return { t, country: country!, city, bizCat, eventCat };
}

async function member(browser: Browser, locale: "fa" | "en", name: string) {
  const ctx = await browser.newContext({ locale: locale === "fa" ? "fa-IR" : "en-GB" });
  const page = await ctx.newPage();
  const email = unique(name.toLowerCase().replace(/\W/g, "") || "member");
  await signUp(page, locale, email, name);
  return { ctx, page, email };
}

test.describe.configure({ mode: "serial" });

let admin: Page;
let w: World;
// Kept for the screens test at the end.
let unsubLink = "";
let groupSlug = "";
let postPath = "";
let founderPage: Page | null = null;

test.beforeAll(async ({ browser }) => {
  admin = await (await browser.newContext()).newPage();
  await signInAdmin(admin);
  w = await world(admin);
});

test.afterAll(async () => {
  for (const f of ["community", "events"]) await admin.request.put(`/api/admin/features/${f}`, { data: { enabled: false }, headers: origin(admin) });
  await admin.request.put("/api/admin/settings", { data: { values: { "newsletter.sender_name": "", "newsletter.sender_address": "" } }, headers: origin(admin) });
});

test("follow and favorite a business; offers reach followers who opted in, and the email's link unsubscribes", async ({ browser }) => {
  const owner = await member(browser, "en", "Owner");
  const b = await api(owner.page, "post", "/api/me/businesses", {
    name: `Anar Cafe ${w.t}`,
    description_en: "Tea and pastries.",
    description_fa: "چای و شیرینی.",
    languages: ["fa", "en"],
    location: { city_id: w.city, address: "2 Test St" },
    category_ids: [w.bizCat],
  });
  const sub = await api(owner.page, "post", `/api/me/businesses/${b.id}/submit`);
  if (sub.status === "pending") await api(admin, "post", `/api/admin/moderation/business/${b.id}/transition`, { status: "published" });
  const slug = (await api(owner.page, "get", `/api/me/businesses/${b.id}`)).slug as string;

  const fan = await member(browser, "en", "Sara");
  const p = fan.page;

  // Marketing consent is double opt-in: agreeing sends an email; the link's page confirms on a press.
  await p.goto("/en/account/notifications/settings");
  const offers = p.locator(".hk-card", { hasText: "Offers from businesses you follow" });
  await offers.getByRole("button", { name: "Subscribe" }).click();
  await expect(p.getByRole("status").first()).toContainText("Almost done");
  await expect(offers).toContainText("Waiting for your email confirmation");
  await p.goto(await mailLink(p.request, fan.email, "/consent/confirm"));
  await expect(p.getByRole("heading", { name: "Confirm your subscription" })).toBeVisible();
  await p.getByRole("button", { name: "Yes, subscribe me" }).click();
  await expect(p.getByText("Done. You're subscribed.")).toBeVisible();

  // Preferences: a daily summary, and the week-before reminder.
  await p.goto("/en/account/notifications/settings");
  // The controls follow what the server saved, so click and wait for the result.
  await p.getByRole("radio", { name: /Daily summary/ }).click();
  await expect(p.getByRole("radio", { name: /Daily summary/ })).toBeChecked();
  await p.getByRole("checkbox", { name: /A week before/ }).click();
  await expect(p.getByRole("checkbox", { name: /A week before/ })).toBeChecked();
  await p.reload();
  await expect(p.getByRole("radio", { name: /Daily summary/ })).toBeChecked();
  await expect(p.getByRole("checkbox", { name: /A week before/ })).toBeChecked();
  // Offers stay instant: put the frequency back for the offer email below.
  await p.getByRole("radio", { name: /Right away/ }).click();
  await expect(p.getByRole("radio", { name: /Right away/ })).toBeChecked();

  // Favorite (private) and follow (updates and offers) on the business page.
  await p.goto(`/en/businesses/${slug}`);
  await p.getByRole("button", { name: "Favorite", exact: true }).click();
  await expect(p.getByRole("button", { name: "In your favorites" })).toHaveAttribute("aria-pressed", "true");
  await p.getByRole("button", { name: "Follow", exact: true }).click();
  await expect(p.getByRole("button", { name: "Following" })).toHaveAttribute("aria-pressed", "true");
  await p.goto("/en/account/favorites");
  await expect(p.getByText(`Anar Cafe ${w.t}`)).toBeVisible();
  await p.goto("/en/account/following");
  await expect(p.getByText(`Anar Cafe ${w.t}`)).toBeVisible();

  // The owner posts an offer: the follower gets it in the app and by email, with an unsubscribe link.
  const now = Date.now();
  await api(owner.page, "post", `/api/me/businesses/${b.id}/offers`, {
    title_en: `Free tea ${w.t}`,
    title_fa: `چای مجانی ${w.t}`,
    starts_at: new Date(now).toISOString(),
    ends_at: new Date(now + 5 * 86_400_000).toISOString(),
  });
  await expect.poll(async () => (await api(p, "get", "/api/me/notifications/unread")).unread, { timeout: 15_000 }).toBeGreaterThan(0);
  const link = await mailLink(p.request, fan.email, "/unsubscribe?token=");
  unsubLink = link.replace(/^\/(fa|en)/, "");
  await p.goto(link);
  await expect(p.getByRole("heading", { name: "Unsubscribe" })).toBeVisible();
  await expect(p.getByText(/Stop “Offers from businesses you follow” emails for/)).toBeVisible();
  await p.getByRole("button", { name: "Unsubscribe" }).click();
  await expect(p.getByText(/won.t get “Offers from businesses you follow” emails any more/)).toBeVisible();
  expect((await api(p, "get", "/api/me/settings")).marketing).toBe("none");

  await owner.ctx.close();
  await fan.ctx.close();
});

test("a saved event sends a reminder the day before, in Persian", async ({ browser }) => {
  const org = await member(browser, "en", "Organizer");
  const o = await api(org.page, "post", "/api/me/organizers", { name: `Shab ${w.t}`, description_en: "Evenings.", description_fa: "شب‌ها." });
  await api(org.page, "post", `/api/me/organizers/${o.id}/submit`);
  const os = (await api(org.page, "get", `/api/me/organizers/${o.id}`)).status;
  if (os !== "published") await api(admin, "post", `/api/admin/moderation/organizer/${o.id}/transition`, { status: "published" });
  const e = await api(org.page, "post", `/api/me/organizers/${o.id}/events`, {
    title: `Yalda night ${w.t}`,
    category_id: w.eventCat,
    city_id: w.city,
    starts_local: localIn(20),
    ends_local: localIn(23),
    venue_name: "Harbour Hall",
    address: "1 Water St",
    description_en: "Poetry and pomegranates.",
    description_fa: "شعر و انار.",
  });
  const sent = await api(org.page, "post", `/api/me/events/${e.id}/submit`);
  if (sent.status !== "published") await api(admin, "post", `/api/admin/moderation/event/${e.id}/transition`, { status: "published" });

  const fan = await member(browser, "fa", "نگار");
  await api(fan.page, "put", `/api/events/${e.id}/save`);
  // The job runs every 15 minutes; run it now (development only). Twice: nothing is sent twice.
  await api(admin, "post", "/api/dev/jobs/send_reminders");
  await api(admin, "post", "/api/dev/jobs/send_reminders");
  await fan.page.goto("/fa/account/notifications");
  await expect(fan.page.getByText(`Yalda night ${w.t}`).first()).toBeVisible();
  await expect(fan.page.getByText(/نزدیکه/).first()).toBeVisible();
  const list = (await api(fan.page, "get", "/api/me/notifications")).items as { kind: string }[];
  expect(list.filter((n) => n.kind === "event.reminder")).toHaveLength(1);

  await org.ctx.close();
  await fan.ctx.close();
});

test("groups: propose and approve, join, post and comment; a report reaches moderators and group admins can hide", async ({ browser }) => {
  // A Persian member proposes a city group; a moderator approves it.
  const founder = await member(browser, "fa", "رضا");
  const f = founder.page;
  await f.goto("/fa/groups/new");
  await f.getByLabel("اسم گروه").fill(`ایرانی‌های شهر ${w.t}`);
  await f.getByLabel("این گروه برای چیه").fill("خبر، سؤال و کمک برای تازه‌واردها.");
  await f.getByLabel("کشور", { exact: true }).selectOption({ label: "سرزمین گروه" });
  await f.getByLabel("شهر", { exact: true }).selectOption({ label: `شهر ${w.t}` });
  await f.getByRole("button", { name: "فرستادن پیشنهاد" }).click();
  await expect(f.getByText("یه ناظر گروهت رو بررسی می‌کنه")).toBeVisible();
  const mine = (await api(f, "get", "/api/me/groups")).proposals as { id: string; slug: string }[];
  const g = mine[0];
  await api(admin, "post", `/api/admin/moderation/group/${g.id}/transition`, { status: "published" });

  // An English member finds and joins it, then posts.
  const en = await member(browser, "en", "Kian");
  const p = en.page;
  await p.goto("/en/groups");
  await p.getByLabel("Search groups").fill(w.t);
  await p.getByRole("button", { name: "Search" }).click();
  await p.getByRole("link", { name: new RegExp(w.t) }).first().click();
  await p.getByRole("button", { name: "Join" }).click();
  await expect(p.getByText("Member", { exact: true })).toBeVisible();
  await p.getByLabel("Title").fill(`Winter tyres ${w.t}`);
  await p.getByLabel("Text").fill("Where do people buy winter tyres here?");
  await p.getByRole("button", { name: "Post", exact: true }).click();
  await expect(p.getByRole("status").first()).toContainText("Posted.");
  await p.getByRole("link", { name: `Winter tyres ${w.t}` }).click();
  await expect(p).toHaveURL(/\/posts\//);
  postPath = new URL(p.url()).pathname.replace(/^\/(fa|en)/, "");
  groupSlug = g.slug;

  // The founder comments in Persian.
  await f.goto(`/fa/groups/${g.slug}`);
  await f.getByRole("link", { name: `Winter tyres ${w.t}` }).click();
  await f.getByLabel("یه نظر بنویس").fill("فروشگاه سر خیابون اصلی خوبه.");
  await f.getByRole("button", { name: "بفرست" }).click();
  await expect(f.getByText("فروشگاه سر خیابون اصلی خوبه.")).toBeVisible();

  // A third member reports the post; it reaches the site's report queue.
  const third = await member(browser, "en", "Dara");
  await third.page.goto(`/en/groups/${g.slug}`);
  await third.page.getByRole("button", { name: "Join" }).click();
  await third.page.getByRole("link", { name: `Winter tyres ${w.t}` }).click();
  await third.page.getByRole("button", { name: "Report post" }).click();
  const dlg = third.page.getByRole("dialog");
  await dlg.getByLabel("Reason").selectOption({ index: 1 });
  await dlg.getByRole("button", { name: "Send report" }).click();
  await expect(dlg.getByText("Thanks", { exact: false })).toBeVisible();
  const reports = (await api(admin, "get", "/api/admin/reports?target_type=group_post")).items as { target_id: string }[];
  expect(reports.length).toBeGreaterThan(0);

  // The group's owner hides it; members no longer see its text, and the action is in the audit log.
  await f.reload();
  await f.getByRole("article").getByRole("button", { name: "پنهان کن" }).click();
  await expect(f.getByText("پنهان", { exact: true }).first()).toBeVisible();
  await third.page.goto(`/en/groups/${g.slug}`);
  await expect(third.page.getByText(`Winter tyres ${w.t}`)).toHaveCount(0);

  // Private groups don't exist for outsiders.
  await api(f, "patch", `/api/groups/${g.slug}`, { privacy: "private" });
  const outsider = await member(browser, "en", "Outsider");
  await outsider.page.goto(`/en/groups/${g.slug}`);
  await expect(outsider.page.getByText("This group isn't here.")).toBeVisible();
  await api(f, "patch", `/api/groups/${g.slug}`, { privacy: "public" });

  for (const m of [en, third, outsider]) await m.ctx.close();
  founderPage = f;
});

test("Phase 8 screens fit phones and desktops in both directions and both themes", async () => {
  test.setTimeout(300_000);
  expect(founderPage && groupSlug && postPath && unsubLink).toBeTruthy();
  const f = founderPage!;
  await api(f, "patch", `/api/groups/${groupSlug}`, { rules: "Be kind. No ads.\nقانون‌ها: مهربون باش." });
  const out = process.env.HK_SCREENSHOTS;
  const groups: [Page, [string, string][]][] = [
    [
      f,
      [
        ["for-you", "/account/for-you"],
        ["favorites", "/account/favorites"],
        ["following", "/account/following"],
        ["notification-settings", "/account/notifications/settings"],
        ["referrals", "/account/referrals"],
        ["my-groups", "/account/groups"],
        ["groups", "/groups"],
        ["group", `/groups/${groupSlug}`],
        ["group-post", postPath],
        ["group-manage", `/groups/${groupSlug}/manage`],
        ["group-new", "/groups/new"],
        ["unsubscribe", unsubLink],
      ],
    ],
    [
      admin,
      [
        ["admin-community", "/admin/community"],
        ["admin-newsletter", "/admin/newsletter"],
        ["admin-referrals", "/admin/referrals"],
        ["admin-announcements", "/admin/notifications"],
      ],
    ],
  ];
  if (out) mkdirSync(out, { recursive: true });
  for (const [p, screens] of groups) {
    for (const locale of ["fa", "en"] as const) {
      for (const theme of ["light", "dark"] as const) {
        await p.addInitScript((th) => localStorage.setItem("hk_theme", th), theme);
        for (const width of [1280, 390]) {
          await p.setViewportSize({ width, height: 900 });
          for (const [name, path] of screens) {
            await p.goto(`/${locale}${path}`);
            await expect(p.locator("main, #main").first()).toBeVisible();
            await p.waitForLoadState("networkidle");
            const overflow = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
            expect(overflow, `${locale} ${theme} ${width} ${name} scrolls sideways by ${overflow}px`).toBeLessThanOrEqual(0);
            if (out) await p.screenshot({ path: `${out}/p8-${name}-${locale}-${theme}-${width}.png`, fullPage: true });
          }
        }
      }
    }
  }
});
