import { expect, test } from "@playwright/test";

import { signInAdmin, signUp, tag, unique } from "./helpers";

test("an announcement reaches each member in their language; preferences are kept", async ({ page, browser }) => {
  const t = tag();
  const fa = await browser.newContext();
  const fp = await fa.newPage();
  await signUp(fp, "fa", unique("ann-fa"), "مریم");
  const en = await browser.newContext();
  const ep = await en.newPage();
  await signUp(ep, "en", unique("ann-en"), "Ali");

  await signInAdmin(page);
  await page.goto("/en/admin/notifications");
  await page.getByLabel("Title in Persian").fill(`یلدا نزدیکه ${t}`);
  await page.getByLabel("Text in Persian").fill("برنامه‌های شب یلدا به‌زودی اضافه می‌شن.");
  await page.getByLabel("Title in English").fill(`Yalda is coming ${t}`);
  await page.getByLabel("Text in English").fill("Yalda Night events are coming soon.");
  await expect(page.getByLabel("Preview")).toContainText(`Yalda is coming ${t}`);
  await page.getByRole("button", { name: "Review and send" }).click();
  await page.getByRole("button", { name: "Send now" }).click();
  await expect(page.getByRole("status")).toContainText(/Sent to \d+ people/);

  // Persian member: the bell, then the list, in Persian (the worker fans it out).
  await expect
    .poll(async () => (await (await fp.request.get("/api/me/notifications/unread")).json()).unread, { timeout: 15_000 })
    .toBeGreaterThan(0);
  await fp.goto("/fa/account/notifications");
  await expect(fp.getByText(`یلدا نزدیکه ${t}`)).toBeVisible();
  await fp.getByRole("button", { name: "همه رو خونده‌شده کن" }).click();
  await expect(fp.getByRole("status")).toContainText("همه خونده شد");
  expect((await (await fp.request.get("/api/me/notifications/unread")).json()).unread).toBe(0);

  // English member turns off announcement emails; the account security row stays locked.
  await ep.goto("/en/account/notifications");
  await expect(ep.getByText(`Yalda is coming ${t}`)).toBeVisible();
  await ep.getByRole("link", { name: "Notification settings" }).click();
  await expect(ep.getByRole("checkbox", { name: "Account security: Email" })).toBeDisabled();
  await ep.getByRole("checkbox", { name: "Announcements: Email" }).uncheck();
  await expect(ep.getByRole("status")).toContainText("Saved.");
  await ep.reload();
  await expect(ep.getByRole("checkbox", { name: "Announcements: Email" })).not.toBeChecked();

  // The email log lists what was sent.
  await page.reload();
  await expect(page.getByRole("heading", { name: "Email log" })).toBeVisible();

  await fa.close();
  await en.close();
});

test("members can't send announcements", async ({ page }) => {
  await signUp(page, "en", unique("nosend"), "Bita");
  await page.goto("/en/admin/notifications");
  await expect(page.getByText("You don't have access to this.")).toBeVisible();
  const r = await page.request.post("/api/admin/announcements", {
    data: { title_en: "x", title_fa: "x", body_en: "x", body_fa: "x" },
    headers: { Origin: new URL(page.url()).origin },
  });
  expect(r.status()).toBe(403);
});
