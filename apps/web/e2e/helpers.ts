import { expect, type APIRequestContext, type Page } from "@playwright/test";

export const PASSWORD = "Correct-horse-42";
export const ADMIN = { email: process.env.E2E_ADMIN_EMAIL ?? "admin@example.com", password: process.env.E2E_ADMIN_PASSWORD ?? "Admin-pass-123" };

export function unique(prefix: string) {
  return `${prefix}-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;
}

/** The newest link to `path` in mail sent to `to` (API in development with HK_EMAIL_BACKEND=memory). */
export async function mailLink(request: APIRequestContext, to: string, path: string): Promise<string> {
  let found: string | undefined;
  await expect
    .poll(
      async () => {
        const rows = (await (await request.get(`/api/dev/outbox?to=${encodeURIComponent(to)}`)).json()) as { links: string[] }[];
        found = rows
          .flatMap((r) => r.links)
          .reverse()
          .find((l) => l.includes(path));
        return found;
      },
      { timeout: 15_000 },
    )
    .toBeTruthy();
  return new URL(found!).pathname + new URL(found!).search;
}

export async function signUp(page: Page, locale: "fa" | "en", email: string, name: string) {
  await page.goto(`/${locale}/sign-up`);
  await page.locator('input[name="display_name"]').fill(name);
  await page.locator('input[name="email"]').fill(email);
  await page.locator('input[name="password"]').fill(PASSWORD);
  await page.locator('form button[type="submit"]').click();
  await expect(page).toHaveURL(new RegExp(`/${locale}/verify-email\\?email=`));
  await page.goto(await mailLink(page.request, email, "/verify-email"));
  await expect(page).toHaveURL(new RegExp(`/${locale}/account$`));
}

export async function signIn(page: Page, email: string, password = PASSWORD, locale: "fa" | "en" = "en") {
  await page.goto(`/${locale}/sign-in`);
  await page.locator('input[name="email"]').fill(email);
  await page.locator('input[name="password"]').fill(password);
  await page.locator('form button[type="submit"]').click();
}

/** A small valid PNG for upload tests. */
export const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAABgAAAAQCAIAAACDRijCAAAAHElEQVR4nGPcLGTPQA3ARBVTRg0aNWjUoBFsEADueAEkSUF9hwAAAABJRU5ErkJggg==", "base64");

export function tag() {
  return `${Date.now() % 1_000_000}${Math.floor(Math.random() * 1000)}`;
}

/** The newest six-digit code emailed to `to` (administrators' sign-in and step-up codes) that differs from
 *  `previous` (the newest one before the action; the development outbox keeps only recent mail). */
export async function mailCode(request: APIRequestContext, to: string, previous = ""): Promise<string> {
  let code: string | undefined;
  await expect
    .poll(
      async () => {
        code = await lastCode(request, to);
        return code && code !== previous ? code : undefined;
      },
      { timeout: 15_000 },
    )
    .toBeTruthy();
  return code!;
}

export async function lastCode(request: APIRequestContext, to: string): Promise<string> {
  const rows = (await (await request.get(`/api/dev/outbox?to=${encodeURIComponent(to)}`)).json()) as { subject: string }[];
  // Persian mail writes the code in Persian digits.
  const ascii = (x: string) => x.replace(/[۰-۹]/g, (d) => String("۰۱۲۳۴۵۶۷۸۹".indexOf(d)));
  const codes = rows.map((r) => ascii(r.subject).match(/\b(\d{6})\b/)?.[1]).filter((c): c is string => !!c);
  return codes[codes.length - 1] ?? "";
}

/** Signs in as the administrator (password, then the emailed code) and waits for the account page. */
export async function signInAdmin(page: Page, locale: "fa" | "en" = "en") {
  const before = await lastCode(page.request, ADMIN.email);
  await signIn(page, ADMIN.email, ADMIN.password, locale);
  // The code page opens in the account's own language.
  await expect(page).toHaveURL(/\/(fa|en)\/sign-in\/code/);
  await page.locator('input[name="code"]').fill(await mailCode(page.request, ADMIN.email, before));
  await page.locator('form button[type="submit"]').click();
  await expect(page).toHaveURL(/\/account$/);
}
