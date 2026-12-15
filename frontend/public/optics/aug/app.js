// SPDX-License-Identifier: AGPL-3.0-only
// Augmented textbook view: the printed figure itself becomes the simulation.
import {solveImaging, traceRefraction, insidePolygon, IMAGING, REFRACTION, MIRRORS, axisAt, frame, objectForImage, deg, rad, vec} from './physics.js';
import {lensMirrorSteps, refractionSteps, renderSteps, num} from './formulas.js';
import {buildLayers, strokeWidth, makeCanvas} from './layers.js';
import {mountExploreGraph} from '../../shared/explore-graph.js';
// Upload pipeline: YOLO + OCR -> ray vectorizer -> SAM 2 masks (backend), then segmentation layers here.

const $ = id => document.getElementById(id);
const canvas = $('canvas'), ctx = canvas.getContext('2d');
const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const opts = {convention: 'real', thirdRay: false, guides: true, angleValues: true, ghost: false, augmented: true};
let S = null;          // the loaded figure and its live state
let library = [];
let drag = null, hover = null, frameRequest = 0, uploadId = 0;

const S_AXIS_NEAR = 90; // px: a lone F / 2F / C letter this close to the axis is a focal marker
const DYNAMIC = new Set(['image_label', 'marker', 'physical_focal', 'angle_label', 'index_n1', 'index_n2', 'tir_note', 'image_follow']);
const SPRITE_LABELS = new Set(['object_label', 'center_label', 'object_follow', 'element_follow']);
const PRETTY = {convex_lens: 'Convex lens', concave_lens: 'Concave lens', concave_mirror: 'Concave mirror',
  convex_mirror: 'Convex mirror', plane_mirror: 'Plane mirror', interface: 'Refraction at a plane surface',
  slab: 'Parallel glass slab', prism_body: 'Triangular prism'};

// ------------------------------------------------------------------ loading
async function loadImage(src) {
  const img = new Image();
  img.src = src;
  await img.decode();
  return img;
}

async function loadLibrary() {
  const select = $('figure');
  try {
    library = await (await fetch('library/index.json')).json();
    select.replaceChildren(...library.map((item, i) => new Option(item.title, i)));
    const wanted = Number(new URLSearchParams(location.search).get('fig') ?? 0);
    select.value = String(Math.min(Math.max(0, wanted), library.length - 1));
    await openLibrary(Number(select.value));
  } catch (error) {
    select.replaceChildren(new Option('Figure library unavailable'));
    hint('The textbook figure library could not be loaded. Upload a diagram instead.');
  }
}
$('figure').onchange = () => { if ($('figure').value !== 'upload') openLibrary(Number($('figure').value)); };

async function openLibrary(i) {
  const item = library[i];
  if (!item) return;
  uploadId++;
  const [fig, img] = await Promise.all([fetch('library/' + item.json).then(r => r.json()), loadImage('library/' + item.file)]);
  start(img, fig, {title: fig.title, origin: 'library'});
  history.replaceState(null, '', '?fig=' + i);
}

function pickElement(elements) {
  return elements.find(e => IMAGING.has(e.kind) && e.object_arrow) || elements.find(e => REFRACTION.has(e.kind)) ||
    elements.find(e => IMAGING.has(e.kind)) || null;
}

function classify(readings, e, origin) {
  return readings.map(r => {
    let role = r.role;
    if (origin !== 'library') {
      const text = (r.text || '').trim().toLowerCase();
      const [cx, cy] = [(r.bbox[0] + r.bbox[2]) / 2, (r.bbox[1] + r.bbox[3]) / 2];
      if (/^(object|বস্তু|লক্ষ্যবস্তু)/.test(text)) role = 'object_label';
      else if (/^(image|প্রতিবিম্ব|বিম্ব)/.test(text)) role = 'image_label';
      else if (role === 'refractive_index') role = 'index_n2';
      else if (role === 'incident_index') role = 'index_n1';
      else if (/^[op]$/.test(text) && Number.isFinite(e.x) && Math.hypot(cx - e.x, cy - e.y) < 90) role = 'center_label';
      else if (IMAGING.has(e.kind) && /^(2?f|c)[12′']?$/.test(text) && Number.isFinite(e.y) && Math.abs(cy - axisAt(e, cx)) < S_AXIS_NEAR) role = 'marker';
      else if (/(^|[^a-z])(n|μ|µ)\s*_?\s*[12₁₂]?\s*=\s*\d/.test(text)) role = 'index_n2';   // live: redrawn by side
      else if (/^(∠\s*)?(i|r|e|δ|θ[12₁₂]?|r[12₁₂])\s*=\s*\d+(\.\d+)?\s*°?$/.test(text.replace(/\s/g, ''))) role = 'angle_label';
      else if (!['marker', 'physical_focal'].includes(role)) role = 'static';
    }
    return {...r, role: role || 'static'};
  });
}

function start(img, fig, meta) {
  const W = img.naturalWidth, H = img.naturalHeight;
  const chosen = pickElement(fig.scene?.elements || []);
  if (!chosen || fig.scene?.review_reason) {
    S = null;
    canvas.width = W; canvas.height = H;
    ctx.drawImage(img, 0, 0);
    $('steps').innerHTML = '';
    hint(fig.scene?.review_reason || 'No lens, mirror, prism or refracting surface was recognised. Try the classic editor to place one by hand.');
    return;
  }
  const e = structuredClone(chosen);
  const assumed = [];
  const bounds = {minX: 0, minY: 0, maxX: W, maxY: H};
  if (IMAGING.has(e.kind)) {
    e.slope = e.slope || 0;
    if (!e.object_arrow) { e.object_arrow = {x: e.x - W * .3, height: -H * .14}; assumed.push('object position'); }
    if (e.kind !== 'plane_mirror' && !(e.focal > 0)) { e.focal = Math.abs(e.x - e.object_arrow.x) * .4; assumed.push('focal length'); }
  } else {
    if (!(e.n1 > 0)) e.n1 = 1;
    if (!(e.n2 > 0) && e.refractive_index?.value > 0) e.n2 = e.refractive_index.value;
    if (!(e.n2 > 0)) { e.n2 = 1.5; assumed.push('n₂ = 1.50'); }
    if (!e.rayTarget) { e.rayTarget = {x: W / 2, y: H / 2}; assumed.push('point of incidence'); }
    if (!e.rayOrigin) { e.rayOrigin = {x: e.rayTarget.x - H * .25, y: e.rayTarget.y - H * .25}; assumed.push('incident ray'); }
    if (e.kind === 'slab' && !(e.thickness > 0)) { e.thickness = H * .25; assumed.push('slab thickness'); }
  }
  const readings = classify(fig.readings || [], e, meta.origin);
  const state = {img, fig, meta, W, H, bounds, e, e0: structuredClone(e), readings, assumed, masks: meta.masks};
  state.stroke = IMAGING.has(e.kind)
    ? strokeWidth(img, {x: W * .02, y: axisAt(e, W * .02)}, {x: W * .98, y: axisAt(e, W * .98)})
    : 2;
  state.scale = scaleFor(e);
  state.font = fontsFrom(readings, H);
  const plan = makePlan(state);
  state.plan = plan;  // kept for inspection and tests
  state.layers = buildLayers(img, plan);
  state.arrowMeta = arrowMeta(state);
  S = state;
  canvas.style.aspectRatio = `${W} / ${H}`;
  sizeCanvas();
  buildControls();
  render();
  const how = ''; // how the figure was segmented is not something students need to read
  hint((IMAGING.has(e.kind)
    ? `Drag the object (its tip changes the height), the ${MIRRORS.has(e.kind) ? 'mirror' : 'lens'}, ${e.kind === 'plane_mirror' ? '' : 'a focal point F, '}or the image itself.`
      + (assumed.length ? ` Assumed: ${assumed.join(', ')}.` : '')
    : 'Drag the light source to change the angle of incidence, or slide the point of incidence along the surface.'
      + (assumed.length ? ` Assumed: ${assumed.join(', ')}.` : '')) + how);
}

function scaleFor(e) {
  if (e.px_per_cm > 0) return {px: e.px_per_cm, unit: 'cm', note: 'Scale from the original figure.'};
  const pf = e.physical_focal;
  if (pf?.value > 0 && e.focal > 0) {
    return {px: e.focal / pf.value, unit: pf.unit || 'cm', note: `Scale from the f = ${pf.value} ${pf.unit} and its drawn length.`};
  }
  return {px: 1, unit: 'px', note: 'No length was found on the figure, so distances are in diagram pixels. Enter a scale to use cm.'};
}

function fontsFrom(readings, H) {
  const size = role => {
    const r = readings.filter(x => x.role === role);
    return r.length ? Math.max(...r.map(x => x.bbox[3] - x.bbox[1])) : null;
  };
  // OCR boxes include padding; glyphs are ~80% of the box height
  const k = v => (v ? Math.min(v * .82, H * .05) : null);
  return {marker: k(size('marker')), label: k(size('object_label') || size('image_label')), angle: k(size('angle_label'))};
}

// ------------------------------------------------------------------ segmentation plan
function detectionBox(fig, e, role) {
  const id = e.provenance?.[role];
  const byId = id && fig.detections?.find(d => d.id === id);
  if (byId) return byId.bbox;
  const ofKind = (fig.detections || []).filter(d => d.kind === role);
  if (!ofKind.length) return null;
  const x = e[role]?.x;
  return ofKind.reduce((a, b) => (Math.abs((b.bbox[0] + b.bbox[2]) / 2 - x) < Math.abs((a.bbox[0] + a.bbox[2]) / 2 - x) ? b : a)).bbox;
}

function arrowBox(e, arrow, stroke) {
  const base = axisAt(e, arrow.x), tip = base + arrow.height, half = Math.max(12, stroke * 5);
  return [arrow.x - half, Math.min(base, tip) - 4, arrow.x + half, Math.max(base, tip) + 4];
}

/**
 * Short printed labels (A, B, A′, B′, M, N, C₁ …) belong to a part of the figure.
 * Letters at the object move with it, letters at the lens move with the lens,
 * and letters at the printed image are re-typeset at the new image.
 */
function assignFollowers(state, objBox, imgBox, elBox) {
  const {readings, e0: e} = state;
  const gap = (b, r) => Math.max(0, b[0] - r[2], r[0] - b[2]) + Math.max(0, b[1] - r[3], r[1] - b[3]);
  const objTip = axisAt(e, e.object_arrow.x) + e.object_arrow.height, objBase = axisAt(e, e.object_arrow.x);
  const imgBase = e.image_arrow ? axisAt(e, e.image_arrow.x) : 0, imgTip = imgBase + (e.image_arrow?.height || 0);
  state.followers = [];
  readings.forEach((r, i) => {
    if (r.role !== 'static') return;
    const t = (r.text || '').replace(/\s/g, '');
    if (!t || t.length > 4) return;
    const m = Math.max(6, (r.bbox[3] - r.bbox[1]) * 1.3);
    const cx = (r.bbox[0] + r.bbox[2]) / 2, cy = (r.bbox[1] + r.bbox[3]) / 2;
    if (gap(objBox, r.bbox) <= m) {
      r.role = 'object_follow';
      state.followers.push({kind: 'object', key: 'follow' + i, anchor: Math.abs(cy - objTip) < Math.abs(cy - objBase) ? 'tip' : 'base'});
    } else if (imgBox && gap(imgBox, r.bbox) <= m) {
      r.role = 'image_follow';
      const tip = Math.abs(cy - imgTip) < Math.abs(cy - imgBase);
      state.followers.push({kind: 'image', text: r.text.trim(), size: (r.bbox[3] - r.bbox[1]) * .85, anchor: tip ? 'tip' : 'base',
        dx: cx - e.image_arrow.x, dy: cy - (tip ? imgTip : imgBase)});
    } else if (gap(elBox, r.bbox) <= m) {
      r.role = 'element_follow';
      state.followers.push({kind: 'element', key: 'follow' + i});
    }
  });
}

/** Decode SAM 2 masks ({id: {bbox, png}}) into bit arrays, grown by 1 px for anti-aliasing. */
async function decodeMasks(masks) {
  const out = {};
  for (const [id, m] of Object.entries(masks || {})) {
    const img = await loadImage('data:image/png;base64,' + m.png);
    const w = img.naturalWidth, h = img.naturalHeight, c = makeCanvas(w + 2, h + 2), x = c.getContext('2d', {willReadFrequently: true});
    x.drawImage(img, 1, 1);
    const d = x.getImageData(0, 0, w + 2, h + 2).data, bits = new Uint8Array((w + 2) * (h + 2));
    for (let j = 0; j < bits.length; j++) if (d[j * 4] > 127) bits[j] = 1;
    const grown = bits.slice();
    for (let yy = 1; yy < h + 1; yy++) for (let xx = 1; xx < w + 1; xx++) {
      const j = yy * (w + 2) + xx;
      if (!bits[j] && (bits[j - 1] || bits[j + 1] || bits[j - w - 2] || bits[j + w + 2])) grown[j] = 1;
    }
    out[id] = {x: m.bbox[0] - 1, y: m.bbox[1] - 1, w: w + 2, h: h + 2, data: grown, score: m.score};
  }
  return out;
}

const segPts = s => [s.a, s.b];
function segDistToPoint(s, p) {
  const ab = vec.sub(s.b, s.a), t = Math.max(0, Math.min(1, vec.dot(vec.sub(p, s.a), ab) / Math.max(1e-9, vec.dot(ab, ab))));
  const q = vec.add(s.a, vec.mul(ab, t));
  return Math.hypot(p.x - q.x, p.y - q.y);
}
function segNearBox(s, b, m) {
  // sample along the segment; a printed ray reaches a part when it passes close to its box
  for (let k = 0; k <= 24; k++) {
    const p = vec.add(s.a, vec.mul(vec.sub(s.b, s.a), k / 24));
    if (p.x >= b[0] - m && p.x <= b[2] + m && p.y >= b[1] - m && p.y <= b[3] + m) return true;
  }
  return false;
}

/**
 * Printed construction lines (vectorized on the backend) that the simulation
 * redraws: rays, their dashed extensions and normals. Static line work (the
 * axis, frames, dimension arrows far from the optics) is left alone.
 */
function constructionSegments(state, parts) {
  const segs = state.fig.augment?.segments || [];
  const {e0: e, W, H} = state;
  const tol = Math.max(6, Math.hypot(W, H) * .008);
  return segs.filter(s => {
    if (IMAGING.has(e.kind)) {
      const along = Math.abs(vec.cross(vec.unit(vec.sub(s.b, s.a)), vec.unit({x: 1, y: e.slope || 0})));
      const offAxis = Math.max(Math.abs(s.a.y - axisAt(e, s.a.x)), Math.abs(s.b.y - axisAt(e, s.b.x)));
      if (along < .03 && offAxis < tol) return false;        // the principal axis itself
      return parts.boxes.some(b => segNearBox(s, b, tol)) || parts.points.some(p => segDistToPoint(s, p) < tol);
    }
    // the printed surfaces themselves (faces, base, interface) are not construction
    const onSurface = parts.lines.some(([a, b]) => {
      const d = vec.unit(vec.sub(b, a));
      return Math.abs(vec.cross(vec.unit(vec.sub(s.b, s.a)), d)) < .1 && Math.abs(vec.cross(d, vec.sub(s.a, a))) < tol && Math.abs(vec.cross(d, vec.sub(s.b, a))) < tol;
    });
    if (onSurface) return false;
    return parts.points.some(p => segDistToPoint(s, p) < tol * 1.5) || parts.lines.some(l => segNearLineEnds(s, l, tol));
  });
}
function segNearLineEnds(s, [a, b], tol) {
  // a ray that ends on (or crosses) a refracting surface, without being that surface
  const d1 = vec.unit(vec.sub(s.b, s.a)), d2 = vec.unit(vec.sub(b, a));
  if (Math.abs(vec.cross(d1, d2)) < .05) return false;
  const line = {a, b};
  return segDistToPoint(line, s.a) < tol || segDistToPoint(line, s.b) < tol;
}

/** Half-width of the protected band around a printed surface: its measured stroke plus a margin. */
function surfaceBand(state, a, b) {
  const d = vec.unit(vec.sub(b, a));
  const widths = (state.fig.augment?.segments || [])
    .filter(s => !s.dashed && Math.abs(vec.cross(vec.unit(vec.sub(s.b, s.a)), d)) < .03
      && Math.abs(vec.cross(d, vec.sub(s.a, a))) < 6 && Math.abs(vec.cross(d, vec.sub(s.b, a))) < 6)
    .map(s => s.width);
  return Math.max(3.5, (widths.length ? Math.max(...widths) : 3) / 2 + 2.5);
}

function makePlan(state) {
  const {e0: e, W, H, readings, fig, bounds, stroke} = state;
  const plan = {protect: [], bands: [], holes: [], eraseBoxes: [], sprites: {}, dynamicLines: []};
  state.followers = [];
  if (IMAGING.has(e.kind)) {
    const objBox = detectionBox(fig, e, 'object_arrow') || arrowBox(e, e.object_arrow, stroke);
    const imgBox = e.image_arrow ? (detectionBox(fig, e, 'image_arrow') || arrowBox(e, e.image_arrow, stroke)) : null;
    const elBox = e.bbox || [e.x - 20, e.y - (e.aperture || H * .5) / 2, e.x + 20, e.y + (e.aperture || H * .5) / 2];
    assignFollowers(state, objBox, imgBox, elBox);
    readings.forEach((r, i) => { if (r.role === 'object_follow' || r.role === 'element_follow') plan.sprites['follow' + i] = {box: r.bbox, pad: 2, clearBox: true}; });
  }
  for (const r of readings) {
    if (DYNAMIC.has(r.role)) plan.eraseBoxes.push(r.bbox);
    else if (!SPRITE_LABELS.has(r.role)) plan.protect.push(r.bbox);
  }
  if (IMAGING.has(e.kind)) {
    const sol = solveImaging(e, bounds, {thirdRay: true});
    const axis = {a: {x: 0, y: axisAt(e, 0)}, b: {x: W, y: axisAt(e, W)}, width: stroke / 2 + 1.6};
    plan.bands.push(axis);
    const rays = sol ? sol.rays.map(r => r.points) : [];
    plan.dynamicLines.push(...rays);
    for (const f of sol?.foci || []) plan.holes.push({...f.point, r: Math.max(10, stroke * 4)});
    if (e.image_arrow) {
      const box = detectionBox(fig, e, 'image_arrow') || arrowBox(e, e.image_arrow, stroke);
      plan.eraseBoxes.push(box);
      state.printedImage = {x: e.image_arrow.x, height: e.image_arrow.height};
      const base = {x: e.image_arrow.x, y: axisAt(e, e.image_arrow.x)};
      plan.dynamicLines.push([base, {x: base.x, y: base.y + e.image_arrow.height}]);
    }
    if (sol?.image) plan.dynamicLines.push([sol.image.base, sol.image.tip]);
    const objBox = detectionBox(fig, e, 'object_arrow') || arrowBox(e, e.object_arrow, stroke);
    const imgBox = e.image_arrow ? (detectionBox(fig, e, 'image_arrow') || arrowBox(e, e.image_arrow, stroke)) : null;
    for (const arrow of [e.object_arrow, e.image_arrow].filter(Boolean)) {
      plan.holes.push({x: arrow.x, y: axisAt(e, arrow.x), r: stroke * 2 + 4});
    }
    state.objBox = objBox;
    const masks = state.masks || {};
    const objMask = masks[`${e.id}:object`], elMask = masks[`${e.id}:element`];
    plan.sprites.object = objMask
      ? {box: objBox, mask: objMask, axis, core: {x: e.object_arrow.x, half: (objBox[2] - objBox[0]) / 2 + 1, shaft: stroke * 1.8 + 1.5}}
      : {box: objBox, rays, axis, core: {x: e.object_arrow.x, half: (objBox[2] - objBox[0]) / 2 + 1, shaft: stroke * 1.8 + 1.5}};
    const box = e.bbox || [e.x - 20, e.y - (e.aperture || H * .5) / 2, e.x + 20, e.y + (e.aperture || H * .5) / 2];
    // include a short stretch beyond the aperture (dashed lens axis, mirror ends)
    plan.sprites.element = elMask
      ? {box: [box[0], box[1] - 36, box[2], box[3] + 36], pad: 3, mask: elMask}
      : {box: [box[0], box[1] - 36, box[2], box[3] + 36], pad: 3, rays, rayWidth: stroke + 2, heal: true};
    state.segmenter = objMask || elMask ? 'SAM 2' : 'classical';
    state.elementBox = box;
    // printed rays found by the vectorizer, whatever angle they were drawn at
    const parts = {boxes: [objBox, imgBox, box].filter(Boolean),
      points: (sol?.foci || []).map(f => f.point)};
    const printed = constructionSegments(state, parts);
    state.erasedSegments = printed.length;
    plan.dynamicLines.push(...printed.map(segPts));
    plan.eraseSegments = printed.map(s => ({a: s.a, b: s.b, width: s.width / 2 + 5}));
    for (const r of readings) {
      if (r.role === 'object_label') plan.sprites.objectLabel = {box: r.bbox, pad: 3, clearBox: true};
      if (r.role === 'center_label') plan.sprites.centerLabel = {box: r.bbox, pad: 3, clearBox: true};
    }
  } else {
    const tr = traceRefraction(e, bounds);
    const body = tr?.body;
    if (body?.surfaces === 'prism') {
      body.poly.forEach((p, i) => plan.bands.push({a: p, b: body.poly[(i + 1) % body.poly.length], width: surfaceBand(state, p, body.poly[(i + 1) % body.poly.length])}));
    } else if (body) {
      plan.bands.push({a: {x: 0, y: body.y}, b: {x: W, y: body.y}, width: surfaceBand(state, {x: 0, y: body.y}, {x: W, y: body.y})});
      if (body.y2 !== undefined) plan.bands.push({a: {x: 0, y: body.y2}, b: {x: W, y: body.y2}, width: surfaceBand(state, {x: 0, y: body.y2}, {x: W, y: body.y2})});
    }
    if (tr) {
      plan.dynamicLines.push(...tr.segments.map(s => [s.a, s.b]));
      // printed construction lines: normals and the dashed extension of the incident ray
      if (tr.events[0]) plan.dynamicLines.push([tr.events[0].point, vec.add(tr.events[0].point, vec.mul(tr.incident, 2000))]);
      for (const ev of tr.events) {
        plan.dynamicLines.push([vec.add(ev.point, vec.mul(ev.normal, 600)), vec.sub(ev.point, vec.mul(ev.normal, 600))]);
      }
    }
    if (tr && body) {
      const lines = body.surfaces === 'prism' ? body.poly.map((p, i) => [p, body.poly[(i + 1) % body.poly.length]])
        : [[{x: 0, y: body.y}, {x: W, y: body.y}], ...(body.y2 !== undefined ? [[{x: 0, y: body.y2}, {x: W, y: body.y2}]] : [])];
      const onNormal = sg => tr.events.some(ev => {
        const d = vec.unit(vec.sub(sg.b, sg.a));
        // on the normal's line through the point of incidence (dashed normals are broken by arcs and labels)
        return Math.abs(vec.cross(d, ev.normal)) < .06 && Math.abs(vec.cross(ev.normal, vec.sub(sg.a, ev.point))) < Math.max(6, Math.hypot(W, H) * .008);
      });
      const printed = [...new Set([...constructionSegments(state, {points: tr.events.map(ev => ev.point), lines}),
        ...(state.fig.augment?.segments || []).filter(onNormal)])];
      // how far the printed normal at each point of incidence reaches on each side, to redraw it the same
      const tol = Math.max(6, Math.hypot(W, H) * .008);
      state.normalReach = tr.events.map(ev => {
        const reach = {front: 0, back: 0};
        for (const sg of state.fig.augment?.segments || []) {
          const d = vec.unit(vec.sub(sg.b, sg.a));
          if (Math.abs(vec.cross(d, ev.normal)) > .06 || Math.abs(vec.cross(ev.normal, vec.sub(sg.a, ev.point))) > tol) continue;
          for (const p of [sg.a, sg.b]) {
            const t = vec.dot(vec.sub(p, ev.point), ev.normal);
            if (t > 0) reach.front = Math.max(reach.front, t); else reach.back = Math.max(reach.back, -t);
          }
        }
        return reach;
      });
      state.erasedSegments = printed.length;
      plan.dynamicLines.push(...printed.map(segPts));
      plan.eraseSegments = printed.map(s => ({a: s.a, b: s.b, width: s.width / 2 + 5}));
      // the printed normal along its whole length, also where it runs between labels (invisible to the vectorizer)
      tr.events.forEach((ev, k) => {
        const r = state.normalReach[k];
        if (r.front || r.back) plan.eraseSegments.push({a: vec.add(ev.point, vec.mul(ev.normal, r.front)), b: vec.sub(ev.point, vec.mul(ev.normal, r.back)), width: 4});
      });
    }
    for (const r of readings) if (r.role === 'center_label') plan.eraseBoxes.push(r.bbox);
  }
  return plan;
}

/** Measure the printed object arrow so its head keeps its shape when stretched. */
function arrowMeta(state) {
  const sp = state.layers.sprites.object, e = state.e0;
  if (!sp) return null;
  const baseX = e.object_arrow.x, baseY = axisAt(e, baseX), height0 = e.object_arrow.height;
  const data = sp.canvas.getContext('2d').getImageData(0, 0, sp.width, sp.height).data;
  const widthAt = row => {
    let n = 0;
    for (let x = 0; x < sp.width; x++) if (data[(row * sp.width + x) * 4 + 3] > 120) n++;
    return n;
  };
  const baseRow = Math.round(baseY - sp.y), tipRow = Math.round(baseY + height0 - sp.y), dir = Math.sign(-height0) || 1;
  const rows = [];
  for (let r = tipRow; dir > 0 ? r <= baseRow : r >= baseRow; r += dir) if (r >= 0 && r < sp.height) rows.push([r, widthAt(r)]);
  const lower = rows.slice(Math.floor(rows.length * .55)).map(([, w]) => w).filter(Boolean).sort((a, b) => a - b);
  const shaft = lower.length ? lower[lower.length >> 1] : state.stroke * 2;
  let headEnd = 0;
  rows.forEach(([, w], k) => { if (w > shaft * 1.6 + 1 && k < rows.length * .6) headEnd = k; });
  return {baseX, baseY, height0, headLen: Math.max(4, headEnd + 2), shaft};
}

// ------------------------------------------------------------------ drawing helpers
function line(points, color, width, dashed = false) {
  if (points.some(p => !p || !Number.isFinite(p.x) || !Number.isFinite(p.y))) return;
  ctx.beginPath();
  ctx.moveTo(points[0].x, points[0].y);
  for (const p of points.slice(1)) ctx.lineTo(p.x, p.y);
  ctx.strokeStyle = color; ctx.lineWidth = width; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
  ctx.setLineDash(dashed ? [width * 4, width * 3] : []);
  ctx.stroke();
  ctx.setLineDash([]);
}
function arrowHead(at, dir, size, color) {
  const d = vec.unit(dir), p = {x: -d.y, y: d.x};
  const back = vec.sub(at, vec.mul(d, size));
  ctx.beginPath();
  ctx.moveTo(at.x, at.y);
  ctx.lineTo(back.x + p.x * size * .38, back.y + p.y * size * .38);
  ctx.lineTo(back.x - p.x * size * .38, back.y - p.y * size * .38);
  ctx.closePath();
  ctx.fillStyle = color; ctx.fill();
}
function ray(points, color, width, dashed, avoid = []) {
  line(points, color, width, dashed);
  if (dashed) return;
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1], b = points[i], len = Math.hypot(b.x - a.x, b.y - a.y);
    if (len < U(45)) continue;
    const at = t => vec.add(a, vec.mul(vec.sub(b, a), t));
    const clear = t => Math.min(1e9, ...avoid.map(q => Math.hypot(at(t).x - q.x, at(t).y - q.y)));
    const t = [.5, .42, .58, .34, .66].find(t => clear(t) > U(26)) ?? .5;
    arrowHead(at(t + U(4) / len), vec.sub(b, a), Math.max(U(8), width * 4), color);
  }
}
function dot(p, r, color) { ctx.beginPath(); ctx.arc(p.x, p.y, r, 0, Math.PI * 2); ctx.fillStyle = color; ctx.fill(); }
function ring(p, r, color, width = 3) { ctx.beginPath(); ctx.arc(p.x, p.y, r, 0, Math.PI * 2); ctx.strokeStyle = color; ctx.lineWidth = width; ctx.stroke(); }
function text(p, s, size, color, {italic = false, align = 'center', base = 'middle', weight = ''} = {}) {
  ctx.font = `${italic ? 'italic ' : ''}${weight} ${size}px "Times New Roman", Times, serif`;
  ctx.fillStyle = color; ctx.textAlign = align; ctx.textBaseline = base;
  ctx.fillText(s, p.x, p.y);
}
function pill(p, s, size, color) {
  ctx.font = `600 ${size}px "Segoe UI", system-ui, sans-serif`;
  const w = ctx.measureText(s).width + size * .8, h = size * 1.45;
  ctx.fillStyle = 'rgba(255,255,255,.88)';
  ctx.beginPath(); ctx.roundRect(p.x - w / 2, p.y - h / 2, w, h, h / 2); ctx.fill();
  ctx.fillStyle = color; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText(s, p.x, p.y + 1);
}
function halo(box, color) {
  ctx.save();
  const m = U(5);
  ctx.fillStyle = color; ctx.globalAlpha = .14;
  ctx.beginPath(); ctx.roundRect(box[0] - m, box[1] - m, box[2] - box[0] + 2 * m, box[3] - box[1] + 2 * m, U(7)); ctx.fill();
  ctx.globalAlpha = .7; ctx.strokeStyle = color; ctx.lineWidth = U(1.5); ctx.stroke();
  ctx.restore();
}

/**
 * Draw the printed object sprite as an arrow standing on `base` with signed
 * vertical extent `height` (negative = up). The head keeps its printed size;
 * only the shaft stretches. A sign change flips the sprite (inverted image).
 */
function drawArrowSprite(base, height, {alpha = 1, dashed = false} = {}) {
  const sp = S.layers.sprites.object, M = S.arrowMeta;
  if (!sp || !M) {
    const tip = {x: base.x, y: base.y + height};
    line([base, vec.add(tip, {x: 0, y: -Math.sign(height) * 14})], S.layers.ink, S.stroke * 2, dashed);
    arrowHead(tip, {x: 0, y: height}, U(14), S.layers.ink);
    return;
  }
  const flip = Math.sign(height) !== Math.sign(M.height0);
  const H0 = Math.abs(M.height0), Hn = Math.abs(height), s0 = Math.sign(M.height0);
  const baseRow = M.baseY - sp.y, tipRow = baseRow + M.height0, headEndRow = tipRow - s0 * M.headLen;
  const cx = M.baseX - sp.x;
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.translate(base.x, base.y);
  if (flip) ctx.scale(1, -1);
  // in this space the arrow points the same way as printed (s0), with |height| = Hn
  const put = (r0, r1, d0, d1) => {
    if (r1 - r0 < .5 || Math.abs(d1 - d0) < .2) return;
    if (dashed && Math.abs(d1 - d0) > 25) {
      const total = d1 - d0, dash = 12, gap = 8;
      for (let a = 0; a < Math.abs(total); a += dash + gap) {
        const b = Math.min(Math.abs(total), a + dash);
        const ra = r0 + (r1 - r0) * a / Math.abs(total), rb = r0 + (r1 - r0) * b / Math.abs(total);
        ctx.drawImage(sp.canvas, 0, ra, sp.width, rb - ra, -cx, d0 + Math.sign(total) * a, sp.width, Math.sign(total) * (b - a));
      }
      return;
    }
    ctx.drawImage(sp.canvas, 0, r0, sp.width, r1 - r0, -cx, d0, sp.width, d1 - d0);
  };
  if (Hn < M.headLen * 1.3) {
    const k = Hn / H0;
    ctx.drawImage(sp.canvas, 0, 0, sp.width, sp.height, -cx, -baseRow * k, sp.width, sp.height * k);
  } else {
    const tipT = s0 * Hn, shift = tipT - (tipRow - baseRow);
    const headEndT = tipT - s0 * M.headLen;
    if (s0 < 0) {
      put(0, headEndRow, -baseRow + shift, headEndRow - baseRow + shift);       // margin + head
      put(headEndRow, baseRow, headEndT, 0);                                     // shaft (stretched)
      put(baseRow, sp.height, 0, sp.height - baseRow);                           // below the base
    } else {
      put(0, baseRow, -baseRow, 0);
      put(baseRow, headEndRow, 0, headEndT);
      put(headEndRow, sp.height, headEndRow - baseRow + shift, sp.height - baseRow + shift);
    }
  }
  ctx.restore();
}

function drawSprite(sp, dx, dy) {
  if (sp) ctx.drawImage(sp.canvas, sp.x + dx, sp.y + dy);
}

// ------------------------------------------------------------------ render
/** Image pixels per CSS pixel: overlays are sized for the screen, not the scan. */
function U(n) {
  const w = canvas.getBoundingClientRect().width;
  return n * (S ? S.W : canvas.width) / (w > 0 ? w : (S ? S.W : canvas.width));
}

/** Back the canvas with enough pixels for the displayed size, so small scans stay sharp. */
function sizeCanvas() {
  if (!S) return;
  const w = canvas.getBoundingClientRect().width || S.W;
  S.k = Math.min(4, Math.max(1, w * (window.devicePixelRatio || 1) / S.W));
  const cw = Math.round(S.W * S.k), ch = Math.round(S.H * S.k);
  if (canvas.width !== cw || canvas.height !== ch) { canvas.width = cw; canvas.height = ch; }
}
new ResizeObserver(() => { if (S) { sizeCanvas(); render(); } }).observe($('stage'));

function render() {
  if (!frameRequest) frameRequest = requestAnimationFrame(draw);
}

function draw() {
  frameRequest = 0;
  if (!S) return;
  sizeCanvas();
  ctx.setTransform(S.k, 0, 0, S.k, 0, 0);
  ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = 'high';
  ctx.globalAlpha = 1;
  ctx.drawImage(opts.augmented ? S.layers.clean : S.img, 0, 0);
  if (opts.augmented && opts.ghost) { ctx.globalAlpha = .16; ctx.drawImage(S.img, 0, 0); ctx.globalAlpha = 1; }
  const solution = IMAGING.has(S.e.kind) ? drawImaging() : drawRefraction();
  panel(solution);
}

function inkColor() { return opts.augmented ? S.layers.ink : css('--q-m') || '#c0392b'; }

function drawImaging() {
  const e = S.e, e0 = S.e0, W = S.W, H = S.H;
  const sol = solveImaging(e, S.bounds, {thirdRay: opts.thirdRay});
  const ink = inkColor(), lw = Math.max(1.5, S.stroke * .9);
  const F = frame(e);
  const fontM = S.font.marker || U(17), fontL = S.font.label || U(17);
  if (opts.augmented) {
    line([{x: 0, y: axisAt(e, 0)}, {x: W, y: axisAt(e, W)}], ink, S.stroke);
    const dx = e.x - e0.x, dy = e.y - e0.y;
    drawSprite(S.layers.sprites.element, dx, dy);
    drawSprite(S.layers.sprites.centerLabel, dx, dy);
    if (!S.layers.sprites.element) drawElementSymbol(e, ink);
  } else drawElementSymbol(e, ink);
  if (!sol) return null;
  // A ray never passes outside the lens or mirror: when the object moves so far that a ray
  // meets the element's plane beyond its drawn rim, the element is drawn tall enough.
  {
    const drawn = opts.augmented && S.layers.sprites.element
      ? (elementBox()[3] - elementBox()[1]) / 2
      : (e.aperture || H * .5) / 2;
    let need = 0;
    for (const r of sol.rays) for (const p of r.points)
      if (Math.abs(p.x - e.x) < 3) need = Math.max(need, Math.abs(p.y - axisAt(e, p.x)));
    if (need + U(6) > drawn) drawElementSymbol({...e, aperture: 2 * (need + U(14))}, ink);
  }
  const avoid = sol.foci.map(f => f.point);
  // focal points
  for (const f of sol.foci) {
    if (f.point.x < -20 || f.point.x > W + 20) continue;
    const active = (hover?.kind === 'focus' && hover.key === f.key) || (drag?.kind === 'focus' && drag.key === f.key);
    dot(f.point, Math.max(U(3.5), S.stroke * 2.6), ink);
    if (active) ring(f.point, U(11), css('--q-f'), U(2.5));
    const below = vec.add(f.point, vec.mul(F.up, -fontM * 1.25));
    text({x: below.x - (f.X > 0 && !F.mirror ? fontM * .5 : 0), y: below.y}, f.label, fontM, ink, {italic: true});
  }
  if (opts.guides) guides(sol, F);
  for (const r of sol.rays) ray(r.points, ink, lw, r.dashed, avoid);
  // image: the printed object, re-imaged by the optics
  if (sol.image && inside(sol.image.base) && inside(sol.image.tip, 400)) {
    drawArrowSprite(sol.image.base, sol.image.tip.y - sol.image.base.y, {alpha: sol.isReal ? 1 : .8, dashed: !sol.isReal});
    const away = Math.sign(sol.image.base.x - e.x) || 1;
    const up = sol.hp > 0;
    if (S.readings.some(r => r.role === 'image_label') || !S.followers.some(f => f.kind === 'image')) {
      text({x: sol.image.tip.x + away * fontL * .5, y: sol.image.tip.y + (up ? 0 : fontL * .9)}, 'Image', fontL, ink,
        {align: away > 0 ? 'left' : 'right'});
    }
    // printed letters of the image (A', B' ...) re-typeset at the new image
    const printedUp = Math.sign(S.printedImage?.height || -1), nowUp = Math.sign(sol.image.tip.y - sol.image.base.y) || -1;
    for (const f of S.followers.filter(f => f.kind === 'image')) {
      const at = f.anchor === 'tip' ? sol.image.tip : sol.image.base;
      text({x: at.x + f.dx, y: at.y + f.dy * (f.anchor === "tip" ? printedUp * nowUp : 1)}, f.text, Math.min(f.size, S.H * .05), ink);
    }
  }
  else if (sol.image) offPage(sol, ink);
  // the object
  const base = sol.object.base;
  drawArrowSprite(base, e.object_arrow.height);
  if (S.layers.sprites.objectLabel) {
    const tip0 = {x: e0.object_arrow.x, y: axisAt(e0, e0.object_arrow.x) + e0.object_arrow.height};
    drawSprite(S.layers.sprites.objectLabel, sol.object.tip.x - tip0.x, sol.object.tip.y - tip0.y);
  } else if (!opts.augmented || !S.readings.some(r => r.role === 'object_label')) {
    if (!S.followers.length) text({x: sol.object.tip.x, y: sol.object.tip.y - fontL}, 'Object', fontL, ink);
  }
  // printed letters that belong to the object or the lens/mirror
  const tip0 = {x: e0.object_arrow.x, y: axisAt(e0, e0.object_arrow.x) + e0.object_arrow.height};
  const base0 = {x: e0.object_arrow.x, y: axisAt(e0, e0.object_arrow.x)};
  for (const f of S.followers) {
    const sp = S.layers.sprites[f.key];
    if (!sp) continue;
    if (f.kind === 'object') {
      const now = f.anchor === 'tip' ? sol.object.tip : sol.object.base, was = f.anchor === 'tip' ? tip0 : base0;
      drawSprite(sp, now.x - was.x, now.y - was.y);
    } else if (f.kind === 'element') drawSprite(sp, e.x - e0.x, e.y - e0.y);
  }
  // live printed values that changed
  for (const r of S.readings) {
    if (r.role !== 'physical_focal' || !opts.augmented) continue;
    const fVal = Math.abs(sol.f) / S.scale.px, radius = /^\s*R/i.test(r.text || '');
    const label = S.scale.unit === 'px' ? r.text
      : `${radius ? 'R' : 'f'} = ${num(radius ? 2 * fVal : fVal, 1).replace(/\.0$/, '')} ${S.scale.unit}`;
    text({x: (r.bbox[0] + r.bbox[2]) / 2, y: (r.bbox[1] + r.bbox[3]) / 2}, label, (r.bbox[3] - r.bbox[1]) * .8, ink, {italic: false});
  }
  // hover feedback
  const target = drag || hover;
  if (target?.kind === 'object' || target?.kind === 'tip') halo(objectBox(sol), css('--q-u'));
  if (target?.kind === 'image' && sol.image) halo(imageBox(sol), css('--q-v'));
  if (target?.kind === 'element') halo(elementBox(), css('--q-f'));
  return sol;
}

/** The image lies outside the printed page: point to it from the page edge. */
function offPage(sol, ink) {
  const t = sol.image.base;
  const y = Math.max(U(16), sol.object.base.y - U(90));
  const dir = Math.sign(t.x - S.W / 2) || 1;
  const size = U(12.5);
  const v = Math.abs(sol.v) / S.scale.px;
  const label = `image ${sol.isReal ? 'real' : 'virtual'}, v = ${num(v, 1)} ${S.scale.unit} → off the page`;
  ctx.font = `600 ${size}px "Segoe UI", system-ui, sans-serif`;
  const half = (ctx.measureText(label).width + size * .8) / 2;
  const tipX = dir > 0 ? S.W - 8 : 8;
  pill({x: tipX - dir * (half + U(14)), y}, label, size, css('--q-v'));
  arrowHead({x: tipX, y}, {x: dir, y: 0}, U(11), css('--q-v'));
}

function inside(p, margin = 0) { return p.x >= -margin && p.x <= S.W + margin && p.y >= -margin && p.y <= S.H + margin; }

function drawElementSymbol(e, color) {
  const F = frame(e), a = (e.aperture || S.H * .5) / 2;
  const top = F.toPx(0, a), bottom = F.toPx(0, -a);
  line([top, bottom], color, 3);
  if (e.kind.endsWith('lens')) {
    const out = e.kind === 'convex_lens';
    for (const [p, s] of [[top, 1], [bottom, -1]]) {
      const d = vec.mul(F.up, s * (out ? 1 : -1) * 14);
      arrowHead(vec.add(p, vec.mul(d, out ? 0 : 1)), out ? d : vec.mul(d, -1), 14, color);
    }
  }
}

function guides(sol, F) {
  const u = sol.u / S.scale.px, unit = S.scale.unit;
  const row1 = U(52), gap = U(24), row2 = row1 + gap, row3 = row2 + gap;
  const below = d => vec.mul(F.up, -d);
  const dim = (a, b, off, label, color, dashed) => {
    const A = vec.add(a, below(off)), B = vec.add(b, below(off));
    if (!inside(A, 50) && !inside(B, 50)) return;
    ctx.save(); ctx.globalAlpha = .9;
    line([A, B], color, U(1.5), dashed);
    for (const P of [A, B]) line([vec.add(P, below(-U(5))), vec.add(P, below(U(5)))], color, U(1.5));
    pill(vec.mul(vec.add(A, B), .5), label, U(12), color);
    ctx.restore();
  };
  const pole = F.toPx(0, 0);
  dim(sol.object.base, pole, row1, `u = ${num(u, 1)} ${unit}`, css('--q-u'));
  if (sol.image) {
    const v = Math.abs(sol.v) / S.scale.px;
    dim(pole, sol.image.base, row2, `v = ${sol.isReal ? '' : '−'}${num(v, 1)} ${unit}`, css('--q-v'), !sol.isReal);
  }
  if (!sol.plane) {
    const fpt = sol.foci.find(f => f.key === 'F2' || f.key === 'F');
    if (fpt) dim(pole, fpt.point, row3, `f = ${num(Math.abs(sol.f) / S.scale.px, 1)} ${unit}`, css('--q-f'));
  }
}

function objectBox(sol) {
  const t = sol.object.tip, b = sol.object.base, half = S.objBox ? (S.objBox[2] - S.objBox[0]) / 2 + 4 : 16;
  return [t.x - half, Math.min(t.y, b.y), t.x + half, Math.max(t.y, b.y)];
}
function imageBox(sol) {
  const t = sol.image.tip, b = sol.image.base, half = S.objBox ? (S.objBox[2] - S.objBox[0]) / 2 + 4 : 16;
  return [t.x - half, Math.min(t.y, b.y), t.x + half, Math.max(t.y, b.y)];
}
function elementBox() {
  const b = S.elementBox, dx = S.e.x - S.e0.x, dy = S.e.y - S.e0.y;
  return [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy];
}

function drawRefraction() {
  const e = S.e;
  const tr = traceRefraction(e, S.bounds);
  const ink = inkColor(), lw = U(1.6);
  if (!tr) return null;
  if (!opts.augmented) {
    const body = tr.body;
    if (body.surfaces === 'prism') line([...body.poly, body.poly[0]], ink, 2.5);
    else { line([{x: 0, y: body.y}, {x: S.W, y: body.y}], ink, 2.5); if (body.y2 !== undefined) line([{x: 0, y: body.y2}, {x: S.W, y: body.y2}], ink, 2.5); }
  }
  const fontA = S.font.angle || U(16);
  const normalLen = U(80), arcR = U(42);
  tr.events.forEach((ev, k) => {
    const reach = S.normalReach?.[k] || {};
    line([vec.add(ev.point, vec.mul(ev.normal, Math.max(normalLen, reach.front || 0))),
      vec.sub(ev.point, vec.mul(ev.normal, Math.max(normalLen, reach.back || 0)))], ink, U(1), true);
    dot(ev.point, U(3), ink);
    const names = e.kind === 'prism_body' ? (k === 0 ? ['i', 'r₁'] : ['r₂', 'e']) : e.kind === 'slab' ? (k === 0 ? ['i', 'r'] : ['r', 'e']) : ['i', 'r'];
    const back = vec.mul(ev.incoming, -1);
    if (k === 0 || e.kind === 'interface') angleArc(ev.point, ev.normal, back, arcR, names[0], ev.i, ink, fontA);
    if (ev.tir) angleArc(ev.point, ev.normal, ev.reflected, arcR, names[0], ev.i, ink, fontA);
    else if (k === 0 || k === 1) angleArc(ev.point, vec.mul(ev.normal, -1), ev.outgoing, arcR, names[1], ev.r, ink, fontA);
  });
  for (const seg of tr.segments) ray([seg.a, seg.b], ink, lw, false, tr.events.map(ev => ev.point));
  if (tr.events[0] && !tr.events[0].tir && e.kind === 'interface') {
    // weak partial reflection, as real glass does
    const ev = tr.events[0];
    ctx.save(); ctx.globalAlpha = .28;
    line([ev.point, vec.add(ev.point, vec.mul(ev.reflected, U(130)))], ink, U(1));
    ctx.restore();
  }
  if (tr.prism) {
    const ev = tr.events[0];
    line([ev.point, vec.add(ev.point, vec.mul(tr.incident, U(220)))], ink, U(1), true);
  }
  if (tr.slab) {
    const a = tr.events[0].point;
    line([a, vec.add(a, vec.mul(tr.incident, (tr.events[1].point.y - a.y) / tr.incident.y + U(60)))], ink, U(1), true);
  }
  // live labels
  for (const r of S.readings) {
    if (!opts.augmented) continue;
    const at = {x: (r.bbox[0] + r.bbox[2]) / 2, y: (r.bbox[1] + r.bbox[3]) / 2}, size = (r.bbox[3] - r.bbox[1]) * .8;
    if (r.role === 'index_n1' || r.role === 'index_n2') {
      // the value of the medium on the label's side of the surface (inside the glass = n2)
      const body = tr.body, inGlass = body.surfaces === 'prism' ? insidePolygon(at, body.poly)
        : body.y2 !== undefined ? (at.y - body.y) * (at.y - body.y2) < 0
        : Math.sign(at.y - body.y) !== Math.sign(e.rayOrigin.y - body.y);
      const n = inGlass ? tr.n2 : tr.n1;
      const label = (r.text || '').replace(/\$/g, '').replace(/n_?([12])?\s*=\s*[\d.]+/, (_, k) => `n${k === '1' ? '₁' : k === '2' ? '₂' : ''} = ${n.toFixed(2)}`);
      text(at, label, size, ink);
    }
    if (r.role === 'tir_note') {
      const c = tr.n1 > tr.n2 ? deg(Math.asin(tr.n2 / tr.n1)) : null;
      const i = tr.events[0]?.i;
      if (c !== null && i !== undefined) text(at, i > c ? `i > c = ${c.toFixed(1)}° : total internal reflection` : `i < c = ${c.toFixed(1)}° : the ray refracts out`, size, ink);
    }
  }
  // handles
  const target = drag || hover;
  ring(e.rayOrigin, U(target?.kind === 'source' ? 11 : 8), css('--q-u'), U(target?.kind === 'source' ? 2.5 : 1.8));
  if (target?.kind === 'incidence') ring(e.rayTarget, U(11), css('--q-v'), U(2));
  return tr;
}

function angleArc(center, from, to, r, name, value, color, size) {
  const a0 = Math.atan2(from.y, from.x);
  let a1 = Math.atan2(to.y, to.x);
  let d = a1 - a0;
  while (d > Math.PI) d -= 2 * Math.PI;
  while (d < -Math.PI) d += 2 * Math.PI;
  if (Math.abs(d) < rad(.5)) return;
  ctx.beginPath(); ctx.arc(center.x, center.y, r, a0, a0 + d, d < 0);
  ctx.strokeStyle = color; ctx.lineWidth = U(1); ctx.stroke();
  const mid = a0 + d / 2;
  const at = {x: center.x + Math.cos(mid) * (r + size * .9), y: center.y + Math.sin(mid) * (r + size * .9)};
  text(at, name, size, color, {italic: true});
  if (opts.angleValues && Number.isFinite(value)) {
    pill({x: center.x + Math.cos(mid) * (r + size * 2.5), y: center.y + Math.sin(mid) * (r + size * 2.5)}, `${value.toFixed(1)}°`,
      U(11.5), name.startsWith('i') ? css('--q-u') : css('--q-v'));
  }
}

// ------------------------------------------------------------------ panel
let lastSteps = '';
function panel(sol) {
  if (!S) return;
  const e = S.e;
  $('elementName').textContent = PRETTY[e.kind] || e.kind;
  const unit = S.scale.unit, px = S.scale.px;
  let steps = null;
  const rows = [];
  if (IMAGING.has(e.kind) && sol) {
    steps = lensMirrorSteps(sol, {convention: opts.convention, scale: px, unit});
    const v = steps.values;
    rows.push(['Object distance u', `${num(v.u, 2)} ${unit}`], ['Image distance v', sol.atInfinity ? '∞' : `${num(v.v, 2)} ${unit}`]);
    if (!sol.plane) rows.push(['Focal length f', `${num(v.f, 2)} ${unit}`]);
    rows.push(['Magnification m', sol.atInfinity ? '∞' : num(v.m, 3)], ['Image height h′', sol.atInfinity ? '∞' : `${num(v.hp, 2)} ${unit}`]);
    rows.push(['Image', sol.atInfinity ? 'at infinity' : `${sol.isReal ? 'real' : 'virtual'}, ${sol.inverted ? 'inverted' : 'upright'}`]);
    $('conventionNote').textContent = opts.convention === 'real'
      ? 'Real-is-positive convention (as in NCTB textbooks): real distances are positive, virtual distances negative; a converging f is positive.'
      : 'New Cartesian convention: distances from the optical centre/pole, positive in the direction of incident light; heights positive upwards.';
  } else if (sol) {
    steps = refractionSteps(sol, e, {scale: px, unit});
    const v = steps.values;
    rows.push(['Angle of incidence i', `${num(v.i, 2)}°`]);
    if (v.r !== undefined) rows.push(['Angle of refraction r', `${num(v.r, 2)}°`]);
    if (v.critical !== undefined) rows.push(['Critical angle c', `${num(v.critical, 2)}°`]);
    if (v.e !== undefined) rows.push(['Emergent angle e', `${num(v.e, 2)}°`]);
    if (v.deviation !== undefined) rows.push(['Deviation δ', `${num(v.deviation, 2)}°`]);
    if (v.shift !== undefined) rows.push(['Lateral shift d', `${num(v.shift, 2)} ${unit}`]);
    if (v.tir) rows.push(['Total internal reflection', 'yes']);
    $('conventionNote').textContent = 'Angles are measured from the normal.';
  }
  const html = steps ? renderSteps(steps) : '<p class="note">Move the object back from the optical centre to form an image.</p>';
  if (html !== lastSteps) { $('steps').innerHTML = html; lastSteps = html; }
  $('readout').replaceChildren(...rows.flatMap(([k, v]) => { const dt = document.createElement('dt'), dd = document.createElement('dd'); dt.textContent = k; dd.textContent = v; return [dt, dd]; }));
  syncSliders();
  explore?.refresh();
}

// explore graph ------------------------------------------------------
// Any slider against any result, solved across the slider's whole range. The point on
// the curve is the figure as it stands; dragging it moves the printed figure.
let explore = null;
const OUTPUTS = {
  v: ['Image distance v', 'len'], m: ['Magnification m', ''], hp: ['Image height h′', 'len'],
  r: ['Angle of refraction r', '°'], deviation: ['Deviation δ', '°'], shift: ['Lateral shift d', 'len'],
  e: ['Emergent angle e', '°'], critical: ['Critical angle c', '°'],
};
// Only what the sliders change (a full copy of the figure is far too slow per sample).
function sliderState(e) {
  return {object_arrow: e.object_arrow && {...e.object_arrow}, focal: e.focal, n1: e.n1, n2: e.n2,
    rayOrigin: e.rayOrigin && {...e.rayOrigin}, rayTarget: e.rayTarget && {...e.rayTarget}};
}
function opticsValues() {
  const e = S.e, sc = {scale: S.scale.px, unit: S.scale.unit};
  if (IMAGING.has(e.kind)) {
    const sol = solveImaging(e, S.bounds);
    if (!sol) return {};
    const v = lensMirrorSteps(sol, {convention: opts.convention, ...sc}).values;
    return sol.atInfinity ? {u: v.u} : {u: v.u, v: v.v, m: v.m, hp: v.hp};
  }
  const tr = traceRefraction(e, S.bounds);
  return tr ? refractionSteps(tr, e, sc).values : {};
}
function mountExplore() {
  const host = $('explore');
  if (!host || explore) return;
  explore = mountExploreGraph(host, {
    inputs: () => S ? sliders.map(s => ({id: s.name, label: s.label, unit: s.name === 'i' ? '°' : s.name.startsWith('n') ? '' : S.scale.unit, min: Number(s.min), max: Number(s.max), value: s.get()})) : [],
    outputs: () => {
      if (!S) return [];
      const now = opticsValues();
      return Object.entries(OUTPUTS).filter(([k]) => k in now || (k === 'v' && IMAGING.has(S.e.kind) && S.e.kind !== 'plane_mirror'))
        .map(([id, [label, unit]]) => ({id, label, unit: unit === 'len' ? S.scale.unit : unit}));
    },
    evaluate(id, x) {
      const s = sliders.find(s => s.name === id);
      if (!S || !s) return undefined;
      const saved = sliderState(S.e);
      try { s.set(x); return opticsValues(); } catch { return undefined; } finally { Object.assign(S.e, saved); }
    },
    seek(id, x) { const s = sliders.find(s => s.name === id); if (s) { s.set(x); render(); } },
    defaults: () => S && IMAGING.has(S.e.kind) ? {input: 'u', output: S.e.kind === 'plane_mirror' ? 'm' : 'v'} : {input: 'i', output: S?.e.kind === 'prism_body' ? 'deviation' : 'r'},
    pinLabel: () => sliders.filter(s => s.name !== explore?.state().input).slice(0, 2).map(s => `${s.label.split(' ').pop()} = ${s.fmt(s.get())}`).join(' · '),
    format: (v, unit) => !Number.isFinite(v) ? '—' : unit === '°' ? `${num(v, 1)}°` : unit ? `${num(v, 1)} ${unit}` : num(v, 2),
    words: {drag: 'Drag the point or click the curve: the figure follows.', none: 'Load a figure to explore its relationships.'},
  });
}

// sliders ------------------------------------------------------------
let sliders = [];
function buildControls() {
  const e = S.e, box = $('sliders');
  box.replaceChildren();
  sliders = [];
  const imaging = IMAGING.has(e.kind);
  $('conventionBox').hidden = !imaging;
  $('thirdRayBox').hidden = !imaging || e.kind === 'plane_mirror';
  $('guidesBox').hidden = !imaging;
  $('anglesBox').hidden = imaging;
  const u = S.scale.unit, px = S.scale.px;
  const add = (name, label, min, max, step, get, set, fmt) => {
    const wrap = document.createElement('label');
    wrap.className = 'slider';
    const title = document.createElement('span'); title.className = 'name'; title.innerHTML = label;
    const out = document.createElement('output');
    const input = document.createElement('input');
    Object.assign(input, {type: 'range', min, max, step});
    input.oninput = () => { set(Number(input.value)); render(); };
    wrap.append(title, out, input);
    box.append(wrap);
    sliders.push({name, label: label.replace(/<[^>]+>/g, ''), min, max, input, out, get, set, fmt});
  };
  if (imaging) {
    const F = frame(e);
    const room = F.mirror || F.side > 0 ? e.x : S.W - e.x;
    add('u', 'Object distance <i>u</i>', 8 / px, Math.max(room, 40) / px, .1 / Math.max(px / 10, .01) > 1 ? 1 : .1,
      () => Math.abs(e.x - e.object_arrow.x) / px,
      v => { e.object_arrow.x = e.x - F.side * Math.max(8, v * px); },
      v => `${num(v, 1)} ${u}`);
    add('h', 'Object height <i>h</i>', 10 / px, S.H * .42 / px, .1,
      () => Math.abs(e.object_arrow.height) / px,
      v => { e.object_arrow.height = (Math.sign(S.e0.object_arrow.height) || -1) * Math.max(10, v * px); },
      v => `${num(v, 1)} ${u}`);
    if (e.kind !== 'plane_mirror') {
      add('f', 'Focal length <i>f</i>', 10 / px, S.W * .6 / px, .1,
        () => e.focal / px, v => { e.focal = Math.max(10, v * px); }, v => `${num(v, 1)} ${u}`);
    }
  } else {
    add('i', 'Angle of incidence <i>i</i>', 0, 89, .5, () => traceRefraction(e, S.bounds)?.events[0]?.i ?? 0, setIncidence, v => `${num(v, 1)}°`);
    add('n1', 'Index of medium 1, <i>n</i>₁', 1, 2.5, .01, () => e.n1, v => { e.n1 = v; }, v => num(v, 2));
    add('n2', `Index of ${e.kind === 'interface' ? 'medium 2' : 'glass'}, <i>n</i>₂`, 1, 2.5, .01, () => e.n2, v => { e.n2 = v; }, v => num(v, 2));
  }
  $('scale').value = S.scale.unit === 'px' ? '' : +S.scale.px.toFixed(3);
  $('unit').value = S.scale.unit;
  $('scaleNote').textContent = S.scale.note;
  syncSliders();
}
function syncSliders() {
  for (const s of sliders) {
    const v = s.get();
    if (document.activeElement !== s.input) s.input.value = v;
    s.out.textContent = s.fmt(v);
  }
}

function setIncidence(iDeg) {
  const e = S.e, tr = traceRefraction(e, S.bounds);
  const ev = tr?.events[0];
  if (!ev) return;
  const n = ev.normal; // points towards the source side
  const back = vec.mul(ev.incoming, -1);
  const side = Math.sign(vec.cross(n, back)) || 1;
  const a = rad(iDeg) * side;
  const dir = {x: n.x * Math.cos(a) - n.y * Math.sin(a), y: n.x * Math.sin(a) + n.y * Math.cos(a)};
  const L = Math.hypot(e.rayOrigin.x - e.rayTarget.x, e.rayOrigin.y - e.rayTarget.y);
  e.rayOrigin = vec.add(e.rayTarget, vec.mul(dir, L));
}

// ------------------------------------------------------------------ interaction
function pagePoint(event) {
  const r = canvas.getBoundingClientRect();
  return {x: (event.clientX - r.left) * S.W / r.width, y: (event.clientY - r.top) * S.H / r.height};
}
const within = (p, b, m = 0) => p.x >= b[0] - m && p.x <= b[2] + m && p.y >= b[1] - m && p.y <= b[3] + m;

function hitTest(p) {
  if (!S) return null;
  const e = S.e, tol = U(14);
  if (IMAGING.has(e.kind)) {
    const sol = solveImaging(e, S.bounds);
    if (!sol) return null;
    const ob = objectBox(sol);
    if (within(p, ob, tol)) {
      const tipZone = Math.abs(p.y - sol.object.tip.y) < Math.max(tol * 1.6, Math.abs(sol.object.tip.y - sol.object.base.y) * .3);
      return {kind: tipZone ? 'tip' : 'object'};
    }
    for (const f of sol.foci) if (Math.hypot(p.x - f.point.x, p.y - f.point.y) < tol * 1.3) return {kind: 'focus', key: f.key, X: f.X};
    if (sol.image && within(p, imageBox(sol), tol)) return {kind: 'image'};
    if (within(p, elementBox(), tol * .5)) return {kind: 'element'};
    return null;
  }
  if (Math.hypot(p.x - e.rayOrigin.x, p.y - e.rayOrigin.y) < tol * 1.6) return {kind: 'source'};
  if (Math.hypot(p.x - e.rayTarget.x, p.y - e.rayTarget.y) < tol * 1.4) return {kind: 'incidence'};
  // anywhere on the incident ray also grabs the source
  const a = e.rayOrigin, b = e.rayTarget, ab = vec.sub(b, a), t = Math.max(0, Math.min(1, vec.dot(vec.sub(p, a), ab) / vec.dot(ab, ab)));
  if (Math.hypot(...Object.values(vec.sub(p, vec.add(a, vec.mul(ab, t))))) < tol && t < .85) return {kind: 'source'};
  return null;
}

canvas.addEventListener('pointerdown', event => {
  if (!S) return;
  const p = pagePoint(event), hit = hitTest(p);
  if (!hit) return;
  drag = {...hit, start: p, e: structuredClone(S.e)};
  canvas.setPointerCapture(event.pointerId);
  canvas.className = 'grabbing';
  event.preventDefault();
  render();
});
canvas.addEventListener('pointermove', event => {
  if (!S) return;
  const p = pagePoint(event);
  if (!drag) {
    const h = hitTest(p);
    if (JSON.stringify(h) !== JSON.stringify(hover)) { hover = h; canvas.className = h ? 'grab' : ''; render(); }
    return;
  }
  applyDrag(p);
  render();
});
const endDrag = () => { if (drag) { drag = null; canvas.className = hover ? 'grab' : ''; render(); } };
canvas.addEventListener('pointerup', endDrag);
canvas.addEventListener('lostpointercapture', endDrag);
canvas.addEventListener('pointerleave', () => { if (!drag && hover) { hover = null; canvas.className = ''; render(); } });

function applyDrag(p) {
  const e = S.e, d0 = drag.e, W = S.W, H = S.H, minGap = 10;
  if (IMAGING.has(e.kind)) {
    const side = frame(d0).side; // +1 object on the left
    const okX = x => (e.x - x) * side >= minGap && x > 2 && x < W - 2;
    if (drag.kind === 'object' || drag.kind === 'tip') {
      const x = d0.object_arrow.x + (p.x - drag.start.x);
      if (okX(x)) e.object_arrow.x = x;
      else e.object_arrow.x = side > 0 ? Math.min(Math.max(2, x), e.x - minGap) : Math.max(Math.min(W - 2, x), e.x + minGap);
      if (drag.kind === 'tip') {
        const sign = Math.sign(d0.object_arrow.height) || -1;
        const height = p.y - axisAt(e, e.object_arrow.x);
        const room = sign < 0 ? axisAt(e, e.object_arrow.x) - 4 : H - axisAt(e, e.object_arrow.x) - 4;
        e.object_arrow.height = sign * Math.min(room, Math.max(10, height * sign));
      }
    } else if (drag.kind === 'element') {
      let x = d0.x + (p.x - drag.start.x);
      x = Math.max(4, Math.min(W - 4, x));
      if ((x - e.object_arrow.x) * side < minGap) x = e.object_arrow.x + side * minGap;
      e.x = x; e.y = d0.y + (d0.slope || 0) * (x - d0.x);
    } else if (drag.kind === 'focus') {
      const L = frame(e).toLocal(p);
      const mult = Math.abs(drag.X) / Math.abs(d0.focal || 1);
      e.focal = Math.max(8, Math.abs(L.X) / (mult || 1));
    } else if (drag.kind === 'image') {
      const F = frame(e), L = F.toLocal(p);
      const sol = solveImaging(e, S.bounds);
      const u = objectForImage(L.X, sol.f);
      if (Number.isFinite(u) && u > minGap) {
        const x = F.toPx(F.mirror ? u : -u, 0).x;
        if (x > 2 && x < W - 2) e.object_arrow.x = x;
      }
    }
    return;
  }
  if (drag.kind === 'source') {
    const off = vec.sub(p, e.rayTarget);
    if (Math.hypot(off.x, off.y) > 20) e.rayOrigin = p;
    // keep the source on the incident side of the first surface
    const tr = traceRefraction(e, S.bounds);
    if (!tr || !tr.events.length || (e.kind !== 'prism_body' && Math.sign(e.rayOrigin.y - e.rayTarget.y) !== Math.sign(d0.rayOrigin.y - d0.rayTarget.y))) e.rayOrigin = d0.rayOrigin;
  } else if (drag.kind === 'incidence') {
    let target;
    if (e.kind === 'prism_body') {
      const tr = traceRefraction(d0, S.bounds), ev = tr?.events[0];
      if (!ev) return;
      const poly = tr.body.poly, a = poly[ev.edge], b = poly[(ev.edge + 1) % poly.length], ab = vec.sub(b, a);
      const t = Math.max(.06, Math.min(.94, vec.dot(vec.sub(p, a), ab) / vec.dot(ab, ab)));
      target = vec.add(a, vec.mul(ab, t));
    } else target = {x: Math.max(4, Math.min(W - 4, p.x)), y: d0.rayTarget.y};
    const shift = vec.sub(target, d0.rayTarget);
    e.rayTarget = target;
    e.rayOrigin = vec.add(d0.rayOrigin, shift);
  }
}

// keyboard: arrows nudge the object or the source
canvas.addEventListener('keydown', event => {
  if (!S) return;
  const step = event.shiftKey ? 10 : 2, e = S.e;
  const k = event.key;
  if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(k)) return;
  event.preventDefault();
  if (IMAGING.has(e.kind)) {
    const side = frame(e).side;
    if (k === 'ArrowLeft' || k === 'ArrowRight') {
      const x = e.object_arrow.x + (k === 'ArrowLeft' ? -step : step);
      if ((e.x - x) * side >= 10 && x > 2 && x < S.W - 2) e.object_arrow.x = x;
    } else {
      // ArrowUp makes the object taller, ArrowDown shorter
      const sign = Math.sign(e.object_arrow.height) || -1;
      e.object_arrow.height = sign * Math.max(10, Math.abs(e.object_arrow.height) + (k === 'ArrowUp' ? step : -step));
    }
  } else {
    const i = traceRefraction(e, S.bounds)?.events[0]?.i ?? 0;
    setIncidence(Math.max(0, Math.min(89, i + (k === 'ArrowUp' || k === 'ArrowRight' ? 1 : -1) * (event.shiftKey ? 5 : 1))));
  }
  render();
});

// ------------------------------------------------------------------ options
for (const button of document.querySelectorAll('[data-convention]')) {
  button.onclick = () => {
    opts.convention = button.dataset.convention;
    document.querySelectorAll('[data-convention]').forEach(b => b.setAttribute('aria-pressed', String(b === button)));
    render();
  };
}
for (const key of ['augmented', 'ghost', 'thirdRay', 'guides', 'angleValues']) {
  $(key).onchange = () => { opts[key] = $(key).checked; render(); };
}
$('reset').onclick = () => { if (S) { S.e = structuredClone(S.e0); buildControls(); render(); } };
const rescale = () => {
  if (!S) return;
  const unit = $('unit').value, v = Number($('scale').value);
  if (unit === 'px') S.scale = {px: 1, unit: 'px', note: 'Distances in diagram pixels.'};
  else if (v > 0) S.scale = {px: v, unit, note: `Set by you: 1 ${unit} = ${v} px.`};
  else return;
  buildControls(); render();
};
$('scale').onchange = rescale;
$('unit').onchange = rescale;

function hint(message) { $('hint').textContent = message; }

// ------------------------------------------------------------------ upload (local backend)
$('file').addEventListener('change', () => {
  const file = $('file').files[0];
  if (!file) return;
  $('file').value = '';
  analyzeFile(file);
});

async function analyzeFile(file, prepared) {
  const id = ++uploadId;
  const url = URL.createObjectURL(file);
  try {
    const img = await loadImage(url);
    S = null; canvas.width = img.naturalWidth; canvas.height = img.naturalHeight; ctx.drawImage(img, 0, 0);
    $('busy').hidden = false; $('progress').value = 0;
    const displayResult = async (r) => {
      let entry = $('figure').querySelector('option[value=upload]');
      if (!entry) { entry = new Option('', 'upload'); $('figure').prepend(entry); }
      entry.textContent = `Uploaded: ${file.name}`;
      $('figure').value = 'upload';
      const masks = await decodeMasks(r.augment?.masks);
      start(img, {scene: r.scene, detections: r.detections, readings: r.readings, augment: r.augment},
        {title: file.name, origin: 'upload', masks, segmenter: r.augment?.segmenter});
    };
    if (prepared && /^\/api\/doc\/[a-f0-9]+\/page\/\d+\/figure\/f\d+\/prepare\?/.test(prepared)) {
      const response = await fetch(prepared, {method: 'POST'});
      if (!response.ok) throw Error('Could not load the prepared diagram.');
      const result = await response.json();
      if (id === uploadId) await displayResult(result);
      return;
    }
    const form = new FormData();
    form.append('image', file);
    const post = await fetch('/api/optics/analyze', {method: 'POST', body: form});
    const job = await post.json();
    if (!post.ok) throw Error(job.detail || 'The analysis service refused the image.');
    while (id === uploadId) {
      const state = await (await fetch('/api/optics/jobs/' + job.job_id)).json();
      $('progress').value = state.percent || 0;
      $('busyText').textContent = ({detect: 'Detecting optical elements', ocr: 'Reading labels', geometry: 'Finding the principal axis',
        associate: 'Matching labels', vectorize: 'Vectorizing printed rays', segment: 'Segmenting with SAM 2',
        scene: 'Building the simulation'})[state.stage] || 'Analysing…';
      if (state.error) throw Error(state.error.code.replaceAll('_', ' '));
      if (state.result) {
        const r = state.result;
        await displayResult(r);
        break;
      }
      await new Promise(resolve => setTimeout(resolve, 250));
    }
  } catch (error) {
    if (id === uploadId) hint(`Analysis failed: ${error.message}. The local backend must be running (run.ps1).`);
  } finally {
    if (id === uploadId) $('busy').hidden = true;
    URL.revokeObjectURL(url);
  }
}

if (!new URLSearchParams(location.search).get("src")) loadLibrary();

// read-only hook for automated browser tests
window.augmentedOptics = {state: () => S, options: opts};

// ------------------------------------------------------------------ embed bridge (Physics Lab page view)
// ?embed=overlay draws only the augmented figure so it sits exactly on the printed page;
// ?embed=focus is the full workspace inside the lab's focus canvas. ?src= is a figure crop.
const embedParams = new URLSearchParams(location.search);
const EMBED = embedParams.get('embed');
function tellParent(type, extra = {}) {
  if (window.parent !== window) window.parent.postMessage({source: 'phys-domain', domain: 'optics', type, ...extra}, location.origin);
}
function describe() {
  if (!S) return null;
  const e = S.e;
  return {title: PRETTY[e.kind] || 'Optics', kind: e.kind, assumed: S.assumed || [],
    readout: [...document.querySelectorAll('#readout dt')].map(dt => [dt.textContent, dt.nextElementSibling?.textContent || ''])};
}
if (EMBED) {
  document.documentElement.dataset.embed = EMBED;
  window.addEventListener('message', event => {
    if (event.origin !== location.origin || event.data?.target !== 'phys-domain') return;
    if (event.data.type === 'capture') {
      let snapshot = '';
      try { snapshot = canvas.toDataURL('image/jpeg', .88); } catch {}
      const info = describe();
      tellParent('capture', {id: event.data.id, capture: {
        domain: 'optics', title: info?.title || 'Optics', snapshot,
        readouts: (info?.readout || []).map(([k, v]) => `${k}: ${v}`),
        document: S ? {kind: 'optics', e: structuredClone(S.e), bounds: S.bounds, scale: S.scale, convention: opts.convention, W: S.W, H: S.H} : null,
      }});
      return;
    }
    if (event.data.type === 'mode') {
      const mode = String(event.data.mode);
      document.documentElement.dataset.embed = mode === 'focus' ? 'focus' : 'overlay';
      document.documentElement.dataset.slot = mode === 'slot' ? 'open' : '';
      if (event.data.figWidth) document.documentElement.style.setProperty('--fig-w', event.data.figWidth + 'px');
      requestAnimationFrame(() => { if (S) { sizeCanvas(); render(); } reportGeometry(); });
    }
    if (event.data.type === 'reset') $('reset').click();
  });
  new ResizeObserver(() => { if (S) { sizeCanvas(); render(); } reportGeometry(); }).observe(document.body);
}
function reportGeometry() {
  const r = canvas.getBoundingClientRect();
  if (r.width > 2) tellParent('geometry', {rect: {x: r.x, y: r.y, width: r.width, height: r.height}, frame: {width: innerWidth, height: innerHeight}});
}
const embedSrc = embedParams.get('src');
if (embedSrc) {
  (async () => {
    tellParent('busy');
    try {
      const blob = await (await fetch(embedSrc)).blob();
      await analyzeFile(new File([blob], embedParams.get('name') || 'figure.png', {type: blob.type || 'image/png'}), embedParams.get('prepared'));
      if (S) { tellParent('ready', {summary: describe()}); setTimeout(reportGeometry, 60); }
      else tellParent('failed', {message: $('hint').textContent});
    } catch (error) { tellParent('failed', {message: String(error.message || error)}); }
  })();
} else if (EMBED) {
  tellParent('ready', {summary: describe()});
}

mountExplore();
