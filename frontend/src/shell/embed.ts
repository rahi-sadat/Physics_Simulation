// SPDX-License-Identifier: AGPL-3.0-only
// Embedding contract with the page explorer (hub). The lab runs inside an iframe:
//   ?embed=overlay  only the live simulation, pixel-aligned over the printed figure
//   ?embed=focus    the full workspace inside the focus canvas
//   ?src=<url>      a figure crop to analyse on load
// Messages to the parent: {source:"phys-domain", domain, type:"busy"|"ready"|"failed"|"geometry"}.
// Loaded by lab.html after main.ts; the imported lab files stay untouched.
import "@fontsource-variable/manrope";
import "./embed.css";

// Inside the page explorer the lab wears the explorer's look (palette, type, light or
// dark), so the parameters slot and focus canvas read as one product with the page.
function followHubTheme() {
  if (!new URLSearchParams(location.search).get("embed")) return;
  let hub: HTMLElement | undefined;
  try {
    hub = window.parent !== window ? window.parent.document.documentElement : undefined;
  } catch {
    hub = undefined;
  }
  const apply = () => {
    const theme = hub?.dataset.theme === "light" ? "light" : "dark";
    document.documentElement.dataset.hubTheme = theme;
    document.documentElement.dataset.theme = theme;
  };
  apply();
  if (hub) new MutationObserver(apply).observe(hub, { attributes: true, attributeFilter: ["data-theme"] });
}
followHubTheme();

// The circuit result shown first is the analysis response's netlist. Observe responses
// (read-only) so the overlay knows which region of the crop the lab is displaying.
interface ShownNet {
  image: { width: number; height: number };
  meta?: { region?: [number, number, number, number] | null };
}
let shownNet: ShownNet | undefined;
let analysisSeconds: number | undefined;
document.addEventListener("page:analysis-duration", (event) => {
  analysisSeconds = (event as CustomEvent<number>).detail;
});
/** Size of the page the circuit was traced on: the crop after the decoder's size cap
 * and any stroke normalization (thick-line drawings are reduced before tracing). */
document.addEventListener("page:circuit-result", (event) => {
  const result = (event as CustomEvent).detail;
  shownNet = result.netlist;
  analysisSeconds = result.timings?.total;
  analysedSize = result.diagnostics?.scale?.analysed_size;
});
let analysedSize: [number, number] | undefined;
if (new URLSearchParams(location.search).get("embed")) {
  const original = window.fetch.bind(window);
  window.fetch = async (...args: Parameters<typeof fetch>) => {
    const response = await original(...args);
    const url = String(args[0] instanceof Request ? args[0].url : args[0]);
    if (/\/api\/analyze(\/[\w-]+)?(\?|$)/.test(url) && response.ok)
      response
        .clone()
        .json()
        .then((body) => {
          const result = body?.result ?? body;
          if (typeof result?.timings?.total === "number") analysisSeconds = result.timings.total;
          const net = result?.netlist;
          if (net?.image?.width) {
            shownNet = net;
            const size = result?.diagnostics?.scale?.analysed_size;
            analysedSize =
              Array.isArray(size) && size[0] > 0 && size[1] > 0 ? [Number(size[0]), Number(size[1])] : undefined;
          }
        })
        .catch(() => {});
    return response;
  };
}

type Domain = "circuit" | "mechanics";

function tell(domain: Domain, type: string, extra: Record<string, unknown> = {}) {
  if (window.parent !== window)
    window.parent.postMessage(
      { source: "phys-domain", domain, type, ...extra },
      location.origin,
    );
}

function feed(input: HTMLInputElement, file: File) {
  const transfer = new DataTransfer();
  transfer.items.add(file);
  input.files = transfer.files;
  input.dispatchEvent(new Event("change", { bubbles: true }));
}

// The upload workspace marks its preview frame aria-busy while an analysis runs.
function waitCircuit(): Promise<string> {
  return new Promise((resolve) => {
    let started = false;
    const check = () => {
      const frame = document.querySelector('[aria-busy]');
      const busy = frame?.getAttribute("aria-busy") === "true";
      if (busy) started = true;
      else if (started) {
        observer.disconnect();
        const error = document.querySelector<HTMLElement>(".upload-progress [role=alert], .upload-error");
        resolve(error && !error.hidden && error.textContent?.trim() ? "analysis_failed" : "");
      }
    };
    const observer = new MutationObserver(check);
    observer.observe(document.body, { subtree: true, attributes: true, attributeFilter: ["aria-busy"] });
  });
}

interface MechanicsInspect {
  analyzing: boolean;
  supported?: boolean;
}

async function waitMechanics(): Promise<string> {
  const read = () =>
    (window as unknown as { mechanicsWorkspace?: MechanicsInspect })
      .mechanicsWorkspace;
  let started = false;
  for (let i = 0; i < 1800; i++) {
    const state = read();
    if (state?.analyzing) started = true;
    else if (started || i > 40) return state?.supported === false ? "unsupported" : "";
    await new Promise((r) => setTimeout(r, 100));
  }
  return "timeout";
}

// Where the figure itself sits inside this frame, so the hub can lay it exactly
// over the printed figure (mechanics pads its canvas so motion can leave the page).
let cropSize: { width: number; height: number } | undefined;

function imageRect(domain: Domain) {
  if (domain === "circuit") {
    const canvas = document.getElementById("overlay");
    const rect = canvas?.getBoundingClientRect();
    if (!rect) return rect;
    // The circuit pipeline may show only one region of the crop (it splits pages
    // into circuits) after decoding it at <=1800 px. Map the canvas back onto the
    // whole crop so the hub can align the crop with the printed figure.
    const net = shownNet;
    if (!cropSize || !net?.image?.width || !canvas) return rect;
    const decoded = analysedSize
      ? analysedSize[0] / cropSize.width
      : Math.min(1, 1800 / Math.max(cropSize.width, cropSize.height));
    const region = net.meta?.region || [0, 0, net.image.width, net.image.height];
    // The renderer letterboxes the raster in its canvas and publishes the mapping.
    const k = Number(canvas.dataset.viewScale) || rect.width / net.image.width; // css px per decoded px
    const ox = rect.x + (Number(canvas.dataset.viewX) || 0),
      oy = rect.y + (Number(canvas.dataset.viewY) || 0);
    const x = ox - region[0] * k,
      y = oy - region[1] * k;
    return new DOMRect(x, y, (cropSize.width * decoded) * k, (cropSize.height * decoded) * k);
  }
  const canvas = document.querySelector<HTMLCanvasElement>(
    '[data-testid="mechanics-canvas"]',
  );
  if (!canvas) return undefined;
  const rect = canvas.getBoundingClientRect();
  const pad = (window as unknown as {
    mechanicsWorkspace?: { padding?: { left: number; top: number; right: number; bottom: number } };
  }).mechanicsWorkspace?.padding;
  if (!pad) return rect;
  const k = rect.width / (canvas.width / (window.devicePixelRatio || 1) || rect.width);
  return new DOMRect(
    rect.x + pad.left * k,
    rect.y + pad.top * k,
    rect.width - (pad.left + pad.right) * k,
    rect.height - (pad.top + pad.bottom) * k,
  );
}

function report(domain: Domain) {
  const rect = imageRect(domain);
  if (!rect || rect.width < 2) return;
  tell(domain, "geometry", {
    rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
    frame: { width: innerWidth, height: innerHeight },
  });
}

interface MechanicsPlayback {
  playing?: boolean;
  time?: number;
  supported?: boolean;
}
const mechanicsState = () =>
  (window as unknown as { mechanicsWorkspace?: MechanicsPlayback }).mechanicsWorkspace;
// Play, Pause, Reset, Step: the workspace's own transport buttons, as a student uses them.
const transport = (index: number) =>
  document.querySelectorAll<HTMLButtonElement>(".mech-playback button")[index];

function play(domain: Domain) {
  if (domain !== "mechanics") return;
  if (!mechanicsState()?.playing) transport(0)?.click();
}

// On the page the figure keeps moving: when a run ends it rests a moment at its
// final state, then starts again from the printed position. A student's pause stops
// the loop until they press play again.
const loop = { on: false, endedAt: 0, lastTime: -1, timer: 0 };

function startLoop(domain: Domain) {
  if (domain !== "mechanics") return;
  loop.on = true;
  if (loop.timer) return;
  loop.timer = window.setInterval(() => {
    const state = mechanicsState();
    if (!loop.on || !state?.supported) return;
    if (state.playing) {
      loop.endedAt = 0;
      loop.lastTime = state.time ?? -1;
      return;
    }
    // stopped by the end of the run, not by a pause or a reset
    const scrub = document.querySelector<HTMLInputElement>('[data-testid="mechanics-time"]');
    const duration = Number(scrub?.max) || 0;
    if (!(duration > 0 && (state.time ?? 0) >= duration - 1e-3)) return;
    if (!loop.endedAt) loop.endedAt = performance.now();
    else if (performance.now() - loop.endedAt > 1400) {
      loop.endedAt = 0;
      transport(0)?.click(); // play() restarts a finished run from t = 0
    }
  }, 200);
}

/** On the printed page the moving print speaks for itself: the live force arrows
 * and their numbers are shown only in the parameters slot and the focus canvas. */
function pageOverlays(domain: Domain, onPage: boolean) {
  if (domain !== "mechanics") return;
  const box = document.querySelector<HTMLInputElement>('input[data-overlay="forces"]');
  if (box && box.checked === onPage) {
    box.checked = !onPage;
    box.dispatchEvent(new Event("change"));
  }
}

function control(domain: Domain, action: string) {
  if (domain !== "mechanics") return;
  if (action === "play") {
    loop.on = true;
    play(domain);
  } else if (action === "pause") {
    loop.on = false;
    transport(1)?.click();
  } else if (action === "reset") {
    transport(2)?.click();
    if (loop.on) setTimeout(() => play(domain), 300);
  }
  tellPlayback(domain);
}

function tellPlayback(domain: Domain) {
  setTimeout(() => tell(domain, "playback", { playing: loop.on }), 50);
}

function summary(domain: Domain) {
  if (domain === "circuit") {
    const readouts = [...document.querySelectorAll(".metric, .readout")]
      .slice(0, 4)
      .map((el) => el.textContent?.replace(/\s+/g, " ").trim() || "");
    return { title: "Electric circuit", readouts };
  }
  // The status line reads "Recognized system: Simple Pendulum Ã‚Â· Ã¢â‚¬Â¦": keep just the system.
  const status = document.querySelector(".mech-status")?.textContent?.replace(/\s+/g, " ") || "";
  const title = /Recognized system:\s*([^Ã‚Â·.]+)/.exec(status)?.[1]?.trim() || "Mechanics";
  return { title, readouts: [] };
}

// A lesson page: what the figure looks like now, its readouts and everything needed to
// bring it back to life later (the circuit netlist or mechanics project, images inline).
async function inlineBlob(url: string) {
  if (!url.startsWith("blob:")) return url;
  const blob = await (await fetch(url)).blob();
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = reject;
    reader.readAsDataURL(blob);
  });
}
function largestCanvas() {
  return [...document.querySelectorAll<HTMLCanvasElement>("canvas")]
    .filter((c) => c.offsetParent)
    .sort((a, b) => b.width * b.height - a.width * a.height)[0];
}
async function capture(domain: Domain) {
  const canvas =
    domain === "circuit"
      ? (document.getElementById("overlay") as HTMLCanvasElement | null)
      : largestCanvas();
  let snapshot = "";
  try {
    snapshot = canvas?.toDataURL("image/jpeg", 0.88) || "";
  } catch {
    snapshot = "";
  }
  const info = summary(domain);
  let doc: unknown = null;
  try {
    if (domain === "circuit") {
      const lab = (window as unknown as { livingPhysics?: { document(): Promise<unknown> } }).livingPhysics;
      doc = (await lab?.document()) ?? null;
    } else {
      const project = (window as unknown as { mechanicsWorkspace?: { project?: { source_image?: string } } })
        .mechanicsWorkspace?.project;
      if (project) doc = { ...project, source_image: await inlineBlob(project.source_image || "") };
    }
  } catch {
    doc = null;
  }
  const readouts =
    domain === "circuit"
      ? [...document.querySelectorAll<HTMLTableRowElement>("#readout tr")].map((tr) =>
          [...tr.cells].map((td) => td.textContent?.trim() || "").join(" Ã‚Â· "),
        )
      : info.readouts;
  return { domain, title: info.title, readouts, snapshot, document: doc };
}

async function startEmbedBridge() {
  const params = new URLSearchParams(location.search);
  const embed = params.get("embed");
  if (!embed) return;
  const domain = (params.get("domain") === "mechanics" ? "mechanics" : "circuit") as Domain;
  document.documentElement.dataset.embed = embed;
  document.documentElement.dataset.domain = domain;
  // Choose the domain through the lab's own selector, exactly as a student would.
  const selector = document.querySelector<HTMLSelectElement>('[data-testid="domain-switch"]');
  if (selector && selector.value !== domain) {
    selector.value = domain;
    selector.dispatchEvent(new Event("change"));
  }
  window.addEventListener("message", (event) => {
    if (event.origin !== location.origin || event.data?.target !== "phys-domain") return;
    if (event.data.type === "mode") {
      // overlay | slot | focus: the same live simulation moves between page, slot and focus canvas.
      const mode = String(event.data.mode);
      document.documentElement.dataset.embed = mode === "focus" ? "focus" : "overlay";
      document.documentElement.dataset.slot = mode === "slot" ? "open" : "";
      pageOverlays(domain, mode === "overlay");
      if (event.data.figWidth)
        document.documentElement.style.setProperty("--fig-w", event.data.figWidth + "px");
      window.dispatchEvent(new Event("resize"));
      setTimeout(() => report(domain), 120);
    }
    if (["play", "pause", "reset"].includes(event.data.type)) control(domain, event.data.type);
    if (event.data.type === "capture")
      void capture(domain).then((page) => tell(domain, "capture", { id: event.data.id, capture: page }));
  });
  new ResizeObserver(() => report(domain)).observe(document.documentElement);
  const src = params.get("src");
  if (!src) {
    tell(domain, "ready");
    return;
  }
  tell(domain, "busy");
  try {
    const blob = await (await fetch(src)).blob();
    try {
      const bitmap = await createImageBitmap(blob);
      cropSize = { width: bitmap.width, height: bitmap.height };
      bitmap.close();
    } catch {
      cropSize = undefined;
    }
    const file = new File([blob], params.get("name") || "figure.png", {
      type: blob.type || "image/png",
    });
    // Let the domain workspace finish mounting before feeding it.
    await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 50)));
    let error = "";
    if (domain === "circuit") {
      const done = waitCircuit();
      feed(document.getElementById("upload") as HTMLInputElement, file);
      error = await done;
    } else {
      const input = document.querySelector<HTMLInputElement>(
        '[data-testid="mechanics-image"]',
      );
      if (!input) throw Error("mechanics workspace missing");
      feed(input, file);
      error = await waitMechanics();
    }
    if (error) tell(domain, "failed", { message: error });
    else {
      tell(domain, "ready", { summary: summary(domain), analysis_seconds: analysisSeconds });
      if (embed === "overlay") {
        pageOverlays(domain, true);
        play(domain);
        startLoop(domain);
        tellPlayback(domain);
      }
      setTimeout(() => report(domain), 60);
      setTimeout(() => report(domain), 600);
    }
  } catch (error) {
    tell(domain, "failed", { message: String((error as Error).message || error) });
  }
}

void startEmbedBridge();
