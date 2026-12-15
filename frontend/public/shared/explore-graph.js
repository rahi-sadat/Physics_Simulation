// SPDX-License-Identifier: AGPL-3.0-only
// Explore graph: the whole relationship behind one figure, not just one value.
//
// A domain gives the graph its inputs (sliders), its outputs (readouts) and a pure
// evaluate(input, x) that solves the figure at another input value. The graph sweeps
// the input across its range and draws the output as a curve with the figure's present
// state as a point on it. The binding is two-way: dragging the point (or clicking the
// curve) moves the figure, and moving the figure moves the point.
//
// Predict mode hides the curve so the student sketches what they expect first, then
// reveals the true relation with a match score (predict, observe, explain).
//
// Plain ES module with no dependencies: the bundled lab, the static optics view and the
// offline lesson player all load this same file.

const SAMPLES = 161;
const PAD = { left: 64, right: 14, top: 14, bottom: 34 };

/** Sample evaluate(x) across [min, max]; linear or logarithmic spacing. */
export function sampleCurve(evaluate, min, max, n = SAMPLES, log = false) {
  const xs = [],
    ys = [];
  const useLog = log && min > 0 && max > min;
  for (let i = 0; i < n; i++) {
    const t = n === 1 ? 0 : i / (n - 1);
    const x = useLog
      ? Math.exp(Math.log(min) + t * (Math.log(max) - Math.log(min)))
      : min + t * (max - min);
    let y = NaN;
    try {
      y = Number(evaluate(x));
    } catch {
      y = NaN;
    }
    xs.push(x);
    ys.push(Number.isFinite(y) ? y : NaN);
  }
  return { xs, ys };
}

/** A y-range that keeps the shape readable when the relation has an asymptote. */
export function robustRange(values, extra = []) {
  const finite = values.filter(Number.isFinite).sort((a, b) => a - b);
  const more = extra.filter(Number.isFinite);
  if (!finite.length && !more.length) return [0, 1];
  const all = finite.length ? finite : more.slice().sort((a, b) => a - b);
  const q = (p) => all[Math.min(all.length - 1, Math.max(0, Math.round(p * (all.length - 1))))];
  let lo = all[0],
    hi = all[all.length - 1];
  const core = q(0.92) - q(0.08);
  // An asymptote stretches the range far beyond where the curve lives: clip to it.
  if (core > 0 && hi - lo > 6 * core) {
    lo = q(0.08) - 0.6 * core;
    hi = q(0.92) + 0.6 * core;
  }
  for (const v of more) {
    if (v < lo) lo = v;
    if (v > hi) hi = v;
  }
  // Keep zero in view when it is close, so signs (real/virtual, direction) read clearly.
  const span0 = hi - lo || Math.abs(hi) || 1;
  if (lo > 0 && lo < 0.6 * span0) lo = 0;
  if (hi < 0 && -hi < 0.6 * span0) hi = 0;
  if (hi - lo < 1e-12) {
    const m = Math.abs(hi) || 1;
    lo -= 0.5 * m;
    hi += 0.5 * m;
  }
  const margin = (hi - lo) * 0.08;
  return [lo - margin, hi + margin];
}

function interpolate(xs, ys, x) {
  if (!xs.length) return NaN;
  if (x <= xs[0]) return ys[0];
  if (x >= xs[xs.length - 1]) return ys[ys.length - 1];
  let a = 0,
    b = xs.length - 1;
  while (b - a > 1) {
    const m = (a + b) >> 1;
    if (xs[m] <= x) a = m;
    else b = m;
  }
  const t = (x - xs[a]) / (xs[b] - xs[a] || 1);
  return ys[a] + t * (ys[b] - ys[a]);
}

/**
 * How well a sketched prediction matches the true curve, 0 to 100. Values and trend
 * both count: the right shape at a slightly wrong height is still good physics.
 */
export function matchScore(sketch, curve, range) {
  const pts = sketch
    .filter((p) => Number.isFinite(p.x) && Number.isFinite(p.y))
    .sort((a, b) => a.x - b.x);
  if (pts.length < 2) return 0;
  const span = Math.max(1e-12, range[1] - range[0]);
  let err = 0,
    n = 0;
  for (const p of pts) {
    const y = interpolate(curve.xs, curve.ys, p.x);
    if (!Number.isFinite(y)) continue;
    err += Math.min(1, Math.abs(p.y - Math.min(range[1], Math.max(range[0], y))) / span);
    n++;
  }
  if (!n) return 0;
  const value = Math.max(0, 1 - 2.2 * (err / n));
  let agree = 0,
    total = 0;
  for (let i = 1; i < pts.length; i++) {
    const dx = pts[i].x - pts[i - 1].x;
    if (dx <= 0) continue;
    const a = interpolate(curve.xs, curve.ys, pts[i - 1].x),
      b = interpolate(curve.xs, curve.ys, pts[i].x);
    if (!Number.isFinite(a) || !Number.isFinite(b)) continue;
    const truth = Math.sign(Math.abs(b - a) < span * 0.004 ? 0 : b - a),
      guess = Math.sign(Math.abs(pts[i].y - pts[i - 1].y) < span * 0.004 ? 0 : pts[i].y - pts[i - 1].y);
    agree += truth === guess ? 1 : truth === 0 || guess === 0 ? 0.5 : 0;
    total++;
  }
  const trend = total ? agree / total : value;
  return Math.round(100 * (0.55 * value + 0.45 * trend));
}

/** Indices where the curve jumps across an asymptote (or is undefined): break the line. */
export function breaks(ys, range) {
  const span = range[1] - range[0];
  const out = new Set();
  for (let i = 1; i < ys.length; i++) {
    const a = ys[i - 1],
      b = ys[i];
    if (!Number.isFinite(a) || !Number.isFinite(b)) out.add(i);
    else if (Math.sign(a) !== Math.sign(b) && Math.abs(b - a) > 1.5 * span) out.add(i);
  }
  return out;
}

const defaultFormat = (v, unit) => {
  if (!Number.isFinite(v)) return "—";
  const a = Math.abs(v);
  const s =
    a !== 0 && (a < 1e-3 || a >= 1e5)
      ? v.toExponential(2)
      : v.toFixed(a >= 100 ? 1 : a >= 10 ? 2 : 3).replace(/\.?0+$/, "");
  return unit ? `${s} ${unit}` : s;
};

const STYLE = `
.xg{display:grid;gap:8px;color:inherit;font:inherit}
.xg-bar{display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px;font-size:13px}
.xg-bar select{font:inherit;font-size:13px;max-width:13rem;padding:3px 6px;border-radius:8px;border:1px solid color-mix(in srgb,currentColor 25%,transparent);background:transparent;color:inherit}
.xg-bar select option{color:#102b44;background:#fff}
.xg-bar .xg-vs{opacity:.65}
.xg-bar .xg-sp{flex:1}
.xg-bar button{font:inherit;font-size:12.5px;padding:4px 10px;border-radius:999px;border:1px solid color-mix(in srgb,currentColor 25%,transparent);background:transparent;color:inherit;cursor:pointer}
.xg-bar button[aria-pressed=true]{background:#db6839;border-color:#db6839;color:#fff}
.xg-predict{display:none!important}
.xg-bar button:hover{border-color:currentColor}
.xg canvas{width:100%;height:220px;display:block;border-radius:12px;background:color-mix(in srgb,currentColor 4%,transparent);touch-action:none;cursor:crosshair}
.xg canvas:focus-visible{outline:2px solid #318c92;outline-offset:2px}
.xg-cap{margin:0;font-size:12.5px;opacity:.85;min-height:1.3em}
.xg-cap b{font-weight:650}
.xg-score{display:inline-block;margin-left:6px;padding:1px 8px;border-radius:999px;background:#318c92;color:#fff;font-weight:650}
`;

function injectStyle(doc) {
  if (doc.getElementById("xg-style")) return;
  const s = doc.createElement("style");
  s.id = "xg-style";
  s.textContent = STYLE;
  doc.head.append(s);
}

/**
 * Mount an explore graph in host.
 * source: {
 *   inputs(): {id,label,unit,min,max,value,log?}[]
 *   outputs(): {id,label,unit}[]
 *   evaluate(inputId, x): Record<outputId, number>   (pure: must not change the figure)
 *   seek(inputId, x): void                            (move the figure to x)
 *   defaults?(): {input?, output?}
 *   pinLabel?(): string
 *   format?(value, unit): string
 *   words?: Record<string,string>                     (interface text, for translation)
 * }
 */
export function mountExploreGraph(host, source) {
  const doc = host.ownerDocument;
  injectStyle(doc);
  const W = Object.assign(
    {
      vs: "against",
      pin: "Pin curve",
      clear: "Clear pins",
      predict: "Predict",
      reveal: "Reveal",
      sketch: "Sketch how {y} changes with {x} on the graph, then press Reveal.",
      drag: "Drag the point or click the curve: the figure follows.",
      matched: "Your prediction matched",
      none: "This figure has no adjustable value to explore yet.",
      undefined: "undefined here",
    },
    source.words || {},
  );
  const fmt = source.format || defaultFormat;
  const root = doc.createElement("div");
  root.className = "xg";
  root.innerHTML = `<div class="xg-bar"><select class="xg-y" aria-label="Quantity on the vertical axis"></select><span class="xg-vs">${W.vs}</span><select class="xg-x" aria-label="Quantity on the horizontal axis"></select><span class="xg-sp"></span><button type="button" class="xg-pin">${W.pin}</button><button type="button" class="xg-predict" aria-pressed="false">${W.predict}</button></div><canvas tabindex="0" role="img"></canvas><p class="xg-cap" aria-live="polite"></p>`;
  host.append(root);
  const ySel = root.querySelector(".xg-y"),
    xSel = root.querySelector(".xg-x"),
    pinBtn = root.querySelector(".xg-pin"),
    predictBtn = root.querySelector(".xg-predict"),
    canvas = root.querySelector("canvas"),
    cap = root.querySelector(".xg-cap");

  const st = {
    input: "",
    output: "",
    curve: null,
    range: [0, 1],
    current: null,
    pins: [],
    predict: "off", // off | sketching | revealed
    sketch: [],
    score: null,
    hover: null,
    dragging: false,
    frame: 0,
    signature: "",
  };

  const inputs = () => source.inputs().filter((i) => Number.isFinite(i.min) && Number.isFinite(i.max) && i.max > i.min);
  const outputs = () => source.outputs();
  const inputOf = () => inputs().find((i) => i.id === st.input);
  const outputOf = () => outputs().find((o) => o.id === st.output);

  function options() {
    const ins = inputs(),
      outs = outputs();
    const sig = ins.map((i) => i.id + i.label).join("|") + "#" + outs.map((o) => o.id + o.label).join("|");
    if (sig !== st.signature) {
      st.signature = sig;
      const d = source.defaults?.() || {};
      if (!ins.some((i) => i.id === st.input)) st.input = ins.some((i) => i.id === d.input) ? d.input : ins[0]?.id || "";
      if (!outs.some((o) => o.id === st.output)) st.output = outs.some((o) => o.id === d.output) ? d.output : outs[0]?.id || "";
      const opt = (list, chosen) =>
        list.map((o) => {
          const el = doc.createElement("option");
          el.value = o.id;
          el.textContent = o.unit ? `${o.label} (${o.unit})` : o.label;
          el.selected = o.id === chosen;
          return el;
        });
      xSel.replaceChildren(...opt(ins, st.input));
      ySel.replaceChildren(...opt(outs, st.output));
    }
    return ins.length > 0 && outs.length > 0;
  }

  function compute() {
    const input = inputOf(),
      output = outputOf();
    if (!input || !output) {
      st.curve = null;
      return;
    }
    st.curve = sampleCurve((x) => source.evaluate(input.id, x)?.[output.id], input.min, input.max, SAMPLES, !!input.log);
    const y = source.evaluate(input.id, input.value)?.[output.id];
    st.current = { x: input.value, y: Number.isFinite(y) ? y : NaN };
    st.range = robustRange(st.curve.ys, [st.current.y]);
  }

  // ---------------------------------------------------------------- coordinates
  function box() {
    const r = canvas.getBoundingClientRect();
    return { w: r.width, h: r.height, left: r.left, top: r.top };
  }
  function toPx(x, y) {
    const b = box(),
      input = inputOf();
    const log = input?.log && input.min > 0;
    const tx = log
      ? (Math.log(x) - Math.log(input.min)) / (Math.log(input.max) - Math.log(input.min))
      : (x - input.min) / (input.max - input.min);
    const ty = (y - st.range[0]) / (st.range[1] - st.range[0]);
    return [PAD.left + tx * (b.w - PAD.left - PAD.right), b.h - PAD.bottom - ty * (b.h - PAD.top - PAD.bottom)];
  }
  function fromPx(px, py) {
    const b = box(),
      input = inputOf();
    let tx = (px - PAD.left) / (b.w - PAD.left - PAD.right);
    tx = Math.min(1, Math.max(0, tx));
    const log = input?.log && input.min > 0;
    const x = log
      ? Math.exp(Math.log(input.min) + tx * (Math.log(input.max) - Math.log(input.min)))
      : input.min + tx * (input.max - input.min);
    const ty = (b.h - PAD.bottom - py) / (b.h - PAD.top - PAD.bottom);
    return { x, y: st.range[0] + ty * (st.range[1] - st.range[0]) };
  }

  // ---------------------------------------------------------------- drawing
  function ink(alpha) {
    const c = getComputedStyle(root).color || "rgb(16,43,68)";
    const m = c.match(/\d+(\.\d+)?/g) || [16, 43, 68];
    return `rgba(${m[0]},${m[1]},${m[2]},${alpha})`;
  }
  function path(ctx, xs, ys) {
    const br = breaks(ys, st.range);
    ctx.beginPath();
    let open = false;
    for (let i = 0; i < xs.length; i++) {
      if (!Number.isFinite(ys[i])) {
        open = false;
        continue;
      }
      const [px, py] = toPx(xs[i], ys[i]);
      if (!open || br.has(i)) {
        ctx.moveTo(px, py);
        open = true;
      } else ctx.lineTo(px, py);
    }
  }
  function draw() {
    st.frame = 0;
    const b = box();
    if (b.w < 10) return;
    const dpr = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(b.w * dpr) || canvas.height !== Math.round(b.h * dpr)) {
      canvas.width = Math.round(b.w * dpr);
      canvas.height = Math.round(b.h * dpr);
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, b.w, b.h);
    ctx.font = "12px system-ui, sans-serif";
    const input = inputOf(),
      output = outputOf();
    if (!st.curve || !input || !output) {
      ctx.fillStyle = ink(0.6);
      ctx.fillText(W.none, 16, 28);
      return;
    }
    // grid and axes
    ctx.strokeStyle = ink(0.1);
    ctx.lineWidth = 1;
    ctx.fillStyle = ink(0.65);
    for (let k = 0; k <= 4; k++) {
      const y = st.range[0] + (k / 4) * (st.range[1] - st.range[0]);
      const [, py] = toPx(input.min, y);
      ctx.beginPath();
      ctx.moveTo(PAD.left, py);
      ctx.lineTo(b.w - PAD.right, py);
      ctx.stroke();
      ctx.textAlign = "right";
      ctx.fillText(fmt(y, output.unit), PAD.left - 6, py + 4);
    }
    if (st.range[0] < 0 && st.range[1] > 0) {
      const [, zy] = toPx(input.min, 0);
      ctx.strokeStyle = ink(0.35);
      ctx.beginPath();
      ctx.moveTo(PAD.left, zy);
      ctx.lineTo(b.w - PAD.right, zy);
      ctx.stroke();
    }
    ctx.textAlign = "left";
    ctx.fillText(fmt(input.min, input.unit), PAD.left, b.h - PAD.bottom + 16);
    ctx.textAlign = "right";
    ctx.fillText(fmt(input.max, input.unit), b.w - PAD.right, b.h - PAD.bottom + 16);
    ctx.textAlign = "center";
    ctx.fillText(`${input.label}${input.unit ? ` (${input.unit})` : ""}`, (PAD.left + b.w - PAD.right) / 2, b.h - 6);
    // asymptotes
    const br = breaks(st.curve.ys, st.range);
    ctx.setLineDash([4, 4]);
    ctx.strokeStyle = ink(0.3);
    for (const i of br) {
      if (!Number.isFinite(st.curve.ys[i]) || !Number.isFinite(st.curve.ys[i - 1])) continue;
      const [px] = toPx((st.curve.xs[i] + st.curve.xs[i - 1]) / 2, 0);
      ctx.beginPath();
      ctx.moveTo(px, PAD.top);
      ctx.lineTo(px, b.h - PAD.bottom);
      ctx.stroke();
    }
    ctx.setLineDash([]);
    ctx.save();
    ctx.beginPath();
    ctx.rect(PAD.left, PAD.top - 2, b.w - PAD.left - PAD.right, b.h - PAD.top - PAD.bottom + 4);
    ctx.clip();
    // pinned curves
    st.pins.forEach((p, k) => {
      ctx.strokeStyle = ink(0.32);
      ctx.setLineDash([6, 4]);
      ctx.lineWidth = 1.6;
      path(ctx, p.xs, p.ys);
      ctx.stroke();
      ctx.setLineDash([]);
      const i = Math.round(p.xs.length * (0.15 + 0.12 * k)) % p.xs.length;
      if (Number.isFinite(p.ys[i])) {
        const [px, py] = toPx(p.xs[i], p.ys[i]);
        ctx.fillStyle = ink(0.55);
        ctx.textAlign = "left";
        ctx.fillText(p.label, px + 4, py - 6);
      }
    });
    // the student's sketch
    if (st.sketch.length > 1) {
      ctx.strokeStyle = "#db6839";
      ctx.lineWidth = 2.5;
      ctx.lineJoin = ctx.lineCap = "round";
      ctx.beginPath();
      st.sketch.forEach((p, i) => {
        const [px, py] = toPx(p.x, p.y);
        if (i) ctx.lineTo(px, py);
        else ctx.moveTo(px, py);
      });
      ctx.stroke();
    }
    // the true relation
    if (st.predict !== "sketching") {
      ctx.strokeStyle = "#318c92";
      ctx.lineWidth = 2.6;
      ctx.lineJoin = ctx.lineCap = "round";
      path(ctx, st.curve.xs, st.curve.ys);
      ctx.stroke();
    }
    ctx.restore();
    // present state of the figure
    if (st.predict !== "sketching" && st.current && Number.isFinite(st.current.y)) {
      const [px, py] = toPx(st.current.x, Math.min(st.range[1], Math.max(st.range[0], st.current.y)));
      ctx.strokeStyle = ink(0.35);
      ctx.setLineDash([2, 3]);
      ctx.beginPath();
      ctx.moveTo(px, b.h - PAD.bottom);
      ctx.lineTo(px, py);
      ctx.lineTo(PAD.left, py);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = "#db6839";
      ctx.beginPath();
      ctx.arc(px, py, st.dragging ? 8 : 6.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "#fff";
      ctx.lineWidth = 2;
      ctx.stroke();
    }
    // hover read-off
    if (st.hover && st.predict !== "sketching" && !st.dragging) {
      const y = interpolate(st.curve.xs, st.curve.ys, st.hover.x);
      if (Number.isFinite(y)) {
        const [px, py] = toPx(st.hover.x, y);
        ctx.fillStyle = "#318c92";
        ctx.beginPath();
        ctx.arc(px, py, 3.5, 0, Math.PI * 2);
        ctx.fill();
        const label = `${fmt(st.hover.x, input.unit)} → ${fmt(y, output.unit)}`;
        ctx.font = "12px system-ui, sans-serif";
        const tw = ctx.measureText(label).width + 12;
        const lx = Math.min(b.w - PAD.right - tw, Math.max(PAD.left, px + 8)),
          ly = Math.max(PAD.top + 2, py - 26);
        ctx.fillStyle = "rgba(16,43,68,.92)";
        ctx.beginPath();
        ctx.roundRect?.(lx, ly, tw, 20, 6);
        ctx.fill();
        ctx.fillStyle = "#fff";
        ctx.textAlign = "left";
        ctx.fillText(label, lx + 6, ly + 14);
      }
    }
    caption();
    canvas.setAttribute(
      "aria-label",
      `${output.label} against ${input.label}. Now ${fmt(st.current?.x, input.unit)} gives ${fmt(st.current?.y, output.unit)}.`,
    );
  }
  function caption() {
    const input = inputOf(),
      output = outputOf();
    if (!input || !output) {
      cap.textContent = "";
      return;
    }
    if (st.predict === "sketching") {
      cap.textContent = W.sketch.replace("{y}", output.label).replace("{x}", input.label);
      return;
    }
    const now = `<b>${input.label} = ${fmt(st.current?.x, input.unit)}</b> → <b>${output.label} = ${
      Number.isFinite(st.current?.y) ? fmt(st.current.y, output.unit) : W.undefined
    }</b>`;
    cap.innerHTML =
      st.predict === "revealed" && st.score !== null
        ? `${now} · ${W.matched}<span class="xg-score">${st.score}%</span>`
        : `${now} · <span style="opacity:.7">${W.drag}</span>`;
  }
  function schedule() {
    if (!st.frame) st.frame = requestAnimationFrame(draw);
  }

  // ---------------------------------------------------------------- interaction
  function localPoint(e) {
    const b = box();
    return [e.clientX - b.left, e.clientY - b.top];
  }
  canvas.addEventListener("pointerdown", (e) => {
    if (!st.curve) return;
    canvas.setPointerCapture(e.pointerId);
    const [px, py] = localPoint(e);
    if (st.predict === "sketching") {
      st.sketch = [fromPx(px, py)];
      st.dragging = true;
      schedule();
      return;
    }
    st.dragging = true;
    seek(px);
  });
  canvas.addEventListener("pointermove", (e) => {
    if (!st.curve) return;
    const [px, py] = localPoint(e);
    if (st.dragging && st.predict === "sketching") {
      const p = fromPx(px, py);
      const last = st.sketch[st.sketch.length - 1];
      if (!last || p.x > last.x) st.sketch.push(p);
      else if (p.x < last.x) {
        // Sketching back over the curve replaces what was drawn there.
        while (st.sketch.length && st.sketch[st.sketch.length - 1].x >= p.x) st.sketch.pop();
        st.sketch.push(p);
      }
      schedule();
      return;
    }
    if (st.dragging) seek(px);
    else {
      st.hover = fromPx(px, py);
      schedule();
    }
  });
  const end = () => {
    st.dragging = false;
    schedule();
  };
  canvas.addEventListener("pointerup", end);
  canvas.addEventListener("pointercancel", end);
  canvas.addEventListener("pointerleave", () => {
    st.hover = null;
    schedule();
  });
  canvas.addEventListener("keydown", (e) => {
    const input = inputOf();
    if (!input || st.predict === "sketching") return;
    const step = (input.max - input.min) / (e.shiftKey ? 10 : 100);
    if (e.key === "ArrowRight" || e.key === "ArrowUp") source.seek(input.id, Math.min(input.max, input.value + step));
    else if (e.key === "ArrowLeft" || e.key === "ArrowDown") source.seek(input.id, Math.max(input.min, input.value - step));
    else return;
    e.preventDefault();
    api.refresh();
  });
  function seek(px) {
    const input = inputOf();
    if (!input) return;
    const { x } = fromPx(px, 0);
    source.seek(input.id, x);
    api.refresh();
  }
  xSel.addEventListener("change", () => {
    st.input = xSel.value;
    resetOverlays();
    api.refresh();
  });
  ySel.addEventListener("change", () => {
    st.output = ySel.value;
    resetOverlays();
    api.refresh();
  });
  pinBtn.addEventListener("click", () => {
    if (!st.curve) return;
    st.pins.push({ xs: st.curve.xs.slice(), ys: st.curve.ys.slice(), label: source.pinLabel?.() || `#${st.pins.length + 1}` });
    if (st.pins.length > 4) st.pins.shift();
    pinBtn.textContent = `${W.pin} (${st.pins.length})`;
    schedule();
  });
  pinBtn.addEventListener("contextmenu", (e) => {
    e.preventDefault();
    st.pins = [];
    pinBtn.textContent = W.pin;
    schedule();
  });
  pinBtn.title = `${W.pin} · right-click: ${W.clear}`;
  predictBtn.addEventListener("click", () => {
    if (st.predict === "sketching") {
      st.predict = "revealed";
      st.score = st.curve ? matchScore(st.sketch, st.curve, st.range) : 0;
      predictBtn.textContent = W.predict;
      predictBtn.setAttribute("aria-pressed", "false");
      root.dispatchEvent(new CustomEvent("xg:revealed", { bubbles: true, detail: { score: st.score, input: st.input, output: st.output } }));
    } else {
      st.predict = "sketching";
      st.sketch = [];
      st.score = null;
      predictBtn.textContent = W.reveal;
      predictBtn.setAttribute("aria-pressed", "true");
    }
    schedule();
  });
  function resetOverlays() {
    st.pins = [];
    pinBtn.textContent = W.pin;
    st.sketch = [];
    st.score = null;
    if (st.predict === "revealed") st.predict = "off";
  }
  const resize = new ResizeObserver(schedule);
  resize.observe(canvas);

  const api = {
    el: root,
    /** Recompute the curve from the figure's present state (cheap; call on every change). */
    refresh() {
      if (!options()) {
        st.curve = null;
        schedule();
        return;
      }
      compute();
      schedule();
    },
    /** For lessons: choose the axes programmatically. */
    select(input, output) {
      if (input) st.input = input;
      if (output) st.output = output;
      st.signature = "";
      api.refresh();
    },
    state: () => ({ input: st.input, output: st.output, score: st.score }),
    destroy() {
      resize.disconnect();
      root.remove();
    },
  };
  api.refresh();
  return api;
}
