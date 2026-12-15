// SPDX-License-Identifier: AGPL-3.0-only
// Screenshot helper for visual review: node scripts/shoot.mjs <url> <out.png> [width] [height] [waitMs] [action]
import { chromium } from "@playwright/test";
const [url, out, w = "1440", h = "900", wait = "1500", action = ""] = process.argv.slice(2);
const browser = await chromium.launch({ channel: process.env.CIRCUIT_BROWSER_CHANNEL || "msedge" });
const page = await browser.newPage({ viewport: { width: +w, height: +h } });
page.on("console", (m) => m.type() === "error" && console.log("console:", m.text()));
page.on("pageerror", (e) => console.log("pageerror:", e.message));
await page.goto(url);
await page.waitForTimeout(+wait);
if (action === "scroll") { await page.mouse.wheel(0, 900); await page.waitForTimeout(1200); }
await page.screenshot({ path: out });
await browser.close();
