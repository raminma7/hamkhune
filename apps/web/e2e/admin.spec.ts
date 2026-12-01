import { expect, test } from "@playwright/test";

import { ADMIN, signIn, signUp, unique } from "./helpers";

test("members can't open administration", async ({ page }) => {
  await signUp(page, "en", unique("member"), "Mina");
  await page.goto("/en/admin");
  await expect(page.getByText("You don't have access to this.")).toBeVisible();
  const r = await page.request.get("/api/admin/users");
  expect(r.status()).toBe(403);
});

test("an administrator grants a role, in Persian, and the activity log records it", async ({ page, browser }) => {
  const email = unique("organizer");
  const ctx = await browser.newContext();
  const newcomer = await ctx.newPage();
  await signUp(newcomer, "en", email, "Kaveh");

  await signIn(page, ADMIN.email, ADMIN.password, "en");
  await expect(page).toHaveURL(/\/account$/);
  await page.goto("/fa/admin/users");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await page.getByRole("search").getByRole("textbox").fill(email);
  await page.getByRole("search").getByRole("button").click();
  await expect(page.locator("tbody tr")).toHaveCount(1);
  await page.getByRole("link", { name: "Kaveh" }).click();
  await page.getByRole("checkbox", { name: /برگزارکننده/ }).check();
  await page.getByRole("button", { name: "ذخیره‌ی نقش‌ها" }).click();
  await expect(page.getByRole("status")).toContainText("نقش‌ها ذخیره شد");

  // The new role reaches the person at once.
  const me = await (await newcomer.request.get("/api/me")).json();
  expect(me.roles.map((r: { key: string }) => r.key)).toContain("event_organizer");

  await page.getByRole("link", { name: "فعالیت‌های این حساب" }).click();
  await expect(page.getByRole("cell", { name: /نقش‌ها تغییر کرد/ })).toBeVisible();
  await ctx.close();
});

test("suspending needs a confirmation and signs the person out", async ({ page, browser }) => {
  const email = unique("suspend");
  const ctx = await browser.newContext();
  const target = await ctx.newPage();
  await signUp(target, "en", email, "Darya");

  await signIn(page, ADMIN.email, ADMIN.password, "en");
  await expect(page).toHaveURL(/\/account$/);
  await page.goto("/en/admin/users");
  await page.getByRole("search").getByRole("textbox").fill(email);
  await page.getByRole("search").getByRole("button").click();
  await expect(page.locator("tbody tr")).toHaveCount(1);
  await page.getByRole("link", { name: "Darya" }).click();
  await page.getByRole("button", { name: "Suspend" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("textbox").fill("Spam reports");
  await dialog.getByRole("button", { name: "Suspend" }).click();
  await expect(page.getByRole("status")).toContainText("Account suspended");

  await target.goto("/en/account");
  await expect(target).toHaveURL(/\/en\/sign-in/);
  await ctx.close();
});

test("custom roles are created from the permission list", async ({ page }) => {
  await signIn(page, ADMIN.email, ADMIN.password, "en");
  await expect(page).toHaveURL(/\/account$/);
  await page.goto("/en/admin/roles");
  await page.getByRole("button", { name: "New role" }).click();
  const key = `support_${Date.now() % 100000}`;
  await page.getByLabel("Key").fill(key);
  await page.getByLabel("Name in Persian").fill("پشتیبانی");
  await page.getByLabel("Name in English").fill("Support");
  await page.getByRole("checkbox", { name: /See accounts and their details/ }).check();
  await page.getByRole("checkbox", { name: /Open the administration area/ }).check();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("status")).toContainText("Role created.");
  await expect(page.getByRole("cell", { name: /Support/ }).first()).toBeVisible();
});
