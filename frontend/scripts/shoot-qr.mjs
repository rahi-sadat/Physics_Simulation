// SPDX-License-Identifier: AGPL-3.0-only
import { chromium } from "@playwright/test";
const browser = await chromium.launch({ channel: "msedge" });
const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
await page.goto("http://127.0.0.1:8010/");
await page.click(".nav [data-phone]");
await page.waitForTimeout(1500);
await page.screenshot({ path: process.argv[2] });
await browser.close();
