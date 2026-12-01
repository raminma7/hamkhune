import { expect, test } from "@playwright/test";

import { mailLink, PASSWORD, signIn, signUp, unique } from "./helpers";

test("Persian sign-up, confirmation and account, right to left", async ({ page }) => {
  const email = unique("fa");
  await page.goto("/fa/sign-up");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.locator("html")).toHaveAttribute("lang", "fa");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("به هم‌خونه بپیوند");
  await signUp(page, "fa", email, "سارا");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("مشخصاتت");
  await expect(page.getByText("عضو", { exact: true })).toBeVisible();
  // Persian digits in dates.
  await expect(page.getByText(/عضو از .*[۰-۹]/)).toBeVisible();
});

test("English sign-up, left to right, and the confirmation email is in English", async ({ page }) => {
  const email = unique("en");
  await signUp(page, "en", email, "Sam");
  await expect(page.locator("html")).toHaveAttribute("dir", "ltr");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Your profile");
  const rows = await (await page.request.get(`/api/dev/outbox?to=${encodeURIComponent(email)}`)).json();
  expect(rows[0].subject).toBe("Confirm your email");
});

test("a path without a language goes to the browser's language, then to the remembered one", async ({ browser }) => {
  const ctx = await browser.newContext({ locale: "fa-IR", extraHTTPHeaders: { "Accept-Language": "fa-IR,fa;q=0.9,en;q=0.5" } });
  const page = await ctx.newPage();
  await page.goto("/");
  await expect(page).toHaveURL(/\/fa$/);
  await page.getByRole("button", { name: "English" }).first().click();
  await expect(page).toHaveURL(/\/en$/);
  await page.goto("/sign-in");
  await expect(page).toHaveURL(/\/en\/sign-in$/);
  await ctx.close();
});

test("the account's language follows the person across sign-ins", async ({ page, context }) => {
  const email = unique("lang");
  await signUp(page, "fa", email, "نیما");
  await page.getByRole("button", { name: "English" }).first().click();
  await expect(page).toHaveURL(/\/en\/account$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Your profile");
  await page.getByRole("button", { name: "Sign out" }).click();
  await context.clearCookies();
  await signIn(page, email, PASSWORD, "fa");
  await expect(page).toHaveURL(/\/en\/account$/);
});

test("wrong password, then reset by email signs other devices out", async ({ page, browser }) => {
  const email = unique("reset");
  await signUp(page, "en", email, "Reza");
  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page, email, "Wrong-password-1");
  await expect(page.locator(".hk-alert-danger")).toHaveText("The email or password is wrong.");

  const other = await browser.newContext();
  const phone = await other.newPage();
  await signIn(phone, email);
  await expect(phone).toHaveURL(/\/en\/account$/);

  await page.goto("/en/forgot-password");
  await page.locator('input[name="email"]').fill(email);
  await page.getByRole("button", { name: "Send the link" }).click();
  await expect(page.getByRole("status")).toContainText("If an account uses this address");
  await page.goto(await mailLink(page.request, email, "/reset-password"));
  await page.locator('input[name="password"]').fill("short");
  await page.locator('input[name="confirm"]').fill("short");
  await page.getByRole("button", { name: "Save the new password" }).click();
  await expect(page.getByText("Use at least 10 characters.")).toBeVisible();
  await page.locator('input[name="password"]').fill("Brand-new-pass-7");
  await page.locator('input[name="confirm"]').fill("Brand-new-pass-7");
  await page.getByRole("button", { name: "Save the new password" }).click();
  await expect(page).toHaveURL(/\/en\/sign-in\?reset=1$/);
  await signIn(page, email, "Brand-new-pass-7");
  await expect(page).toHaveURL(/\/en\/account$/);

  await phone.goto("/en/account");
  await expect(phone).toHaveURL(/\/en\/sign-in/);
  await other.close();
});

test("sessions: see devices and sign the others out", async ({ page, browser }) => {
  const email = unique("sess");
  await signUp(page, "en", email, "Leila");
  const other = await browser.newContext();
  const phone = await other.newPage();
  await signIn(phone, email);
  await expect(phone).toHaveURL(/\/en\/account$/);
  await page.goto("/en/account/security");
  await expect(page.getByText("This device")).toBeVisible();
  await page.getByRole("button", { name: "Sign out other devices" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Sign out other devices" }).click();
  await expect(page.getByRole("button", { name: "Sign out other devices" })).toHaveCount(0);
  await phone.goto("/en/account");
  await expect(phone).toHaveURL(/\/en\/sign-in/);
  await other.close();
});

test("guests are sent to sign-in and back", async ({ page }) => {
  await page.goto("/fa/account/security");
  await expect(page).toHaveURL(/\/fa\/sign-in\?next=%2Ffa%2Faccount%2Fsecurity$/);
});
