import { expect, test } from "@playwright/test";

import { PNG, signInAdmin, signUp, tag, unique } from "./helpers";

test("a member uploads in Persian; another reports it; the administrator suspends and reinstates it; both are told", async ({ page, browser }) => {
  const name = `poster-${tag()}.png`;
  const owner = await browser.newContext();
  const op = await owner.newPage();
  await signUp(op, "fa", unique("owner"), "سارا");

  // Upload (the file's content is checked on the server).
  await op.goto("/fa/account/media");
  await expect(op.locator("html")).toHaveAttribute("dir", "rtl");
  await op.locator("#hk-upload").setInputFiles({ name, mimeType: "image/png", buffer: PNG });
  await expect(op.getByRole("status").first()).toContainText("آپلود شد");
  const card = op.getByRole("article", { name });
  await expect(card.getByText("منتشرشده")).toBeVisible();
  // A disguised file is refused.
  await op.locator("#hk-upload").setInputFiles({ name: "photo.png", mimeType: "image/png", buffer: Buffer.from("<html><script>alert(1)</script></html>") });
  await expect(op.locator(".hk-alert-danger")).toContainText("این نوع فایل قبول نمی‌شه");
  const mine = await (await op.request.get("/api/me/media")).json();
  const id = mine.items.find((m: { original_name: string }) => m.original_name === name).id;

  // Another member reports it from its page, in English.
  const rc = await browser.newContext();
  const rp = await rc.newPage();
  await signUp(rp, "en", unique("reporter"), "Reza");
  await rp.goto(`/en/media/${id}`);
  await expect(rp.locator("html")).toHaveAttribute("dir", "ltr");
  await rp.getByRole("button", { name: "Report" }).click();
  const dlg = rp.getByRole("dialog");
  await dlg.getByLabel("Reason").selectOption({ label: "Spam or advertising" });
  await dlg.getByLabel("Details").fill("Looks like an ad");
  await dlg.getByRole("button", { name: "Send report" }).click();
  await expect(rp.getByRole("status")).toContainText("Thanks.");

  // The administrator resolves the report and suspends the file.
  await signInAdmin(page);
  await page.goto("/en/admin/reports");
  const report = page.getByRole("listitem").filter({ hasText: name });
  await expect(report.getByText("Looks like an ad")).toBeVisible();
  await report.getByRole("button", { name: "Resolve" }).click();
  const resolve = page.getByRole("dialog");
  await resolve.getByRole("checkbox", { name: /Also suspend the item/ }).check();
  await resolve.getByLabel("Reason").selectOption({ label: "Spam or advertising" });
  await resolve.getByLabel("Note for the owner").fill("Please don't post ads");
  await resolve.getByRole("button", { name: "Resolve" }).click();
  await expect(page.getByRole("status")).toContainText("Report resolved.");

  // The owner sees it in Persian, with the reason, and the file is hidden from others.
  await op.goto("/fa/account/notifications");
  await expect(op.getByText("محتوات تعلیق شد")).toBeVisible();
  await expect(op.getByText(/دلیل: اسپم یا تبلیغ/)).toBeVisible();
  await expect(op.getByRole("link", { name: /اعلان‌ها: ۱ تازه/ })).toBeVisible();
  expect((await rp.request.get(`/api/media/${id}/file`)).status()).toBe(404);
  // The reporter hears back.
  await rp.goto("/en/account/notifications");
  await expect(rp.getByText("Your report was reviewed")).toBeVisible();

  // History, then reinstate from the moderation queue.
  await page.goto("/en/admin/moderation");
  await page.getByRole("button", { name: "Suspended" }).click();
  const item = page.getByRole("article", { name });
  await item.getByRole("button", { name: "History" }).click();
  await expect(page.getByRole("dialog").getByText("Please don't post ads")).toBeVisible();
  await page.getByRole("dialog").getByRole("button", { name: "Close" }).click();
  await item.getByRole("button", { name: "Reinstate" }).click();
  await expect(page.getByRole("status")).toContainText("is published");
  expect((await rp.request.get(`/api/media/${id}/file`)).status()).toBe(200);

  await owner.close();
  await rc.close();
});

test("with review before publishing, an upload waits and the administrator approves it in Persian", async ({ page, browser }) => {
  await signInAdmin(page);
  const origin = new URL(page.url()).origin;
  const set = (on: boolean) => page.request.put("/api/admin/settings", { data: { values: { "moderation.media_pre_approval": on } }, headers: { Origin: origin } });
  expect((await set(true)).status()).toBe(200);
  try {
    const name = `menu-${tag()}.png`;
    const ctx = await browser.newContext();
    const op = await ctx.newPage();
    await signUp(op, "en", unique("waiting"), "Nima");
    await op.goto("/en/account/media");
    await expect(op.getByText("New files are checked by the Hamkhuneh team")).toBeVisible();
    await op.locator("#hk-upload").setInputFiles({ name, mimeType: "image/png", buffer: PNG });
    await expect(op.getByRole("article", { name }).getByText("Waiting for review")).toBeVisible();

    await page.goto("/fa/admin/moderation");
    const item = page.getByRole("article", { name });
    await item.getByRole("button", { name: "تأیید کن" }).click();
    await expect(page.getByRole("status")).toContainText("منتشر شد");
    await op.goto("/en/account/notifications");
    await expect(op.getByText("Your content is published")).toBeVisible();
    await ctx.close();
  } finally {
    await set(false);
  }
});
