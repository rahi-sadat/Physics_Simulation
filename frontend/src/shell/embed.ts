// Embedding contract with the page explorer (hub). The lab runs inside an iframe:
//   ?embed=overlay  only the live simulation, pixel-aligned over the printed figure
//   ?embed=focus    the full workspace inside the focus canvas
//   ?src=<url>      a figure crop to analyse on load
// Messages to the parent: {source:"phys-domain", domain, type:"busy"|"ready"|"failed"|"geometry"}.
// Loaded by lab.html after main.ts; the imported lab files stay untouched.
import "./embed.css";

// The circuit result shown first is the analysis response's netlist. Observe responses
// (read-only) so the overlay knows which region of the crop the lab is displaying.
interface ShownNet {
  image: { width: number; height: number };
  meta?: { region?: [number, number, number, number] | null };
}
let shownNet: ShownNet | undefined;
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
          const net = (body?.result ?? body)?.netlist;
          if (net?.image?.width) shownNet = net;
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
    const decoded = Math.min(1, 1800 / Math.max(cropSize.width, cropSize.height));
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

function play(domain: Domain) {
  if (domain !== "mechanics") return;
  const buttons = [...document.querySelectorAll<HTMLButtonElement>(".mech-playback button")];
  const state = (window as unknown as { mechanicsWorkspace?: { playing?: boolean } })
    .mechanicsWorkspace;
  if (!state?.playing) buttons[0]?.click();
}

function summary(domain: Domain) {
  if (domain === "circuit") {
    const readouts = [...document.querySelectorAll(".metric, .readout")]
      .slice(0, 4)
      .map((el) => el.textContent?.replace(/\s+/g, " ").trim() || "");
    return { title: "Electric circuit", readouts };
  }
  const title =
    document.querySelector(".mech-status")?.textContent?.replace(/\s+/g, " ").trim() || "Mechanics";
  return { title, readouts: [] };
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
      if (event.data.figWidth)
        document.documentElement.style.setProperty("--fig-w", event.data.figWidth + "px");
      window.dispatchEvent(new Event("resize"));
      setTimeout(() => report(domain), 120);
    }
    if (event.data.type === "play") play(domain);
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
      tell(domain, "ready", { summary: summary(domain) });
      if (embed === "overlay") play(domain);
      setTimeout(() => report(domain), 60);
      setTimeout(() => report(domain), 600);
    }
  } catch (error) {
    tell(domain, "failed", { message: String((error as Error).message || error) });
  }
}

void startEmbedBridge();
