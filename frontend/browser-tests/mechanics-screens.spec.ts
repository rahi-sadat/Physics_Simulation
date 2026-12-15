// SPDX-License-Identifier: AGPL-3.0-only
import { test, expect, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import path from "node:path";

// Writes review screenshots to .cache/interactive/screens/<label>-*.png and checks
// that the mechanics workspace never scrolls horizontally at phone width.
const label = process.env.MECHANICS_SCREEN_LABEL || "current";
const out = path.resolve(process.cwd(), "..", ".cache/interactive/screens");
const state = (page: Page) =>
  page.evaluate(() => (window as any).mechanicsWorkspace);

for (const [width, height] of [
  [1440, 1000],
  [390, 844],
] as const)
  for (const theme of ["light", "dark"] as const)
    test(`mechanics screen ${width} ${theme}`, async ({ page }) => {
      mkdirSync(out, { recursive: true });
      await page.setViewportSize({ width, height });
      await page.addInitScript(
        (theme) => localStorage.setItem("circuit-theme", theme),
        theme,
      );
      await page.goto("/lab.html");
      await page.getByTestId("domain-switch").selectOption("mechanics");
      await page.getByTestId("mechanics-fixture").selectOption("pendulum");
      await expect(page.getByTestId("mechanics-workspace")).toHaveAttribute(
        "data-ready",
        "true",
      );
      expect((await state(page)).supported).toBe(true);
      await page.screenshot({
        path: path.join(out, `${label}-${width}-${theme}.png`),
        fullPage: true,
      });
      const overflow = await page.evaluate(
        () =>
          document.documentElement.scrollWidth -
          document.documentElement.clientWidth,
      );
      expect(overflow).toBeLessThanOrEqual(0);
    });

test("default screen: diagram, playback and parameters; everything else in a collapsed Inspect", async ({
  page,
}) => {
  await page.goto("/lab.html");
  await page.getByTestId("domain-switch").selectOption("mechanics");
  await page.getByTestId("mechanics-fixture").selectOption("pendulum");
  await expect(page.getByTestId("mechanics-workspace")).toHaveAttribute(
    "data-ready",
    "true",
  );
  const visible = (selector: string) =>
    expect(page.locator(`.mechanics-workspace ${selector}`)).toBeVisible();
  const hidden = (selector: string) =>
    expect(page.locator(`.mechanics-workspace ${selector}`)).toBeHidden();
  await visible('[data-testid="mechanics-canvas"]');
  await visible('[data-testid="mechanics-dropzone"]');
  for (const name of ["play", "pause", "reset"])
    await visible(`[data-action="${name}"]`);
  await visible('[data-field="speed"]');
  await visible('[data-parameter="angle"]');
  await expect(page.getByTestId("mechanics-inspect")).not.toHaveAttribute(
    "open",
    "",
  );
  for (const name of ["explore", "edit_scene", "export_project", "run"])
    await hidden(`[data-action="${name}"]`);
  await hidden('[data-testid="mechanics-provenance"]');
  await hidden('[data-testid="mechanics-warnings"]');
  // The fixture keeps assumed Values, so the single contextual fix action shows.
  await visible('[data-action="fix_interpretation"]');
  await page
    .locator('.mechanics-workspace [data-action="fix_interpretation"]')
    .click();
  await expect(page.getByTestId("mechanics-inspect")).toHaveAttribute(
    "open",
    "",
  );
  await visible('[data-action="explore"]');
  await page.locator('.mechanics-workspace [data-action="explore"]').click();
  // Editing a field moves the drawn object and its handle.
  const before = (await state(page)).physicsHandles[0].point;
  const number = page.locator('[data-parameter="angle"] input[type="number"]');
  await number.fill("-30");
  await number.press("Tab");
  const after = (await state(page)).physicsHandles[0].point;
  expect(after[0]).toBeLessThan(before[0]);
});
