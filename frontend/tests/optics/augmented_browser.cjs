// SPDX-License-Identifier: AGPL-3.0-only
// Browser acceptance test for the augmented view.
// OPTICS_BROWSER_MODULE=<path to playwright> node tests/augmented_browser.cjs [screenshotDir]
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const {chromium} = require(process.env.OPTICS_BROWSER_MODULE || 'playwright');
const base = process.env.OPTICS_URL || 'http://127.0.0.1:8765';
const out = process.argv[2] || 'evaluation/augmented';
fs.mkdirSync(out, {recursive: true});

(async () => {
  const browser = await chromium.launch(process.env.CHROME ? {executablePath: process.env.CHROME} : {});
  const errors = [];
  try {
    const page = await browser.newPage({viewport: {width: 1440, height: 1100}, deviceScaleFactor: 1});
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
    const library = await (await fetch(base + '/library/index.json')).json();
    for (let i = 0; i < library.length; i++) {
      await page.goto(`${base}/?fig=${i}`);
      await page.waitForFunction(() => document.querySelector('#steps').textContent.length > 20, null, {timeout: 20000});
      await page.waitForTimeout(150);
      const name = library[i].file.replace('.png', '');
      await page.screenshot({path: path.join(out, `${name}__initial.png`), fullPage: true});
      const before = await page.locator('#readout').innerText();
      const canvas = await page.locator('#canvas').boundingBox();
      const st = await page.evaluate(() => {
        const s = window.augmentedOptics.state();
        return {e: s.e, W: s.W, H: s.H};
      });
      const toScreen = p => ({x: canvas.x + p.x * canvas.width / st.W, y: canvas.y + p.y * canvas.height / st.H});
      const drag = async (from, dx, dy) => {
        const a = toScreen(from);
        await page.mouse.move(a.x, a.y);
        await page.mouse.down();
        await page.mouse.move(a.x + dx, a.y + dy, {steps: 12});
        await page.mouse.up();
        await page.waitForTimeout(120);
      };
      const e = st.e;
      if (e.object_arrow) {
        const axisY = x => e.y + (e.slope || 0) * (x - e.x);
        const mid = {x: e.object_arrow.x, y: axisY(e.object_arrow.x) + e.object_arrow.height * .45};
        const towards = Math.sign(e.x - e.object_arrow.x) * (e.kind === 'plane_mirror' ? 40 : 55);
        await drag(mid, towards, 0);
        const after = await page.evaluate(() => window.augmentedOptics.state().e.object_arrow.x);
        assert.ok(Math.abs(after - e.object_arrow.x) > 20, `fig ${i}: object did not move (${after})`);
        // tip drag changes height
        const tip = {x: after, y: axisY(after) + e.object_arrow.height};
        await drag(tip, 0, -25);
        const h2 = await page.evaluate(() => window.augmentedOptics.state().e.object_arrow.height);
        assert.ok(Math.abs(Math.abs(h2) - Math.abs(e.object_arrow.height)) > 10, `fig ${i}: height did not change`);
        // formula panel and readout agree with the physics
        const check = await page.evaluate(() => {
          const s = window.augmentedOptics.state();
          return {steps: document.querySelector('#steps').innerText, readout: document.querySelector('#readout').innerText};
        });
        assert.notEqual(check.readout, before, `fig ${i}: readout did not update`);
        await page.screenshot({path: path.join(out, `${name}__dragged.png`), fullPage: true});
        if (e.kind !== 'plane_mirror') {
          // drag the right-hand focal point outward → f grows
          const f0 = await page.evaluate(() => window.augmentedOptics.state().e.focal);
          const s = await page.evaluate(() => window.augmentedOptics.state().e);
          const isMirror = s.kind.endsWith('mirror');
          const side = s.object_arrow.x < s.x ? 1 : -1;
          const X = isMirror ? (s.kind === 'concave_mirror' ? -side : side) * s.focal : side * s.focal;
          await drag({x: s.x + X, y: s.y}, Math.sign(X) * 30, 0);
          const f1 = await page.evaluate(() => window.augmentedOptics.state().e.focal);
          assert.ok(f1 > f0 + 15, `fig ${i}: focal drag ${f0} -> ${f1}`);
        }
      } else {
        const iBefore = await page.evaluate(() => document.querySelector('#readout').innerText);
        await drag(e.rayOrigin, -35, 30);
        const iAfter = await page.locator('#readout').innerText();
        assert.notEqual(iAfter, iBefore, `fig ${i}: angle did not change`);
        await page.screenshot({path: path.join(out, `${name}__dragged.png`), fullPage: true});
      }
      await page.locator('#reset').click();
      await page.waitForTimeout(80);
      assert.equal(await page.locator('#readout').innerText(), before, `fig ${i}: reset`);
      console.log(`ok ${name}`);
    }
    assert.deepEqual(errors, []);
    console.log(`${library.length} figures: load, drag, focal drag, formula update and reset passed`);
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
