// SPDX-License-Identifier: AGPL-3.0-only
// Live figures on an uploaded page must show the whole figure at every screen size:
// nothing inside a figure's frame may cut off its own content, and the drawing must
// fit the frame. This guards the bottom of circuits, which the lab's viewport cap cut.
import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

const samples = ["exercise-page.png", "parallel-circuit.png", "concave-mirror.png", "incline.png"];
const sizes = [
  { name: "phone", width: 375, height: 812 },
  { name: "tablet", width: 768, height: 1024 },
  { name: "desktop", width: 1920, height: 1080 },
];

async function upload(page: Page, name: string): Promise<string> {
  const response = await page.request.post("/api/doc", {
    multipart: {
      image: {
        name,
        mimeType: "image/png",
        buffer: readFileSync(new URL(`../../public/samples/${name}`, import.meta.url)),
      },
    },
  });
  expect(response.ok()).toBeTruthy();
  return (await response.json()).doc_id;
}

async function liveFigures(page: Page) {
  // Figures are found on the server first; the button acts on the figures listed.
  await expect(page.locator(".fig-row").first()).toBeVisible({ timeout: 180_000 });
  await page.getByRole("button", { name: /Bring all to life/ }).click();
  // Wait until no figure is still queued or being read, then check every live one.
  await expect
    .poll(
      () =>
        page.evaluate(() =>
          [...document.querySelectorAll(".fig-row")].every(
            (row) => !/queued|reading figure/.test(row.textContent || ""),
          ),
        ),
      { timeout: 240_000 },
    )
    .toBe(true);
  await page.waitForTimeout(1500);
  return page.evaluate(() =>
    [...document.querySelectorAll<HTMLIFrameElement>("iframe.sim-frame.on")].map((frame) => {
      const doc = frame.contentDocument!,
        win = frame.contentWindow!;
      const clipped = [...doc.querySelectorAll<HTMLElement>("*")]
        .filter((e) => {
          const style = win.getComputedStyle(e),
            rect = e.getBoundingClientRect();
          if (style.display === "none" || style.visibility === "hidden") return false;
          if (rect.width < 2 || rect.height < 2) return false;
          return (
            (style.overflowY !== "visible" && e.scrollHeight > e.clientHeight + 2) ||
            (style.overflowX !== "visible" && e.scrollWidth > e.clientWidth + 2)
          );
        })
        .map((e) => `${e.tagName}.${e.className} ${e.clientWidth}x${e.clientHeight} < ${e.scrollWidth}x${e.scrollHeight}`);
      const outside = [...doc.querySelectorAll("canvas, svg")]
        .map((e) => e.getBoundingClientRect())
        .filter((r) => r.width > 50 && r.height > 50)
        .filter((r) => r.bottom > win.innerHeight + 1 || r.right > win.innerWidth + 1)
        .map((r) => `${Math.round(r.right)}x${Math.round(r.bottom)} > ${win.innerWidth}x${win.innerHeight}`);
      return { domain: doc.documentElement.dataset.domain, clipped, outside };
    }),
  );
}

for (const size of sizes)
  test(`live figures are shown whole on a ${size.name} screen`, async ({ page }) => {
    test.setTimeout(900_000);
    await page.setViewportSize(size);
    for (const name of samples) {
      const id = await upload(page, name);
      await page.goto(`/?doc=${id}`);
      const figures = await liveFigures(page);
      expect(figures.length, name).toBeGreaterThan(0);
      for (const figure of figures) {
        expect(figure.clipped, `${name} ${figure.domain}: content cut off`).toEqual([]);
        expect(figure.outside, `${name} ${figure.domain}: drawing outside its frame`).toEqual([]);
      }
    }
  });
