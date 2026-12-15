// SPDX-License-Identifier: AGPL-3.0-only
// End-to-end check of the page explorer: opens a sample, waits for every figure to go live,
// screenshots the page, opens a slot, then the focus canvas. Usage:
//   node scripts/explore-run.mjs <outdir> [sampleIndex] [maxSeconds]
import { chromium } from "@playwright/test";
const [out, sample = "0", maxSeconds = "300", pageIndex = "0"] = process.argv.slice(2);
const browser = await chromium.launch({ channel: process.env.CIRCUIT_BROWSER_CHANNEL || "msedge" });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.on("pageerror", (e) => console.log("pageerror:", e.message));
page.on("console", (m) => m.type() === "error" && console.log("console:", m.text().slice(0, 200)));
await page.goto("http://127.0.0.1:8010/");
const t0 = Date.now();
await page.click(`[data-sample="${sample}"]`);
await page.waitForSelector(".explorer:not([hidden]) .fig", { timeout: 180000 });
if (+pageIndex > 0) {
  await page.click(`.thumb >> nth=${pageIndex}`);
  await page.waitForTimeout(500);
  await page.waitForSelector(".explorer:not([hidden]) .fig", { timeout: 180000 });
}
console.log("figures found after", ((Date.now() - t0) / 1000).toFixed(1), "s");
await page.waitForTimeout(800);
await page.screenshot({ path: `${out}/ex-0-found.png` });
let last = "";
for (let i = 0; i < +maxSeconds / 3; i++) {
  const states = await page.$$eval(".fig-row", (rows) =>
    rows.map((r) => r.querySelector("strong")?.textContent + " → " + r.querySelector(".state")?.textContent).join(" | "));
  if (states !== last) { console.log(((Date.now() - t0) / 1000).toFixed(0) + "s", states); last = states; }
  if (!/queued|reading|ready/.test(states)) break;
  await page.waitForTimeout(3000);
}
await page.waitForTimeout(2500);
await page.screenshot({ path: `${out}/ex-1-live.png` });
const params = await page.$("[aria-label=\"Parameters and worked solution\"]");
if (params) {
  await params.click();
  await page.waitForTimeout(1600);
  await page.screenshot({ path: `${out}/ex-2-slot.png` });
  await page.click(".slot-head .btn:not(.icon)");
  await page.waitForTimeout(1600);
  await page.screenshot({ path: `${out}/ex-3-focus.png` });
  await page.keyboard.press("Escape");
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${out}/ex-4-back.png` });
}
await browser.close();
