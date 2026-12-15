// SPDX-License-Identifier: AGPL-3.0-only
import { test, expect, type Page } from "@playwright/test";
import { mkdirSync, readdirSync, writeFileSync } from "node:fs";
import path from "node:path";

// Opt-in run of real diagrams through the full upload pipeline:
//   MECHANICS_REAL_DIR=<folder of images> npx playwright test mechanics-real-images
// Needs a running server with the installed detector and OCR. For each image it
// records the recognised system, whether the page itself moves (sprites, not an
// overlay fallback), which printed labels are live-bound, then plays, edits the
// printed value, drags a handle and saves a screenshot after each step.
const dir = process.env.MECHANICS_REAL_DIR ?? "";
const root = path.resolve(process.cwd(), "..");
const out = path.join(root, ".cache/mech-real-browser");
const images = dir
  ? readdirSync(dir)
      .filter((f) => /\.(png|jpe?g|webp)$/i.test(f))
      .sort()
  : [];
const results: Record<string, unknown>[] = [];
const state = (page: Page) =>
  page.evaluate(() => (window as any).mechanicsWorkspace);

test.skip(!dir, "opt-in: set MECHANICS_REAL_DIR");
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() =>
    localStorage.setItem("mechanics-inspect", "open"),
  );
});
test.afterAll(() => {
  mkdirSync(out, { recursive: true });
  writeFileSync(
    path.join(out, "results.json"),
    JSON.stringify(results, null, 2),
  );
});

// Printed values worth editing first, per system.
const PRIMARY = [
  "launch_speed",
  "launch_angle",
  "theta_",
  "release_angle",
  "mass_",
];

for (const name of images)
  test(`real image ${name}: upload, move, edit printed value, drag`, async ({
    page,
  }) => {
    test.setTimeout(240000);
    const stem = name.replace(/\.[^.]+$/, "").slice(0, 40);
    const shot = (step: string) =>
      page
        .getByTestId("mechanics-canvas")
        .screenshot({ path: path.join(out, `${stem}-${step}.png`) });
    const row: Record<string, unknown> = { image: name };
    results.push(row);
    mkdirSync(out, { recursive: true });
    await page.goto("/lab.html");
    await page.getByTestId("domain-switch").selectOption("mechanics");
    await page
      .getByTestId("mechanics-image")
      .setInputFiles(path.join(dir, name));
    await expect
      .poll(async () => (await state(page)).analyzing, { timeout: 200000 })
      .toBe(false);
    let s = await state(page);
    const scene = s.project.scene;
    row.archetype = scene.archetype;
    row.provenance = scene.meta.provenance;
    row.supported = !!s.supported;
    row.degraded = s.degraded;
    row.render = s.renderExplanation;
    row.frame0 = s.frame0;
    row.background = s.backgroundChecks;
    row.assumed_parts = [
      ...scene.bodies,
      ...scene.surfaces,
      ...scene.links,
      ...scene.pulleys,
    ]
      .map((o: { id: string }) => o.id)
      .filter((id: string) => id.startsWith("assumed_"));
    const bound = scene.bindings.filter(
      (b: { labels: string[] }) => b.labels.length > 0,
    );
    row.live_labels = bound.map((b: { id: string; labels: string[] }) => {
      const text = b.labels
        .map(
          (id) =>
            scene.annotations.find((a: { id: string }) => a.id === id)?.geometry
              ?.text,
        )
        .join(" | ");
      return `${b.id} <- ${text}`;
    });
    await shot("1-analyzed");
    if (!s.supported) {
      row.result = "not simulated";
      return;
    }
    await page.locator('.mechanics-workspace [data-action="play"]').click();
    await expect
      .poll(async () => (await state(page)).time, { timeout: 15000 })
      .toBeGreaterThan(0.3);
    await page.locator('.mechanics-workspace [data-action="pause"]').click();
    s = await state(page);
    const start = Object.values(s.initialState.positions)[0] as any,
      now = Object.values(s.currentState.positions)[0] as any;
    row.moved = Math.hypot(now.x - start.x, now.y - start.y) > 1e-4;
    await shot("2-playing");
    // Edit a live-bound printed value if there is one, else the primary one.
    const ids: string[] = scene.bindings.map((b: { id: string }) => b.id);
    const pick =
      bound.find((b: { id: string }) => PRIMARY.some((p) => b.id.startsWith(p)))
        ?.id ??
      PRIMARY.map((p) => ids.find((id) => id.startsWith(p))).find(Boolean);
    row.edited = pick ?? null;
    if (pick) {
      const input = page.locator(
        `[data-parameter="${pick}"] input[type="number"]`,
      );
      if (await input.count()) {
        const before = Number(await input.first().inputValue());
        const after = Number((before * 1.25 || 1).toFixed(2));
        if (await input.first().isEditable()) {
          await input.first().fill(String(after));
          await input.first().press("Tab");
          s = await state(page);
          row.edit_applied =
            Object.keys(s.project.parameter_overrides).length > 0;
          row.edit = `${before} -> ${after}`;
        } else row.edit_applied = "locked";
      }
    }
    await shot("3-edited");
    s = await state(page);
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
        b = css([handle.point[0] + 30, handle.point[1] - 20]);
      await page.mouse.move(a.x, a.y);
      await page.mouse.down();
      await page.mouse.move(b.x, b.y, { steps: 8 });
      await page.waitForTimeout(150);
      await page.mouse.up();
      row.drag =
        JSON.stringify((await state(page)).project.parameter_overrides) !==
        before;
      await shot("4-dragged");
    }
    row.result = "simulated";
  });
