// SPDX-License-Identifier: AGPL-3.0-only
// Checks the augmented-view physics against the independently generated
// ground truth in textbook_diagrams/*.json (Python generator) and against
// textbook closed forms. Run: node tests/unit/test_augmented_view.js
import assert from 'node:assert/strict';
import {readFileSync, readdirSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {dirname, join} from 'node:path';
import {solveImaging, traceRefraction, gaussian, objectForImage, closed, IMAGING, vec} from '../../../public/optics/aug/physics.js';
import {lensMirrorSteps, refractionSteps} from '../../../public/optics/aug/formulas.js';
import {heal} from '../../../public/optics/aug/layers.js';

const root = join(dirname(fileURLToPath(import.meta.url)), '../..');
const folder = join(root, '../public/optics/library');
let checks = 0;
const near = (a, b, tol, what) => { checks++; assert.ok(Math.abs(a - b) <= tol, `${what}: ${a} vs ${b}`); };
const lineDistance = (p, a, b) => Math.abs(vec.cross(vec.sub(b, a), vec.sub(p, a))) / Math.hypot(b.x - a.x, b.y - a.y);

// Thick textbook rays used to leave white cuts across the lens sprite because
// the repair searched only six pixels, shorter than the erased band itself.
const sprite = new Uint8ClampedArray(32 * 40 * 4), cuts = [];
for (let y = 2; y < 38; y++) for (let x = 12; x <= 20; x++) {
  if (y >= 12 && y <= 25) { cuts.push([x, y]); continue; }
  sprite.set([40, 130, 200, 255], (y * 32 + x) * 4);
}
cuts.push([2, 18]); // The repair must leave background transparent.
heal(sprite, 32, 40, cuts, 18);
assert.equal(sprite[(18 * 32 + 16) * 4 + 3], 255);
assert.equal(sprite[(18 * 32 + 2) * 4 + 3], 0);

for (const name of readdirSync(folder).filter(n => /^\d.*\.json$/.test(n))) {
  const fig = JSON.parse(readFileSync(join(folder, name), 'utf8'));
  const e = fig.scene.elements[0], t = fig.truth;
  const bounds = {minX: 0, minY: 0, maxX: fig.scene.width, maxY: fig.scene.height};
  if (IMAGING.has(e.kind)) {
    const r = solveImaging(e, bounds, {thirdRay: true});
    const k = e.px_per_cm;
    near(r.u / k, t.u_cm, 1e-9, `${name} u`);
    near(r.v / k, t.v_cm, 1e-9, `${name} v`);
    near(r.m, t.m, 1e-9, `${name} m`);
    near(r.hp / k, t.image_height_cm, 1e-9, `${name} h'`);
    near(r.image.base.x, e.image_arrow.x, 1e-6, `${name} image x matches printed figure`);
    near(r.image.tip.y - r.image.base.y, e.image_arrow.height, 1e-6, `${name} image height matches printed figure`);
    assert.equal(r.isReal, t.nature.startsWith('real'));
    // every ray (or its backward extension) passes through the image tip
    for (const ray of r.rays.filter(ray => !ray.id.endsWith('_virtual'))) {
      const [, hit, end] = ray.points;
      near(lineDistance(r.image.tip, hit, end), 0, 1e-6, `${name} ray ${ray.id} through image`);
    }
  } else {
    const r = traceRefraction(e, bounds);
    near(r.events[0].i, t.i_deg, 1e-6, `${name} i`);
    if (e.kind === 'interface') {
      assert.equal(r.events[0].tir, t.tir);
      if (!t.tir) near(r.events[0].r, t.r_deg, 1e-9, `${name} r`);
      else near(closed.critical(e.n1, e.n2), t.critical_deg, 1e-9, `${name} critical angle`);
    }
    if (e.kind === 'slab') {
      near(r.events[0].r, t.r_deg, 1e-9, `${name} r`);
      near(r.events[1].r, t.e_deg, 1e-9, `${name} emergent angle equals incidence`);
      near(r.slab.shift, t.lateral_shift_px, 1e-6, `${name} lateral shift (traced)`);
      near(closed.slabShift(e.thickness, t.i_deg, t.r_deg), t.lateral_shift_px, 1e-6, `${name} lateral shift (formula)`);
    }
    if (e.kind === 'prism_body') {
      near(r.prism.apex, t.A_deg, 1e-9, `${name} apex`);
      near(r.events[0].r, t.r1_deg, 1e-4, `${name} r1`);
      near(r.prism.exit.i, t.r2_deg, 1e-4, `${name} r2`);
      near(r.prism.exit.r, t.e_deg, 1e-4, `${name} e`);
      near(r.prism.deviation, t.deviation_deg, 1e-4, `${name} deviation (traced)`);
      near(closed.minDeviation(t.n, t.A_deg), t.min_deviation_deg, 1e-9, `${name} minimum deviation`);
    }
  }
}

// Textbook closed forms
near(gaussian(20, 10).v, 20, 1e-12, 'object at 2F gives image at 2F');
near(gaussian(20, 10).m, -1, 1e-12, 'magnification at 2F');
near(gaussian(30, -15).v, -10, 1e-12, 'concave lens');
near(objectForImage(gaussian(37, 12).v, 12), 37, 1e-9, 'inverse imaging');
assert.ok(!Number.isFinite(gaussian(10, 10).v)); checks++;
near(closed.snell(1, 1.5, 45), 28.1255, 1e-4, 'Snell air-glass 45°');
near(closed.critical(1.5, 1), 41.8103, 1e-4, 'critical angle glass-air');
const p = closed.prism(1.5, 60, 48.5904);
near(p.r1, 30, 1e-3, 'prism r1 at minimum deviation'); near(p.deviation, 37.18, 1e-2, 'prism δm');

// The pole ray of a concave mirror must continue to the image (regression for the old mirrorEngine sign error)
const m = solveImaging({kind: 'concave_mirror', x: 500, y: 300, slope: 0, focal: 100, object_arrow: {x: 200, height: -100}},
  {minX: 0, minY: 0, maxX: 1000, maxY: 600});
const pole = m.rays.find(r => r.id === 'centre');
near(lineDistance(m.image.tip, pole.points[1], pole.points[2]), 0, 1e-9, 'pole ray reaches the image');
assert.ok(pole.points[2].y > 300); checks++;

// Formula panel numbers in both sign conventions
const lens = solveImaging({kind: 'convex_lens', x: 700, y: 400, slope: 0, focal: 200, object_arrow: {x: 100, height: -120}},
  {minX: 0, minY: 0, maxX: 1400, maxY: 800});
for (const convention of ['real', 'cartesian']) {
  const s = lensMirrorSteps(lens, {convention, scale: 20, unit: 'cm'});
  near(s.values.u, convention === 'real' ? 30 : -30, 1e-9, `${convention} u`);
  near(s.values.v, 15, 1e-9, `${convention} v`);
  near(s.values.m, -.5, 1e-9, `${convention} m`);
  near(s.values.f, 10, 1e-9, `${convention} f`);
}
const mirror = lensMirrorSteps(m, {convention: 'cartesian', scale: 10, unit: 'cm'});
near(mirror.values.f, -10, 1e-9, 'Cartesian concave mirror f is negative');
near(mirror.values.u, -30, 1e-9, 'Cartesian object distance is negative');
near(1 / mirror.values.v + 1 / mirror.values.u, 1 / mirror.values.f, 1e-12, 'Cartesian mirror formula holds');
const refr = refractionSteps(traceRefraction({kind: 'interface', n1: 1, n2: 1.5, rayOrigin: {x: 0, y: 0}, rayTarget: {x: 100, y: 100}},
  {minX: -500, minY: -500, maxX: 500, maxY: 500}), {kind: 'interface'});
near(refr.values.r, 28.1255, 1e-4, 'formula panel r');

console.log(`augmented view: ${checks} checks passed`);
