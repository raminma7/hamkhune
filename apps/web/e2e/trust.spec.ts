import { mkdirSync } from "node:fs";

import { expect, test, type Page } from "@playwright/test";

import { ADMIN, lastCode, mailCode, PNG, signIn, signInAdmin, signUp, tag, unique } from "./helpers";

/* Phase 5: administrators' emailed sign-in code, configurable reasons and appeals, translations, suspicious activity,
   and the new administration screens in Persian and English. Test data only; everything changed is put back. */

const OUT = process.env.HK_SCREENSHOTS;

function origin(page: Page) {
  return { Origin: new URL(page.url()).origin };
}

async function api(page: Page, method: "post" | "put" | "patch" | "delete", path: string, data: object = {}) {
  const r = await page.request[method](path, { data, headers: origin(page) });
  expect([200, 201, 204], `${method} ${path}: ${r.status()} ${await r.text()}`).toContain(r.status());
  return r.status() === 204 ? null : r.json();
}

test.describe.configure({ mode: "serial" });

test("an administrator signs in with the emailed code, in Persian; a wrong code is refused", async ({ page }) => {
  const before = await lastCode(page.request, ADMIN.email);
  await signIn(page, ADMIN.email, ADMIN.password, "fa");
  // The code page opens in the account's language (English here); the administrator switches to Persian.
  await expect(page).toHaveURL(/\/en\/sign-in\/code/);
  await page.goto("/fa/sign-in/code");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.getByRole("heading", { name: "کد رو وارد کن" })).toBeVisible();
  const code = await mailCode(page.request, ADMIN.email, before);
  // Administration stays closed until the code is entered.
  expect((await page.request.get("/api/admin/overview")).status()).toBe(403);
  await page.locator('input[name="code"]').fill(code === "000000" ? "111111" : "000000");
  await page.locator('form button[type="submit"]').click();
  await expect(page.locator(".hk-alert-danger")).toContainText("این کد درست نیست");
  await page.locator('input[name="code"]').fill(code);
  await page.locator('form button[type="submit"]').click();
  await expect(page).toHaveURL(/\/account$/);
  await page.goto("/fa/admin");
  await expect(page.getByRole("heading", { name: "منتظر بررسی" })).toBeVisible();
  await expect(page.getByRole("link", { name: /تجدیدنظرهای باز/ })).toBeVisible();
  // Opening administration from another tab of a session without the code sends to the code page.
  const other = await page.context().browser()!.newContext();
  const op = await other.newPage();
  await signIn(op, ADMIN.email, ADMIN.password, "en");
  await expect(op).toHaveURL(/\/en\/sign-in\/code/);
  await op.goto("/en/admin/users");
  await expect(op).toHaveURL(/\/en\/sign-in\/code\?next=/);
  await other.close();
});

test("a custom reason is used in a rejection, the owner appeals in Persian and the appeal is upheld", async ({ page, browser }) => {
  test.setTimeout(120_000);
  const t = tag();
  const name = `poster-${t}.png`;
  await signInAdmin(page);
  // A reason of the administrators' own, for rejecting files.
  await page.goto("/en/admin/moderation/rules");
  await page.getByRole("button", { name: "Reasons" }).click();
  await page.getByRole("button", { name: "New reason" }).click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("Key").fill(`blurry_${t}`);
  await dlg.getByLabel("Label in English").fill(`Blurry photo ${t}`);
  await dlg.getByLabel("Label in Persian").fill(`عکس تار ${t}`);
  await dlg.getByRole("checkbox", { name: "Rejecting" }).check();
  await dlg.getByRole("checkbox", { name: "a file" }).check();
  await dlg.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("status")).toContainText("The reason was saved.");
  const reasons = (await (await page.request.get("/api/admin/moderation/reasons")).json()).items as { id: string; key: string }[];
  const reason = reasons.find((r) => r.key === `c_blurry_${t}`)!;
  await api(page, "put", "/api/admin/settings", { values: { "moderation.media_pre_approval": true } });

  try {
    const owner = await browser.newContext();
    const op = await owner.newPage();
    await signUp(op, "fa", unique("appealer"), "سارا");
    await op.goto("/fa/account/media");
    await op.locator("#hk-upload").setInputFiles({ name, mimeType: "image/png", buffer: PNG });
    await expect(op.getByRole("article", { name }).getByText("منتظر بررسی")).toBeVisible();

    // Rejected from the queue with the custom reason (only reasons for files are offered).
    await page.goto("/en/admin/moderation?type=media");
    const item = page.getByRole("article", { name });
    await item.getByRole("button", { name: "Reject" }).click();
    const reject = page.getByRole("dialog");
    await expect(reject.getByLabel("Reason").locator("option", { hasText: "Spam or advertising" })).toHaveCount(0);
    await reject.getByLabel("Reason").selectOption({ label: `Blurry photo ${t}` });
    await reject.getByRole("button", { name: "Reject" }).click();
    await expect(page.getByRole("status")).toContainText("was rejected");

    // The owner sees the reason in Persian and appeals from "My files".
    await op.goto("/fa/account/notifications");
    await expect(op.getByText(`دلیل: عکس تار ${t}`)).toBeVisible();
    await op.goto("/fa/account/media");
    const card = op.getByRole("article", { name });
    await expect(card.getByText(`عکس تار ${t}`)).toBeVisible();
    await card.getByRole("button", { name: "درخواست بررسی دوباره" }).click();
    const appeal = op.getByRole("dialog");
    await appeal.getByLabel("پیامت").fill("این عکس خودمه و واضحه، لطفاً دوباره ببینید.");
    await appeal.getByRole("button", { name: "فرستادن درخواست" }).click();
    await expect(card.getByText("درخواست فرستاده شد، منتظر جواب")).toBeVisible();
    await op.goto("/fa/account/appeals");
    await expect(op.getByText("این عکس خودمه و واضحه")).toBeVisible();

    // A reviewer upholds it, in Persian; the file is published again and the owner is told.
    await page.goto("/fa/admin/appeals");
    const row = page.locator("section.hk-panel").filter({ hasText: "این عکس خودمه" });
    await expect(row.getByText(`عکس تار ${t}`)).toBeVisible();
    await row.getByRole("button", { name: "پذیرفتن و برگردوندن" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "پذیرفتن و برگردوندن" }).click();
    await expect(page.getByRole("status")).toContainText("تجدیدنظر پذیرفته شد");
    await op.goto("/fa/account/media");
    await expect(op.getByRole("article", { name }).getByText("منتشرشده")).toBeVisible();
    await op.goto("/fa/account/notifications");
    await expect(op.getByText("جواب درخواست تجدیدنظرت")).toBeVisible();
    await owner.close();
  } finally {
    await api(page, "put", "/api/admin/settings", { values: { "moderation.media_pre_approval": false } });
    await api(page, "patch", `/api/admin/moderation/reasons/${reason.id}`, {
      label_en: `Blurry photo ${t}`,
      label_fa: `عکس تار ${t}`,
      help_en: "",
      help_fa: "",
      content_types: ["media"],
      actions: ["reject"],
      note_required: false,
      enabled: false,
      sort_order: 0,
    });
  }
});

test("translations: an interface text is changed and reset; a category gets its Persian description", async ({ page }) => {
  test.setTimeout(180_000);
  const t = tag();
  await signInAdmin(page);
  // Interface text: the Persian sign-in line.
  await page.goto("/en/admin/translations");
  await page.getByLabel("Search").fill("auth.signIn.lede");
  const msg = page.getByRole("listitem").filter({ hasText: "auth.signIn.lede" });
  await msg.getByRole("button", { name: "Edit" }).click();
  const dlg = page.getByRole("dialog");
  const fa = dlg.locator('textarea[lang="fa"]');
  await fa.fill(`با ایمیلت بیا تو ${t}`);
  await dlg.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("status")).toContainText("Saved.");
  await expect(msg.getByText("Changed")).toBeVisible();
  // Visitors see it within a minute (the pages refresh the overrides every 60 seconds).
  const visitor = await (await page.context().browser()!.newContext()).newPage();
  await expect
    .poll(
      async () => {
        await visitor.goto("/fa/sign-in");
        return visitor.locator(".hk-lede").first().textContent();
      },
      { timeout: 120_000, intervals: [5_000] },
    )
    .toContain(`با ایمیلت بیا تو ${t}`);
  // Placeholders are protected.
  await page.getByLabel("Search").fill("account.roles.since");
  const since = page.getByRole("listitem").filter({ hasText: "account.roles.since" });
  await since.getByRole("button", { name: "Edit" }).click();
  await dlg.locator('textarea[lang="en"]').fill("Member for a while");
  await dlg.getByRole("button", { name: "Save" }).click();
  await expect(dlg.locator(".hk-alert-danger")).toContainText("Keep the same placeholders");
  await dlg.getByRole("button", { name: "Cancel" }).click();
  // Reset the Persian text.
  await page.getByLabel("Search").fill("auth.signIn.lede");
  await msg.getByRole("button", { name: "Reset Persian" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Reset" }).click();
  await expect(page.getByRole("status")).toContainText("The original text is back.");
  await visitor.context().close();

  // Content: a new category without descriptions.
  await api(page, "put", "/api/admin/features/directory", { enabled: true });
  try {
    await api(page, "post", "/api/admin/directory/categories", { key: `tr-${t}`, name_en: `Tailors ${t}`, name_fa: `خیاط ${t}`, icon: "store" });
    await page.goto("/en/admin/translations");
    await page.getByRole("button", { name: "Content" }).click();
    await page.getByRole("button", { name: /^Business categories/ }).click();
    await page.getByLabel("Search").fill(`Tailors ${t}`);
    const row = page.getByRole("row").filter({ hasText: `tr-${t}` });
    await expect(row.getByText("No description").first()).toBeVisible();
    await row.getByRole("button", { name: "Edit" }).click();
    const edit = page.getByRole("dialog");
    await edit.getByLabel("description · English").fill("Alterations and made-to-measure clothes.");
    await edit.getByLabel("description · Persian").fill("دوخت و تعمیر لباس.");
    await edit.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("status")).toContainText("Saved.");
    await expect(page.getByRole("row").filter({ hasText: `tr-${t}` })).toHaveCount(0); // nothing missing any more
  } finally {
    await api(page, "put", "/api/admin/features/directory", { enabled: false });
  }
});

test("wrong sign-in codes raise a signal; the administrator lifts the flag", async ({ page, browser }) => {
  await signInAdmin(page);
  await api(page, "put", "/api/admin/settings", { values: { "trust.failure_threshold": 3 } });
  try {
    const ctx = await browser.newContext();
    const other = await ctx.newPage();
    await signIn(other, ADMIN.email, ADMIN.password, "en");
    await expect(other).toHaveURL(/\/sign-in\/code/);
    for (let i = 0; i < 3; i++) {
      await other.locator('input[name="code"]').fill("999999");
      await other.locator('form button[type="submit"]').click();
      await expect(other.locator(".hk-alert-danger")).toBeVisible();
    }
    await ctx.close();
    await page.goto("/en/admin/signals");
    const sig = page.getByRole("listitem").filter({ hasText: "Wrong sign-in codes" }).first();
    await expect(sig).toBeVisible();
    await expect(sig.getByText("Flagged")).toBeVisible();
    await sig.getByRole("button", { name: "Lift the flag" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Lift the flag" }).click();
    await expect(page.getByRole("status")).toContainText("The flag was lifted.");
    await page.getByRole("button", { name: "Cleared" }).click();
    await expect(page.getByRole("listitem").filter({ hasText: "Wrong sign-in codes" }).first()).toBeVisible();
  } finally {
    await api(page, "put", "/api/admin/settings", { values: { "trust.failure_threshold": 10 } });
  }
});

test("the new administration screens fit phones and desktops in both directions and both themes", async ({ page }) => {
  test.setTimeout(300_000);
  await signInAdmin(page);
  const screens: [string, string][] = [
    ["admin-overview", "/admin"],
    ["admin-appeals", "/admin/appeals"],
    ["admin-signals", "/admin/signals"],
    ["admin-rules", "/admin/moderation/rules"],
    ["admin-translations", "/admin/translations"],
    ["admin-suspensions", "/admin/suspensions"],
    ["admin-reviews", "/admin/reviews"],
    ["admin-organizers", "/admin/organizers"],
    ["admin-events", "/admin/events/list"],
    ["account-appeals", "/account/appeals"],
  ];
  if (OUT) mkdirSync(OUT, { recursive: true });
  for (const locale of ["fa", "en"] as const) {
    for (const theme of ["light", "dark"] as const) {
      for (const width of [1280, 390]) {
        await page.setViewportSize({ width, height: 900 });
        await page.addInitScript((th) => localStorage.setItem("hk_theme", th), theme);
        for (const [name, path] of screens) {
          await page.goto(`/${locale}${path}`);
          await expect(page.locator("main, #main").first()).toBeVisible();
          await page.waitForLoadState("networkidle");
          const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
          expect(overflow, `${locale} ${theme} ${width} ${name} scrolls sideways by ${overflow}px`).toBeLessThanOrEqual(0);
          if (OUT) await page.screenshot({ path: `${OUT}/${name}-${locale}-${theme}-${width}.png`, fullPage: true });
        }
      }
    }
  }
  // The phone menu opens and closes.
  await page.setViewportSize({ width: 390, height: 900 });
  await page.goto("/en/admin");
  await page.getByRole("button", { name: "Overview" }).click();
  await expect(page.getByRole("navigation").getByRole("link", { name: "Appeals", exact: true })).toBeVisible();
  if (OUT) await page.screenshot({ path: `${OUT}/admin-menu-en-390.png` });
  await page.getByRole("navigation").getByRole("link", { name: "Appeals", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Appeals", level: 1 })).toBeVisible();
});
