// SPDX-License-Identifier: AGPL-3.0-only
﻿import { expect, test } from "@playwright/test";
import { fileURLToPath } from "node:url";

test("later PDF pages prepare while the student stays on the first simulation", async ({ page }) => {
  test.setTimeout(480_000);
  const sample = fileURLToPath(new URL("../../public/samples/two-page-chapter.pdf", import.meta.url));
  await page.goto("/");
  await page.locator("[data-file]").setInputFiles(sample);
  const pages = page.locator(".thumb");
  await expect(pages).toHaveCount(2);
  await expect(pages.nth(1)).toContainText("Ready", { timeout: 420_000 });
  await expect(pages.first()).toHaveAttribute("aria-current", "true");
  await expect(page.locator(".fig.live").first()).toBeVisible();
  await pages.nth(1).click();
  await expect(pages.nth(1)).toHaveAttribute("aria-current", "true");
  await expect(pages.nth(1)).toContainText("Ready", { timeout: 60_000 });
  await expect(page.locator(".fig.live")).toHaveCount(3);
});
