import { expect, test } from "@playwright/test";

import { signInAdmin } from "./helpers";

test("settings are saved, recorded and the public ones are published", async ({ page }) => {
  await signInAdmin(page);
  await page.goto("/en/admin/settings");
  const email = page.getByLabel(/Contact email/);
  await email.fill("team@example.org");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("status")).toContainText("Settings saved.");
  expect((await (await page.request.get("/api/config")).json()).settings["contact.email"]).toBe("team@example.org");

  await email.fill("not an email");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("alert").first()).toBeVisible();

  await email.fill("");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("status")).toContainText("Settings saved.");
  await page.goto("/en/admin/audit");
  await expect(page.getByRole("cell", { name: /Settings changed/ }).first()).toBeVisible();
});

test("features switch on and off on the server; paid ones stay off", async ({ page }) => {
  await signInAdmin(page);
  await page.goto("/en/admin/features");
  const events = page.getByRole("row", { name: /Events/ }).first();
  await events.getByRole("button", { name: /Turn on: Events/ }).click();
  await expect(page.getByRole("status")).toContainText("Events is on.");
  expect((await (await page.request.get("/api/config")).json()).features).toContain("events");

  const ticketing = page.getByRole("row", { name: /Ticket sales/ });
  await expect(ticketing.getByText("Needs commercial setup")).toBeVisible();
  await expect(ticketing.getByRole("button", { name: /Turn on/ })).toBeDisabled();
  const r = await page.request.put("/api/admin/features/ticketing", { data: { enabled: true }, headers: { Origin: new URL(page.url()).origin } });
  expect(r.status()).toBe(409);

  await events.getByRole("button", { name: /Turn off: Events/ }).click();
  await expect(page.getByRole("status")).toContainText("Events is off.");
  expect((await (await page.request.get("/api/config")).json()).features).not.toContain("events");
});
