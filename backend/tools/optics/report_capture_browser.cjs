// SPDX-License-Identifier: AGPL-3.0-only
// Capture the augmented view stages for the teacher report.
// node tools/report_capture_browser.cjs <image> <out_dir> [base_url]
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require(process.env.OPTICS_BROWSER_MODULE || 'D:/SimuVerse/frontend/node_modules/playwright');
const [image, out, base = 'http://127.0.0.1:8765'] = process.argv.slice(2);
fs.mkdirSync(out, {recursive: true});
const save = (name, dataUrl) => fs.writeFileSync(path.join(out, name), Buffer.from(dataUrl.split(',')[1], 'base64'));

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({viewport: {width: 1440, height: 1250}, deviceScaleFactor: 1.5});
  await page.goto(base);
  await page.waitForFunction(() => window.augmentedOptics);
  await page.locator('#file').setInputFiles(image);
  await page.waitForFunction(name => document.querySelector('#busy').hidden && window.augmentedOptics.state()?.meta?.title === name,
    path.basename(image), {timeout: 240000});
  await page.waitForTimeout(300);
  // cleaned page and the pixels that were removed / cut out
  const layers = await page.evaluate(() => {
    const s = window.augmentedOptics.state();
    const mk = () => { const c = document.createElement('canvas'); c.width = s.W; c.height = s.H; return c; };
    const clean = mk(); clean.getContext('2d').drawImage(s.layers.clean, 0, 0);
    const orig = mk(), oc = orig.getContext('2d'); oc.drawImage(s.img, 0, 0);
    const a = oc.getImageData(0, 0, s.W, s.H), b = clean.getContext('2d').getImageData(0, 0, s.W, s.H);
    const diff = mk(), dc = diff.getContext('2d'); dc.drawImage(s.img, 0, 0);
    const d = dc.getImageData(0, 0, s.W, s.H);
    let changed = 0;
    for (let i = 0; i < d.data.length; i += 4) {
      const delta = Math.abs(a.data[i] - b.data[i]) + Math.abs(a.data[i + 1] - b.data[i + 1]) + Math.abs(a.data[i + 2] - b.data[i + 2]);
      if (delta > 60) { d.data[i] = 220; d.data[i + 1] = 38; d.data[i + 2] = 38; changed++; }
      else { d.data[i] = 255 - (255 - d.data[i]) * .25; d.data[i + 1] = 255 - (255 - d.data[i + 1]) * .25; d.data[i + 2] = 255 - (255 - d.data[i + 2]) * .25; }
    }
    dc.putImageData(d, 0, 0);
    // sprites laid out on a light grid background
    const sp = mk(), sc = sp.getContext('2d');
    sc.fillStyle = '#f4f6f9'; sc.fillRect(0, 0, s.W, s.H);
    for (const [k, v] of Object.entries(s.layers.sprites)) if (v) sc.drawImage(v.canvas, v.x, v.y);
    return {clean: clean.toDataURL(), removed: diff.toDataURL(), sprites: sp.toDataURL(), changed,
      spriteNames: Object.keys(s.layers.sprites).filter(k => s.layers.sprites[k]), segmenter: s.segmenter,
      erased: s.erasedSegments, followers: s.followers, scale: s.scale, e0: s.e0, hint: document.querySelector('#hint').innerText};
  });
  save('b01_clean.png', layers.clean); save('b02_removed.png', layers.removed); save('b03_sprites.png', layers.sprites);
  const canvas = page.locator('#canvas');
  await canvas.screenshot({path: path.join(out, 'b04_live_initial.png')});
  await page.locator('.formulas').screenshot({path: path.join(out, 'b05_formula_initial.png')});
  const readInitial = await page.locator('#readout').innerText();
  await page.locator('.panel').screenshot({path: path.join(out, 'b06_panel_initial.png')});
  // drag the object 12 cm away from the lens (beyond 2F)
  const box = await canvas.boundingBox();
  const st = await page.evaluate(() => { const s = window.augmentedOptics.state(); return {e: s.e, W: s.W, H: s.H, px: s.scale.px}; });
  const to = p => ({x: box.x + p.x * box.width / st.W, y: box.y + p.y * box.height / st.H});
  const grab = to({x: st.e.object_arrow.x, y: st.e.y + st.e.object_arrow.height * .4});
  await page.mouse.move(grab.x, grab.y); await page.mouse.down();
  const dx = -12 * st.px * box.width / st.W * Math.sign(st.e.x - st.e.object_arrow.x);
  await page.mouse.move(grab.x + dx, grab.y, {steps: 15}); await page.mouse.up();
  await page.waitForTimeout(250);
  await canvas.screenshot({path: path.join(out, 'b07_live_dragged.png')});
  await page.locator('.formulas').screenshot({path: path.join(out, 'b08_formula_dragged.png')});
  const readDragged = await page.locator('#readout').innerText();
  // drag the object inside F: virtual image (magnifier)
  const st2 = await page.evaluate(() => { const s = window.augmentedOptics.state(); return {e: s.e}; });
  const grab2 = to({x: st2.e.object_arrow.x, y: st2.e.y + st2.e.object_arrow.height * .4});
  const target = to({x: st2.e.x - .6 * st2.e.focal * Math.sign(st2.e.x - st2.e.object_arrow.x), y: 0});
  await page.mouse.move(grab2.x, grab2.y); await page.mouse.down();
  await page.mouse.move(target.x, grab2.y, {steps: 20}); await page.mouse.up();
  await page.waitForTimeout(250);
  await canvas.screenshot({path: path.join(out, 'b09_live_virtual.png')});
  await page.locator('.formulas').screenshot({path: path.join(out, 'b10_formula_virtual.png')});
  const readVirtual = await page.locator('#readout').innerText();
  // New Cartesian view of the same state
  await page.locator('[data-convention=cartesian]').click();
  await page.waitForTimeout(150);
  await page.locator('.formulas').screenshot({path: path.join(out, 'b11_formula_cartesian.png')});
  await page.locator('[data-convention=real]').click();
  await page.locator('#reset').click();
  await page.waitForTimeout(150);
  const readReset = await page.locator('#readout').innerText();
  await page.screenshot({path: path.join(out, 'b12_full_page.png'), fullPage: true});
  const info = {...layers, clean: undefined, removed: undefined, sprites: undefined,
    readInitial, readDragged, readVirtual, readReset};
  fs.writeFileSync(path.join(out, 'browser.json'), JSON.stringify(info, null, 1));
  console.log(JSON.stringify({segmenter: info.segmenter, erased: info.erased, changed: info.changed, sprites: info.spriteNames,
    scale: info.scale, readInitial, readDragged, readVirtual, resetMatches: readReset === readInitial}, null, 1));
  await browser.close();
})().catch(e => { console.error(e); process.exitCode = 1; });
