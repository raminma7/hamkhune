import { expect, test, type APIRequestContext } from "@playwright/test";

import { signInAdmin } from "./helpers";

// ISO keeps XA–XZ and XTS for private and test use, so these never clash with real data.
const CODE = "XQ";
const CURRENCY = "XTS";
const ZONE = "America/Toronto";

/** Removes what this spec creates (also left-overs of an earlier, interrupted run). */
async function cleanup(request: APIRequestContext) {
  const countries = (await (await request.get(`/api/admin/geo/countries?q=${CODE}`)).json()).items ?? [];
  for (const c of countries.filter((x: { code: string }) => x.code === CODE)) {
    const cities = (await (await request.get(`/api/admin/geo/countries/${c.id}/cities`)).json()).items;
    for (const x of cities) await request.delete(`/api/admin/geo/cities/${x.id}`);
    for (const r of await (await request.get(`/api/admin/geo/countries/${c.id}/regions`)).json()) await request.delete(`/api/admin/geo/regions/${r.id}`);
    await request.delete(`/api/admin/geo/countries/${c.id}`);
  }
  for (const c of await (await request.get("/api/admin/currencies")).json()) if (c.code === CURRENCY) await request.delete(`/api/admin/currencies/${c.id}`);
  await request.delete(`/api/admin/timezones/${ZONE}`);
}

test("an administrator builds a country, region and city in Persian, and only enabled places are public", async ({ page }) => {
  await signInAdmin(page);
  await cleanup(page.request);

  // Timezone from the IANA database.
  await page.goto("/fa/admin/timezones");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await page.getByRole("search").getByRole("textbox").fill("Toronto");
  await page.getByRole("search").getByRole("button").click();
  await page.getByRole("button", { name: "اضافه کن" }).click();
  await expect(page.getByRole("status")).toContainText("America/Toronto اضافه شد");

  // Currency.
  await page.goto("/fa/admin/currencies");
  await page.getByRole("button", { name: "واحد پول تازه" }).click();
  const cur = page.getByRole("dialog");
  await cur.getByLabel("کد", { exact: true }).fill(CURRENCY);
  await cur.getByLabel("اسم فارسی").fill("پول آزمایشی");
  await cur.getByLabel("اسم انگلیسی").fill("Test currency");
  await cur.getByRole("button", { name: "ذخیره" }).click();
  await expect(page.getByRole("status")).toContainText("واحد پول اضافه شد");

  // Country.
  await page.goto("/fa/admin/geography");
  await page.getByRole("button", { name: "کشور تازه" }).click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("کد", { exact: true }).fill(CODE);
  await dlg.getByLabel("اسم فارسی").fill("سرزمین آزمایشی");
  await dlg.getByLabel("اسم انگلیسی").fill("Testland");
  await dlg.getByLabel("واحد پول پیش‌فرض").selectOption({ label: `${CURRENCY} · پول آزمایشی` });
  await dlg.getByLabel("منطقه‌ی زمانی پیش‌فرض").selectOption(ZONE);
  await dlg.getByRole("checkbox", { name: /فعال/ }).check();
  await dlg.getByRole("button", { name: "ذخیره" }).click();
  await expect(page.getByRole("status")).toContainText("کشور اضافه شد");
  await page.getByRole("link", { name: "سرزمین آزمایشی" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("سرزمین آزمایشی");

  // Region and city.
  await page.getByRole("button", { name: "استان یا ایالت تازه" }).click();
  await page.getByRole("dialog").getByLabel("اسم فارسی").fill("استان یک");
  await page.getByRole("dialog").getByLabel("اسم انگلیسی").fill("Province One");
  await page.getByRole("dialog").getByRole("button", { name: "ذخیره" }).click();
  await expect(page.getByRole("status")).toContainText("استان یا ایالت اضافه شد");
  await page.getByRole("button", { name: "شهر تازه" }).click();
  const city = page.getByRole("dialog");
  await city.getByLabel("اسم فارسی").fill("شهر نمونه");
  await city.getByLabel("اسم انگلیسی").fill("Sample City");
  await city.getByLabel("اسم آدرس").fill("sample-city");
  await city.getByLabel("استان یا ایالت").selectOption({ label: "استان یک" });
  await city.getByRole("button", { name: "ذخیره" }).click();
  await expect(page.getByRole("status")).toContainText("شهر اضافه شد");
  await expect(page.getByRole("cell", { name: /شهر نمونه/ })).toBeVisible();

  // Public lists show it, with both names.
  const pub = await (await page.request.get("/api/geo/countries")).json();
  expect(pub.find((c: { code: string }) => c.code === CODE)).toMatchObject({ name_fa: "سرزمین آزمایشی", default_currency: CURRENCY, default_timezone: ZONE });
  expect((await (await page.request.get(`/api/geo/countries/${CODE}/cities`)).json()).map((c: { slug: string }) => c.slug)).toEqual(["sample-city"]);

  // A disabled region hides its cities.
  await page.getByRole("region", { name: "استان‌ها و ایالت‌ها" }).getByRole("row", { name: /استان یک/ }).getByRole("button", { name: "ویرایش" }).click();
  await page.getByRole("dialog").getByRole("checkbox").uncheck();
  await page.getByRole("dialog").getByRole("button", { name: "ذخیره" }).click();
  await expect(page.getByRole("status")).toContainText("ذخیره شد");
  expect(await (await page.request.get(`/api/geo/countries/${CODE}/cities`)).json()).toEqual([]);

  // Something in use can't be deleted.
  await page.getByRole("region", { name: "استان‌ها و ایالت‌ها" }).getByRole("row", { name: /استان یک/ }).getByRole("button", { name: "حذف" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "حذف" }).click();
  await expect(page.locator(".hk-alert-danger")).toContainText("هنوز داره استفاده می‌شه");

  await cleanup(page.request);
});

test("people without the permission can't manage places", async ({ page }) => {
  const r = await page.request.get("/api/admin/geo/countries");
  expect(r.status()).toBe(401);
});
