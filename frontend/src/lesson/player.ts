// SPDX-License-Identifier: AGPL-3.0-only
// Lesson player: presents a lesson page by page. The same bundle runs inside the app
// (/lesson.html?id=...) and as the downloaded single-file lesson, offline: circuits and
// optics stay live (their solvers run in the browser), mechanics shows its capture.
import "./player.css";
import { parseLesson, type Lesson, type LessonPage } from "./model";
import { lessonStore } from "./store";
import { setLanguage, format } from "../shell/language";
import { solve, supported } from "../domains/circuit/solver/mna";
import { Renderer } from "../domains/circuit/overlay/renderer";
import { createAppState } from "../domains/circuit/ui/state";
import { mountCircuitExplore, inputRange } from "../domains/circuit/ui/explore";
import type { Netlist } from "../domains/circuit/types";
import { mountExploreGraph, type ExploreGraph } from "../../public/shared/explore-graph.js";
import { parseProject, restoreEngine } from "../domains/mechanics/project";
import { MechanicsRenderer, type RenderOptions } from "../domains/mechanics/renderer";
import { sample } from "../domains/mechanics/sampling";
import { PhysicsInteractionController } from "../domains/mechanics/interaction";
import { SimulationClock } from "../shared/sim/clock";
import { drawGraphs } from "../shared/sim/graphs";
import { solveImaging, traceRefraction, IMAGING } from "../../public/optics/aug/physics.js";
import { lensMirrorSteps, refractionSteps, renderSteps, num } from "../../public/optics/aug/formulas.js";

const $ = <T extends HTMLElement = HTMLElement>(sel: string, root: ParentNode = document) =>
  root.querySelector<T>(sel)!;
const h = <K extends keyof HTMLElementTagNameMap>(tag: K, cls = "", html = "") => {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (html) el.innerHTML = html;
  return el;
};
const esc = (s: string) =>
  s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
/** Notes: plain text with **bold** and blank-line paragraphs. Nothing else is HTML. */
const prose = (s: string) =>
  s
    .trim()
    .split(/\n{2,}/)
    .map((p) => `<p>${esc(p).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/\n/g, "<br>")}</p>`)
    .join("");

const DOMAIN = { circuit: "Electric circuit", optics: "Ray optics", mechanics: "Mechanics" } as const;

interface Live {
  stop(): void;
}

// ------------------------------------------------------------------ loading
async function loadLesson(): Promise<Lesson | null> {
  const inline = document.getElementById("lesson-data");
  if (inline?.textContent?.trim()) return parseLesson(JSON.parse(inline.textContent));
  const id = new URLSearchParams(location.search).get("id");
  if (!id) return null;
  const saved = await lessonStore.get(id).catch(() => undefined);
  return saved ? parseLesson(saved) : null;
}

// ------------------------------------------------------------------ circuit
function circuitStage(page: LessonPage, stage: HTMLElement, side: HTMLElement): Live | null {
  const doc = page.document as { kind?: string; net?: Netlist } | null;
  if (doc?.kind !== "circuit" || !doc.net) return null;
  const app = createAppState();
  app.net = structuredClone(doc.net);
  app.solution = solve(app.net);
  const canvas = h("canvas", "circuit-canvas");
  canvas.setAttribute("aria-label", `${page.title}: live circuit`);
  stage.append(canvas);
  const renderer = new Renderer(canvas);
  renderer.setImage(app.net.image.path);

  const controls = h("div", "controls");
  const table = h("table", "readouts");
  const graphBox = h("div", "graph-box");
  side.append(h("h3", "", "Change the circuit"), controls, h("h3", "", "Readouts"), table, h("h3", "", "Explore"), graphBox);

  const valued = app.net.components.filter(
    (c) => !c.disabled && Number.isFinite(c.value.number) && supported.has(c.type) && !["switch", "ammeter", "voltmeter", "galvanometer"].includes(c.type),
  );
  const inputs = new Map<string, HTMLInputElement>();
  for (const c of valued) {
    const v = c.value.number || 0;
    const { min, max } = inputRange(v);
    const unit = c.value.unit === "ohm" ? "Ω" : c.value.unit;
    const row = h("label", "control");
    const out = h("output");
    const input = h("input") as HTMLInputElement;
    Object.assign(input, { type: "range", min: String(min), max: String(max), step: "any", value: String(v) });
    input.setAttribute("aria-label", `${c.id} ${unit}`);
    const show = () => (out.textContent = format(c.value.number || 0, unit));
    input.oninput = () => set(c.id, input.valueAsNumber);
    row.append(h("span", "name", esc(c.id)), out, input);
    controls.append(row);
    inputs.set(c.id, input);
    show();
    (input as unknown as { show: () => void }).show = show;
  }
  let graph: ExploreGraph | undefined;
  const readouts = () => {
    table.innerHTML =
      `<tr><th></th><th>V</th><th>I</th><th>P</th></tr>` +
      app.net.components
        .filter((c) => app.solution.components[c.id] && supported.has(c.type))
        .map((c) => {
          const r = app.solution.components[c.id];
          return `<tr><td>${esc(c.id)}</td><td>${esc(format(r.v_drop, "V"))}</td><td>${esc(format(Math.abs(r.current), "A"))}</td><td>${esc(format(Math.abs(r.power), "W"))}</td></tr>`;
        })
        .join("");
  };
  function set(id: string, value: number) {
    const c = app.net.components.find((c) => c.id === id);
    if (!c || !Number.isFinite(value)) return;
    c.value.number = value;
    app.solution = solve(app.net);
    const input = inputs.get(id);
    if (input) {
      if (document.activeElement !== input) input.value = String(value);
      (input as unknown as { show: () => void }).show();
    }
    readouts();
    graph?.refresh();
  }
  readouts();
  graph = mountCircuitExplore(graphBox, app, set);
  if (page.graph) graph.select(page.graph.input, page.graph.output);
  let raf = 0;
  const loop = (now: number) => {
    renderer.render(app.net, app.solution, now);
    raf = requestAnimationFrame(loop);
  };
  raf = requestAnimationFrame(loop);
  return { stop: () => cancelAnimationFrame(raf) };
}

// ------------------------------------------------------------------ mechanics
/** The printed figure itself moves: the same engine as the app, from the saved project. */
function mechanicsStage(page: LessonPage, stage: HTMLElement, side: HTMLElement): Live | null {
  let p;
  try {
    p = parseProject(page.document);
  } catch {
    return null;
  }
  const project = p;
  let engine = restoreEngine({
    scene: project.scene,
    overrides: project.parameter_overrides,
    unlocked: project.unlocked_geometry,
    recognition: project.recognition_scene,
  });
  if (!engine.trajectory.supported || !engine.trajectory.states.length) return null;

  const canvas = h("canvas", "mech-canvas") as HTMLCanvasElement;
  canvas.setAttribute("aria-label", `${page.title}: live motion`);
  stage.append(canvas);
  const bar = h("div", "mech-bar");
  const play = h("button", "primary", "▶ Play") as HTMLButtonElement;
  const reset = h("button", "", "↺ Reset") as HTMLButtonElement;
  const scrub = h("input") as HTMLInputElement;
  Object.assign(scrub, { type: "range", min: "0", step: "any", value: "0" });
  scrub.setAttribute("aria-label", "Time");
  const clockOut = h("output", "mech-time");
  const speed = h("select") as HTMLSelectElement;
  speed.setAttribute("aria-label", "Speed");
  for (const n of [0.25, 0.5, 1, 2]) speed.add(new Option(`${n}×`, String(n), false, n === 1));
  bar.append(play, reset, scrub, clockOut, speed);
  stage.append(bar);

  const controls = h("div", "controls");
  const table = h("table", "readouts");
  const energy = h("canvas", "mech-graph") as HTMLCanvasElement;
  energy.width = 960;
  energy.height = 240;
  side.append(h("h3", "", "Change the set-up"), controls, h("h3", "", "Readouts"), table, h("h3", "", "Graphs"), energy);

  const clock = new SimulationClock(engine.trajectory.duration);
  const options: RenderOptions = { forces: true, components: false, trail: true, original: false, marker: false, handles: false };
  let renderer: MechanicsRenderer | null = null;
  let raf = 0;
  let stopped = false;

  const unitText = (u: string) => u.replace("^2", "²").replace("^3", "³").replace(/^deg$/, "°").replace(/^1\/s$/, "s⁻¹");
  const fmt = (v: number, unit: string) => {
    const n = Math.abs(v) >= 100 ? v.toFixed(0) : String(Number(v.toFixed(Math.abs(v) >= 10 ? 1 : 2)));
    const u = unitText(unit);
    return u === "°" ? `${n}°` : `${n} ${u}`;
  };
  const draw = () => {
    if (!renderer) return;
    const run = engine.trajectory;
    const time = clock.displayTime;
    const st = sample(run, time);
    renderer.render(canvas, engine.solverParameters(), st, run, options);
    scrub.max = String(run.duration);
    scrub.value = String(time);
    clockOut.value = `${time.toFixed(2)} s`;
    play.textContent = clock.playing ? "❚❚ Pause" : "▶ Play";
    const id = engine.document.bodies[0]?.id;
    const v = id ? st.velocities[id] : undefined;
    const rows: [string, string][] = [["time", fmt(time, "s")]];
    if (v) rows.push(["speed", fmt(Math.hypot(v.x, v.y), "m/s")]);
    if (st.scalars.angle_deg !== undefined) rows.push(["angle", fmt(st.scalars.angle_deg, "°")]);
    rows.push(["kinetic energy", fmt(st.kinetic, "J")], ["potential energy", fmt(st.potential, "J")], ["total energy", fmt(st.kinetic + st.potential, "J")]);
    table.innerHTML = rows.map(([k, val]) => `<tr><th>${k}</th><td>${val}</td></tr>`).join("");
    if (id) {
      const axis = engine.document.params.vertical?.number === 1 || engine.document.archetype === "atwood" ? "y" : "x";
      drawGraphs(
        energy,
        run.times,
        [
          { label: `${axis} position`, unit: "m", values: run.states.map((s) => s.positions[id][axis]), color: "#165f9e", dash: [] },
          { label: `${axis} velocity`, unit: "m/s", values: run.states.map((s) => s.velocities[id][axis]), color: "#005b42", dash: [5, 3] },
          { label: "total energy", unit: "J", values: run.states.map((s) => s.kinetic + s.potential), color: "#6b318c", dash: [2, 3] },
        ],
        time,
        undefined,
        "ui-monospace, Consolas, monospace",
        { live: true, columns: true },
      );
    }
  };
  const loop = (ms: number) => {
    if (stopped) return;
    clock.tick(ms);
    draw();
    raf = clock.playing ? requestAnimationFrame(loop) : 0;
  };
  const kick = () => {
    if (!raf && !stopped) raf = requestAnimationFrame(loop);
  };
  const resolved = () => {
    clock.duration = engine.trajectory.duration;
    clock.seek(0);
    renderer?.fitTrajectory(engine.trajectory, engine.solverParameters());
  };
  play.onclick = () => {
    if (clock.playing) clock.pause();
    else clock.play();
    draw();
    kick();
  };
  reset.onclick = () => {
    clock.reset();
    draw();
  };
  scrub.oninput = () => {
    clock.pause();
    clock.seek(Number(scrub.value));
    draw();
  };
  speed.onchange = () => clock.setSpeed(Number(speed.value));

  // Drag the bodies as in the lab: grabbing pauses, release replays from the new state.
  const native = (ev: PointerEvent): [number, number] => {
    const r = canvas.getBoundingClientRect(),
      dpr = renderer?.dpr ?? 1,
      pad = renderer?.padding ?? { left: 0, top: 0 };
    return [((ev.clientX - r.left) * canvas.width) / dpr / r.width - pad.left, ((ev.clientY - r.top) * canvas.height) / dpr / r.height - pad.top];
  };
  let selected = "";
  const interaction = new PhysicsInteractionController({
    canvas,
    viewport: stage,
    engine: () => engine,
    enabled: () => !!renderer && !stopped,
    point: native,
    radius: () => (22 * canvas.width) / (renderer?.dpr ?? 1) / (canvas.getBoundingClientRect().width || 1),
    time: () => clock.displayTime,
    pause: () => clock.reset(),
    playing: () => clock.playing,
    resume: () => {
      if (!engine.trajectory.supported) return;
      clock.duration = engine.trajectory.duration;
      clock.reset();
      clock.play();
      kick();
    },
    throwOnRelease: () => true,
    reducedMotion: () => matchMedia("(prefers-reduced-motion: reduce)").matches,
    selected: () => selected,
    select: (id) => (selected = id),
    snapshot: () => ({
      scene: structuredClone(engine.original),
      recognition: structuredClone(engine.recognition),
      overrides: { ...engine.params },
      unlocked: [...engine.unlocked],
    }),
    restore: (state) => {
      engine = restoreEngine(state);
      resolved();
      draw();
    },
    preview: () => {
      if (renderer && engine.trajectory.supported) {
        const padding = renderer.padding;
        renderer.fitTrajectory(engine.trajectory, engine.params);
        renderer.padding = padding;
      }
      draw();
    },
    commit: () => {
      clock.duration = engine.trajectory.duration;
      syncSliders();
      draw();
      kick();
    },
    error: () => draw(),
  });
  canvas.style.touchAction = "none";
  canvas.addEventListener("pointerdown", (ev) => interaction.down(ev));
  canvas.addEventListener("pointermove", (ev) => interaction.move(ev));
  canvas.addEventListener("pointerup", (ev) => interaction.up(ev));
  canvas.addEventListener("pointercancel", () => interaction.cancel());
  canvas.addEventListener("lostpointercapture", () => interaction.cancel());
  const sliderInputs = new Map<string, HTMLInputElement>();
  const syncSliders = () => {
    for (const row of engine.rows()) {
      const input = sliderInputs.get(row.id);
      if (input && row.value !== null) {
        input.value = String(row.value);
        input.dispatchEvent(new Event("show"));
      }
    }
  };

  // Sliders for the values students can sensibly vary: physics values, not geometry.
  for (const row of engine.rows()) {
    if (row.locked || row.value === null || !Number.isFinite(row.min) || !Number.isFinite(row.max) || row.max <= row.min) continue;
    const label = h("label", "control");
    const out = h("output");
    const input = h("input") as HTMLInputElement;
    Object.assign(input, { type: "range", min: String(row.min), max: String(row.max), step: String(row.step || "any"), value: String(row.value) });
    const show = () => (out.value = fmt(Number(input.value), row.unit));
    show();
    sliderInputs.set(row.id, input);
    input.addEventListener("show", show);
    input.oninput = () => {
      show();
      const playing = clock.playing;
      try {
        engine.set(row.id, Number(input.value));
        if (engine.preview) engine.complete();
      } catch {
        return;
      }
      resolved();
      if (playing) clock.play();
      draw();
      kick();
    };
    label.append(h("span", "", esc(row.label)), input, out);
    controls.append(label);
  }
  if (!controls.childElementCount) controls.append(h("p", "note", "This figure has no adjustable values."));

  void MechanicsRenderer.load(engine.document, project.source_image, engine.recognition)
    .then((r) => {
      if (stopped) return;
      renderer = r;
      if (engine.trajectory.states.length) r.renderFrame0Check(engine.trajectory.states[0]);
      r.fitTrajectory(engine.trajectory, engine.solverParameters());
      draw();
      // A short first run shows that it moves; students then replay and change it.
      if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
        clock.play();
        kick();
      }
    })
    .catch(() => {
      stage.replaceChildren(h("p", "note", "This figure could not be drawn in this browser."));
    });

  return {
    stop() {
      stopped = true;
      cancelAnimationFrame(raf);
      clock.pause();
    },
  };
}

// ------------------------------------------------------------------ optics
interface OpticsDoc {
  kind: "optics";
  e: Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  bounds: { minX: number; minY: number; maxX: number; maxY: number };
  scale: { px: number; unit: string };
  convention: string;
  W: number;
  H: number;
}

function opticsStage(page: LessonPage, stage: HTMLElement, side: HTMLElement): Live | null {
  const doc = page.document as OpticsDoc | null;
  if (doc?.kind !== "optics" || !doc.e) return null;
  const e = structuredClone(doc.e);
  const imaging = IMAGING.has(e.kind);
  const px = doc.scale?.px || 1,
    unit = doc.scale?.unit || "px";
  const canvas = h("canvas", "optics-canvas");
  canvas.setAttribute("aria-label", `${page.title}: live ray diagram`);
  stage.append(canvas);
  const controls = h("div", "controls");
  const steps = h("div", "steps");
  const graphBox = h("div", "graph-box");
  side.append(h("h3", "", "Change the figure"), controls, h("h3", "", "Worked solution"), steps, h("h3", "", "Explore"), graphBox);

  type Slider = { id: string; label: string; unit: string; min: number; max: number; get(): number; set(v: number): void };
  const sliders: Slider[] = [];
  if (imaging) {
    const side0 = e.object_arrow.x <= e.x ? 1 : -1;
    const room = Math.max(Math.abs(e.x - e.object_arrow.x) * 2.2, 60);
    sliders.push({
      id: "u", label: "Object distance u", unit, min: 8 / px, max: room / px,
      get: () => Math.abs(e.x - e.object_arrow.x) / px,
      set: (v) => (e.object_arrow.x = e.x - side0 * Math.max(8, v * px)),
    });
    const h0 = e.object_arrow.height;
    sliders.push({
      id: "h", label: "Object height h", unit, min: 10 / px, max: (Math.abs(h0) * 2.5) / px,
      get: () => Math.abs(e.object_arrow.height) / px,
      set: (v) => (e.object_arrow.height = (Math.sign(h0) || -1) * Math.max(10, v * px)),
    });
    if (e.kind !== "plane_mirror")
      sliders.push({
        id: "f", label: "Focal length f", unit, min: 10 / px, max: (e.focal * 3) / px,
        get: () => e.focal / px,
        set: (v) => (e.focal = Math.max(10, v * px)),
      });
  } else {
    sliders.push(
      { id: "n1", label: "Index n₁", unit: "", min: 1, max: 2.5, get: () => e.n1, set: (v) => (e.n1 = v) },
      { id: "n2", label: "Index n₂", unit: "", min: 1, max: 2.5, get: () => e.n2, set: (v) => (e.n2 = v) },
    );
  }
  const fmt = (v: number, u: string) => (!Number.isFinite(v) ? "—" : u === "°" ? `${num(v, 1)}°` : u ? `${num(v, 1)} ${u}` : num(v, 2));
  const rows = sliders.map((s) => {
    const row = h("label", "control");
    const out = h("output");
    const input = h("input") as HTMLInputElement;
    Object.assign(input, { type: "range", min: String(s.min), max: String(s.max), step: "any", value: String(s.get()) });
    input.oninput = () => {
      s.set(input.valueAsNumber);
      update();
    };
    row.append(h("span", "name", esc(s.label)), out, input);
    controls.append(row);
    return { s, out, input };
  });
  const values = () => {
    if (imaging) {
      const sol = solveImaging(e, doc.bounds);
      if (!sol) return {};
      const v = lensMirrorSteps(sol, { convention: doc.convention, scale: px, unit }).values;
      return sol.atInfinity ? { u: v.u } : v;
    }
    const tr = traceRefraction(e, doc.bounds);
    return tr ? refractionSteps(tr, e, { scale: px, unit }).values : {};
  };
  const OUT: Record<string, [string, string]> = {
    v: ["Image distance v", unit], m: ["Magnification m", ""], hp: ["Image height h′", unit],
    r: ["Angle of refraction r", "°"], deviation: ["Deviation δ", "°"], shift: ["Lateral shift d", unit], e: ["Emergent angle e", "°"],
  };
  const graph = mountExploreGraph(graphBox, {
    inputs: () => sliders.map((s) => ({ id: s.id, label: s.label, unit: s.unit, min: s.min, max: s.max, value: s.get() })),
    outputs: () => {
      const now = values();
      return Object.entries(OUT)
        .filter(([k]) => k in now || (k === "v" && imaging && e.kind !== "plane_mirror"))
        .map(([id, [label, u]]) => ({ id, label, unit: u }));
    },
    evaluate(id, x) {
      const s = sliders.find((s) => s.id === id);
      if (!s) return undefined;
      const saved = { oa: e.object_arrow && { ...e.object_arrow }, f: e.focal, n1: e.n1, n2: e.n2 };
      try {
        s.set(x);
        return values();
      } finally {
        if (saved.oa) e.object_arrow = saved.oa;
        e.focal = saved.f;
        e.n1 = saved.n1;
        e.n2 = saved.n2;
      }
    },
    seek(id, x) {
      sliders.find((s) => s.id === id)?.set(x);
      update(false);
    },
    defaults: () => (imaging ? { input: "u", output: e.kind === "plane_mirror" ? "m" : "v" } : { input: "n2", output: "r" }),
    format: fmt,
  });
  if (page.graph) graph.select(page.graph.input, page.graph.output);

  function draw() {
    const ctx = canvas.getContext("2d")!;
    const w = canvas.clientWidth || 600,
      hgt = Math.round((w * doc!.H) / doc!.W);
    const dpr = devicePixelRatio || 1;
    canvas.style.height = hgt + "px";
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(hgt * dpr);
    const k = (w / doc!.W) * dpr;
    ctx.setTransform(k, 0, 0, k, 0, 0);
    ctx.fillStyle = "#fffdf8";
    ctx.fillRect(0, 0, doc!.W, doc!.H);
    const lw = Math.max(1.2, doc!.W / 500);
    const line = (pts: { x: number; y: number }[], color: string, width = lw, dash: number[] = []) => {
      ctx.strokeStyle = color;
      ctx.lineWidth = width;
      ctx.setLineDash(dash.map((d) => d * lw));
      ctx.beginPath();
      pts.forEach((p, i) => (i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y)));
      ctx.stroke();
      ctx.setLineDash([]);
    };
    const arrow = (base: { x: number; y: number }, tip: { x: number; y: number }, color: string, dash: number[] = []) => {
      line([base, tip], color, lw * 2.2, dash);
      const a = Math.atan2(tip.y - base.y, tip.x - base.x),
        s = lw * 7;
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.moveTo(tip.x, tip.y);
      ctx.lineTo(tip.x - s * Math.cos(a - 0.4), tip.y - s * Math.sin(a - 0.4));
      ctx.lineTo(tip.x - s * Math.cos(a + 0.4), tip.y - s * Math.sin(a + 0.4));
      ctx.fill();
    };
    ctx.font = `${Math.round(lw * 9)}px system-ui, sans-serif`;
    if (imaging) {
      const sol = solveImaging(e, { minX: 0, minY: 0, maxX: doc!.W, maxY: doc!.H });
      const slope = e.slope || 0;
      line([{ x: 0, y: e.y - slope * e.x }, { x: doc!.W, y: e.y + slope * (doc!.W - e.x) }], "#9aa3ad", lw, [4, 3]);
      // element: a tall stroke with the lens or mirror shape suggested at its ends
      // tall enough that every ray meets the lens or mirror inside its rim
      let half = doc!.H * 0.36;
      for (const r of sol?.rays || []) for (const p of r.points) if (Math.abs(p.x - e.x) < 3) half = Math.max(half, Math.abs(p.y - e.y) + lw * 8);
      line([{ x: e.x, y: e.y - half }, { x: e.x, y: e.y + half }], "#3a6ea5", lw * 3);
      ctx.fillStyle = "#102b44";
      ctx.textAlign = "center";
      ctx.fillText(e.kind.replace(/_/g, " "), e.x, e.y - half - lw * 4);
      if (sol) {
        for (const f of sol.foci || []) {
          ctx.fillStyle = "#102b44";
          ctx.beginPath();
          ctx.arc(f.point.x, f.point.y, lw * 2.2, 0, Math.PI * 2);
          ctx.fill();
          ctx.fillText(f.label, f.point.x, f.point.y + lw * 12);
        }
        for (const r of sol.rays || []) line(r.points, "#db6839", lw * 1.4, r.dashed ? [5, 4] : []);
        arrow(sol.object.base, sol.object.tip, "#102b44");
        if (sol.image) arrow(sol.image.base, sol.image.tip, "#318c92", sol.isReal ? [] : [5, 4]);
      }
    } else {
      const tr = traceRefraction(e, { minX: 0, minY: 0, maxX: doc!.W, maxY: doc!.H });
      if (e.vertices) line([...e.vertices, e.vertices[0]], "#3a6ea5", lw * 2);
      for (const s of tr?.segments || []) line([s.a, s.b], s.inside ? "#318c92" : "#db6839", lw * 1.6);
      for (const ev of tr?.events || []) {
        const n = ev.normal,
          L = doc!.H * 0.18;
        line([{ x: ev.point.x - n.x * L, y: ev.point.y - n.y * L }, { x: ev.point.x + n.x * L, y: ev.point.y + n.y * L }], "#9aa3ad", lw, [3, 3]);
      }
    }
  }
  function update(syncInputs = true) {
    for (const { s, out, input } of rows) {
      if (syncInputs || document.activeElement !== input) input.value = String(s.get());
      out.textContent = fmt(s.get(), s.unit);
    }
    try {
      if (imaging) {
        const sol = solveImaging(e, doc!.bounds);
        steps.innerHTML = sol ? renderSteps(lensMirrorSteps(sol, { convention: doc!.convention, scale: px, unit })) : "";
      } else {
        const tr = traceRefraction(e, doc!.bounds);
        steps.innerHTML = tr ? renderSteps(refractionSteps(tr, e, { scale: px, unit })) : "";
      }
    } catch {
      steps.textContent = "";
    }
    draw();
    graph.refresh();
  }
  // Drag on the figure as in the lab: the object arrow (its foot moves it, its tip
  // changes its height) or the lens/mirror itself.
  if (imaging) {
    const toDoc = (ev: PointerEvent) => {
      const r = canvas.getBoundingClientRect();
      const k = doc.W / (r.width || 1);
      return { x: (ev.clientX - r.left) * k, y: (ev.clientY - r.top) * k, k };
    };
    let grab: "tip" | "object" | "element" | null = null;
    const pick = (p: { x: number; y: number; k: number }) => {
      const oa = e.object_arrow;
      const near = 18 * p.k;
      const tipY = e.y + oa.height;
      if (Math.hypot(p.x - oa.x, p.y - tipY) < near) return "tip";
      if (Math.abs(p.x - oa.x) < near && (p.y - e.y) * (p.y - tipY) <= near * near) return "object";
      if (Math.abs(p.x - e.x) < near && Math.abs(p.y - e.y) < doc.H * 0.36) return "element";
      return null;
    };
    canvas.style.touchAction = "none";
    canvas.addEventListener("pointermove", (ev) => {
      const p = toDoc(ev);
      if (!grab) {
        const g = pick(p);
        canvas.style.cursor = g === "tip" ? "ns-resize" : g ? "ew-resize" : "";
        return;
      }
      if (grab === "tip") {
        const hgt = p.y - e.y;
        if (Math.abs(hgt) > 6) e.object_arrow.height = hgt;
      } else if (grab === "object") {
        if (Math.abs(p.x - e.x) > 8) e.object_arrow.x = Math.min(doc.W - 4, Math.max(4, p.x));
      } else {
        const x = Math.min(doc.W - 4, Math.max(4, p.x));
        if (Math.abs(x - e.object_arrow.x) > 8) e.x = x;
      }
      update();
    });
    canvas.addEventListener("pointerdown", (ev) => {
      grab = pick(toDoc(ev));
      if (grab) canvas.setPointerCapture(ev.pointerId);
    });
    const release = () => (grab = null);
    canvas.addEventListener("pointerup", release);
    canvas.addEventListener("pointercancel", release);
  }
  const resize = new ResizeObserver(() => draw());
  resize.observe(canvas);
  update();
  return { stop: () => resize.disconnect() };
}

// ------------------------------------------------------------------ static page
function staticStage(page: LessonPage, stage: HTMLElement, side: HTMLElement, lesson: Lesson) {
  if (page.snapshot) {
    const img = h("img", "snapshot") as HTMLImageElement;
    img.src = page.snapshot;
    img.alt = page.title;
    stage.append(img);
  }
  if (page.readouts.length) {
    side.append(h("h3", "", "Readouts"));
    const ul = h("ul", "readout-list");
    for (const r of page.readouts) ul.append(h("li", "", esc(r)));
    side.append(ul);
  }
  const live = /^https?:/.test(lesson.origin) && !/localhost|127\.0\.0\.1/.test(lesson.origin) ? lesson.origin : "";
  side.append(
    h(
      "p",
      "note",
      `The motion of this figure runs in the Living Physics app${live ? `: <a href="${esc(live)}" target="_blank" rel="noopener">open it there</a>` : ""}.`,
    ),
  );
}

// ------------------------------------------------------------------ activities
/** A short, concrete task for each figure, so a page always asks the student to do
 * something with the simulation, even when the teacher wrote no notes. */
function tryThis(page: LessonPage): string[] {
  const doc = page.document as {
    scene?: { archetype?: string };
    e?: { kind?: string };
  } | null;
  if (page.domain === "mechanics") {
    const kind = doc?.scene?.archetype ?? "";
    const tasks: Record<string, string[]> = {
      pendulum: [
        "Press **Play** and time one full swing.",
        "Make the pendulum longer. Does it swing faster or slower?",
        "Double the mass. Does the swing time change? Why?",
        "On the graph, find where the speed is greatest. Where is the bob then?",
      ],
      projectile: [
        "Press **Play** and watch the path.",
        "Change the launch angle. Which angle sends it farthest?",
        "Increase the launch speed. How much higher does it go?",
        "On the graph, what is the vertical velocity at the top of the path?",
      ],
      incline_block: [
        "Press **Play**. Does the block slide?",
        "Make the slope steeper. At what angle does it start to slide?",
        "Change the friction. What happens to the acceleration?",
        "Which force arrow pulls the block down the slope?",
      ],
      spring_mass: [
        "Press **Play** and time one oscillation.",
        "Make the spring stiffer. Faster or slower?",
        "Increase the mass. What happens to the period?",
        "On the energy graph, when is all the energy stored in the spring?",
      ],
      collision_1d: [
        "Press **Play** and watch the collision.",
        "Change one mass. Which body moves faster afterwards?",
        "Compare the total momentum before and after.",
        "Is the kinetic energy the same after the collision?",
      ],
    };
    const pulley = [
      "Press **Play**. Which way does the system move?",
      "Make the masses equal. What happens now?",
      "Change one mass. How does the acceleration change?",
      "Is the rope tension more or less than the hanging weight?",
    ];
    return (
      tasks[kind] ??
      (/pulley|atwood/.test(kind)
        ? pulley
        : [
            "Press **Play** and describe the motion in one sentence.",
            "Change one value at a time. Which one changes the motion most?",
            "Look at the graph. What stays constant?",
          ])
    );
  }
  if (page.domain === "optics") {
    const kind = doc?.e?.kind ?? "";
    const part = kind.includes("mirror") ? "mirror" : "lens";
    if (kind === "plane_mirror")
      return [
        "Move the object. How far behind the mirror is the image?",
        "Is the image ever larger or smaller than the object?",
        "Is the image real or virtual? How can you tell from the rays?",
      ];
    if (IMAGING.has(kind))
      return [
        `Move the object closer to the ${part}. When does the image turn upside down?`,
        "Find the object position where the image is the same size as the object.",
        `Where must the object be for the image to be virtual (behind the ${part})?`,
        "Use the graph: what happens to the image distance as the object nears the focus?",
      ];
    return [
      "Increase the second refractive index. Does the ray bend towards or away from the normal?",
      "Find the angle at which the ray no longer leaves the denser medium.",
      "Check Snell's law with the numbers shown.",
    ];
  }
  return [
    "Move a slider and watch the current in each part.",
    "Which component uses the most power? Check the readouts.",
    "If one resistance doubles, does the total current halve?",
    "Use the Explore graph to see how one value depends on another.",
  ];
}

// ------------------------------------------------------------------ pages
function pageView(lesson: Lesson, page: LessonPage, index: number) {
  const el = h("article", "page");
  el.dataset.domain = page.domain;
  el.innerHTML = `<header class="page-head"><span class="eyebrow">${index + 1} / ${lesson.pages.length} · ${DOMAIN[page.domain]}</span><h2>${esc(page.title)}</h2></header>`;
  const grid = h("div", "page-grid");
  const left = h("div", "left");
  const stage = h("div", "stage");
  const shot = h("img", "print-shot") as HTMLImageElement;
  shot.src = page.snapshot;
  shot.alt = "";
  left.append(stage, shot);
  const right = h("div", "right");
  if (page.notes.trim()) right.append(h("div", "notes", prose(page.notes)));
  const tasks = tryThis(page);
  if (tasks.length) {
    const box = h("section", "try");
    box.innerHTML = `<h3>Try this</h3><ol>${tasks.map((t) => `<li>${prose(t).replace(/^<p>|<\/p>$/g, "")}</li>`).join("")}</ol>`;
    right.append(box);
  }
  const sim = h("div", "sim-side");
  grid.append(left, right);
  el.append(grid);

  let live: Live | null = null;
  const start = () => {
    if (live || stage.dataset.started) return;
    stage.dataset.started = "1";
    live =
      (page.domain === "circuit" && circuitStage(page, stage, sim)) ||
      (page.domain === "optics" && opticsStage(page, stage, sim)) ||
      (page.domain === "mechanics" && mechanicsStage(page, stage, sim)) ||
      null;
    if (!live) staticStage(page, stage, sim, lesson);
  };

  if (page.question?.prompt)
    right.append(h("div", "notes", prose(page.question.prompt + (page.question.answer ? "\n\n" + page.question.answer : ""))));
  right.append(sim);
  return { el, start, stop: () => live?.stop(), locked: () => false };
}

// ------------------------------------------------------------------ app
async function main() {
  const root = $("#player");
  let lesson: Lesson | null = null;
  try {
    lesson = await loadLesson();
  } catch {
    lesson = null;
  }
  if (!lesson || !lesson.pages.length) {
    root.innerHTML = `<div class="empty"><h1>No lesson here</h1><p>Open a lesson from the Living Physics page explorer, or open a downloaded lesson file.</p></div>`;
    return;
  }
  setLanguage(lesson.lang);
  document.title = `${lesson.title} · Living Physics lesson`;
  const print = new URLSearchParams(location.search).has("print");
  root.innerHTML = `<header class="bar"><div class="brand"><b>${esc(lesson.title)}</b>${lesson.author ? `<span>${esc(lesson.author)}</span>` : ""}</div><nav class="nav"><button class="prev" aria-label="Previous page">←</button><span class="count"></span><button class="next" aria-label="Next page">→</button><button class="print">Print / PDF</button></nav></header><main class="pages"></main><footer class="foot">Made with Living Physics · runs offline in any browser</footer>`;
  const pagesEl = $(".pages", root);
  const views = lesson.pages.map((p, i) => pageView(lesson!, p, i));
  views.forEach((v) => pagesEl.append(v.el));
  let current = 0;
  const show = (i: number) => {
    current = Math.max(0, Math.min(views.length - 1, i));
    views.forEach((v, k) => (v.el.hidden = k !== current));
    $(".count", root).textContent = `${current + 1} / ${views.length}`;
    ($(".prev", root) as HTMLButtonElement).disabled = current === 0;
    ($(".next", root) as HTMLButtonElement).disabled = current === views.length - 1;
    if (!views[current].locked()) views[current].start();
    history.replaceState(null, "", `#${current + 1}`);
    scrollTo({ top: 0 });
  };
  $(".prev", root).onclick = () => show(current - 1);
  $(".next", root).onclick = () => show(current + 1);
  $(".print", root).onclick = () => window.print();
  document.addEventListener("keydown", (e) => {
    if ((e.target as HTMLElement).closest("input, textarea, select")) return;
    if (e.key === "ArrowRight" || e.key === "PageDown") show(current + 1);
    if (e.key === "ArrowLeft" || e.key === "PageUp") show(current - 1);
  });
  // Printing shows every page (with its captured figure) whatever page is open.
  addEventListener("beforeprint", () => document.documentElement.classList.add("printing"));
  addEventListener("afterprint", () => document.documentElement.classList.remove("printing"));
  show(Number(location.hash.slice(1)) - 1 || 0);
  if (print) {
    await Promise.all([...document.images].map((img) => img.decode().catch(() => undefined)));
    setTimeout(() => window.print(), 300);
  }
}
void main();
