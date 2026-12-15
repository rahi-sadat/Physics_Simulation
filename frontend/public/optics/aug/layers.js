// SPDX-License-Identifier: AGPL-3.0-only
// Augmented-reality layers for a printed diagram.
//
// The segment-remove-reinsert approach (segment the printed objects, remove them
// from the page, and re-insert them as live sprites), this module:
//   1. estimates the paper colour and an ink mask,
//   2. cuts the printed object (and the lens/mirror, and their labels) out as
//      RGBA sprites that keep the original print appearance,
//   3. erases everything that the simulation will redraw (printed rays, the
//      printed image, focal markers, angle arcs, stale numeric labels) and
//      inpaints the holes from the surrounding paper,
// so the live simulation is drawn into a clean copy of the page itself.
// Classical image processing is enough for line-art figures; the regions come
// from the detector (or the generator's ground truth).

const HARD = 70;   // max channel difference from paper counted as ink
const SOFT = 14;   // faint anti-aliasing / tinted fills

export function makeCanvas(w, h) {
  const c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h));
  return c;
}

function median(values) {
  const a = Float64Array.from(values).sort();
  return a.length ? a[a.length >> 1] : 255;
}

function distToSegment(px, py, a, b) {
  const dx = b.x - a.x, dy = b.y - a.y, l2 = dx * dx + dy * dy;
  let t = l2 ? ((px - a.x) * dx + (py - a.y) * dy) / l2 : 0;
  t = Math.max(0, Math.min(1, t));
  return Math.hypot(px - a.x - t * dx, py - a.y - t * dy);
}
function distToPolylines(px, py, lines) {
  let best = Infinity;
  for (const pts of lines) for (let i = 1; i < pts.length; i++) best = Math.min(best, distToSegment(px, py, pts[i - 1], pts[i]));
  return best;
}

const clampBox = (b, w, h, pad = 0) => [Math.max(0, Math.floor(b[0] - pad)), Math.max(0, Math.floor(b[1] - pad)),
  Math.min(w - 1, Math.ceil(b[2] + pad)), Math.min(h - 1, Math.ceil(b[3] + pad))];

/**
 * @param image  decoded HTMLImageElement / ImageBitmap
 * @param plan   {
 *   protect: [[x0,y0,x1,y1]],         static text / caption boxes kept as printed
 *   bands:   [{a,b,width}],            static lines kept (principal axis, refracting surfaces)
 *   holes:   [{x,y,r}],                discs always erased (printed focal dots)
 *   eraseBoxes: [[...]],               boxes erased completely (stale labels)
 *   sprites: {name: {box, rays, core:{x,half}, axis:{a,b}}},  printed things that become movable
 *   keepOutside: bool                  if true, unprotected ink outside sprites is kept (no ray erasure)
 * }
 */
export function buildLayers(image, plan) {
  const w = image.naturalWidth || image.width, h = image.naturalHeight || image.height;
  const src = makeCanvas(w, h), sctx = src.getContext('2d', {willReadFrequently: true});
  sctx.drawImage(image, 0, 0, w, h);
  const data = sctx.getImageData(0, 0, w, h), px = data.data;
  // paper colour = median of the outer frame
  const border = [[], [], []];
  for (let x = 0; x < w; x += 2) for (const y of [0, 1, h - 2, h - 1]) { const i = (y * w + x) * 4; for (let c = 0; c < 3; c++) border[c].push(px[i + c]); }
  for (let y = 0; y < h; y += 2) for (const x of [0, 1, w - 2, w - 1]) { const i = (y * w + x) * 4; for (let c = 0; c < 3; c++) border[c].push(px[i + c]); }
  const paper = border.map(median);
  const diff = new Uint8Array(w * h);
  for (let i = 0, j = 0; j < w * h; i += 4, j++) {
    diff[j] = Math.max(Math.abs(px[i] - paper[0]), Math.abs(px[i + 1] - paper[1]), Math.abs(px[i + 2] - paper[2]));
  }
  const protectedMask = new Uint8Array(w * h);
  for (const b of plan.protect || []) {
    const [x0, y0, x1, y1] = clampBox(b, w, h, 2);
    for (let y = y0; y <= y1; y++) protectedMask.fill(1, y * w + x0, y * w + x1 + 1);
  }
  for (const band of plan.bands || []) markBand(protectedMask, w, h, band, 2);  // 2 = static line (axis, surface), 1 = text
  const erase = new Uint8Array(w * h);
  // 1. printed construction: connected strokes of unprotected ink that touch a
  //    line the simulation redraws (rays, normals) or a moving part. Unrelated
  //    drawings on the page (an eye, a candle, decorations) stay untouched.
  if (!plan.keepOutside) {
    const near = new Uint8Array(w * h);
    for (const pts of plan.dynamicLines || []) {
      for (let i = 1; i < pts.length; i++) markBand(near, w, h, {a: pts[i - 1], b: pts[i], width: 6}, 1);
    }
    for (const b of [...Object.values(plan.sprites || {}).map(s => s.box), ...(plan.eraseBoxes || [])]) {
      const [x0, y0, x1, y1] = clampBox(b, w, h, 4);
      for (let y = y0; y <= y1; y++) near.fill(1, y * w + x0, y * w + x1 + 1);
    }
    for (const {x, y, r} of plan.holes || []) markBand(near, w, h, {a: {x, y}, b: {x, y}, width: r + 3}, 1);
    const seen = new Uint8Array(w * h), stack = [];
    for (let s = 0; s < w * h; s++) {
      if (seen[s] || diff[s] <= HARD || protectedMask[s]) continue;
      const component = [];
      let touches = false;
      seen[s] = 1; stack.push(s);
      while (stack.length) {
        const j = stack.pop();
        component.push(j);
        if (near[j]) touches = true;
        const x = j % w, y = (j / w) | 0;
        for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
          const xx = x + dx, yy = y + dy;
          if (xx < 0 || yy < 0 || xx >= w || yy >= h) continue;
          const k = yy * w + xx;
          if (!seen[k] && diff[k] > HARD && !protectedMask[k]) { seen[k] = 1; stack.push(k); }
        }
      }
      if (touches) for (const j of component) erase[j] = 1;
    }
  }
  // 2. sprites: cut, then erase their footprint (soft threshold also takes fills)
  const sprites = {};
  for (const [name, spec] of Object.entries(plan.sprites || {})) {
    sprites[name] = cutSprite(px, diff, w, h, paper, spec, erase, protectedMask);
  }
  // printed rays from the vectorizer: erase the stroke itself, even where it is
  // drawn at a different angle from the simulated ray
  for (const seg of plan.eraseSegments || []) {
    const x0 = Math.max(0, Math.floor(Math.min(seg.a.x, seg.b.x) - seg.width - 1)), x1 = Math.min(w - 1, Math.ceil(Math.max(seg.a.x, seg.b.x) + seg.width + 1));
    const y0 = Math.max(0, Math.floor(Math.min(seg.a.y, seg.b.y) - seg.width - 1)), y1 = Math.min(h - 1, Math.ceil(Math.max(seg.a.y, seg.b.y) + seg.width + 1));
    // the printed ray's own colour, sampled where it is not under a label
    const samples = [[], [], []];
    for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) {
      const j = y * w + x;
      if (diff[j] > HARD && !protectedMask[j] && distToSegment(x, y, seg.a, seg.b) <= seg.width) for (let c = 0; c < 3; c++) samples[c].push(px[j * 4 + c]);
    }
    const color = samples[0].length ? samples.map(median) : null;
    for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) {
      const j = y * w + x;
      if (protectedMask[j] === 2 || distToSegment(x, y, seg.a, seg.b) > seg.width) continue;  // refracting surface stays
      if (protectedMask[j] === 1) {
        // inside a text box: remove only pixels of the ray's colour, keep the glyphs
        if (diff[j] <= 6 || !color) continue;
        const d = Math.abs(px[j * 4] - color[0]) + Math.abs(px[j * 4 + 1] - color[1]) + Math.abs(px[j * 4 + 2] - color[2]);
        const textLike = Math.abs(px[j * 4] - px[j * 4 + 1]) + Math.abs(px[j * 4 + 1] - px[j * 4 + 2]) < 40;
        const rayLike = Math.abs(color[0] - color[1]) + Math.abs(color[1] - color[2]) < 40;
        // same hue as the ray (catches its faint edge pixels too): compare directions away from paper
        const v = [0, 1, 2].map(c => px[j * 4 + c] - paper[c]), u = [0, 1, 2].map(c => color[c] - paper[c]);
        const cos = (v[0] * u[0] + v[1] * u[1] + v[2] * u[2]) / (Math.hypot(...v) * Math.hypot(...u) + 1e-9);
        const sameHue = !rayLike && cos > .93;
        if (!sameHue && (diff[j] <= SOFT || d > 90 || (textLike && !rayLike))) continue;
        erase[j] = 1;
        continue;
      }
      // the whole band, including the faint anti-aliased / JPEG halo of the stroke
      erase[j] = 1;
    }
  }
  for (const b of plan.eraseBoxes || []) {
    const [x0, y0, x1, y1] = clampBox(b, w, h, 3);
    for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) if (protectedMask[y * w + x] !== 2) erase[y * w + x] = 1;
  }
  for (const {x, y, r} of plan.holes || []) {
    for (let yy = Math.max(0, Math.floor(y - r)); yy <= Math.min(h - 1, Math.ceil(y + r)); yy++)
      for (let xx = Math.max(0, Math.floor(x - r)); xx <= Math.min(w - 1, Math.ceil(x + r)); xx++)
        if ((xx - x) ** 2 + (yy - y) ** 2 <= r * r && diff[yy * w + xx] > SOFT) erase[yy * w + xx] = 1;
  }
  // grow by 2 px to swallow anti-aliased halos, but never into protected ink
  const grown = dilate(erase, w, h, 2);
  for (let j = 0; j < w * h; j++) if (grown[j] && protectedMask[j] && diff[j] > HARD && !erase[j]) grown[j] = 0;
  inpaint(px, grown, w, h, paper);
  sctx.putImageData(data, 0, 0);
  return {clean: src, sprites, paper, ink: estimateInk(image, w, h, paper), width: w, height: h};
}

function markBand(mask, w, h, {a, b, width}, value) {
  const x0 = Math.max(0, Math.floor(Math.min(a.x, b.x) - width)), x1 = Math.min(w - 1, Math.ceil(Math.max(a.x, b.x) + width));
  const y0 = Math.max(0, Math.floor(Math.min(a.y, b.y) - width)), y1 = Math.min(h - 1, Math.ceil(Math.max(a.y, b.y) + width));
  for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) if (distToSegment(x, y, a, b) <= width) mask[y * w + x] = value;
}

function cutSprite(px, diff, w, h, paper, spec, erase, protectedMask) {
  const box = spec.mask ? [Math.min(spec.box[0], spec.mask.x), Math.min(spec.box[1], spec.mask.y),
    Math.max(spec.box[2], spec.mask.x + spec.mask.w), Math.max(spec.box[3], spec.mask.y + spec.mask.h)] : spec.box;
  const [x0, y0, x1, y1] = clampBox(box, w, h, spec.pad ?? 4);
  const cw = x1 - x0 + 1, ch = y1 - y0 + 1;
  const canvas = makeCanvas(cw, ch), ctx = canvas.getContext('2d');
  const out = ctx.createImageData(cw, ch), o = out.data;
  const rays = spec.rays || [];
  const axisBand = spec.axis;
  let any = false;
  const cut = [];
  for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) {
    const j = y * w + x;
    if (diff[j] <= SOFT) {
      if (spec.mask && protectedMask[j] !== 2) {
        const m = spec.mask, mx = x - m.x, my = y - m.y;
        if (mx >= 0 && my >= 0 && mx < m.w && my < m.h && m.data[my * m.w + mx]) erase[j] = 1;
      }
      continue;
    }
    if (spec.keepProtected === false && protectedMask[j] && diff[j] > HARD) continue;
    if (spec.mask) {
      // SAM 2 decided which pixels belong to this part
      const m = spec.mask, mx = x - m.x, my = y - m.y;
      if (mx < 0 || my < 0 || mx >= m.w || my >= m.h || !m.data[my * m.w + mx]) continue;
    }
    const far = !spec.core || Math.abs(x - spec.core.x) > spec.core.half;
    if (rays.length && far && distToPolylines(x, y, rays) < (spec.rayWidth ?? 3.2)) { erase[j] = 1; cut.push([x, y]); continue; }
    if (axisBand && distToSegment(x, y, axisBand.a, axisBand.b) <= axisBand.width) {
      // keep the axis in the page; only the arrow's own shaft crosses it
      if (!spec.core || Math.abs(x - spec.core.x) > spec.core.shaft) continue;
    }
    const i = j * 4, k = ((y - y0) * cw + (x - x0)) * 4;
    const alpha = Math.min(1, diff[j] / 200);
    for (let c = 0; c < 3; c++) {
      const value = (px[i + c] - (1 - alpha) * paper[c]) / Math.max(alpha, 1e-3);
      o[k + c] = Math.max(0, Math.min(255, value));
    }
    o[k + 3] = Math.round(alpha * 255);
    erase[j] = 1;
    any = true;
  }
  if (spec.clearBox) {
    // a moving label: its whole box leaves the page, faint halo included
    for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) if (protectedMask[y * w + x] !== 2) erase[y * w + x] = 1;
  }
  if (spec.heal) heal(o, cw, ch, cut.map(([x, y]) => [x - x0, y - y0]), Math.max(6, Math.ceil((spec.rayWidth ?? 3.2) * 2 + 2)));
  ctx.putImageData(out, 0, 0);
  return any ? {canvas, x: x0, y: y0, width: cw, height: ch} : null;
}

/**
 * Close the gaps left where printed rays crossed a sprite (e.g. a lens outline):
 * a removed pixel is restored when sprite pixels lie on both sides of it.
 */
export function heal(o, cw, ch, cut, reach = 6) {
  const alphaAt = (x, y) => (x < 0 || y < 0 || x >= cw || y >= ch ? 0 : o[(y * cw + x) * 4 + 3]);
  const dirs = [[1, 0], [0, 1], [1, 1], [1, -1]];
  for (let pass = 0; pass < 2; pass++) {
    const fills = [];
    for (const [x, y] of cut) {
      if (alphaAt(x, y)) continue;
      for (const [dx, dy] of dirs) {
        let a = null, b = null;
        for (let s = 1; s <= reach && !(a && b); s++) {
          if (!a && alphaAt(x + dx * s, y + dy * s) > 20) a = [x + dx * s, y + dy * s];
          if (!b && alphaAt(x - dx * s, y - dy * s) > 20) b = [x - dx * s, y - dy * s];
        }
        if (a && b) {
          const ia = (a[1] * cw + a[0]) * 4, ib = (b[1] * cw + b[0]) * 4;
          fills.push([(y * cw + x) * 4, [0, 1, 2, 3].map(c => (o[ia + c] + o[ib + c]) / 2)]);
          break;
        }
      }
    }
    for (const [k, v] of fills) for (let c = 0; c < 4; c++) o[k + c] = v[c];
  }
}

function dilate(mask, w, h, r) {
  let cur = mask;
  for (let k = 0; k < r; k++) {
    const next = cur.slice();
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const j = y * w + x;
      if (cur[j]) continue;
      if ((x > 0 && cur[j - 1]) || (x < w - 1 && cur[j + 1]) || (y > 0 && cur[j - w]) || (y < h - 1 && cur[j + w])) next[j] = 1;
    }
    cur = next;
  }
  return cur;
}

/** Onion-peel inpainting: fill holes inwards with the mean of already-known neighbours. */
function inpaint(px, mask, w, h, paper) {
  const known = new Uint8Array(w * h);
  for (let j = 0; j < w * h; j++) known[j] = mask[j] ? 0 : 1;
  let frontier = [];
  const queued = new Uint8Array(w * h), deferred = new Uint8Array(w * h);
  for (let j = 0; j < w * h; j++) {
    if (known[j]) continue;
    const x = j % w, y = (j / w) | 0;
    if ((x > 0 && known[j - 1]) || (x < w - 1 && known[j + 1]) || (y > 0 && known[j - w]) || (y < h - 1 && known[j + w])) { frontier.push(j); queued[j] = 1; }
  }
  const offsets = [[-1, 0], [1, 0], [0, -1], [0, 1], [-1, -1], [1, -1], [-1, 1], [1, 1]];
  while (frontier.length) {
    const fills = [], nextRound = [];
    for (const j of frontier) {
      if (known[j]) continue;
      const x = j % w, y = (j / w) | 0;
      // average known *background* neighbours; ink (e.g. the axis line that
      // crosses an erased dot) must not bleed into the hole
      let r = 0, g = 0, b = 0, n = 0, inkSeen = 0;
      for (const [dx, dy] of offsets) {
        const xx = x + dx, yy = y + dy;
        if (xx < 0 || yy < 0 || xx >= w || yy >= h) continue;
        const k = yy * w + xx;
        if (!known[k]) continue;
        const isInk = Math.max(Math.abs(px[k * 4] - paper[0]), Math.abs(px[k * 4 + 1] - paper[1]), Math.abs(px[k * 4 + 2] - paper[2])) > HARD;
        if (isInk) { inkSeen++; continue; }
        r += px[k * 4]; g += px[k * 4 + 1]; b += px[k * 4 + 2]; n++;
      }
      if (!n && inkSeen && !deferred[j]) { deferred[j] = 1; nextRound.push(j); continue; }
      fills.push(n ? [j, r / n, g / n, b / n] : [j, ...paper]);
    }
    const next = [];
    for (const [j, r, g, b] of fills) {
      px[j * 4] = r; px[j * 4 + 1] = g; px[j * 4 + 2] = b; px[j * 4 + 3] = 255; known[j] = 1;
    }
    for (const [j] of fills) {
      const x = j % w, y = (j / w) | 0;
      for (const [dx, dy] of offsets.slice(0, 4)) {
        const xx = x + dx, yy = y + dy;
        if (xx < 0 || yy < 0 || xx >= w || yy >= h) continue;
        const k = yy * w + xx;
        if (!known[k] && !queued[k]) { queued[k] = 1; next.push(k); }
      }
    }
    frontier = next.concat(nextRound);
  }
}

function estimateInk(image, w, h, paper) {
  // darkest common colour = printing ink
  const c = makeCanvas(Math.min(w, 400), Math.min(h, 400) * h / Math.max(h, 1));
  const ctx = c.getContext('2d', {willReadFrequently: true});
  ctx.drawImage(image, 0, 0, c.width, c.height);
  const d = ctx.getImageData(0, 0, c.width, c.height).data;
  const dark = [[], [], []];
  for (let i = 0; i < d.length; i += 4) {
    if (Math.max(Math.abs(d[i] - paper[0]), Math.abs(d[i + 1] - paper[1]), Math.abs(d[i + 2] - paper[2])) > 160) {
      for (let k = 0; k < 3; k++) dark[k].push(d[i + k]);
    }
  }
  return dark[0].length ? `rgb(${dark.map(median).join(',')})` : '#111';
}

/** Measure the printed stroke width of a straight line (e.g. the principal axis). */
export function strokeWidth(image, a, b) {
  const w = image.naturalWidth || image.width, h = image.naturalHeight || image.height;
  const c = makeCanvas(w, h), ctx = c.getContext('2d', {willReadFrequently: true});
  ctx.drawImage(image, 0, 0);
  const d = ctx.getImageData(0, 0, w, h).data;
  const widths = [];
  const len = Math.hypot(b.x - a.x, b.y - a.y), nx = -(b.y - a.y) / len, ny = (b.x - a.x) / len;
  for (let k = 1; k < 40; k++) {
    const t = k / 40, x = a.x + (b.x - a.x) * t, y = a.y + (b.y - a.y) * t;
    let run = 0;
    for (let s = -8; s <= 8; s += .5) {
      const xx = Math.round(x + nx * s), yy = Math.round(y + ny * s);
      if (xx < 0 || yy < 0 || xx >= w || yy >= h) continue;
      const i = (yy * w + xx) * 4;
      if (d[i] + d[i + 1] + d[i + 2] < 3 * 140) run += .5;
    }
    if (run > 0 && run < 8) widths.push(run);
  }
  return widths.length ? median(widths) : 2;
}
