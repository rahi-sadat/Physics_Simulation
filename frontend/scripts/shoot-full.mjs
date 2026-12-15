// SPDX-License-Identifier: AGPL-3.0-only
// Full-page screenshot: node scripts/shoot-full.mjs <url> <out.png> [width] [theme]
import { chromium } from "@playwright/test";
const [url, out, w = "1440", theme = ""] = process.argv.slice(2);
const browser = await chromium.launch({ channel: process.env.CIRCUIT_BROWSER_CHANNEL || "msedge" });
const page = await browser.newPage({ viewport: { width: +w, height: 900 } });
if (theme) await page.addInitScript((t) => localStorage.setItem("lp-theme", t), theme);
await page.goto(url);
await page.waitForTimeout(1200);
for (let y = 0; y < 4000; y += 600) { await page.mouse.wheel(0, 600); await page.waitForTimeout(250); }
await page.waitForTimeout(1200);
await page.screenshot({ path: out, fullPage: true });
await browser.close();
