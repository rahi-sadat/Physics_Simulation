import "./style.css";
import { mountHero } from "./hero";
import { brandMark, icon } from "./icons";
import { Explorer } from "./explorer";
import { openPhoneModal } from "./phone-modal";
import { ERRORS, uploadDoc, type DocSummary } from "./api";
import { toast } from "./toast";

const SAMPLES: { file: string; title: string; domains: string[]; preview?: string }[] = [
  {
    file: "exercise-page.png",
    title: "Textbook page with three figures",
    domains: ["circuit", "optics", "mechanics"],
  },
  {
    file: "two-page-chapter.pdf",
    preview: "chapter-preview.png",
    title: "PDF chapter, two pages",
    domains: ["optics", "mechanics", "circuit"],
  },
  { file: "parallel-circuit.png", title: "Parallel resistor network", domains: ["circuit"] },
  { file: "pulley.png", title: "Two masses over a pulley", domains: ["mechanics"] },
  { file: "incline.png", title: "Cylinder rolling down an incline", domains: ["mechanics"] },
];

const PIPELINE = [
  ["scan", "Find figures", "Every diagram on the page is separated from the text around it."],
  ["cpu", "Detect parts", "Three trained detectors recognise lenses, resistors, pulleys and more."],
  ["text", "Read labels", "Printed and handwritten values are read in English and Bangla."],
  ["link", "Associate", "Each value is matched to the part it describes: R₁ = 10 Ω, f = 15 cm."],
  ["mask", "Segment", "SAM 2 cuts out the parts you can move, so the print itself moves."],
  ["formula", "Simulate", "Physics runs live on the figure, with the formula worked step by step."],
] as const;

// ------------------------------------------------------------------ theme
const stored = (() => {
  try {
    return localStorage.getItem("lp-theme");
  } catch {
    return null;
  }
})();
if (stored === "light" || stored === "dark") document.documentElement.dataset.theme = stored;
else if (matchMedia("(prefers-color-scheme: light)").matches)
  document.documentElement.dataset.theme = "light";

function themeIcon() {
  return document.documentElement.dataset.theme === "light" ? icon.moon : icon.sun;
}

// ------------------------------------------------------------------ markup
const app = document.getElementById("hub")!;
app.innerHTML = `
<a class="skip" href="#start">Skip to upload</a>
<nav class="nav" aria-label="Main">
  <a class="brand" href="/">${brandMark()}<span>Living Physics</span></a>
  <a class="btn ghost" href="#samples"><span class="nav-label">Samples</span></a>
  <a class="btn ghost" href="#how"><span class="nav-label">How it works</span></a>
  <a class="btn ghost" href="/lab.html" title="Circuit and mechanics workspaces"><span class="nav-label">Lab</span></a>
  <a class="btn ghost" href="/optics/index.html" title="Augmented optics library"><span class="nav-label">Optics</span></a>
  <button class="btn" data-phone>${icon.phone}<span class="nav-label">Phone camera</span></button>
  <button class="btn ghost icon" data-theme aria-label="Switch light or dark theme">${themeIcon()}</button>
</nav>
<main class="home" id="home">
  <section class="hero">
    <div class="hero-inner">
      <div class="hero-copy">
        <h1 class="h1 gradient-text">Your textbook diagrams, moving.</h1>
        <p class="body-lg tagline">Upload a page, a PDF or a photo from your phone. Every circuit, lens, mirror and pendulum on it starts running right where it is printed, with the formula worked out beside it.</p>
        <div class="hero-actions">
          <button class="btn primary lg" data-choose>${icon.upload}Upload a page</button>
          <button class="btn lg" data-phone>${icon.qr}Use your phone camera</button>
        </div>
        <div class="trust caption">
          <span>${icon.lock}Runs on this computer</span>
          <span>${icon.text}English and Bangla labels</span>
          <span>${icon.file}PNG, JPG, WebP, HEIC, PDF</span>
        </div>
      </div>
      <figure class="specimen" aria-label="Three live systems: a thin lens, a pendulum and an electric dipole">
        <canvas class="hero-canvas" aria-hidden="true"></canvas>
        <figcaption>
          <span class="domains-row caption">
            <span class="chip"><i class="dot" style="--d:var(--optics)"></i>Thin lens</span>
            <span class="chip"><i class="dot" style="--d:var(--mechanics)"></i>Pendulum</span>
            <span class="chip"><i class="dot" style="--d:var(--circuit)"></i>Dipole field</span>
          </span>
          <span class="specimen-readout num caption" aria-live="off"></span>
        </figcaption>
      </figure>
    </div>
  </section>

  <section class="section drop-section">
    <label class="drop" id="start" tabindex="0" aria-label="Upload a page, figure or PDF">
      <svg class="drop-orbit" viewBox="0 0 96 96" aria-hidden="true">
        <circle cx="48" cy="48" r="40" fill="none" stroke="var(--border-strong)" stroke-dasharray="2 6"/>
        <circle cx="48" cy="48" r="26" fill="none" stroke="var(--border)"/>
        <g style="color:var(--accent)">${icon.upload.replace("<svg ", '<svg x="32" y="32" width="32" height="32" ')}</g>
        <circle r="3" fill="var(--optics)"><animateMotion dur="6s" repeatCount="indefinite" path="M48 8a40 40 0 1 1 0 80a40 40 0 1 1 0-80"/></circle>
        <circle r="3" fill="var(--circuit)"><animateMotion dur="4s" repeatCount="indefinite" path="M48 22a26 26 0 1 0 0 52a26 26 0 1 0 0-52"/></circle>
      </svg>
      <div class="drop-copy">
        <p class="h3">Drop a page or a figure anywhere</p>
        <p class="body-sm">A whole textbook page with several figures, a PDF chapter, one cropped diagram or a handwritten sketch. Click to choose a file, or paste an image.</p>
        <div class="domains-row caption">
          <span class="chip"><i class="dot" style="--d:var(--circuit)"></i>Circuits</span>
          <span class="chip"><i class="dot" style="--d:var(--optics)"></i>Lenses, mirrors, prisms</span>
          <span class="chip"><i class="dot" style="--d:var(--mechanics)"></i>Pendulums, inclines, pulleys</span>
        </div>
      </div>
      <span class="btn primary lg" aria-hidden="true">${icon.upload}Choose a file</span>
      <input type="file" accept="image/png,image/jpeg,image/webp,image/heic,.heif,application/pdf" data-file>
    </label>
  </section>

  <section class="section" id="samples">
    <div class="section-head reveal">
      <h2 class="h2">Try one of these first</h2>
      <p class="body-lg">Each opens in the page explorer and comes to life on its own.</p>
    </div>
    <div class="bento reveal">
      ${SAMPLES.map(
        (s, i) => `<button class="sample" data-sample="${i}">
          <img src="/samples/${s.preview || s.file}" alt="${s.title}" loading="lazy">${s.file.endsWith(".pdf") ? `<span class="chip pdf-badge">${icon.file}PDF</span>` : ""}
          <span class="sample-meta"><strong>${s.title}</strong><span class="domains-row">${s.domains
            .map((d) => `<i class="dot" style="--d:var(--${d})" title="${d}"></i>`)
            .join("")}</span></span>
        </button>`,
      ).join("")}
    </div>
  </section>

  <section class="section" id="how">
    <div class="section-head reveal">
      <h2 class="h2">From printed page to live physics</h2>
      <p class="body-lg">Six stages run on your computer for every figure. Values that cannot be read are marked as assumptions, never hidden.</p>
    </div>
    <div class="pipeline">
      ${PIPELINE.map(
        ([ic, t, d], i) => `<article class="stage reveal" style="transition-delay:${i * 60}ms">
          <span class="stage-n">0${i + 1}</span>
          ${icon[ic].replace("<svg ", '<svg class="stage-icon" ')}
          <h3>${t}</h3><p>${d}</p></article>`,
      ).join("")}
    </div>
  </section>

  <footer class="foot caption">
    <span>Living Physics · circuits, optics and mechanics in one lab</span>
    <span>Uploads stay in memory on this computer and expire after an hour.</span>
  </footer>
</main>`;

// ------------------------------------------------------------------ behaviour
mountHero(
  app.querySelector(".hero-canvas") as HTMLCanvasElement,
  app.querySelector(".specimen-readout") as HTMLElement,
);

const explorer = new Explorer(() => {
  document.getElementById("home")!.hidden = false;
  app.querySelector<HTMLElement>(".nav")!.hidden = false;
  history.replaceState(null, "", "/");
});
document.body.append(explorer.root);

function showDoc(doc: DocSummary) {
  document.getElementById("home")!.hidden = true;
  app.querySelector<HTMLElement>(".nav")!.hidden = true;
  history.replaceState(null, "", `/?doc=${doc.doc_id}`);
  void explorer.open(doc);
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
};
app.querySelector<HTMLElement>("[data-choose]")!.onclick = () => input.click();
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
for (const type of ["dragleave", "drop"])
  drop.addEventListener(type, () => drop.classList.remove("over"));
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

const themeButton = app.querySelector<HTMLButtonElement>("[data-theme]")!;
themeButton.onclick = () => {
  const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  document.documentElement.dataset.theme = next;
  try {
    localStorage.setItem("lp-theme", next);
  } catch {
    /* private mode: theme just won't persist */
  }
  themeButton.innerHTML = themeIcon();
};

// tagline words light up one by one in reading order
const tagline = app.querySelector(".tagline") as HTMLElement;
tagline.innerHTML = tagline.textContent!
  .split(" ")
  .map((w) => `<span class="w">${w}</span>`)
  .join(" ");
const words = [...tagline.querySelectorAll(".w")];
words.forEach((w, i) => setTimeout(() => w.classList.add("on"), 300 + i * 45));

// scroll reveals (once), plus the pipeline lighting up stage by stage
const io = new IntersectionObserver(
  (entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add("in");
      io.unobserve(entry.target);
      if (entry.target.classList.contains("stage")) {
        const all = [...app.querySelectorAll(".stage")];
        setTimeout(() => entry.target.classList.add("lit"), 300 + all.indexOf(entry.target) * 160);
      }
    }
  },
  { threshold: 0.2 },
);
app.querySelectorAll(".reveal").forEach((el) => io.observe(el));

// reopening /?doc=<id> (same session) returns to the explorer
const reopen = new URLSearchParams(location.search).get("doc");
if (reopen) {
  import("./api").then(({ getDoc }) =>
    getDoc(reopen)
      .then(showDoc)
      .catch(() => history.replaceState(null, "", "/")),
  );
}
