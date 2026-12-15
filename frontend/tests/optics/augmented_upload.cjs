// SPDX-License-Identifier: AGPL-3.0-only
// Upload real or unknown figures through the full local pipeline
// (YOLO + OCR -> ray vectorizer -> SAM 2 masks) into the augmented view, drag the object,
// and record per-image results in <out>/summary.json.
// OPTICS_BROWSER_MODULE=<playwright> node tests/augmented_upload.cjs out img1 img2 ...
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const {chromium} = require(process.env.OPTICS_BROWSER_MODULE || 'playwright');
const base = process.env.OPTICS_URL || 'http://127.0.0.1:8765';
const scale = Number(process.env.DPR || 1);
const [out, ...images] = process.argv.slice(2);
fs.mkdirSync(out, {recursive: true});

(async () => {
  const browser = await chromium.launch();
  const summary = [];
  try {
    const page = await browser.newPage({viewport: {width: 1440, height: 1100}, deviceScaleFactor: scale});
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.goto(base);
    await page.waitForFunction(() => window.augmentedOptics);
    for (const file of images) {
      const stem = path.basename(file, path.extname(file));
      try {
        await page.locator('#file').setInputFiles(file);
        await page.waitForFunction(name => document.querySelector('#busy').hidden && window.augmentedOptics.state()?.meta?.title === name,
          path.basename(file), {timeout: 240000});
        await page.screenshot({path: path.join(out, `upload_${stem}__initial.png`), fullPage: true});
        const s = await page.evaluate(() => {
          const s = window.augmentedOptics.state();
          return {e: s.e, W: s.W, H: s.H, readout: document.querySelector('#readout').innerText};
        });
        const box = await page.locator('#canvas').boundingBox();
        if (s.e.object_arrow) {
          const y = s.e.y + s.e.object_arrow.height * .45, x = s.e.object_arrow.x;
          const sx = box.x + x * box.width / s.W, sy = box.y + y * box.height / s.H;
          await page.mouse.move(sx, sy); await page.mouse.down();
          await page.mouse.move(sx + Math.sign(s.e.x - x) * 40, sy, {steps: 10}); await page.mouse.up();
          await page.waitForTimeout(150);
          assert.notEqual(await page.locator('#readout').innerText(), s.readout, `${stem}: drag had no effect`);
          await page.screenshot({path: path.join(out, `upload_${stem}__dragged.png`), fullPage: true});
        } else if (s.e.rayOrigin) {
          // refraction: drag the light source to change the angle of incidence
          const o = s.e.rayOrigin, t = s.e.rayTarget;
          const sx = box.x + o.x * box.width / s.W, sy = box.y + o.y * box.height / s.H;
          const away = {x: o.x - t.x, y: o.y - t.y}, len = Math.hypot(away.x, away.y) || 1;
          // rotate the source about the point of incidence by about 7 degrees
          const k = .12, nx = (away.x - away.y * k) / len * len, ny = (away.y + away.x * k) / len * len;
          await page.mouse.move(sx, sy); await page.mouse.down();
          await page.mouse.move(box.x + (t.x + nx) * box.width / s.W, box.y + (t.y + ny) * box.height / s.H, {steps: 10});
          await page.mouse.up();
          await page.waitForTimeout(150);
          assert.notEqual(await page.locator('#readout').innerText(), s.readout, `${stem}: source drag had no effect`);
          await page.screenshot({path: path.join(out, `upload_${stem}__dragged.png`), fullPage: true});
        }
        const hint = await page.locator('#hint').innerText();
        summary.push({file: stem, ok: true, kind: s.e.kind, hint, readout: s.readout.replace(/\n/g, ' | ')});
        console.log(`ok ${stem}: ${s.e.kind}\n${s.readout.replace(/\n/g, ' | ')}`);
      } catch (error) {
        const message = String(error.message).split('\n')[0];
        const hint = await page.locator('#hint').innerText().catch(() => '');
        summary.push({file: stem, ok: false, error: message, hint});
        console.log(`FAIL ${stem}: ${message} | ${hint}`);
        await page.goto(base);
        await page.waitForFunction(() => window.augmentedOptics);
      }
    }
    fs.writeFileSync(path.join(out, 'summary.json'), JSON.stringify(summary, null, 1));
    console.log(`${summary.filter(r => r.ok).length}/${summary.length} images produced a working simulation`);
    assert.deepEqual(errors, []);
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
