// SPDX-License-Identifier: AGPL-3.0-only
// Hero specimen: three real systems drawn like a textbook plate, each in its domain colour.
//  - optics: parallel rays refracted by a thin lens through its focus F
//  - mechanics: a nonlinear pendulum, theta'' = -(g/L) sin(theta), integrated with RK4
//  - circuit/electrostatics: dipole field lines (integrated once) with charges flowing along them
// Paused off-screen; a single still frame under prefers-reduced-motion.

const css = (name: string) =>
  getComputedStyle(document.documentElement).getPropertyValue(name).trim();

type Pt = [number, number];

export function mountHero(canvas: HTMLCanvasElement, readout?: HTMLElement) {
  const ctx = canvas.getContext("2d")!;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let w = 0,
    h = 0,
    raf = 0,
    visible = true,
    last = performance.now(),
    clock = 0;
  let colors = read();
  let lines: { pts: Pt[]; len: number[] }[] = [];
  let theta = 0.62,
    omega = 0;
  const period = 3.4;
  const gOverL = ((2 * Math.PI) / period) ** 2; // small-angle reference; motion itself is nonlinear
  const trail: Pt[] = [];

  function read() {
    return {
      circuit: css("--circuit") || "#f0b45a",
      optics: css("--optics") || "#a99cf5",
      mechanics: css("--mechanics") || "#6cc3f2",
      grid: css("--border") || "#313131",
      text: css("--text-3") || "#8a8a86",
    };
  }

  // ---------------------------------------------------------- geometry
  const lens = () => ({ x: w * 0.6, y: h * 0.2, f: w * 0.17, half: h * 0.12 });
  const pivot = (): Pt => [w * 0.24, h * 0.36];
  const length = () => h * 0.3;
  const charges = () => [
    { x: w * 0.6, y: h * 0.76, q: 1 },
    { x: w * 0.88, y: h * 0.76, q: -1 },
  ];

  function field(x: number, y: number): Pt {
    let ex = 0,
      ey = 0;
    for (const c of charges()) {
      const dx = x - c.x,
        dy = y - c.y;
      const r2 = dx * dx + dy * dy;
      const r3 = r2 * Math.sqrt(r2) + 1e-6;
      ex += (c.q * dx) / r3;
      ey += (c.q * dy) / r3;
    }
    return [ex, ey];
  }

  function traceLines() {
    const [plus, minus] = charges();
    lines = [];
    const n = 18;
    for (let k = 0; k < n; k++) {
      const a = (k / n) * Math.PI * 2 + 0.09;
      let x = plus.x + Math.cos(a) * 10,
        y = plus.y + Math.sin(a) * 10;
      const pts: Pt[] = [[x, y]];
      for (let i = 0; i < 1400; i++) {
        // midpoint (RK2) step along the unit field direction
        const [ex, ey] = field(x, y);
        const m = Math.hypot(ex, ey) || 1;
        const hx = x + (ex / m) * 1.5,
          hy = y + (ey / m) * 1.5;
        const [mx, my] = field(hx, hy);
        const mm = Math.hypot(mx, my) || 1;
        x += (mx / mm) * 3;
        y += (my / mm) * 3;
        pts.push([x, y]);
        if (Math.hypot(x - minus.x, y - minus.y) < 9) break;
        if (x < w * 0.44 || x > w * 1.02 || y < h * 0.5 || y > h * 1.02) break;
      }
      const len = [0];
      for (let i = 1; i < pts.length; i++)
        len.push(len[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
      if (len[len.length - 1] > 30) lines.push({ pts, len });
    }
  }

  function resize() {
    const rect = canvas.getBoundingClientRect();
    const dpr = Math.min(2, devicePixelRatio || 1);
    w = rect.width;
    h = rect.height;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    traceLines();
    trail.length = 0;
  }

  // ---------------------------------------------------------- drawing helpers
  function label(text: string, x: number, y: number, color: string) {
    ctx.font = "italic 13px Cambria, 'Times New Roman', serif";
    ctx.fillStyle = color;
    ctx.globalAlpha = 0.85;
    ctx.fillText(text, x, y);
    ctx.globalAlpha = 1;
  }

  function at(line: { pts: Pt[]; len: number[] }, d: number): Pt {
    const { pts, len } = line;
    let i = 1;
    while (i < len.length - 1 && len[i] < d) i++;
    const t = (d - len[i - 1]) / (len[i] - len[i - 1] || 1);
    return [pts[i - 1][0] + t * (pts[i][0] - pts[i - 1][0]), pts[i - 1][1] + t * (pts[i][1] - pts[i - 1][1])];
  }

  function drawGrid() {
    ctx.strokeStyle = colors.grid;
    ctx.globalAlpha = 0.5;
    ctx.lineWidth = 1;
    for (let x = 24; x < w; x += 24)
      for (let y = 24; y < h; y += 24) {
        ctx.beginPath();
        ctx.arc(x, y, 0.6, 0, Math.PI * 2);
        ctx.fillStyle = colors.grid;
        ctx.fill();
      }
    ctx.globalAlpha = 1;
  }

  function drawOptics() {
    const L = lens();
    const t = (clock * 0.28) % 1;
    ctx.save();
    ctx.strokeStyle = colors.optics;
    ctx.lineWidth = 1;
    ctx.globalAlpha = 0.35;
    ctx.setLineDash([3, 5]);
    ctx.beginPath();
    ctx.moveTo(w * 0.06, L.y);
    ctx.lineTo(w * 0.96, L.y);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.globalAlpha = 0.9;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.ellipse(L.x, L.y, 8, L.half, 0, 0, Math.PI * 2);
    ctx.stroke();
    for (const s of [-1, 1]) {
      ctx.beginPath();
      ctx.arc(L.x + s * L.f, L.y, 2.5, 0, Math.PI * 2);
      ctx.fillStyle = colors.optics;
      ctx.fill();
    }
    label("F", L.x + L.f - 4, L.y + 18, colors.optics);
    label("F", L.x - L.f - 4, L.y + 18, colors.optics);
    const rays = 5;
    for (let i = 0; i < rays; i++) {
      const y0 = L.y + (i / (rays - 1) - 0.5) * 2 * L.half * 0.78;
      const x0 = w * 0.08,
        x2 = w * 0.96;
      const y2 = y0 + ((L.y - y0) / L.f) * (x2 - L.x);
      ctx.globalAlpha = 0.45;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x0, y0);
      ctx.lineTo(L.x, y0);
      ctx.lineTo(x2, y2);
      ctx.stroke();
      const a = L.x - x0,
        b = Math.hypot(x2 - L.x, y2 - y0);
      const d = ((t + i * 0.11) % 1) * (a + b);
      const p: Pt = d < a ? [x0 + d, y0] : [L.x + ((d - a) / b) * (x2 - L.x), y0 + ((d - a) / b) * (y2 - y0)];
      ctx.globalAlpha = 1;
      ctx.beginPath();
      ctx.arc(p[0], p[1], 2.2, 0, Math.PI * 2);
      ctx.fillStyle = colors.optics;
      ctx.fill();
    }
    ctx.restore();
  }

  function rk4(dt: number) {
    const acc = (q: number) => -gOverL * Math.sin(q);
    const k1t = omega,
      k1w = acc(theta);
    const k2t = omega + 0.5 * dt * k1w,
      k2w = acc(theta + 0.5 * dt * k1t);
    const k3t = omega + 0.5 * dt * k2w,
      k3w = acc(theta + 0.5 * dt * k2t);
    const k4t = omega + dt * k3w,
      k4w = acc(theta + dt * k3t);
    theta += (dt / 6) * (k1t + 2 * k2t + 2 * k3t + k4t);
    omega += (dt / 6) * (k1w + 2 * k2w + 2 * k3w + k4w);
  }

  function drawPendulum() {
    const [px, py] = pivot();
    const L = length();
    const bx = px + L * Math.sin(theta),
      by = py + L * Math.cos(theta);
    trail.push([bx, by]);
    if (trail.length > 70) trail.shift();
    ctx.save();
    ctx.strokeStyle = colors.mechanics;
    ctx.lineWidth = 1;
    ctx.globalAlpha = 0.7;
    ctx.beginPath();
    ctx.moveTo(px - 36, py);
    ctx.lineTo(px + 36, py);
    ctx.stroke();
    for (let i = -32; i <= 32; i += 8) {
      ctx.beginPath();
      ctx.moveTo(px + i, py);
      ctx.lineTo(px + i + 6, py - 6);
      ctx.stroke();
    }
    ctx.globalAlpha = 0.3;
    ctx.setLineDash([2, 4]);
    ctx.beginPath();
    ctx.moveTo(px, py);
    ctx.lineTo(px, py + L + 18);
    ctx.stroke();
    ctx.setLineDash([]);
    for (let i = 1; i < trail.length; i++) {
      ctx.globalAlpha = (i / trail.length) * 0.6;
      ctx.beginPath();
      ctx.moveTo(trail[i - 1][0], trail[i - 1][1]);
      ctx.lineTo(trail[i][0], trail[i][1]);
      ctx.stroke();
    }
    // angle arc
    ctx.globalAlpha = 0.8;
    ctx.beginPath();
    ctx.arc(px, py, 30, Math.PI / 2, Math.PI / 2 - theta, theta > 0);
    ctx.stroke();
    label("θ", px + 6 + 20 * Math.sin(theta / 2), py + 44, colors.mechanics);
    ctx.globalAlpha = 1;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(px, py);
    ctx.lineTo(bx, by);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(bx, by, 11, 0, Math.PI * 2);
    ctx.fillStyle = colors.mechanics;
    ctx.fill();
    ctx.restore();
  }

  function drawField() {
    ctx.save();
    ctx.strokeStyle = colors.circuit;
    ctx.fillStyle = colors.circuit;
    ctx.lineWidth = 1;
    for (const [k, line] of lines.entries()) {
      ctx.globalAlpha = 0.28;
      ctx.beginPath();
      ctx.moveTo(line.pts[0][0], line.pts[0][1]);
      for (const p of line.pts) ctx.lineTo(p[0], p[1]);
      ctx.stroke();
      const total = line.len[line.len.length - 1];
      for (let j = 0; j < 2; j++) {
        const d = ((clock * 46 + k * 37 + j * total * 0.5) % total + total) % total;
        const [x, y] = at(line, d);
        ctx.globalAlpha = 0.95;
        ctx.beginPath();
        ctx.arc(x, y, 1.8, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    for (const c of charges()) {
      ctx.globalAlpha = 1;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.arc(c.x, c.y, 10, 0, Math.PI * 2);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(c.x - 4.5, c.y);
      ctx.lineTo(c.x + 4.5, c.y);
      if (c.q > 0) {
        ctx.moveTo(c.x, c.y - 4.5);
        ctx.lineTo(c.x, c.y + 4.5);
      }
      ctx.stroke();
    }
    ctx.restore();
  }

  let readoutTick = 0;
  function frame(now: number) {
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    clock += dt;
    for (let i = 0; i < 4; i++) rk4(dt / 4);
    ctx.clearRect(0, 0, w, h);
    drawGrid();
    drawField();
    drawOptics();
    drawPendulum();
    if (readout && (readoutTick++ & 7) === 0) {
      // live values from the same integrator the drawing uses
      const energy = 0.5 * omega * omega + gOverL * (1 - Math.cos(theta));
      readout.innerHTML = `<span>θ = ${((theta * 180) / Math.PI).toFixed(1)}°</span><span>ω = ${omega.toFixed(2)} rad/s</span><span>E/mL² = ${energy.toFixed(2)}</span>`;
    }
    if (!reduce && visible) raf = requestAnimationFrame(frame);
  }

  resize();
  const ro = new ResizeObserver(() => {
    resize();
    if (reduce) frame(performance.now());
  });
  ro.observe(canvas);
  const io = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    cancelAnimationFrame(raf);
    if (visible && !reduce) {
      last = performance.now();
      raf = requestAnimationFrame(frame);
    }
  });
  io.observe(canvas);
  const themeWatch = new MutationObserver(() => (colors = read()));
  themeWatch.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  if (reduce) frame(performance.now());
  else raf = requestAnimationFrame(frame);
}
