// SPDX-License-Identifier: AGPL-3.0-only
import "../../public/shared/theme.css";
import "./style.css";
import "./home.css";
import { mountTopbar, brandMark } from "../../public/shared/topbar.js";
import { mountMotion, type SceneKind } from "./motion";
import { icon } from "./icons";
import { Explorer } from "./explorer";
import { openPhoneModal } from "./phone-modal";
import { ERRORS, uploadDoc, type DocSummary } from "./api";
import { toast } from "./toast";
import { parseLesson } from "../lesson/model";
import { lessonStore } from "../lesson/store";

const SAMPLES: { file: string; title: string; domains: string[]; preview?: string }[] = [
  { file: "exercise-page.png", title: "Textbook page with three figures", domains: ["circuit", "optics", "mechanics"] },
  { file: "two-page-chapter.pdf", preview: "chapter-preview.png", title: "PDF chapter, two pages", domains: ["optics", "mechanics", "circuit"] },
  { file: "parallel-circuit.png", title: "Parallel resistor network", domains: ["circuit"] },
  { file: "concave-mirror.png", title: "Concave mirror: object beyond C", domains: ["optics"] },
  { file: "incline.png", title: "Rolling cylinder on an incline", domains: ["mechanics"] },
];

const LABS = [
  {
    id: "circuit",
    n: "01",
    href: "/lab.html",
    title: "Circuits",
    fig: "Series circuit",
    text: "Batteries, resistor networks and capacitors. Change a value and watch the current, every voltage and the worked solution follow.",
    tags: ["Ohm's law", "Series & parallel", "RC charging"],
  },
  {
    id: "optics",
    n: "02",
    href: "/optics/index.html",
    title: "Optics",
    fig: "Convex lens",
    text: "Lenses, mirrors and refraction. Drag the object and the image moves with it, traced by the principal rays.",
    tags: ["Lens formula", "Mirrors", "Snell's law"],
  },
  {
    id: "mechanics",
    n: "03",
    href: "/lab.html?domain=mechanics",
    title: "Mechanics",
    fig: "Simple pendulum",
    text: "Projectile motion, a block on an inclined plane and a simple pendulum. Play the motion, scrub through time and read its graphs as it moves.",
    tags: ["Projectile", "Inclined plane", "Pendulum"],
  },
] as const;

const STEPS = [
  ["Upload a page", "A photo from your phone, a scan or a PDF chapter. One page can hold several figures."],
  ["Every figure is found", "Circuits, lenses, mirrors, pendulums and inclines are picked out of the page together with their printed values."],
  ["It comes alive", "Each figure runs where it was printed. Drag it, change any value, and read the graph and the worked formula beside it."],
] as const;

// ------------------------------------------------------------------ markup
const app = document.getElementById("hub")!;
app.innerHTML = `
<a class="skip" href="#upload">Skip to upload</a>
<header data-home-nav></header>
<main class="home hm" id="home">
  <div class="hm-rules" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div>

  <section class="hm-hero">
    <div class="hm-hero-copy">
      <p class="hm-meta"><span>Vol. 01</span><span>Circuits · Optics · Mechanics</span></p>
      <h1 class="hm-title"><span class="hm-line">Your textbook,</span><span class="hm-line"><em>in motion.</em></span></h1>
      <p class="hm-lead">Upload a page, a PDF or a photo. Every circuit, lens and pendulum on it starts to move where it was printed, with its graph and its worked formula beside it.</p>
      <div class="hm-actions">
        <button class="hm-btn" data-choose>${icon.upload}<span>Upload a page</span></button>
        <a class="hm-btn ghost" href="#labs"><span>Open a lab</span><span aria-hidden="true">↘</span></a>
        <button class="hm-btn ghost" data-phone>${icon.qr}<span>Phone camera</span></button>
      </div>
    </div>
    <figure class="lp-window hm-sheet">
      <div class="lp-window-bar"><i></i><span>Page 42 · Exercise 3</span><button class="hm-flip" data-flip type="button" aria-pressed="false"><span data-state>Original</span></button></div>
      <canvas class="hm-page" aria-label="A textbook page whose three figures come to life"></canvas>
    </figure>
  </section>

  <section class="hm-stats" aria-label="Live values from the page above">
    <div style="--d:var(--lp-circuit)"><span class="hm-stat-k">Current through R₁</span><b data-live="circuit.I">—</b><span class="hm-stat-f">I = V / (R₁ + R₂)</span></div>
    <div style="--d:var(--lp-optics)"><span class="hm-stat-k">Image distance</span><b data-live="optics.v">—</b><span class="hm-stat-f">1/f = 1/v − 1/u</span></div>
    <div style="--d:var(--lp-mechanics)"><span class="hm-stat-k">Pendulum angle</span><b data-live="mechanics.θ">—</b><span class="hm-stat-f">θ″ = −(g/L) sin θ</span></div>
  </section>

  <section class="hm-section" id="labs">
    <header class="hm-head reveal">
      <p class="hm-kicker">§ 1 — The labs</p>
      <h2>Three labs. <em>One notebook.</em></h2>
    </header>
    <div class="hm-labs">
      ${LABS.map(
        (l) => `<a class="hm-lab lp-window reveal" href="${l.href}" style="--d:var(--lp-${l.id})">
          <span class="lp-window-bar"><i></i><span>Fig. ${l.n} — ${l.fig}</span><span>Live</span></span>
          <canvas class="hm-lab-canvas" data-scene="${l.id}" aria-hidden="true"></canvas>
          <span class="hm-lab-body">
            <span class="hm-lab-n">${l.n}</span>
            <strong class="hm-lab-title">${l.title}</strong>
            <span class="hm-lab-text">${l.text}</span>
            <span class="hm-tags">${l.tags.map((t) => `<span>${t}</span>`).join("")}</span>
            <span class="hm-open">Open the ${l.title.toLowerCase()} lab <span aria-hidden="true">→</span></span>
          </span>
        </a>`,
      ).join("")}
    </div>
  </section>

  <section class="hm-section hm-how" id="how">
    <div class="hm-how-steps">
      <header class="hm-head left">
        <p class="hm-kicker">§ 2 — How it works</p>
        <h2>From ink <em>to motion.</em></h2>
      </header>
      ${STEPS.map(
        ([t, d], i) => `<article class="hm-step" data-step="${i}">
          <span class="hm-step-n">${String.fromCharCode(97 + i)})</span>
          <h3>${t}</h3><p>${d}</p></article>`,
      ).join("")}
    </div>
    <div class="hm-how-stage">
      <figure class="lp-window">
        <div class="lp-window-bar"><i></i><span data-how-label>Step a) — the page</span><span>Living Physics</span></div>
        <div class="hm-how-canvas-wrap"><canvas class="hm-how-canvas" aria-hidden="true"></canvas><span class="hm-scan" aria-hidden="true"></span></div>
      </figure>
    </div>
  </section>

  <section class="hm-section hm-graph" id="graphs">
    <header class="hm-head reveal">
      <p class="hm-kicker">§ 3 — Graphs</p>
      <h2>Every motion leaves <em>a graph.</em></h2>
      <p>Change the length or the release angle and watch the period respond, in the motion and in the curve at once.</p>
    </header>
    <figure class="lp-window reveal" style="--d:var(--lp-mechanics)">
      <div class="lp-window-bar"><i></i><span>Fig. 04 — Pendulum and θ(t)</span><span>Drag the sliders</span></div>
      <div class="hm-graph-body">
        <canvas class="hm-graph-canvas" aria-label="A pendulum and its angle against time"></canvas>
        <div class="hm-graph-panel">
          <label><span>Length <i>L</i></span><output data-out="L">1.00 m</output><input type="range" min="0.3" max="2.5" step="0.05" value="1" data-param="L"></label>
          <label><span>Release angle <i>θ₀</i></span><output data-out="theta0">34°</output><input type="range" min="5" max="80" step="1" value="34" data-param="theta0"></label>
          <dl>
            <div><dt>Period</dt><dd data-g="T">—</dd></div>
            <div><dt>Angle</dt><dd data-g="θ">—</dd></div>
            <div><dt>Angular speed</dt><dd data-g="ω">—</dd></div>
          </dl>
          <p class="hm-formula">T ≈ 2π √(L / g)</p>
        </div>
      </div>
    </figure>
  </section>

  <section class="hm-section hm-lessons" id="lessons">
    <div class="hm-lessons-copy reveal">
      <p class="hm-kicker">§ 4 — For teachers</p>
      <h2>Teach it <em>live.</em><br>Carry it in one file.</h2>
      <p>Upload the page you teach from, write your own explanation beside each simulation, and download the lesson as a single HTML file. Open it on the classroom computer: the simulations still run, with no internet and nothing to install.</p>
      <ol class="hm-lesson-steps">
        <li><b>a)</b>Upload the page</li>
        <li><b>b)</b>Add each figure and write your notes</li>
        <li><b>c)</b>Download one file, present full screen</li>
      </ol>
      <div class="hm-actions">
        <button class="hm-btn" data-lesson>${icon.file}<span>Build a lesson</span></button>
        <label class="hm-btn ghost hm-file">${icon.play}<span>Open a lesson file</span><input type="file" accept=".html,.json,text/html,application/json" data-open-lesson></label>
      </div>
    </div>
    <div class="hm-lesson-mock lp-window reveal" aria-hidden="true">
      <div class="lp-window-bar"><i></i><span>convex-lens-lesson.html</span><span>Page 2 / 5</span></div>
      <div class="hm-mock-body">
        <canvas class="hm-mock-canvas" data-scene="optics"></canvas>
        <div class="hm-mock-note">
          <span class="hm-mock-k">Teacher's note</span>
          <b>Object beyond 2F</b>
          <span class="hm-type">Move the object toward F. The image grows and moves away from the lens. What happens exactly at F?</span>
          <span class="hm-mock-dots"><i></i><i class="on"></i><i></i><i></i><i></i></span>
        </div>
      </div>
    </div>
  </section>

  <section class="hm-section" id="samples">
    <header class="hm-head left reveal">
      <p class="hm-kicker">§ 5 — Try it now</p>
      <h2>Start from <em>a sample page.</em></h2>
    </header>
    <div class="hm-samples reveal">
      ${SAMPLES.map(
        (s, i) => `<button class="hm-sample" data-sample="${i}">
          <span class="hm-sample-img"><img src="/samples/${s.preview || s.file}" alt="" loading="lazy">${s.file.endsWith(".pdf") ? `<span class="hm-badge">PDF</span>` : ""}</span>
          <span class="hm-sample-meta"><span class="hm-sample-n">p. ${String(i + 1).padStart(2, "0")}</span><strong>${s.title}</strong><span class="domains-row">${s.domains
            .map((d) => `<i class="dot" style="--d:var(--lp-${d})" title="${d}"></i>`)
            .join("")}</span></span>
        </button>`,
      ).join("")}
    </div>
  </section>

  <section class="hm-section">
    <label class="drop hm-drop reveal" id="upload" tabindex="0" aria-label="Upload a page, figure or PDF">
      <span class="hm-drop-copy">
        <span class="hm-kicker">Drop it here</span>
        <strong>Bring a page <em>to life.</em></strong>
        <span>PNG, JPG, WebP, HEIC or PDF. Click to choose a file, or paste an image.</span>
      </span>
      <span class="hm-btn" aria-hidden="true">${icon.upload}<span>Choose a file</span></span>
      <input type="file" accept="image/png,image/jpeg,image/webp,image/heic,.heif,application/pdf" data-file>
    </label>
  </section>

  <footer class="hm-foot">
    <nav><a href="/lab.html">Circuits</a><a href="/optics/index.html">Optics</a><a href="/lab.html?domain=mechanics">Mechanics</a><a href="#lessons">Lessons</a><a href="#upload">Upload</a></nav>
    <p class="hm-wordmark" aria-hidden="true">${brandMark()}<span>Living <em>Physics</em></span></p>
  </footer>
</main>`;

// ------------------------------------------------------------------ behaviour
const nav = app.querySelector<HTMLElement>("[data-home-nav]")!;
mountTopbar(nav, "");
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;

// Hero: the page is printed when it loads, then comes alive. The button flips it back.
const t0 = performance.now();
let alive = true;
let flippedAt = -1;
const flip = app.querySelector<HTMLButtonElement>("[data-flip]")!;
const flipState = flip.querySelector<HTMLElement>("[data-state]")!;
function heroLife() {
  const now = performance.now();
  if (flippedAt >= 0) {
    const k = Math.min(1, (now - flippedAt) / 1400);
    return alive ? k : 1 - k;
  }
  return Math.min(1, Math.max(0, (now - t0 - 900) / 1800));
}
flip.onclick = () => {
  alive = !alive;
  flippedAt = performance.now();
  flip.setAttribute("aria-pressed", String(!alive));
};
const live = [...app.querySelectorAll<HTMLElement>("[data-live]")];
mountMotion(app.querySelector(".hm-page") as HTMLCanvasElement, "page", {
  life: heroLife,
  onFrame: (h) => {
    for (const el of live) {
      const [kind, key] = el.dataset.live!.split(".") as [SceneKind, string];
      el.textContent = h.readout(kind)[key] ?? "—";
    }
    flipState.textContent = heroLife() > 0.5 ? "Live — show original" : "Original — bring to life";
  },
});
app.querySelectorAll<HTMLCanvasElement>("canvas[data-scene]").forEach((c) => mountMotion(c, c.dataset.scene as SceneKind));

// How it works: the sticky figure follows the step being read.
let howStep = 0,
  howAt = performance.now();
const howLabel = app.querySelector<HTMLElement>("[data-how-label]")!;
const scan = app.querySelector<HTMLElement>(".hm-scan")!;
const since = () => (performance.now() - howAt) / 1000;
mountMotion(app.querySelector(".hm-how-canvas") as HTMLCanvasElement, "page", {
  life: () => (howStep < 2 ? 0 : Math.min(1, since() / 1.4)),
  frames: () => (howStep === 0 ? 0 : howStep === 1 ? Math.min(1, since() / 1.6) : 1),
});
const stepEls = [...app.querySelectorAll<HTMLElement>(".hm-step")];
const labels = ["Step a) — the page", "Step b) — figures found", "Step c) — alive"];
function setStep(i: number) {
  if (i === howStep) return;
  howStep = i;
  howAt = performance.now();
  howLabel.textContent = labels[i];
  scan.classList.toggle("on", i === 0);
  stepEls.forEach((el, k) => el.classList.toggle("on", k === i));
}
stepEls[0].classList.add("on");
scan.classList.add("on");
const stepIO = new IntersectionObserver(
  (entries) => {
    for (const e of entries) if (e.isIntersecting) setStep(Number((e.target as HTMLElement).dataset.step));
  },
  { rootMargin: "-45% 0px -45% 0px" },
);
stepEls.forEach((el) => stepIO.observe(el));

// Graph playground
const graphOut = [...app.querySelectorAll<HTMLElement>("[data-g]")];
const pend = mountMotion(app.querySelector(".hm-graph-canvas") as HTMLCanvasElement, "mechanics", {
  graph: true,
  onFrame: (h) => {
    const r = h.readout("mechanics");
    for (const el of graphOut) el.textContent = r[el.dataset.g!] ?? "—";
  },
});
pend.set("mechanics", "theta0", (34 * Math.PI) / 180);
app.querySelectorAll<HTMLInputElement>("[data-param]").forEach((input) => {
  const out = app.querySelector<HTMLOutputElement>(`[data-out="${input.dataset.param}"]`)!;
  input.oninput = () => {
    const v = Number(input.value);
    if (input.dataset.param === "L") {
      out.value = `${v.toFixed(2)} m`;
      pend.set("mechanics", "L", v);
    } else {
      out.value = `${v}°`;
      pend.set("mechanics", "theta0", (v * Math.PI) / 180);
    }
  };
});

// ------------------------------------------------------------------ uploads and the explorer
const explorer = new Explorer(() => {
  document.getElementById("home")!.hidden = false;
  nav.hidden = false;
  history.replaceState(null, "", "/");
});
document.body.append(explorer.root);

/** Set when the upload was started from "Build a lesson": the lesson drawer opens with the page. */
let lessonMode = false;
function showDoc(doc: DocSummary) {
  document.getElementById("home")!.hidden = true;
  nav.hidden = true;
  history.replaceState(null, "", `/?doc=${doc.doc_id}`);
  void explorer.open(doc);
  if (lessonMode) {
    lessonMode = false;
    setTimeout(() => explorer.lessons.toggle(true), 400);
  }
}

let uploading = false;
async function upload(file: Blob, name: string) {
  if (uploading) return;
  uploading = true;
  const drop = app.querySelector(".drop") as HTMLElement;
  drop.setAttribute("aria-busy", "true");
  const status = document.createElement("div");
  status.setAttribute("role", "status");
  status.className = "upload-status";
  status.textContent = `Uploading ${name}...`;
  document.body.append(status);
  try {
    showDoc(await uploadDoc(file, name, (message) => { status.textContent = message; }));
  } catch (error) {
    lessonMode = false;
    const code = (error as Error).message;
    toast(ERRORS[code] || `Upload failed (${code}).`, true);
  } finally {
    status.remove();
    uploading = false;
    drop.removeAttribute("aria-busy");
  }
}

const input = app.querySelector("[data-file]") as HTMLInputElement;
input.onchange = () => {
  const file = input.files?.[0];
  input.value = "";
  if (file) void upload(file, file.name);
  else lessonMode = false;
};
app.querySelector<HTMLElement>("[data-choose]")!.onclick = () => input.click();
app.querySelector<HTMLElement>("[data-lesson]")!.onclick = () => {
  lessonMode = true;
  input.click();
};
// The top bar's "Upload a page" opens the file picker when already on the home page.
nav.querySelector<HTMLAnchorElement>(".lp-pill")?.addEventListener("click", (e) => {
  e.preventDefault();
  input.click();
});

// A lesson file someone downloaded earlier: keep it in this browser and present it.
const lessonFile = app.querySelector("[data-open-lesson]") as HTMLInputElement;
lessonFile.onchange = async () => {
  const file = lessonFile.files?.[0];
  lessonFile.value = "";
  if (!file) return;
  try {
    const text = await file.text();
    const json = /^\s*</.test(text)
      ? new DOMParser().parseFromString(text, "text/html").getElementById("lesson-data")?.textContent || ""
      : text;
    const lesson = parseLesson(JSON.parse(json));
    await lessonStore.put(lesson);
    location.href = `/lesson.html?id=${encodeURIComponent(lesson.id)}`;
  } catch {
    toast("This file is not a Living Physics lesson.", true);
  }
};

const drop = app.querySelector(".drop") as HTMLElement;
drop.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    input.click();
  }
});
for (const type of ["dragenter", "dragover"])
  drop.addEventListener(type, (e) => {
    e.preventDefault();
    drop.classList.add("over");
  });
for (const type of ["dragleave", "drop"]) drop.addEventListener(type, () => drop.classList.remove("over"));
const dropAnywhere = document.createElement("div");
dropAnywhere.className = "drop-anywhere";
dropAnywhere.innerHTML = `<div>${icon.upload}<p class="h3">Release to bring it to life</p></div>`;
dropAnywhere.hidden = true;
document.body.append(dropAnywhere);
let dragDepth = 0;
window.addEventListener("dragenter", (e) => {
  if (!document.getElementById("home")!.hidden && e.dataTransfer?.types.includes("Files")) {
    dragDepth++;
    dropAnywhere.hidden = false;
  }
});
window.addEventListener("dragleave", () => {
  if (--dragDepth <= 0) {
    dragDepth = 0;
    dropAnywhere.hidden = true;
  }
});
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("drop", (e) => {
  e.preventDefault();
  dragDepth = 0;
  dropAnywhere.hidden = true;
  const file = e.dataTransfer?.files[0];
  if (file && !document.getElementById("home")!.hidden) void upload(file, file.name);
});
document.addEventListener("paste", (e) => {
  const file = [...(e.clipboardData?.files || [])].find((f) => /image|pdf/.test(f.type));
  if (file && !document.getElementById("home")!.hidden) void upload(file, file.name || "pasted.png");
});

app.querySelectorAll<HTMLButtonElement>("[data-sample]").forEach((b) => {
  b.onclick = async () => {
    const s = SAMPLES[Number(b.dataset.sample)];
    const blob = await (await fetch(`/samples/${s.file}`)).blob();
    void upload(blob, s.file.endsWith(".pdf") ? s.title + ".pdf" : s.title + ".png");
  };
});
app.querySelectorAll<HTMLButtonElement>("[data-phone]").forEach((b) => {
  b.onclick = () => void openPhoneModal(showDoc);
});

// scroll reveals (once)
const io = new IntersectionObserver(
  (entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add("in");
      io.unobserve(entry.target);
    }
  },
  { threshold: 0.12 },
);
app.querySelectorAll(".reveal").forEach((el) => io.observe(el));
if (reduce) app.querySelectorAll(".reveal").forEach((el) => el.classList.add("in"));

// reopening /?doc=<id> (same session) returns to the explorer
const reopen = new URLSearchParams(location.search).get("doc");
if (reopen) {
  import("./api").then(({ getDoc }) =>
    getDoc(reopen)
      .then(showDoc)
      .catch(() => history.replaceState(null, "", "/")),
  );
}
