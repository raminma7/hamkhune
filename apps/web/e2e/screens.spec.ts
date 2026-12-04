import { mkdirSync } from "node:fs";

import { expect, test, type Page } from "@playwright/test";

import { lastCode, mailCode, signInAdmin, signUp, tag, unique } from "./helpers";

/* Phase 4, 6 and 7 screens in Persian and English, Rooz and Shab, at desktop and phone width: none may scroll sideways. With
   HK_SCREENSHOTS=<folder> the screens are also saved there for a person to look at. Test data only. */

const OUT = process.env.HK_SCREENSHOTS;
const TZ = "America/Halifax";

function origin(page: Page) {
  return { Origin: new URL(page.url()).origin };
}

async function api(page: Page, method: "post" | "put", path: string, data: object = {}) {
  const r = await page.request[method](path, { data, headers: origin(page) });
  expect([200, 201, 202, 204], `${method} ${path}: ${r.status()} ${await r.text()}`).toContain(r.status());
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

test("commerce screens fit phones and desktops in both directions and both themes", async ({ page, browser }) => {
  test.setTimeout(300_000);
  await signInAdmin(page);
  const t = tag();
  const made = { plan: "", pkg: "" };
  try {
    await api(page, "put", "/api/admin/features/directory", { enabled: true });
    const countries = (await (await page.request.get("/api/admin/geo/countries?q=XF")).json()).items as { id: string; code: string }[];
    const country = countries.find((c) => c.code === "XF")?.id ?? (await api(page, "post", "/api/admin/geo/countries", { code: "XF", name_en: "Dirland", name_fa: "سرزمین راهنما", enabled: true })).id;
    await page.request.post("/api/admin/timezones", { data: { name: TZ }, headers: origin(page) });
    const city = await api(page, "post", `/api/admin/geo/countries/${country}/cities`, { slug: `bazar-${t}`, name_en: `Bazar ${t}`, name_fa: `بازار ${t}`, latitude: 44.6, longitude: -63.6, timezone: TZ });
    const cat = await api(page, "post", "/api/admin/directory/categories", { key: `bakery-${t}`, name_en: `Bakeries ${t}`, name_fa: `نانوایی ${t}` });
    await page.request.post("/api/admin/currencies", { data: { code: "XHS", name_en: "Test currency", name_fa: "ارز آزمایشی", minor_units: 2, enabled: true }, headers: origin(page) });
    const cur = ((await (await page.request.get("/api/admin/currencies")).json()) as { id: string; code: string }[]).find((c) => c.code === "XHS")!;
    await page.request.patch(`/api/admin/currencies/${cur.id}`, { data: { enabled: true }, headers: origin(page) });
    // Test offers only: a plan with a monthly and a yearly test price, a home-page package with a test price.
    const plan = await api(page, "post", "/api/admin/billing/plans", {
      key: `screens-${t}`,
      name_en: `Growth ${t}`,
      name_fa: `رشد ${t}`,
      description_en: "More photos and longer statistics for a growing business.",
      description_fa: "عکس بیشتر و آمار طولانی‌تر برای کسب‌وکاری که داره رشد می‌کنه.",
      tier: 1,
      enabled: true,
      limits: { gallery_max: 30, stats_days_max: 365 },
      benefits: [{ en: "A plan badge on the page", fa: "نشان اشتراک روی صفحه" }],
      promotion_credits: { home: 7 },
    });
    made.plan = plan.id;
    await api(page, "post", `/api/admin/billing/plans/${plan.id}/prices`, { interval: "month", currency_id: cur.id, amount_minor: 1250, enabled: true });
    await api(page, "post", `/api/admin/billing/plans/${plan.id}/prices`, { interval: "year", currency_id: cur.id, amount_minor: 12500, enabled: true });
    await api(page, "put", "/api/admin/billing/placements/home", { enabled: true, max_live: 3, priority: 0 });
    const pkg = await api(page, "post", "/api/admin/billing/packages", { placement: "home", subject: "business", name_en: `Showcase ${t}`, name_fa: `ویترین ${t}`, duration_days: 7, enabled: true });
    made.pkg = pkg.id;
    await api(page, "post", `/api/admin/billing/packages/${pkg.id}/prices`, { currency_id: cur.id, amount_minor: 2000, enabled: true });
    await api(page, "put", "/api/admin/features/memberships", { enabled: true });
    await api(page, "put", "/api/admin/features/advertising", { enabled: true });

    // An owner with a paid plan (through the test checkout) and an invoice.
    const ctx = await browser.newContext({ locale: "en-GB" });
    const o = await ctx.newPage();
    await signUp(o, "en", unique("commerce"), "Commerce");
    const b = await api(o, "post", "/api/me/businesses", {
      name: `Nan-e Barbari Bakery and Cafe ${t}`,
      description_en: "Fresh bread every morning.",
      description_fa: "نون تازه هر صبح.",
      languages: ["fa", "en"],
      location: { city_id: city.id, address: "1 Test St" },
      category_ids: [cat.id],
    });
    const sub = await api(o, "post", `/api/me/businesses/${b.id}/submit`);
    if (sub.status === "pending") await api(page, "post", `/api/admin/moderation/business/${b.id}/transition`, { status: "published" });
    const m = (await (await o.request.get(`/api/me/businesses/${b.id}/membership`)).json()) as { offers: { id: string; prices: { id: string; interval: string }[] }[] };
    const price = m.offers.find((p) => p.id === plan.id)!.prices.find((p) => p.interval === "month")!;
    const out = await api(o, "post", `/api/me/businesses/${b.id}/membership/checkout`, { price_id: price.id });
    await o.request.post(`${new URL(out.checkout_url).pathname}/pay`, { headers: origin(o), maxRedirects: 0 });
    let invoice = "";
    await expect
      .poll(async () => {
        const items = ((await (await o.request.get("/api/me/billing/payments")).json()) as { items: { invoice_id: string | null }[] }).items;
        invoice = items.find((x) => x.invoice_id)?.invoice_id ?? "";
        return invoice;
      })
      .toBeTruthy();

    const ownerScreens: [string, string][] = [
      ["membership", `/account/businesses/${b.id}/membership`],
      ["promotion", `/account/businesses/${b.id}/promotion`],
      ["billing", "/account/billing"],
      ["invoice", `/account/billing/invoices/${invoice}`],
    ];
    const adminScreens: [string, string][] = [
      ["admin-commerce", "/admin/billing"],
      ["admin-plans", "/admin/billing/plans"],
      ["admin-promotions", "/admin/billing/promotions"],
      ["admin-subscriptions", "/admin/billing/subscriptions"],
      ["admin-payments", "/admin/billing/payments"],
      ["admin-discounts", "/admin/billing/discounts"],
      ["admin-tax", "/admin/billing/tax"],
      ["admin-disputes", "/admin/billing/disputes"],
      ["admin-campaigns", "/admin/billing/campaigns"],
    ];
    if (OUT) mkdirSync(OUT, { recursive: true });
    for (const [who, screens] of [
      [o, ownerScreens],
      [page, adminScreens],
    ] as const) {
      for (const locale of ["fa", "en"] as const) {
        for (const theme of ["light", "dark"] as const) {
          for (const width of [1280, 390]) {
            await who.setViewportSize({ width, height: 900 });
            await who.addInitScript((th) => localStorage.setItem("hk_theme", th), theme);
            for (const [name, path] of screens) {
              await who.goto(`/${locale}${path}`);
              await expect(who.locator("main, #main").first()).toBeVisible();
              await who.waitForLoadState("networkidle");
              await expect(who.locator(".hk-skel").first()).toHaveCount(0);
              const overflow = await who.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
              expect(overflow, `${locale} ${theme} ${width} ${name} scrolls sideways by ${overflow}px`).toBeLessThanOrEqual(0);
              if (OUT) await who.screenshot({ path: `${OUT}/${name}-${locale}-${theme}-${width}.png`, fullPage: true });
            }
          }
        }
      }
    }
    // The checkout dialog (amounts first) in Persian on a phone.
    await o.setViewportSize({ width: 390, height: 900 });
    await o.goto(`/fa/account/businesses/${b.id}/promotion`);
    await o.locator("section.hk-plan", { hasText: `ویترین ${t}` }).getByRole("button", { name: "خرید" }).click();
    await expect(o.getByRole("dialog").getByLabel("تاریخ شروع")).toBeVisible();
    await o.getByRole("dialog").getByRole("button", { name: "بعدی" }).click();
    await expect(o.getByRole("dialog").getByText("جمع کل")).toBeVisible();
    if (OUT) await o.screenshot({ path: `${OUT}/checkout-fa-390.png` });
    await ctx.close();
  } finally {
    // Paid features and the test offers off again for the other specs.
    await page.request.put("/api/admin/features/memberships", { data: { enabled: false }, headers: origin(page) });
    await page.request.put("/api/admin/features/advertising", { data: { enabled: false }, headers: origin(page) });
    if (made.plan) await page.request.patch(`/api/admin/billing/plans/${made.plan}`, { data: { enabled: false }, headers: origin(page) });
    if (made.pkg) await page.request.patch(`/api/admin/billing/packages/${made.pkg}`, { data: { enabled: false }, headers: origin(page) });
  }
});

test("ticketing screens fit phones and desktops in both directions and both themes", async ({ page, browser }) => {
  test.setTimeout(300_000);
  await signInAdmin(page);
  const t = tag();
  let rule = "";
  try {
    await api(page, "put", "/api/admin/features/events", { enabled: true });
    await api(page, "put", "/api/admin/settings", { values: { "events.event_pre_approval": false, "events.organizer_pre_approval": false } });
    await page.request.post("/api/admin/timezones", { data: { name: TZ }, headers: origin(page) });
    const countries = (await (await page.request.get("/api/admin/geo/countries?q=XF")).json()).items as { id: string; code: string }[];
    const country = countries.find((c) => c.code === "XF")?.id ?? (await api(page, "post", "/api/admin/geo/countries", { code: "XF", name_en: "Dirland", name_fa: "سرزمین راهنما", enabled: true })).id;
    const city = await api(page, "post", `/api/admin/geo/countries/${country}/cities`, { slug: `bandar-${t}`, name_en: `Bandar ${t}`, name_fa: `بندر ${t}`, latitude: 44.6, longitude: -63.6, timezone: TZ });
    const cat = await api(page, "post", "/api/admin/events/categories", { key: `nights-${t}`, name_en: `Nights ${t}`, name_fa: `شب‌ها ${t}`, icon: "music" });
    await page.request.post("/api/admin/currencies", { data: { code: "XTS", name_en: "Test currency", name_fa: "ارز آزمایشی", minor_units: 2, enabled: true }, headers: origin(page) });
    const cur = ((await (await page.request.get("/api/admin/currencies")).json()) as { id: string; code: string }[]).find((c) => c.code === "XTS")!;
    await page.request.patch(`/api/admin/currencies/${cur.id}`, { data: { enabled: true }, headers: origin(page) });

    // An organizer with a verified test payout account and an event selling two test ticket types.
    const ctx = await browser.newContext({ locale: "en-GB" });
    const o = await ctx.newPage();
    const email = unique("tickets");
    await signUp(o, "en", email, "Tickets");
    const org = await api(o, "post", "/api/me/organizers", { name: `Kanoon-e Shab ${t}`, name_alt: `کانون شب ${t}`, description_en: "Music nights.", description_fa: "شب‌های موسیقی." });
    const os = await api(o, "post", `/api/me/organizers/${org.id}/submit`);
    if (os.status === "pending") await api(page, "post", `/api/admin/moderation/organizer/${org.id}/transition`, { status: "published" });
    rule = (await api(page, "post", "/api/admin/ticketing/rules", { scope: "organizer", organizer_id: org.id, percent: "8", fixed_minor: 50, currency_id: cur.id, enabled: true })).id;
    await api(page, "put", "/api/admin/features/ticketing", { enabled: true });
    const before = await lastCode(o.request, email);
    await api(o, "post", "/api/auth/mfa/send", { purpose: "step_up" });
    await api(o, "post", "/api/auth/mfa/verify", { purpose: "step_up", code: await mailCode(o.request, email, before) });
    const acct = await api(o, "post", `/api/me/organizers/${org.id}/payout-account`, { country: "CA" });
    await o.request.post(`${new URL(acct.onboarding_url).pathname}/verify`, { headers: origin(o), maxRedirects: 0 });
    const e = await api(o, "post", `/api/me/organizers/${org.id}/events`, {
      title: `Shab-e Yalda: a night of music and poetry ${t}`,
      title_alt: `شب یلدا: شبی با موسیقی و شعر ${t}`,
      category_id: cat.id,
      city_id: city.id,
      starts_local: `${day(20)}T19:30`,
      ends_local: `${day(20)}T23:00`,
      venue_name: "Harbourfront Centre Concert Stage",
      address: "235 Queens Quay West",
      description_en: "Persian classical music and Hafez readings.",
      description_fa: "موسیقی اصیل ایرانی و فال حافظ.",
      capacity: 400,
    });
    const es = await api(o, "post", `/api/me/events/${e.id}/submit`);
    // Published at once, or after a moderator's approval when the platform holds new accounts' content for review.
    if (es.status === "pending") await api(page, "post", `/api/admin/moderation/event/${e.id}/transition`, { status: "published" });
    await api(o, "put", `/api/me/events/${e.id}/ticketing`, { currency_id: cur.id, refund_policy: "until", refund_days: 3 });
    const general = (await api(o, "post", `/api/me/events/${e.id}/ticket-types`, { name_en: "General admission", name_fa: "ورودی عمومی", price_minor: 4500, quantity: 300 })).types.find((x: { name_en: string }) => x.name_en === "General admission");
    await api(o, "post", `/api/me/events/${e.id}/ticket-types`, { name_en: "Family table for six", name_fa: "میز خانوادگی شش‌نفره", badge: "vip", price_minor: 16000, quantity: 20 });
    await api(o, "post", `/api/me/events/${e.id}/ticket-discounts`, { code: `YALDA${t}`.slice(0, 20), kind: "percent", percent: "10", enabled: true });
    await api(o, "put", `/api/me/events/${e.id}/ticketing`, { on_sale: true });

    // A buyer with a paid order (through the test checkout) and one ticket checked in.
    const bctx = await browser.newContext({ locale: "en-GB" });
    const b = await bctx.newPage();
    await signUp(b, "en", unique("buyer"), "Buyer");
    const out = await api(b, "post", `/api/events/${e.id}/tickets/orders`, { items: [{ ticket_type_id: general.id, quantity: 2 }], idempotency_key: `screens-${t}` });
    await b.request.post(`${new URL(out.checkout_url).pathname}/pay`, { headers: origin(b), maxRedirects: 0 });
    let order: { id: string; tickets: { id: string; code: string }[] } = { id: "", tickets: [] };
    await expect
      .poll(async () => {
        order = await (await b.request.get(`/api/me/tickets/orders/${out.order.id}`)).json();
        return order.tickets?.length ?? 0;
      })
      .toBe(2);
    await api(o, "post", `/api/me/events/${e.id}/checkin`, { code: order.tickets[0].code, method: "typed" });
    const slug = ((await (await o.request.get(`/api/me/events/${e.id}`)).json()) as { slug: string }).slug;

    const groups: [Page, [string, string][]][] = [
      [b, [
        ["ticketbox", `/events/${slug}`],
        ["my-tickets", "/account/tickets"],
        ["order", `/account/tickets/orders/${order.id}`],
        ["ticket", `/account/tickets/${order.tickets[1].id}`],
      ]],
      [o, [
        ["selling", `/account/events/${e.id}/selling`],
        ["attendees", `/account/events/${e.id}/attendees`],
        ["checkin", `/account/events/${e.id}/checkin`],
        ["payouts", `/account/organizers/${org.id}/payouts`],
      ]],
      [page, [["admin-ticketing", "/admin/billing/ticketing"]]],
    ];
    if (OUT) mkdirSync(OUT, { recursive: true });
    for (const [p, screens] of groups) {
      for (const locale of ["fa", "en"] as const) {
        for (const theme of ["light", "dark"] as const) {
          for (const width of [1280, 390]) {
            await p.setViewportSize({ width, height: 900 });
            await p.addInitScript((th) => localStorage.setItem("hk_theme", th), theme);
            for (const [name, path] of screens) {
              await p.goto(`/${locale}${path}`);
              await expect(p.locator("main, #main").first()).toBeVisible();
              await p.waitForLoadState("networkidle");
              const overflow = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
              // On failure, name the widest elements that stick out (the innermost ones first).
              const culprits =
                overflow > 0
                  ? await p.evaluate(() => {
                      const w = document.documentElement.clientWidth;
                      const out = (el: Element) => { const r = el.getBoundingClientRect(); return r.right > w + 1 || r.left < -1; };
                      const clipped = (el: Element) => { for (let a = el.parentElement; a; a = a.parentElement) if (getComputedStyle(a).overflowX !== "visible") return true; return false; };
                      return [...document.querySelectorAll("body *")]
                        .filter((el) => out(el) && !clipped(el) && el.parentElement && !out(el.parentElement))
                        .slice(0, 5)
                        .map((el) => `${el.tagName.toLowerCase()}.${[...el.classList].join(".")} "${(el.textContent ?? "").trim().slice(0, 40)}"`)
                        .join("; ");
                    })
                  : "";
              expect(overflow, `${locale} ${theme} ${width} ${name} scrolls sideways by ${overflow}px: ${culprits}`).toBeLessThanOrEqual(0);
              if (OUT) await p.screenshot({ path: `${OUT}/${name}-${locale}-${theme}-${width}.png`, fullPage: true });
            }
          }
        }
      }
    }
    // The ticket box with a quote, in Persian on a phone.
    await b.setViewportSize({ width: 390, height: 900 });
    await b.goto(`/fa/events/${slug}`);
    await b.locator(".hk-ticketbox").getByRole("button", { name: "یکی بیشتر" }).first().click();
    await b.locator(".hk-ticketbox").getByRole("button", { name: /^ادامه/ }).click();
    await expect(b.locator(".hk-breakdown")).toBeVisible();
    if (OUT) await b.screenshot({ path: `${OUT}/ticketbox-quote-fa-390.png`, fullPage: true });
    await bctx.close();
    await ctx.close();
  } finally {
    // Test data off again: the ticketing switch and this run's commission rule.
    await page.request.put("/api/admin/features/ticketing", { data: { enabled: false }, headers: origin(page) });
    if (rule) await page.request.delete(`/api/admin/ticketing/rules/${rule}`, { headers: origin(page) });
  }
});

test("analytics screens fit phones and desktops in both directions and both themes", async ({ page, browser }) => {
  test.setTimeout(300_000);
  await signInAdmin(page);
  const t = tag();
  await api(page, "put", "/api/admin/features/directory", { enabled: true });
  await api(page, "put", "/api/admin/features/events", { enabled: true });
  await api(page, "put", "/api/admin/settings", { values: { "directory.business_pre_approval": false, "events.event_pre_approval": false, "events.organizer_pre_approval": false } });
  await page.request.post("/api/admin/timezones", { data: { name: TZ }, headers: origin(page) });
  const countries = (await (await page.request.get("/api/admin/geo/countries?q=XF")).json()).items as { id: string; code: string }[];
  const country = countries.find((c) => c.code === "XF")?.id ?? (await api(page, "post", "/api/admin/geo/countries", { code: "XF", name_en: "Dirland", name_fa: "سرزمین راهنما", enabled: true })).id;
  const city = await api(page, "post", `/api/admin/geo/countries/${country}/cities`, { slug: `negah-${t}`, name_en: `Negah ${t}`, name_fa: `نگاه ${t}`, latitude: 44.6, longitude: -63.6, timezone: TZ });
  const bcat = await api(page, "post", "/api/admin/directory/categories", { key: `bakery-${t}`, name_en: `Bakeries ${t}`, name_fa: `نانوایی ${t}` });
  const ecat = await api(page, "post", "/api/admin/events/categories", { key: `poetry-${t}`, name_en: `Poetry ${t}`, name_fa: `شعر ${t}`, icon: "music" });

  // A business and an event with a few counted visits (test data only).
  const ctx = await browser.newContext({ locale: "en-GB" });
  const o = await ctx.newPage();
  await signUp(o, "en", unique("analytics"), "Analytics");
  const b = await api(o, "post", "/api/me/businesses", {
    name: `Golestan Bakery and Tea House ${t}`,
    name_alt: `نانوایی و چای‌خانه‌ی گلستان ${t}`,
    description_en: "Fresh bread every morning.",
    description_fa: "نان تازه هر روز صبح.",
    languages: ["fa", "en"],
    phone: "+1 902 555 0199",
    website: "https://golestan.example.com",
    location: { city_id: city.id, address: "12 Spring Garden Rd" },
  });
  await api(o, "put", `/api/me/businesses/${b.id}/categories`, { ids: [bcat.id] });
  await api(o, "post", `/api/me/businesses/${b.id}/submit`);
  const org = await api(o, "post", "/api/me/organizers", { name: `Kanoon-e Sher ${t}`, name_alt: `کانون شعر ${t}`, description_en: "Poetry nights.", description_fa: "شب‌های شعر." });
  await api(o, "post", `/api/me/organizers/${org.id}/submit`);
  const e = await api(o, "post", `/api/me/organizers/${org.id}/events`, {
    title: `An Evening of Hafez and Rumi ${t}`,
    title_alt: `شبی با حافظ و مولانا ${t}`,
    category_id: ecat.id,
    city_id: city.id,
    starts_local: `${day(15)}T19:30`,
    ends_local: `${day(15)}T22:00`,
    venue_name: "Harbour Hall",
    address: "1 Water St",
    description_en: "Readings and music.",
    description_fa: "شعرخوانی و موسیقی.",
  });
  await api(o, "put", `/api/me/events/${e.id}/links`, { items: [{ label_en: "Tickets", url: "https://tickets.example.com/hafez" }] });
  await api(o, "post", `/api/me/events/${e.id}/submit`);
  const bslug = (await (await o.request.get(`/api/me/businesses/${b.id}`)).json()).slug;
  const eslug = (await (await o.request.get(`/api/me/events/${e.id}`)).json()).slug;
  for (let i = 0; i < 3; i++) {
    const g = await browser.newContext({ locale: "en-GB", userAgent: `Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/13${i}.0.0.0 Safari/537.36` });
    const gp = await g.newPage();
    await gp.goto(`/en/businesses/${bslug}`);
    await gp.goto(`/en/events/${eslug}`);
    await g.close();
  }
  await api(page, "post", "/api/dev/jobs/analytics_flush");
  await api(page, "post", "/api/dev/jobs/analytics_rollup");

  const groups: [Page, [string, string][]][] = [
    [o, [
      ["business-analytics", `/account/businesses/${b.id}/analytics?compare=previous`],
      ["organizer-analytics", `/account/organizers/${org.id}/analytics`],
      ["event-analytics", `/account/events/${e.id}/stats`],
      ["privacy-settings", "/account/notifications/settings#statistics"],
    ]],
    [page, [
      ["admin-analytics", "/admin/analytics"],
      ["admin-analytics-users", "/admin/analytics/users"],
      ["admin-analytics-places", `/admin/analytics/places?compare=previous&country_id=${country}&city_id=${city.id}`],
      ["admin-analytics-search", "/admin/analytics/search"],
      ["admin-analytics-finance", "/admin/analytics/finance"],
      ["admin-analytics-items", `/admin/analytics/items?kind=business&id=${b.id}`],
    ]],
  ];
  if (OUT) mkdirSync(OUT, { recursive: true });
  for (const [p, screens] of groups) {
    for (const locale of ["fa", "en"] as const) {
      for (const theme of ["light", "dark"] as const) {
        for (const width of [1280, 390]) {
          await p.setViewportSize({ width, height: 900 });
          await p.addInitScript((th) => localStorage.setItem("hk_theme", th), theme);
          for (const [name, path] of screens) {
            await p.goto(`/${locale}${path}`);
            await expect(p.locator("main, #main").first()).toBeVisible();
            await p.waitForLoadState("networkidle");
            const overflow = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
            const culprits =
              overflow > 0
                ? await p.evaluate(() => {
                    const w = document.documentElement.clientWidth;
                    const out = (el: Element) => { const r = el.getBoundingClientRect(); return r.right > w + 1 || r.left < -1; };
                    const clipped = (el: Element) => { for (let a = el.parentElement; a; a = a.parentElement) if (getComputedStyle(a).overflowX !== "visible") return true; return false; };
                    return [...document.querySelectorAll("body *")]
                      .filter((el) => out(el) && !clipped(el) && el.parentElement && !out(el.parentElement))
                      .slice(0, 5)
                      .map((el) => `${el.tagName.toLowerCase()}.${[...el.classList].join(".")} "${(el.textContent ?? "").trim().slice(0, 40)}"`)
                      .join("; ");
                  })
                : "";
            expect(overflow, `${locale} ${theme} ${width} ${name} scrolls sideways by ${overflow}px: ${culprits}`).toBeLessThanOrEqual(0);
            if (OUT) await p.screenshot({ path: `${OUT}/${name}-${locale}-${theme}-${width}.png`, fullPage: true });
          }
        }
      }
    }
  }
  // A chart's tooltip and a metric's "how it's calculated", open, in Persian on a phone.
  await o.setViewportSize({ width: 390, height: 900 });
  await o.goto(`/fa/account/businesses/${b.id}/analytics?compare=previous`);
  await o.locator('[data-metric="business.views"] summary').click();
  const chart = o.locator(".hk-chart-plot svg").first();
  await chart.scrollIntoViewIfNeeded();
  const box = (await chart.boundingBox())!;
  await chart.click({ position: { x: box.width * 0.1, y: box.height / 2 } });
  await expect(o.locator(".hk-chart-tip").first()).toBeVisible();
  if (OUT) await o.screenshot({ path: `${OUT}/analytics-open-fa-390.png`, fullPage: true });
  await ctx.close();
});
