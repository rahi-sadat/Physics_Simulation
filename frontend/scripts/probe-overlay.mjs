// SPDX-License-Identifier: AGPL-3.0-only
import { chromium } from "@playwright/test";
const base = "http://127.0.0.1:8010";
const fs = await import("node:fs");
const form = new FormData();
form.append("image", new Blob([fs.readFileSync(new URL("../../fixtures/pages/two_pages.pdf", import.meta.url))]), "p.pdf");
const doc = await (await fetch(base + "/api/doc", { method: "POST", body: form })).json();
const figs = (await (await fetch(`${base}/api/doc/${doc.doc_id}/page/1/figures`, { method: "POST" })).json()).figures;
const f = figs.find((x) => x.domain === "circuit");
const browser = await chromium.launch({ channel: "msedge" });
const page = await browser.newPage({ viewport: { width: 900, height: 700 } });
await page.goto(`${base}/lab.html?domain=circuit&embed=overlay&src=${encodeURIComponent(f.crop_url)}`);
await page.waitForFunction(() => window.circuitNet?.image?.width && window.circuitNet.image.width !== 606, null, { timeout: 120000 });
await page.waitForTimeout(1500);
const info = await page.evaluate(() => {
  const c = document.getElementById("overlay").getBoundingClientRect();
  const y = c.bottom + 20, x = c.x + c.width / 2;
  const chain = [];
  for (let el = document.elementFromPoint(x, y); el; el = el.parentElement)
    chain.push(`${el.tagName}.${el.className}#${el.id} bg=${getComputedStyle(el).backgroundColor} h=${Math.round(el.getBoundingClientRect().height)}`);
  return { canvas: c.toJSON(), region: window.circuitNet.meta.region, image: window.circuitNet.image.width + "x" + window.circuitNet.image.height, chain };
});
console.log(JSON.stringify(info, null, 1));
await page.screenshot({ path: process.argv[2] });
await browser.close();
