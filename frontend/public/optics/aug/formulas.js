// SPDX-License-Identifier: AGPL-3.0-only
// Step-by-step worked numericals for the formula panel. Returns plain HTML strings
// (no DOM access) so the same code runs in node tests.
import {closed} from './physics.js';

const MINUS = '−';
export function num(x, digits = 2) {
  if (x === Infinity) return '∞';
  if (x === -Infinity) return MINUS + '∞';
  if (!Number.isFinite(x)) return '—';
  const s = Math.abs(x) >= 1000 ? x.toFixed(0) : x.toFixed(digits);
  return s.replace('-', MINUS);
}
const signed = (x, d) => (x > 0 ? '+' : '') + num(x, d);
const paren = (x, d) => (x < 0 ? `(${num(x, d)})` : num(x, d));
const q = (cls, html) => `<span class="q q-${cls}">${html}</span>`;
const frac = (a, b) => `<span class="frac"><span>${a}</span><span>${b}</span></span>`;
const sym = s => `<i>${s}</i>`;
const U = q('u', sym('u')), V = q('v', sym('v')), Fq = q('f', sym('f')), M = q('m', sym('m'));
const H = q('h', sym('h')), HP = q('h', sym('h′'));

/**
 * Worked solution for a lens or mirror.
 * sol: result of solveImaging; options: {convention: 'real'|'cartesian', scale: px per unit, unit}
 */
export function lensMirrorSteps(sol, {convention = 'real', scale = 1, unit = 'px'} = {}) {
  const lens = !sol.mirror, k = scale;
  const name = lens ? 'Lens' : 'Mirror';
  const u0 = sol.u / k, v0 = sol.v / k, f0 = sol.f / k, h0 = sol.h / k, hp0 = sol.hp / k;
  const cart = convention === 'cartesian';
  // Cartesian: distances measured from O/P, positive along the incident light.
  const u = cart ? -u0 : u0;
  const v = cart && !lens ? -v0 : v0;
  const f = cart && !lens ? -f0 : f0;
  const m = sol.m;
  const values = {u, v, f, m, h: h0, hp: hp0};
  const lines = [];
  const unitInv = unit === 'px' ? 'px⁻¹' : `${unit}⁻¹`;
  const d = 2;
  if (sol.plane) {
    lines.push(['Plane mirror', `${V} = ${MINUS}${U}, &nbsp; ${M} = +1`]);
    lines.push(['Substitute', `${U} = ${q('u', num(u0, d))} ${unit} &nbsp;⇒&nbsp; image ${q('v', num(u0, d) + ' ' + unit)} behind the mirror`]);
    lines.push(['Size', `${HP} = ${H} = ${q('h', num(h0, d))} ${unit} (same size, upright, virtual)`]);
    return {values, lines, nature: nature(sol), formula: `${V} = ${MINUS}${U}`};
  }
  let general, solveLine;
  const fv = q('f', num(Math.abs(f) === Infinity ? f : f, d)), uv = q('u', paren(u, d));
  if (!cart) {
    general = `${frac(1, U)} + ${frac(1, V)} = ${frac(1, Fq)}`;
    solveLine = `${frac(1, V)} = ${frac(1, Fq)} ${MINUS} ${frac(1, U)} = ${frac(1, fv)} ${MINUS} ${frac(1, uv)}`;
  } else if (lens) {
    general = `${frac(1, V)} ${MINUS} ${frac(1, U)} = ${frac(1, Fq)}`;
    solveLine = `${frac(1, V)} = ${frac(1, Fq)} + ${frac(1, U)} = ${frac(1, fv)} + ${frac(1, uv)}`;
  } else {
    general = `${frac(1, V)} + ${frac(1, U)} = ${frac(1, Fq)}`;
    solveLine = `${frac(1, V)} = ${frac(1, Fq)} ${MINUS} ${frac(1, U)} = ${frac(1, fv)} ${MINUS} ${frac(1, uv)}`;
  }
  const mDef = cart && lens ? `${M} = ${frac(V, U)}` : `${M} = ${MINUS}${frac(V, U)}`;
  lines.push([`${name} formula`, `${general} &emsp; ${mDef} = ${frac(HP, H)}`]);
  const kind = {convex_lens: 'convex', concave_lens: 'concave', concave_mirror: 'concave', convex_mirror: 'convex'}[sol.kind];
  lines.push(['Given', `${U} = ${q('u', num(u, d))} ${unit}, &nbsp; ${Fq} = ${q('f', signed(f, d))} ${unit} (${kind}), &nbsp; ${H} = ${q('h', num(h0, d))} ${unit}`
    + (lens ? '' : ` &nbsp;·&nbsp; <i>R</i> = 2<i>f</i> = ${num(2 * Math.abs(f0), d)} ${unit}`)]);
  if (sol.atInfinity) {
    lines.push(['Solve', `${solveLine} = 0 &nbsp;⇒&nbsp; ${V} → ∞`]);
    lines.push(['Result', 'Object at the focus: refracted/reflected rays leave parallel, the image forms at infinity.']);
    return {values, lines, nature: nature(sol), formula: general};
  }
  lines.push(['Solve', `${solveLine} = ${num(1 / v, 4)} ${unitInv} &nbsp;⇒&nbsp; ${V} = ${q('v', signed(v, d))} ${unit}`]);
  const mCalc = cart && lens ? `${frac(q('v', paren(v, d)), q('u', paren(u, d)))}` : `${MINUS}${frac(q('v', paren(v, d)), q('u', paren(u, d)))}`;
  lines.push(['Magnification', `${M} = ${mCalc} = ${q('m', signed(m, d))} &emsp; ${HP} = ${M}${H} = ${q('m', paren(m, d))} × ${num(h0, d)} = ${q('h', signed(hp0, d))} ${unit}`]);
  if (lens && unit !== 'px') {
    const metres = {cm: 100, mm: 1000, m: 1}[unit];
    if (metres) lines.push(['Power', `<i>P</i> = ${frac(1, '<i>f</i> (m)')} = ${frac(1, num(f0 / metres, 3))} = ${signed(metres / f0, 2)} D`]);
  }
  return {values, lines, nature: nature(sol), formula: general};
}

function nature(sol) {
  if (sol.atInfinity) return ['At infinity', 'Highly magnified'];
  return [sol.isReal ? 'Real' : 'Virtual', sol.inverted ? 'Inverted' : 'Upright', cap(sol.size),
    `Object ${sol.region.object}`, `Image ${sol.region.image}`];
}
const cap = s => s[0].toUpperCase() + s.slice(1);

/** Worked solution for refraction at a boundary, a slab or a prism. */
export function refractionSteps(trace, e, {scale = 1, unit = 'px'} = {}) {
  const lines = [], values = {};
  const n1 = trace.n1, n2 = trace.n2;
  const first = trace.events[0];
  if (!first) return {values, lines: [['Ray', 'The incident ray does not meet the surface. Drag the source or the point of incidence.']], nature: []};
  const i = first.i;
  values.i = i;
  const N1 = q('f', `<i>n</i>₁`), N2 = q('f', `<i>n</i>₂`), I = q('u', sym('i')), R = q('v', sym('r'));
  const sin = x => `sin&thinsp;${x}`;
  const kind = e.kind;
  const nIn = first.from, nOut = first.to;
  lines.push(["Snell's law", `${N1} ${sin(I)} = ${N2} ${sin(R)} &emsp; ${frac('<i>n</i>₂', '<i>n</i>₁')} = ${frac(sin('<i>i</i>'), sin('<i>r</i>'))}`]);
  const sr = nIn * Math.sin(i * Math.PI / 180) / nOut;
  lines.push(['Substitute', `${sin(R)} = ${frac(`${q('f', num(nIn, 2))} × ${sin(q('u', num(i, 1) + '°'))}`, q('f', num(nOut, 2)))} = ${num(sr, 4)}`
    + (first.tir ? ` &gt; 1` : ` &nbsp;⇒&nbsp; ${R} = ${q('v', num(first.r, 2) + '°')}`)]);
  if (nIn > nOut) {
    const c = closed.critical(nIn, nOut);
    values.critical = c;
    lines.push(['Critical angle', `${sin('<i>c</i>')} = ${frac(q('f', num(nOut, 2)), q('f', num(nIn, 2)))} ⇒ <i>c</i> = ${num(c, 2)}° &emsp; `
      + (first.tir ? `<b>${I} = ${num(i, 1)}° &gt; <i>c</i> ⇒ total internal reflection</b> (angle of reflection = ${num(i, 1)}°)`
        : `${I} = ${num(i, 1)}° &lt; <i>c</i> ⇒ the ray refracts out`)]);
  }
  if (first.tir) return {values: {...values, tir: true}, lines, nature: ['Total internal reflection', 'No refracted ray']};
  values.r = first.r;
  if (kind === 'interface') {
    lines.push(['Deviation', `δ = |${I} ${MINUS} ${R}| = ${num(Math.abs(i - first.r), 2)}° &emsp; ray bends ${nOut > nIn ? 'towards' : 'away from'} the normal`]);
    lines.push(['Speed of light', `<i>v</i> = <i>c</i>/<i>n</i>₂ = ${frac('3.00 × 10⁸', num(nOut, 2))} = ${num(3 / nOut, 2)} × 10⁸ m s⁻¹`]);
    return {values, lines, nature: [nOut > nIn ? 'Bends towards the normal' : 'Bends away from the normal']};
  }
  if (kind === 'slab' && trace.slab) {
    const ex = trace.slab.exit;
    values.e = ex.r;
    const t = e.thickness / scale, shift = closed.slabShift(t, i, first.r);
    values.shift = shift;
    lines.push(['Second face', `${N2} ${sin(q('v', num(first.r, 2) + '°'))} = ${N1} ${sin('<i>e</i>')} ⇒ <i>e</i> = ${num(ex.r, 2)}° = ${I} (emergent ray ∥ incident ray)`]);
    lines.push(['Lateral shift', `<i>d</i> = ${frac(`<i>t</i> ${sin(`(${I} ${MINUS} ${R})`)}`, `cos ${R}`)} = ${frac(`${num(t, 2)} × ${sin(num(i - first.r, 2) + '°')}`, `cos ${num(first.r, 2)}°`)} = ${q('h', num(shift, 2))} ${unit}`]);
    return {values, lines, nature: ['Emergent ray parallel to incident ray', `Shifted sideways by ${num(shift, 2)} ${unit}`]};
  }
  if (kind === 'prism_body') {
    const p = trace.prism;
    if (!p) {
      const tir = trace.events.slice(1).some(ev => ev.tir);
      lines.push(['Second face', tir ? 'The ray is totally internally reflected inside the prism (r₂ greater than the critical angle).' : 'The ray leaves through another face.']);
      return {values, lines, nature: tir ? ['Total internal reflection inside the prism'] : []};
    }
    const A = p.apex, r2 = p.exit.i, eAng = p.exit.r;
    Object.assign(values, {A, r2, e: eAng, deviation: p.deviation});
    lines.push(['Inside', `<i>r</i>₁ + <i>r</i>₂ = <i>A</i> ⇒ <i>r</i>₂ = ${num(A, 2)}° ${MINUS} ${num(first.r, 2)}° = ${num(r2, 2)}°`]);
    lines.push(['Second face', `${sin('<i>e</i>')} = ${frac(`${num(n2, 2)} × ${sin(num(r2, 2) + '°')}`, num(n1, 2))} ⇒ <i>e</i> = ${num(eAng, 2)}°`]);
    const dm = closed.minDeviation(n2 / n1, A);
    values.minDeviation = dm;
    lines.push(['Deviation', `δ = ${I} + <i>e</i> ${MINUS} <i>A</i> = ${num(i, 2)}° + ${num(eAng, 2)}° ${MINUS} ${num(A, 2)}° = ${q('h', num(i + eAng - A, 2) + '°')} &emsp; δ<sub>min</sub> = ${num(dm, 2)}° (from <i>n</i> = ${frac('sin ((<i>A</i>+δ<sub>m</sub>)/2)', 'sin (<i>A</i>/2)')})`]);
    const atMin = Math.abs(i + eAng - A - dm) < .05;
    return {values, lines, nature: [atMin ? 'Minimum deviation (i = e, ray inside ∥ base)' : `${num(i + eAng - A - dm, 2)}° above minimum deviation`]};
  }
  return {values, lines, nature: []};
}

/** Render a step list into the formula panel markup. */
export function renderSteps({lines, nature}) {
  const rows = lines.map(([label, html]) => `<div class="step"><span class="step-label">${label}</span><span class="step-math">${html}</span></div>`).join('');
  const chips = (nature || []).map(t => `<span class="chip">${t}</span>`).join('');
  return `${rows}<div class="chips">${chips}</div>`;
}
