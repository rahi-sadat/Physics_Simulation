// SPDX-License-Identifier: AGPL-3.0-only
// Shape Bangla phrases with a real browser text engine and save alpha sprites.
// Usage (from repo root): node backend/tools/mechanics/synth/render_bangla.mjs <out_dir>
// Requires the frontend's Playwright and an installed Edge (or CIRCUIT_BROWSER_CHANNEL).
import { createRequire } from "node:module";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { resolve, dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "../../../..");
const require = createRequire(join(root, "frontend", "package.json"));
const { chromium } = require("playwright");

const out = resolve(process.argv[2] || join(root, ".cache", "mech_synth", "bangla"));
const bank = JSON.parse(readFileSync(join(here, "bangla_phrases.json"), "utf8"));
const SIZE = 96;

const faces = Object.entries(bank.fonts)
  .filter(([, f]) => f.file)
  .map(([, f]) => {
    const file = f.file.match(/^[A-Za-z]:/) ? f.file : join(root, f.file);
    // about:blank cannot load file:// fonts; embed the bytes instead.
    const data = readFileSync(file).toString("base64");
    return `@font-face{font-family:"${f.family}";src:url(data:font/ttf;base64,${data});}`;
  })
  .join("\n");

const browser = await chromium.launch({ channel: process.env.CIRCUIT_BROWSER_CHANNEL || "msedge" });
const page = await browser.newPage({ deviceScaleFactor: 1 });
const index = { size_px: SIZE, fonts: {}, phrases: bank.phrases };
for (const [key, font] of Object.entries(bank.fonts)) {
  const spans = Object.entries(bank.phrases)
    .map(
      ([id, text]) =>
        `<div><span id="p_${id}" style="font-family:'${font.family}';font-size:${SIZE}px;` +
        `line-height:1.9;padding:0 ${SIZE * 0.3}px;color:#000;white-space:nowrap">${text}</span></div>`,
    )
    .join("");
  await page.setContent(
    `<html><head><style>${faces} body{margin:0;background:transparent}</style></head><body>${spans}</body></html>`,
  );
  await page.evaluate(() => document.fonts.ready);
  const dir = join(out, key);
  mkdirSync(dir, { recursive: true });
  const used = await page.evaluate((family) => document.fonts.check(`16px "${family}"`, "ক"), font.family);
  index.fonts[key] = { family: font.family, available: used };
  for (const id of Object.keys(bank.phrases)) {
    await page.locator(`#p_${id}`).screenshot({ path: join(dir, `${id}.png`), omitBackground: true });
  }
}
writeFileSync(join(out, "index.json"), JSON.stringify(index, null, 2), "utf8");
await browser.close();
console.log(`wrote ${Object.keys(bank.phrases).length} phrases x ${Object.keys(bank.fonts).length} fonts to ${out}`);
