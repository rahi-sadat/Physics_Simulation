// SPDX-License-Identifier: AGPL-3.0-only
// Motion graphics for the home page, drawn like a textbook plate. Every figure is real
// physics and has a "life" from 0 to 1: at 0 it is printed ink, still, as on the page; at 1
// it moves in its domain colour with its live values beside it.
//  - circuit: battery, R1, R2 and a lamp in series; charges move at a speed set by I = V/(R1+R2)
//  - optics: a convex lens; the object slides and the image follows 1/f = 1/v - 1/u
//  - mechanics: a nonlinear pendulum, theta'' = -(g/L) sin(theta), RK4, with theta(t)
// Scenes pause off-screen; under prefers-reduced-motion they are drawn once, alive.

type Pt = [number, number];
interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}
interface Palette {
  ink: string;
  ink2: string;
  ink3: string;
  line: string;
  paper: string;
  circuit: string;
  optics: string;
  mechanics: string;
  accent: string;
}
export type SceneKind = "circuit" | "optics" | "mechanics";

const css = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const palette = (): Palette => ({
  ink: css("--lp-ink") || "#16140f",
  ink2: css("--lp-text-2") || "#4d4a42",
  ink3: css("--lp-text-3") || "#8a857a",
  line: css("--lp-line-strong") || "rgba(0,0,0,.25)",
  paper: css("--lp-surface") || "#fbf9f4",
  circuit: css("--lp-circuit") || "#d99100",
  optics: css("--lp-optics") || "#2a5cf0",
  mechanics: css("--lp-mechanics") || "#e0402a",
  accent: css("--lp-accent") || "#ff4d17",
});

function rgb(c: string): [number, number, number] {
  const m = /^#([0-9a-f]{6})$/i.exec(c);
  if (m) {
    const n = parseInt(m[1], 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  const r = /rgba?\(([^)]+)\)/.exec(c);
  if (r) {
    const [a, b, d] = r[1].split(/[ ,/]+/).map(Number);
    return [a, b, d];
  }
  return [128, 128, 128];
}
/** Ink while printed, the domain colour once alive. */
function mix(a: string, b: string, t: number) {
  const [r1, g1, b1] = rgb(a),
    [r2, g2, b2] = rgb(b);
  const k = Math.max(0, Math.min(1, t));
  return `rgb(${Math.round(r1 + (r2 - r1) * k)},${Math.round(g1 + (g2 - g1) * k)},${Math.round(b1 + (b2 - b1) * k)})`;
}
const ease = (t: number) => 1 - Math.pow(1 - Math.max(0, Math.min(1, t)), 3);

function serif(ctx: CanvasRenderingContext2D, text: string, x: number, y: number, color: string, size = 14, align: CanvasTextAlign = "center") {
  ctx.save();
  ctx.font = `italic ${size}px "Instrument Serif LP", Georgia, serif`;
  ctx.fillStyle = color;
  ctx.textAlign = align;
  ctx.fillText(text, x, y);
  ctx.restore();
}
function chip(ctx: CanvasRenderingContext2D, text: string, x: number, y: number, color: string, alpha: number, paper: string) {
  if (alpha <= 0.01) return;
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.font = `500 11px "Geist Mono LP", ui-monospace, monospace`;
  const w = ctx.measureText(text).width + 14;
  ctx.fillStyle = paper;
  ctx.strokeStyle = color;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.rect(x - w / 2, y - 11, w, 20);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = color;
  ctx.textAlign = "center";
  ctx.fillText(text, x, y + 3);
  ctx.restore();
}
function dot(ctx: CanvasRenderingContext2D, x: number, y: number, r: number, color: string, alpha = 1) {
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}
function polyline(ctx: CanvasRenderingContext2D, pts: Pt[]) {
  ctx.beginPath();
  pts.forEach((p, i) => (i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1])));
  ctx.stroke();
}
function along(pts: Pt[], d: number): Pt {
  for (let i = 1; i < pts.length; i++) {
    const a = pts[i - 1],
      b = pts[i];
    const l = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (d <= l || i === pts.length - 1) {
      const t = l ? Math.min(1, d / l) : 0;
      return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
    }
    d -= l;
  }
  return pts[0];
}
const length = (pts: Pt[]) => pts.slice(1).reduce((s, p, i) => s + Math.hypot(p[0] - pts[i][0], p[1] - pts[i][1]), 0);
function arrowHead(ctx: CanvasRenderingContext2D, x: number, y: number, angle: number, size: number, color: string) {
  ctx.save();
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.moveTo(x, y);
  ctx.lineTo(x - size * Math.cos(angle - 0.42), y - size * Math.sin(angle - 0.42));
  ctx.lineTo(x - size * Math.cos(angle + 0.42), y - size * Math.sin(angle + 0.42));
  ctx.fill();
  ctx.restore();
}

interface Scene {
  draw(ctx: CanvasRenderingContext2D, r: Rect, dt: number, p: Palette, life: number): void;
  readout(): Record<string, string>;
  set?(key: string, value: number): void;
}

// ------------------------------------------------------------------ circuit
function circuitScene(): Scene {
  let clock = 0,
    V = 12,
    I = 0;
  const R1 = 2000,
    R2 = 1000;
  return {
    draw(ctx, r, dt, p, life) {
      clock += dt * life;
      V = 10.5 + 1.5 * Math.sin(clock * 0.5);
      I = V / (R1 + R2);
      const wire = mix(p.ink, p.ink, 0);
      const hot = mix(p.ink, p.circuit, ease(life));
      const x0 = r.x + r.w * 0.14,
        x1 = r.x + r.w * 0.86,
        y0 = r.y + r.h * 0.18,
        y1 = r.y + r.h * 0.82,
        by = (y0 + y1) / 2;
      const loop: Pt[] = [
        [x0, by - 10],
        [x0, y0],
        [x1, y0],
        [x1, y1],
        [x0, y1],
        [x0, by + 10],
      ];
      ctx.save();
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.strokeStyle = wire;
      ctx.lineWidth = 1.6;
      polyline(ctx, loop);
      // battery: long and short plates
      ctx.fillStyle = p.paper;
      ctx.fillRect(x0 - 18, by - 10, 36, 20);
      ctx.strokeStyle = hot;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(x0 - 15, by - 9);
      ctx.lineTo(x0 + 15, by - 9);
      ctx.moveTo(x0 - 8, by + 9);
      ctx.lineTo(x0 + 8, by + 9);
      ctx.stroke();
      serif(ctx, life > 0.5 ? `${V.toFixed(1)} V` : "12 V", x0 - 22, by + 5, p.ink, 15, "right");
      // R1 on top
      const rx = (x0 + x1) / 2,
        rw = Math.min(84, r.w * 0.26);
      ctx.fillStyle = p.paper;
      ctx.fillRect(rx - rw / 2 - 1, y0 - 9, rw + 2, 18);
      const zig: Pt[] = [[rx - rw / 2, y0]];
      for (let i = 1; i < 8; i++) zig.push([rx - rw / 2 + (i * rw) / 8, y0 + (i % 2 ? -7 : 7)]);
      zig.push([rx + rw / 2, y0]);
      ctx.strokeStyle = hot;
      ctx.lineWidth = 1.8;
      polyline(ctx, zig);
      serif(ctx, "R₁ = 2 kΩ", rx, y0 - 15, p.ink, 15);
      // R2 on the right
      const ry = (y0 + y1) / 2,
        rh = Math.min(64, r.h * 0.34);
      ctx.fillStyle = p.paper;
      ctx.fillRect(x1 - 9, ry - rh / 2 - 1, 18, rh + 2);
      const zag: Pt[] = [[x1, ry - rh / 2]];
      for (let i = 1; i < 7; i++) zag.push([x1 + (i % 2 ? 7 : -7), ry - rh / 2 + (i * rh) / 7]);
      zag.push([x1, ry + rh / 2]);
      polyline(ctx, zag);
      serif(ctx, "R₂ = 1 kΩ", x1 + 14, ry + 5, p.ink, 15, "left");
      // lamp: glows with P = I²R once alive
      const lx = (x0 + x1) / 2;
      ctx.fillStyle = p.paper;
      ctx.beginPath();
      ctx.arc(lx, y1, 11, 0, Math.PI * 2);
      ctx.fill();
      const glow = ease(life) * Math.min(1, I / 0.0042);
      if (glow > 0.02) {
        const g = ctx.createRadialGradient(lx, y1, 2, lx, y1, 34);
        g.addColorStop(0, p.circuit);
        g.addColorStop(1, "transparent");
        ctx.globalAlpha = 0.55 * glow;
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(lx, y1, 34, 0, Math.PI * 2);
        ctx.fill();
        ctx.globalAlpha = 1;
      }
      ctx.strokeStyle = hot;
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.arc(lx, y1, 11, 0, Math.PI * 2);
      ctx.moveTo(lx - 7, y1 - 7);
      ctx.lineTo(lx + 7, y1 + 7);
      ctx.moveTo(lx + 7, y1 - 7);
      ctx.lineTo(lx - 7, y1 + 7);
      ctx.stroke();
      // conventional current: arrowed charges around the loop
      if (life > 0.05) {
        const path: Pt[] = loop.slice(0);
        const total = length(path);
        const gap = 24;
        const off = (clock * I * 26000) % gap;
        for (let d = off; d < total; d += gap) {
          const [x, y] = along(path, d);
          dot(ctx, x, y, 2.4, p.circuit, ease(life));
        }
      }
      chip(ctx, `I = ${(I * 1000).toFixed(2)} mA`, rx, (y0 + y1) / 2, p.circuit, ease((life - 0.55) / 0.45), p.paper);
      ctx.restore();
    },
    readout: () => ({ V: `${V.toFixed(1)} V`, I: `${(I * 1000).toFixed(2)} mA`, P: `${(V * I * 1000).toFixed(1)} mW` }),
  };
}

// ------------------------------------------------------------------ optics
function opticsScene(): Scene {
  let clock = 0,
    u = 0,
    v = 0;
  return {
    draw(ctx, r, dt, p, life) {
      clock += dt * life;
      const ax = r.y + r.h * 0.56,
        lx = r.x + r.w * 0.52,
        f = r.w * 0.115;
      // u stays between 1.75f and 2.75f so every ray meets the lens inside its rim
      u = f * (2.25 + 0.5 * Math.sin(clock * 0.55));
      v = (u * f) / (u - f);
      const ho = r.h * 0.24,
        hi = (ho * v) / u;
      const ox = lx - u,
        ix = lx + v;
      const lit = mix(p.ink, p.optics, ease(life));
      ctx.save();
      ctx.lineCap = "round";
      ctx.strokeStyle = p.ink;
      ctx.globalAlpha = 0.55;
      ctx.lineWidth = 1;
      ctx.setLineDash([5, 4]);
      ctx.beginPath();
      ctx.moveTo(r.x + 4, ax);
      ctx.lineTo(r.x + r.w - 4, ax);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.globalAlpha = 1;
      // lens with arrow tips, as printed
      const half = Math.max(r.h * 0.38, ho + 10, hi + 10);
      ctx.lineWidth = 1.6;
      ctx.strokeStyle = lit;
      ctx.beginPath();
      ctx.ellipse(lx, ax, 7, half, 0, 0, Math.PI * 2);
      ctx.stroke();
      for (const [s, k] of [
        [-1, 1],
        [-1, 2],
        [1, 1],
        [1, 2],
      ]) {
        dot(ctx, lx + s * f * k, ax, 2.4, p.ink);
        serif(ctx, k === 1 ? "F" : "2F", lx + s * f * k, ax + 19, p.ink, 15);
      }
      const tip: Pt = [ox, ax - ho],
        img: Pt = [ix, ax + hi];
      const out = (a: Pt, b: Pt): Pt => {
        const k = (r.x + r.w - 4 - a[0]) / (b[0] - a[0] || 1);
        return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k];
      };
      const rays: Pt[][] = [
        [tip, [lx, ax - ho], out([lx, ax - ho], img)],
        [tip, out(tip, [lx, ax])],
        [tip, [lx, ax + hi], out([lx, ax + hi], img)],
      ];
      ctx.lineWidth = 1.2;
      ctx.strokeStyle = lit;
      for (const ray of rays) polyline(ctx, ray);
      if (life > 0.05)
        for (const [n, ray] of rays.entries()) {
          const total = length(ray);
          for (let j = 0; j < 3; j++) {
            const [x, y] = along(ray, ((clock * 120 + n * 53 + (j * total) / 3) % total + total) % total);
            dot(ctx, x, y, 2.2, p.optics, ease(life));
          }
        }
      // object (ink) and image (domain colour)
      const arrow = (x: number, y0: number, y1: number, color: string, dashed = false) => {
        ctx.strokeStyle = color;
        ctx.lineWidth = 2.2;
        if (dashed) ctx.setLineDash([4, 4]);
        ctx.beginPath();
        ctx.moveTo(x, y0);
        ctx.lineTo(x, y1);
        ctx.stroke();
        ctx.setLineDash([]);
        arrowHead(ctx, x, y1, y1 < y0 ? -Math.PI / 2 : Math.PI / 2, 9, color);
      };
      arrow(ox, ax, ax - ho, p.ink);
      serif(ctx, "O", ox, ax + 19, p.ink, 15);
      if (ix < r.x + r.w - 8) {
        arrow(ix, ax, ax + hi, lit);
        serif(ctx, "I", ix + 10, ax - 8, lit, 15);
      }
      chip(ctx, `v = ${((v / ((u * v) / (u + v))) * 10).toFixed(1)} cm`, Math.min(ix, r.x + r.w - 50), ax + hi + 22, p.optics, ease((life - 0.55) / 0.45), p.paper);
      ctx.restore();
    },
    readout: () => {
      const f = u && v ? (u * v) / (u + v) : 1;
      return { u: `${((u / f) * 10).toFixed(1)} cm`, v: `${((v / f) * 10).toFixed(1)} cm`, m: `${(-(v / u)).toFixed(2)}` };
    },
  };
}

// ------------------------------------------------------------------ mechanics
function pendulumScene(withGraph: boolean): Scene {
  let theta0 = 0.6,
    lengthM = 1,
    theta = 0.6,
    omega = 0,
    clock = 0,
    sampleClock = 0;
  const g = 9.81;
  const trail: Pt[] = [];
  const history: number[] = [];
  const rk4 = (dt: number) => {
    const k = g / lengthM;
    const acc = (q: number) => -k * Math.sin(q);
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
  };
  const period = () => 2 * Math.PI * Math.sqrt(lengthM / g) * (1 + theta0 ** 2 / 16);
  return {
    set(key, value) {
      if (key === "L") lengthM = value;
      if (key === "theta0") theta0 = value;
      theta = theta0;
      omega = 0;
      trail.length = 0;
      history.length = 0;
    },
    draw(ctx, r, dt, p, life) {
      const step = dt * life;
      clock += step;
      for (let i = 0; i < 6; i++) rk4(step / 6);
      const shown = life < 0.02 ? theta0 : theta;
      const graphW = withGraph ? r.w * 0.5 : 0;
      const area: Rect = { x: r.x, y: r.y, w: r.w - graphW, h: r.h };
      const px = area.x + area.w * 0.5,
        py = area.y + area.h * 0.12;
      const Lpx = Math.min(area.h * 0.7, area.w * 0.8) * (withGraph ? 0.55 + 0.4 * Math.min(1, lengthM / 2) : 1);
      const bx = px + Lpx * Math.sin(shown),
        by = py + Lpx * Math.cos(shown);
      const lit = mix(p.ink, p.mechanics, ease(life));
      ctx.save();
      ctx.lineCap = "round";
      ctx.strokeStyle = p.ink;
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(px - 44, py);
      ctx.lineTo(px + 44, py);
      ctx.stroke();
      ctx.lineWidth = 1;
      for (let i = -40; i <= 40; i += 8) {
        ctx.beginPath();
        ctx.moveTo(px + i, py);
        ctx.lineTo(px + i + 6, py - 6);
        ctx.stroke();
      }
      ctx.globalAlpha = 0.5;
      ctx.setLineDash([3, 4]);
      ctx.beginPath();
      ctx.moveTo(px, py);
      ctx.lineTo(px, py + Lpx + 14);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.globalAlpha = 1;
      if (life > 0.05) {
        trail.push([bx, by]);
        if (trail.length > 50) trail.shift();
        ctx.strokeStyle = p.mechanics;
        ctx.lineWidth = 2;
        for (let i = 1; i < trail.length; i++) {
          ctx.globalAlpha = (i / trail.length) * 0.6 * life;
          ctx.beginPath();
          ctx.moveTo(trail[i - 1][0], trail[i - 1][1]);
          ctx.lineTo(trail[i][0], trail[i][1]);
          ctx.stroke();
        }
        ctx.globalAlpha = 1;
      }
      ctx.strokeStyle = p.ink;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(px, py, 30, Math.PI / 2, Math.PI / 2 - shown, shown > 0);
      ctx.stroke();
      serif(ctx, "θ", px + 40 * Math.sin(shown / 2), py + 50, p.ink, 17);
      serif(ctx, "L", px + (Lpx / 2) * Math.sin(shown) + 12, py + (Lpx / 2) * Math.cos(shown), p.ink, 17, "left");
      ctx.strokeStyle = p.ink;
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(px, py);
      ctx.lineTo(bx, by);
      ctx.stroke();
      const R = Math.max(9, Math.min(15, area.h * 0.05));
      ctx.fillStyle = life > 0.02 ? lit : p.paper;
      ctx.strokeStyle = p.ink;
      ctx.beginPath();
      ctx.arc(bx, by, R, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      serif(ctx, "m", bx + R + 8, by + 5, p.ink, 17, "left");
      if (!withGraph) {
        chip(ctx, `θ = ${((theta * 180) / Math.PI).toFixed(1)}°`, px, area.y + area.h - 14, p.mechanics, ease((life - 0.55) / 0.45), p.paper);
        ctx.restore();
        return;
      }
      // theta(t): the same integrator, scrolling left
      sampleClock += step;
      while (sampleClock > 1 / 30) {
        sampleClock -= 1 / 30;
        history.push(theta);
        if (history.length > 240) history.shift();
      }
      const gx = r.x + r.w - graphW + 12,
        gy = r.y + 20,
        gw = graphW - 24,
        gh = r.h - 50;
      ctx.strokeStyle = p.line;
      ctx.lineWidth = 1;
      ctx.strokeRect(gx, gy, gw, gh);
      ctx.setLineDash([2, 4]);
      for (const f of [0.25, 0.5, 0.75]) {
        ctx.beginPath();
        ctx.moveTo(gx, gy + gh * f);
        ctx.lineTo(gx + gw, gy + gh * f);
        ctx.stroke();
      }
      ctx.setLineDash([]);
      ctx.strokeStyle = p.mechanics;
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      history.forEach((q, i) => {
        const x = gx + (i / 239) * gw,
          y = gy + gh / 2 - (q / 1.25) * (gh / 2);
        if (i) ctx.lineTo(x, y);
        else ctx.moveTo(x, y);
      });
      ctx.stroke();
      if (history.length) {
        const i = history.length - 1;
        dot(ctx, gx + (i / 239) * gw, gy + gh / 2 - (history[i] / 1.25) * (gh / 2), 4, p.mechanics);
      }
      ctx.font = `500 11px "Geist Mono LP", monospace`;
      ctx.fillStyle = p.ink2;
      ctx.fillText("θ (rad)", gx + 8, gy + 16);
      ctx.textAlign = "right";
      ctx.fillText("t →", gx + gw - 8, gy + gh - 8);
      ctx.restore();
    },
    readout: () => ({
      θ: `${((theta * 180) / Math.PI).toFixed(1)}°`,
      ω: `${omega.toFixed(2)} rad/s`,
      T: `${period().toFixed(2)} s`,
    }),
  };
}

// ------------------------------------------------------------------ the printed page
interface Slot {
  kind: SceneKind;
  rect: Rect;
  caption: string;
}
function pageSlots(w: number, h: number): { slots: Slot[]; text: Rect[] } {
  const m = Math.max(18, w * 0.045);
  if (w < h * 0.95) {
    const fh = (h - m * 2 - 70) / 3;
    return {
      text: [{ x: m, y: m, w: w - 2 * m, h: 34 }],
      slots: [
        { kind: "circuit", caption: "Fig. 1  A series circuit", rect: { x: m, y: m + 50, w: w - 2 * m, h: fh - 18 } },
        { kind: "optics", caption: "Fig. 2  Convex lens, object beyond 2F", rect: { x: m, y: m + 50 + fh, w: w - 2 * m, h: fh - 18 } },
        { kind: "mechanics", caption: "Fig. 3  Simple pendulum", rect: { x: m, y: m + 50 + 2 * fh, w: w - 2 * m, h: fh - 18 } },
      ],
    };
  }
  const col = (w - 3 * m) / 2;
  const top = m + 44,
    fh = (h - top - m) * 0.5;
  return {
    text: [
      { x: m, y: m, w: w - 2 * m, h: 30 },
      { x: m, y: top + fh + 4, w: col, h: fh - 30 },
    ],
    slots: [
      { kind: "circuit", caption: "Fig. 1  A series circuit", rect: { x: m, y: top, w: col, h: fh - 30 } },
      { kind: "optics", caption: "Fig. 2  Convex lens, object beyond 2F", rect: { x: 2 * m + col, y: top, w: col, h: fh - 30 } },
      { kind: "mechanics", caption: "Fig. 3  Simple pendulum", rect: { x: 2 * m + col, y: top + fh, w: col, h: fh - 30 } },
    ],
  };
}
const EXERCISE = [
  "1. In the circuit of Fig. 1 a 12 V battery drives a current through R₁ and R₂ in series. Find the current and the power in the lamp.",
  "2. An object stands 30 cm from the convex lens of Fig. 2, whose focal length is 10 cm. Where is the image formed, and is it real?",
  "3. The bob of Fig. 3 is released from 30°. Find the period of the pendulum and its speed at the lowest point.",
];
/** The page's own text: a heading line, then the exercise set like a textbook. */
function textBlock(ctx: CanvasRenderingContext2D, r: Rect, p: Palette, index: number) {
  ctx.save();
  ctx.fillStyle = p.ink;
  ctx.textAlign = "left";
  if (index === 0) {
    ctx.font = `600 ${Math.max(12, Math.min(16, r.w / 46))}px "Manrope LP", sans-serif`;
    ctx.fillText("Exercise 3  ·  Current, light and motion", r.x, r.y + 18);
    ctx.globalAlpha = 0.5;
    ctx.fillRect(r.x, r.y + 28, r.w, 1);
    ctx.restore();
    return;
  }
  const size = Math.max(12, Math.min(15, r.w / 30));
  ctx.font = `${size}px "Instrument Serif LP", Georgia, serif`;
  let y = r.y + size + 4;
  for (const para of EXERCISE) {
    let line = "";
    for (const word of para.split(" ")) {
      const next = line ? line + " " + word : word;
      if (ctx.measureText(next).width > r.w && line) {
        if (y > r.y + r.h) break;
        ctx.fillText(line, r.x, y);
        y += size * 1.35;
        line = word;
      } else line = next;
    }
    if (y <= r.y + r.h) ctx.fillText(line, r.x, y);
    y += size * 1.9;
  }
  ctx.restore();
}

// ------------------------------------------------------------------ mounting
export interface MotionHandle {
  readout(kind: SceneKind): Record<string, string>;
  set(kind: SceneKind, key: string, value: number): void;
}
export interface MotionOptions {
  onFrame?: (h: MotionHandle) => void;
  /** 0 = printed, 1 = alive. Defaults to alive. */
  life?: () => number;
  /** 0..1: detection frames being drawn around each figure (page layout only). */
  frames?: () => number;
  /** mechanics card: show theta(t) beside the pendulum */
  graph?: boolean;
}

/** One scene (a lab card) or a whole printed page of figures, drawn into a canvas. */
export function mountMotion(canvas: HTMLCanvasElement, layout: SceneKind | "page", opts: MotionOptions = {}): MotionHandle {
  const ctx = canvas.getContext("2d")!;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const scenes: Partial<Record<SceneKind, Scene>> = {};
  if (layout === "page" || layout === "circuit") scenes.circuit = circuitScene();
  if (layout === "page" || layout === "optics") scenes.optics = opticsScene();
  if (layout === "page" || layout === "mechanics") scenes.mechanics = pendulumScene(layout === "mechanics" && !!opts.graph);
  let w = 0,
    h = 0,
    raf = 0,
    visible = true,
    last = performance.now(),
    tick = 0,
    pal = palette();
  const handle: MotionHandle = {
    readout: (k) => scenes[k]?.readout() ?? {},
    set: (k, key, value) => scenes[k]?.set?.(key, value),
  };
  function resize() {
    const box = canvas.getBoundingClientRect();
    const dpr = Math.min(2, devicePixelRatio || 1);
    w = box.width;
    h = box.height;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  function frame(now: number) {
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    const life = reduce ? 1 : (opts.life?.() ?? 1);
    ctx.clearRect(0, 0, w, h);
    if (layout === "page") {
      const { slots, text } = pageSlots(w, h);
      text.forEach((r, i) => textBlock(ctx, r, pal, i));
      const frames = opts.frames?.() ?? 0;
      for (const [i, s] of slots.entries()) {
        scenes[s.kind]!.draw(ctx, s.rect, dt, pal, life);
        serif(ctx, s.caption, s.rect.x + s.rect.w / 2, s.rect.y + s.rect.h + 22, pal.ink, 15);
        // detection frames: drawn edge by edge, one figure after another
        const f = Math.max(0, Math.min(1, frames * slots.length - i));
        if (f > 0) {
          const r = s.rect,
            color = pal[s.kind];
          const per = 2 * (r.w + r.h);
          ctx.save();
          ctx.strokeStyle = color;
          ctx.lineWidth = 1.5;
          ctx.setLineDash([per * f, per]);
          ctx.strokeRect(r.x - 6, r.y - 6, r.w + 12, r.h + 34);
          ctx.setLineDash([]);
          ctx.globalAlpha = ease(f);
          ctx.fillStyle = color;
          ctx.font = `600 10.5px "Geist Mono LP", monospace`;
          const label = s.kind.toUpperCase();
          const lw = ctx.measureText(label).width + 12;
          ctx.fillRect(r.x - 6, r.y - 24, lw, 18);
          ctx.fillStyle = pal.paper;
          ctx.fillText(label, r.x, r.y - 11);
          ctx.restore();
        }
      }
    } else {
      scenes[layout]!.draw(ctx, { x: 0, y: 0, w, h }, dt, pal, life);
    }
    if (opts.onFrame && (tick++ & 3) === 0) opts.onFrame(handle);
    if (!reduce && visible) raf = requestAnimationFrame(frame);
  }
  resize();
  new ResizeObserver(() => {
    resize();
    if (reduce) frame(performance.now());
  }).observe(canvas);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    cancelAnimationFrame(raf);
    if (visible && !reduce) {
      last = performance.now();
      raf = requestAnimationFrame(frame);
    }
  }).observe(canvas);
  new MutationObserver(() => {
    pal = palette();
    if (reduce) frame(performance.now());
  }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  if (reduce) frame(performance.now());
  else raf = requestAnimationFrame(frame);
  return handle;
}
