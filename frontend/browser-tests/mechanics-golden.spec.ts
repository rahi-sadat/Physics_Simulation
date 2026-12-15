// SPDX-License-Identifier: AGPL-3.0-only
import { test, expect, type Page } from "@playwright/test";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";

// Opt-in golden path through the real upload pipeline (MECHANICS_GOLDEN=1).
// Needs a running server whose MECHANICS_MODEL points at a local checkpoint.
// Synthetic authored fixtures only: this is a usability run, not accuracy.
const root = path.resolve(process.cwd(), "..");
const out = path.join(root, ".cache/interactive/golden.json");
const names = [
  "projectile_ground",
  "incline",
  "pendulum",
  "spring_horizontal",
  "atwood",
  "table_pulley",
  "incline_pulley",
  "collision",
  "pendulum_grid",
  "incline_ruled",
  "incline_mirrored",
  "projectile_mirrored",
  "spring_mirrored",
  "table_pulley_mirrored",
  "incline_pulley_mirrored",
];
const results: Record<string, unknown>[] = [];
const state = (page: Page) =>
  page.evaluate(() => (window as any).mechanicsWorkspace);

test.skip(!process.env.MECHANICS_GOLDEN, "opt-in golden path run");
// Save after every fixture, merged by name, so one failure never hides the rest.
test.afterEach(() => {
  mkdirSync(path.dirname(out), { recursive: true });
  let saved: Record<string, unknown>[] = [];
  try {
    saved = JSON.parse(readFileSync(out, "utf8"));
  } catch {
    saved = [];
  }
  for (const row of results.splice(0)) {
    saved = saved.filter((r) => r.fixture !== row.fixture);
    saved.push(row);
  }
  saved.sort(
    (a, b) =>
      names.indexOf(String(a.fixture)) - names.indexOf(String(b.fixture)),
  );
  writeFileSync(out, JSON.stringify(saved, null, 2));
});

for (const name of names)
  test(`golden path ${name}: upload, move, edit, drag`, async ({ page }) => {
    test.setTimeout(120000);
    const row: Record<string, unknown> = { fixture: name };
    results.push(row);
    await page.goto("/lab.html");
    await page.getByTestId("domain-switch").selectOption("mechanics");
    await page
      .getByTestId("mechanics-image")
      .setInputFiles(path.join(root, `fixtures/mechanics/${name}.png`));
    await expect
      .poll(async () => (await state(page)).analyzing, { timeout: 90000 })
      .toBe(false);
    let s = await state(page);
    row.archetype = s.project.scene.archetype;
    row.provenance = s.project.scene.meta.provenance;
    row.supported = !!s.supported;
    row.tentative = s.project.scene.warnings.some(
      (w: { code: string }) => w.code === "tentative_interpretation",
    );
    row.recognizer = await page.getByTestId("mechanics-recognizer").innerText();
    row.degraded = s.degraded;
    row.frame0 = s.frame0;
    row.render = s.renderExplanation;
    if (!s.supported) {
      row.result = "not simulated";
      return;
    }
    await page.locator('.mechanics-workspace [data-action="play"]').click();
    // Some runs end early (a spring reaching its compression limit), so look
    // for clear progress rather than a fixed time.
    await expect
      .poll(async () => (await state(page)).time, { timeout: 10000 })
      .toBeGreaterThan(0.05);
    await page.locator('.mechanics-workspace [data-action="pause"]').click();
    s = await state(page);
    const start = Object.values(s.initialState.positions)[0] as any,
      now = Object.values(s.currentState.positions)[0] as any;
    row.moved = Math.hypot(now.x - start.x, now.y - start.y) > 1e-4;
    const mass = page
      .locator('[data-parameter^="mass_"] input[type="number"]')
      .first();
    await mass.fill("3");
    await mass.press("Tab");
    s = await state(page);
    row.parameter_edit = Object.keys(s.project.parameter_overrides).some((k) =>
      k.endsWith(".mass"),
    );
    const handle = s.physicsHandles[0];
    row.handle = handle?.id ?? null;
    if (handle) {
      const before = JSON.stringify(s.project.parameter_overrides);
      const canvas = page.getByTestId("mechanics-canvas");
      const box = (await canvas.boundingBox())!;
      const size = await canvas.evaluate((c: HTMLCanvasElement) => ({
        w: c.width,
        h: c.height,
      }));
      const css = (p: number[]) => ({
        x: box.x + ((p[0] + s.padding.left) * s.dpr * box.width) / size.w,
        y: box.y + ((p[1] + s.padding.top) * s.dpr * box.height) / size.h,
      });
      const a = css(handle.point),
        b = css([handle.point[0] + 18, handle.point[1] - 12]);
      await page.mouse.move(a.x, a.y);
      await page.mouse.down();
      await page.mouse.move(b.x, b.y, { steps: 6 });
      await page.mouse.up();
      row.drag =
        JSON.stringify((await state(page)).project.parameter_overrides) !==
        before;
    }
    row.result = "simulated";
  });
