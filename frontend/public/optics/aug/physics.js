// SPDX-License-Identifier: AGPL-3.0-only
// Pure optics for the augmented textbook view. No DOM access.
//
// Lenses and spherical mirrors use the paraxial Gaussian model taught in school
// textbooks. Internally everything is real-is-positive:
//     1/u + 1/v = 1/f,   m = -v/u,   f > 0 converging, f < 0 diverging.
// Plane boundaries, slabs and prisms use exact vector Snell's law with total
// internal reflection. All geometry is in native diagram pixels (y down).

export const MIRRORS = new Set(['concave_mirror', 'convex_mirror', 'plane_mirror']);
export const IMAGING = new Set(['convex_lens', 'concave_lens', ...MIRRORS]);
export const REFRACTION = new Set(['interface', 'slab', 'prism_body']);

const add = (a, b) => ({x: a.x + b.x, y: a.y + b.y});
const sub = (a, b) => ({x: a.x - b.x, y: a.y - b.y});
const mul = (a, s) => ({x: a.x * s, y: a.y * s});
const dot = (a, b) => a.x * b.x + a.y * b.y;
const cross = (a, b) => a.x * b.y - a.y * b.x;
const unit = a => { const l = Math.hypot(a.x, a.y); return l ? {x: a.x / l, y: a.y / l} : {x: 0, y: 0}; };
export const deg = r => r * 180 / Math.PI;
export const rad = d => d * Math.PI / 180;
export const vec = {add, sub, mul, dot, cross, unit};

/** Signed focal length in pixels (real-is-positive); Infinity for a plane mirror. */
export function signedFocal(e) {
  if (e.kind === 'plane_mirror') return Infinity;
  const f = Math.abs(e.focal);
  return e.kind === 'concave_lens' || e.kind === 'convex_mirror' ? -f : f;
}

/** Gaussian imaging, real-is-positive. Returns v and m (v = ±Infinity at the focus). */
export function gaussian(u, f) {
  if (!Number.isFinite(f)) return {v: -u, m: 1};
  if (Math.abs(u - f) < 1e-9 * Math.max(1, Math.abs(f))) return {v: Infinity, m: Infinity};
  const v = f * u / (u - f);
  return {v, m: -v / u};
}

/** Object distance that produces image distance v (the formula is symmetric in u and v). */
export function objectForImage(v, f) {
  if (!Number.isFinite(f)) return -v;
  return f * v / (v - f);
}

export const axisAt = (e, x) => e.y + (e.slope || 0) * (x - e.x);

/**
 * Local frame of a lens or mirror. X runs along the principal axis from the
 * optical centre / pole towards the side light leaves on; Y is "up" on the page.
 * For a lens the object sits at X = -u, for a mirror at X = +u.
 */
export function frame(e, objectX = e.object_arrow?.x ?? e.x - 1) {
  const s = e.slope || 0, n = Math.hypot(1, s);
  const side = objectX <= e.x ? 1 : -1; // +1: object on the left of the element
  const mirror = MIRRORS.has(e.kind);
  const t = mul({x: 1 / n, y: s / n}, mirror ? -side : side);
  const up = {x: s / n, y: -1 / n};
  const c = {x: e.x, y: e.y};
  return {
    t, up, c, side, mirror,
    toPx: (X, Y) => add(c, add(mul(t, X), mul(up, Y))),
    toLocal: p => { const d = sub(p, c); return {X: dot(d, t), Y: dot(d, up)}; },
  };
}

/** Clip a ray from p along d to a rectangle; returns the exit point. */
export function toBounds(p, d, b) {
  let best = Infinity;
  if (d.x > 1e-12) best = Math.min(best, (b.maxX - p.x) / d.x);
  if (d.x < -1e-12) best = Math.min(best, (b.minX - p.x) / d.x);
  if (d.y > 1e-12) best = Math.min(best, (b.maxY - p.y) / d.y);
  if (d.y < -1e-12) best = Math.min(best, (b.minY - p.y) / d.y);
  if (!Number.isFinite(best) || best < 0) best = 0;
  return add(p, mul(d, best));
}

const inBox = (p, b) => p.x >= b.minX - 1e-6 && p.x <= b.maxX + 1e-6 && p.y >= b.minY - 1e-6 && p.y <= b.maxY + 1e-6;

/**
 * Solve a lens or mirror scene element.
 * e: {kind, x, y, slope, focal(px magnitude), object_arrow:{x, height}}
 * Returns local-frame numbers (px) plus pixel-space rays for drawing.
 */
export function solveImaging(e, bounds, {thirdRay = false, extend = 140} = {}) {
  if (!IMAGING.has(e.kind) || !e.object_arrow || !Number.isFinite(e.x)) return null;
  const f = signedFocal(e);
  if (!(Number.isFinite(f) ? Math.abs(f) > 1e-6 : true)) return null;
  const F = frame(e);
  const base = {x: e.object_arrow.x, y: axisAt(e, e.object_arrow.x)};
  const tip = {x: base.x, y: base.y + e.object_arrow.height};
  const u = Math.abs(F.toLocal(base).X);
  const h = F.toLocal(tip).Y - F.toLocal(base).Y;
  if (u < 1 || Math.abs(h) < 1) return null;
  const {v, m} = gaussian(u, f);
  const atInfinity = !Number.isFinite(v);
  const hp = atInfinity ? NaN : m * h;
  const objX = F.mirror ? u : -u;
  const T = {X: objX, Y: h};
  const box = {minX: -1e6, maxX: 1e6, minY: -1e6, maxY: 1e6};
  const rays = [];
  const local = [];
  const plane = !Number.isFinite(f);
  // [hit height on the principal plane, outgoing direction]
  const paths = [];
  if (plane) {
    paths.push({id: 'oblique', Y: 1.5 * h, d: unit({x: u, y: .5 * h})}); // i = r at the mirror
    paths.push({id: 'pole', Y: 0, d: unit({x: u, y: -h})});
  } else {
    paths.push({id: 'parallel', Y: h, d: unit({x: Math.sign(f) * f, y: -Math.sign(f) * h})});
    paths.push({id: 'centre', Y: 0, d: unit({x: u, y: -h})});
    if (thirdRay && !atInfinity) paths.push({id: 'focal', Y: -h * f / (u - f), d: {x: 1, y: 0}});
  }
  for (const {id, Y, d} of paths) {
    const hit = {X: 0, Y};
    let end;
    if (!atInfinity && v > 0) {
      const X = v + Math.max(extend, Math.abs(v) * .18);
      end = {X, Y: Y + d.y * (X / d.x)};
    } else {
      end = null;
    }
    local.push({id, hit, d, end});
  }
  const toPx = p => F.toPx(p.X, p.Y);
  const tipPx = toPx(T);
  for (const r of local) {
    const hitPx = toPx(r.hit);
    const dPx = unit(sub(F.toPx(r.d.x, r.d.y), F.toPx(0, 0)));
    let endPx = r.end ? toPx(r.end) : toBounds(hitPx, dPx, bounds);
    if (r.end && !inBox(endPx, bounds)) endPx = toBounds(hitPx, dPx, bounds);
    rays.push({id: r.id, points: [tipPx, hitPx, endPx], dashed: false});
    if (!atInfinity && v <= 0) rays.push({id: r.id + '_virtual', points: [hitPx, toPx({X: v, Y: hp})], dashed: true});
  }
  const foci = [];
  if (!plane) {
    const a = Math.abs(f);
    if (F.mirror) {
      foci.push({key: 'F', X: f, label: 'F'}, {key: 'C', X: 2 * f, label: 'C'});
    } else {
      foci.push({key: 'F1', X: -a, label: 'F'}, {key: 'F2', X: a, label: 'F'},
        {key: '2F1', X: -2 * a, label: '2F'}, {key: '2F2', X: 2 * a, label: '2F'});
    }
    foci.forEach(p => { p.point = F.toPx(p.X, 0); });
  }
  const image = atInfinity ? null : {base: F.toPx(v, 0), tip: F.toPx(v, hp)};
  return {
    kind: e.kind, frame: F, f, u, v, h, hp, m, atInfinity, plane, mirror: F.mirror,
    isReal: !atInfinity && v > 0, inverted: !atInfinity && m < 0,
    size: atInfinity ? 'highly magnified' : Math.abs(Math.abs(m) - 1) < .015 ? 'same size'
      : Math.abs(m) > 1 ? 'magnified' : 'diminished',
    object: {base, tip}, image, rays, foci,
    region: region(e.kind, u, f, v),
  };
}

function region(kind, u, f, v) {
  const a = Math.abs(f), near = (x, y) => Math.abs(x - y) < .01 * a;
  if (kind === 'plane_mirror') return {object: 'in front of the mirror', image: 'as far behind the mirror as the object is in front'};
  if (kind === 'concave_lens') return {object: 'anywhere in front of the lens', image: 'between O and F on the object side'};
  if (kind === 'convex_mirror') return {object: 'anywhere in front of the mirror', image: 'between P and F behind the mirror'};
  const lens = kind === 'convex_lens';
  const [P, C] = lens ? ['O', '2F'] : ['P', 'C'];
  if (near(u, f)) return {object: 'at F', image: 'at infinity'};
  if (near(u, 2 * a)) return {object: `at ${C}`, image: `at ${C}${lens ? ' on the other side' : ''}`};
  if (u > 2 * a) return {object: `beyond ${C}`, image: `between F and ${C}${lens ? ' on the other side' : ''}`};
  if (u > a) return {object: `between F and ${C}`, image: `beyond ${C}${lens ? ' on the other side' : ''}`};
  return {object: `between ${P} and F`, image: lens ? 'on the same side as the object' : 'behind the mirror'};
}

// --------------------------------------------------------------------------- refraction

function refractDir(d, nrm, n1, n2) {
  // nrm faces the incoming ray (dot(d, nrm) < 0)
  const cosi = -dot(d, nrm), eta = n1 / n2, k = 1 - eta * eta * (1 - cosi * cosi);
  if (k < 0) return null;
  return unit(add(mul(d, eta), mul(nrm, eta * cosi - Math.sqrt(k))));
}
const reflectDir = (d, nrm) => sub(d, mul(nrm, 2 * dot(d, nrm)));

export function insidePolygon(p, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const a = poly[i], b = poly[j];
    if ((a.y > p.y) !== (b.y > p.y) && p.x < (b.x - a.x) * (p.y - a.y) / (b.y - a.y) + a.x) inside = !inside;
  }
  return inside;
}

/** Medium-2 polygon and named surfaces for a refraction element. */
export function refractionBody(e) {
  const O = e.rayTarget, S = e.rayOrigin;
  if (!O || !S) return null;
  const far = 1e5;
  if (e.kind === 'prism_body') {
    if (e.vertices?.length !== 3) return null;
    return {poly: e.vertices.map(p => ({x: p.x, y: p.y})), surfaces: 'prism'};
  }
  const away = S.y <= O.y ? 1 : -1; // medium 2 lies on the far side of the boundary
  if (e.kind === 'interface') {
    return {poly: [{x: -far, y: O.y}, {x: far, y: O.y}, {x: far, y: O.y + away * far}, {x: -far, y: O.y + away * far}],
      surfaces: 'interface', y: O.y, away};
  }
  if (!(e.thickness > 0)) return null;
  const y2 = O.y + away * e.thickness;
  return {poly: [{x: -far, y: O.y}, {x: far, y: O.y}, {x: far, y: y2}, {x: -far, y: y2}],
    surfaces: 'slab', y: O.y, y2, away};
}

/**
 * Trace one ray through medium 2 (index n2) embedded in medium 1 (index n1).
 * Returns segments, per-surface events (angles in degrees) and the final direction.
 */
export function traceRefraction(e, bounds, maxEvents = 8) {
  const n1 = e.n1 ?? 1, n2 = e.n2;
  if (!(n1 > 0 && n2 > 0)) return null;
  const body = refractionBody(e);
  if (!body) return null;
  const d0 = unit(sub(e.rayTarget, e.rayOrigin));
  if (!d0.x && !d0.y) return null;
  const poly = body.poly;
  let p = {...e.rayOrigin}, d = d0, inside = insidePolygon(p, poly);
  const segments = [], events = [];
  for (let k = 0; k <= maxEvents; k++) {
    let best = null;
    for (let i = 0; i < poly.length; i++) {
      const a = poly[i], b = poly[(i + 1) % poly.length], edge = sub(b, a);
      const den = cross(d, edge);
      if (Math.abs(den) < 1e-12) continue;
      const w = sub(a, p);
      const t = cross(w, edge) / den, s = cross(w, d) / den;
      if (t > 1e-6 && s >= -1e-9 && s <= 1 + 1e-9 && (!best || t < best.t)) best = {t, i, edge};
    }
    const exitPt = best ? add(p, mul(d, best.t)) : null;
    if (!best || !inBox(exitPt, bounds)) {
      segments.push({a: p, b: toBounds(p, d, bounds), inside});
      break;
    }
    segments.push({a: p, b: exitPt, inside});
    let nrm = unit({x: -best.edge.y, y: best.edge.x});
    if (dot(nrm, d) > 0) nrm = mul(nrm, -1);
    const from = inside ? n2 : n1, to = inside ? n1 : n2;
    const out = refractDir(d, nrm, from, to);
    const i = deg(Math.acos(Math.min(1, -dot(d, nrm))));
    const refl = reflectDir(d, nrm);
    events.push({point: exitPt, normal: nrm, edge: best.i, i, r: out ? deg(Math.acos(Math.min(1, -dot(out, nrm)))) : null,
      tir: !out, from, to, incoming: d, outgoing: out || refl, reflected: refl});
    if (out) { d = out; inside = !inside; } else { d = refl; }
    p = exitPt;
  }
  const result = {n1, n2, body, segments, events, incident: d0, final: d};
  if (e.kind === 'prism_body' && events.length >= 2 && !events[0].tir) {
    const exit = events.find((ev, j) => j > 0 && !ev.tir);
    if (exit) {
      // apex = vertex shared by the entry and exit faces
      const shared = [events[0].edge, (events[0].edge + 1) % 3].find(j => j === exit.edge || j === (exit.edge + 1) % 3);
      const A = poly[shared], P = poly[(shared + 1) % 3], Q = poly[(shared + 2) % 3];
      const apex = deg(Math.acos(Math.max(-1, Math.min(1, dot(unit(sub(P, A)), unit(sub(Q, A)))))));
      result.prism = {apex, apexPoint: A, entry: events[0], exit,
        deviation: deg(Math.acos(Math.max(-1, Math.min(1, dot(d0, exit.outgoing)))))};
    }
  }
  if (e.kind === 'slab' && events.length >= 2 && !events[0].tir && !events[1].tir) {
    const shift = Math.abs(cross(sub(events[1].point, events[0].point), d0));
    result.slab = {shift, entry: events[0], exit: events[1]};
  }
  return result;
}

/** Textbook closed forms used by the formula panel (degrees in, degrees out). */
export const closed = {
  snell: (n1, n2, i) => { const s = n1 * Math.sin(rad(i)) / n2; return s > 1 ? null : deg(Math.asin(s)); },
  critical: (n1, n2) => (n1 > n2 ? deg(Math.asin(n2 / n1)) : null),
  slabShift: (t, i, r) => t * Math.sin(rad(i - r)) / Math.cos(rad(r)),
  prism: (n, A, i, n1 = 1) => {
    const r1 = deg(Math.asin(n1 * Math.sin(rad(i)) / n)), r2 = A - r1, s = n * Math.sin(rad(r2)) / n1;
    if (Math.abs(s) > 1) return {r1, r2, e: null, deviation: null};
    const e = deg(Math.asin(s));
    return {r1, r2, e, deviation: i + e - A};
  },
  minDeviation: (n, A, n1 = 1) => 2 * deg(Math.asin(Math.min(1, n * Math.sin(rad(A / 2)) / n1))) - A,
};
