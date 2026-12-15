// SPDX-License-Identifier: AGPL-3.0-only
// Page explorer: the uploaded page (or PDF page) with every figure found on it.
// Each recognised figure is brought to life in place: its domain workspace runs in an
// iframe laid exactly over the printed figure. Clicking a figure pops the same live
// simulation out into a slot (parameters + worked formula); the slot can grow into
// a full focus canvas. The iframe is never reloaded between these states.
import {
  DOMAIN_LABEL,
  domainUrl,
  findFigures,
  type DocSummary,
  type DomainId,
  type Figure,
} from "./api";
import { icon } from "./icons";
import { toast } from "./toast";
import { LessonPanel, type Capture } from "./lesson-panel";

type SimState = "idle" | "queued" | "analysing" | "live" | "failed";
type Mode = "overlay" | "slot" | "focus";

interface Geometry {
  rect: { x: number; y: number; width: number; height: number };
  frame: { width: number; height: number };
}

interface Sim {
  fig: Figure;
  domain: DomainId;
  state: SimState;
  message?: string;
  frame?: HTMLIFrameElement;
  geometry?: Geometry;
  box: HTMLElement;
  chip: HTMLElement;
  row: HTMLElement;
  frameSize: { width: number; height: number };

  seconds?: number;
  /** Mechanics on the page loops its motion; the chip pauses or resumes it. */
  playing?: boolean;
  needsValues?: boolean;
  /** "Try again" on a failed figure: the server must not answer from its cache. */
  retry?: boolean;
  cancelFrameWait?: () => void;
}

const STEPS = [
  ["find", "Find every figure on the page"],
  ["route", "Route each figure to its physics"],
  ["read", "Read labels and values (OCR)"],
  ["segment", "Segment movable parts"],
  ["simulate", "Simulate with worked formulas"],
] as const;

const h = <K extends keyof HTMLElementTagNameMap>(
  tag: K,
  cls = "",
  html = "",
): HTMLElementTagNameMap[K] => {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (html) el.innerHTML = html;
  return el;
};

function duration(seconds?: number): string | undefined {
  if (seconds === undefined || !Number.isFinite(seconds) || seconds < 0) return undefined;
  if (seconds < 0.001) return "<1 ms";
  if (seconds < 1) return Math.round(seconds * 1000) + " ms";
  return seconds.toFixed(1) + " s";
}

const domainVar = (d: DomainId) => `var(--${d})`;

// Overlay iframe height for a figure of the given aspect (height / width). Each domain
// lays its canvas out differently: the circuit canvas uses at most 76% of the frame
// height, mechanics pads its canvas for motion. The hub clips to the figure anyway.
function frameHeight(domain: DomainId, width: number, aspect: number) {
  const figure = width * aspect;
  if (domain === "circuit") return Math.round(Math.max(figure / 0.74, 420)) + 8;
  if (domain === "mechanics") return Math.round(figure) + 90;
  return Math.round(figure) + 4;
}

export class Explorer {
  root = h("section", "explorer");
  private stage = h("div", "ex-stage");
  private paper = h("div", "paper");
  private paperImg = h("img");
  private layer = h("div", "overlay-layer");
  private pagesRail = h("nav", "ex-pages");
  private side = h("aside", "ex-side");
  private stepsList = h("ol", "steps");
  private figList = h("div", "fig-list");
  private title = h("div", "ex-title");
  private zoomOut = h("output");
  private lifeButton = h("button", "btn primary");
  private originalButton = h("button", "btn");
  private note = h("div", "empty-note");
  private doc?: DocSummary;
  private page = 0;
  private finishedPages = new Set<number>();
  private foregroundBusy = false;
  private backgroundRunning = false;

  private pageStatus(index: number, status: string) {
    const label = this.pagesRail.children[index]?.querySelector("span");
    if (label) label.textContent = `Page ${index + 1} - ${status}`;
  }

  private preparation(fig: Figure, domain: DomainId) {
    if (!fig.prepare_url) return undefined;
    const url = new URL(fig.prepare_url, location.origin);
    url.searchParams.set("domain", domain);
    url.searchParams.set("lang", (localStorage.getItem("circuit-language") || navigator.language).startsWith("bn") ? "bn" : "en");
    return url.pathname + url.search;
  }

  private async prepare(url: string, retry = false) {
    const response = await fetch(url + "&summary=true" + (retry ? "&retry=true" : ""), { method: "POST" });
    if (!response.ok) throw new Error("Could not prepare this figure.");
    return await response.json() as {state: string; reason?: string; analysis_seconds?: number; needs_values?: boolean};
  }

  private async background() {
    if (this.backgroundRunning || this.foregroundBusy || !this.doc) return;
    this.backgroundRunning = true;
    const doc = this.doc;
    try {
      for (const p of doc.pages) {
        if (this.doc !== doc || this.foregroundBusy) break;
        if (p.index === this.page || this.finishedPages.has(p.index)) continue;
        this.pageStatus(p.index, "Preparing");
        let ready = 0;
        try {
          const { figures } = await findFigures(doc.doc_id, p.index);
          for (const fig of figures) {
            if (this.doc !== doc || this.foregroundBusy || p.index === this.page) break;
            const url = this.preparation(fig, fig.domain);
            if (url && fig.domain !== "unknown" && (await this.prepare(url)).state === "ready") ready++;
          }
          if (this.doc !== doc || this.foregroundBusy || p.index === this.page) break;
          this.pageStatus(p.index, ready ? "Ready" : figures.length ? "Needs review" : "No supported diagram");
        } catch {
          if (this.doc !== doc || p.index === this.page) break;
          this.pageStatus(p.index, "Open to retry");
        }
        this.finishedPages.add(p.index);
      }
    } finally {
      this.backgroundRunning = false;
      if (this.doc && !this.foregroundBusy && this.doc.pages.some(p => p.index !== this.page && !this.finishedPages.has(p.index))) void this.background();
    }
  }

  private sims: Sim[] = [];
  private view = { scale: 1, x: 0, y: 0 };
  /** The page is shown fitted until the student zooms or pans it themselves. */
  private fitted = true;
  private fitScale = 1;
  private generation = 0;
  private running = false;
  private showOriginal = false;
  private slot?: {
    sim: Sim;
    card: HTMLElement;
    scrim: HTMLElement;
    mode: Mode;
  };
  private stepState: Record<
    string,
    { state: "todo" | "doing" | "done"; t?: string }
  > = {};
  readonly lessons = new LessonPanel();
  private captures = new Map<string, (capture: Capture | null) => void>();

  constructor(private onClose: () => void) {
    this.build();
    window.addEventListener("message", (e) => this.onMessage(e));
    window.addEventListener("resize", () => {
      if (this.fitted) this.fit();
      else this.layout();
      if (this.slot) this.placeSlot(this.slot.mode); // the open slot follows the window
    });
    // The stage changes size when the explorer opens, the side panel wraps or the
    // window resizes; a fitted page refits so it is never left at a stale zoom.
    new ResizeObserver(() => {
      if (!this.root.hidden && this.fitted) this.fit();
      else this.layout();
    }).observe(this.stage);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.slot) this.closeSlot();
    });
  }

  // ------------------------------------------------------------ structure
  private build() {
    const top = h("header", "ex-top");
    const back = h(
      "button",
      "btn ghost",
      `${icon.back}<span class="nav-label">Home</span>`,
    );
    back.onclick = () => this.close();
    this.title.innerHTML = "<strong></strong><span></span>";
    this.lifeButton.innerHTML = `${icon.play}<span class="nav-label">Bring all to life</span>`;
    this.lifeButton.setAttribute("aria-label", "Bring all to life");
    this.lifeButton.onclick = () => this.simulateAll(true);
    this.lessons.source = {
      offers: () =>
        this.sims
          .filter((s) => s.domain !== "unknown")
          .map((s) => ({
            label: this.lessonTitle(s),
            live: s.state === "live",
            busy: s.state === "queued" || s.state === "analysing",
            add: () => this.addToLesson(s),
          })),
      bringToLife: () => void this.simulateAll(true),
    };
    this.originalButton.innerHTML = `${icon.eye}<span class="nav-label">Original page</span>`;
    this.originalButton.setAttribute("aria-pressed", "false");
    this.originalButton.title =
      "Hide the simulations and look at the original page";
    this.originalButton.onclick = () => {
      this.showOriginal = !this.showOriginal;
      this.originalButton.setAttribute(
        "aria-pressed",
        String(this.showOriginal),
      );
      this.originalButton.classList.toggle("primary", this.showOriginal);
      this.layout();
    };
    top.append(
      back,
      this.title,
      this.originalButton,
      this.lessons.button,
      this.lifeButton,
    );

    this.paper.append(this.paperImg);
    this.paperImg.alt = "Uploaded page";
    this.stage.append(this.paper, this.layer, this.note);
    this.note.hidden = true;
    const zoom = h("div", "zoom-ctl");
    const zin = h("button", "btn ghost", icon.plus);
    zin.setAttribute("aria-label", "Zoom in");
    const zout = h("button", "btn ghost", icon.minus);
    zout.setAttribute("aria-label", "Zoom out");
    const zfit = h("button", "btn ghost", icon.fit);
    zfit.setAttribute("aria-label", "Fit page");
    zin.onclick = () => this.zoomBy(1.25);
    zout.onclick = () => this.zoomBy(0.8);
    this.zoomOut.title = "Double-click the page to fit it";
    zfit.onclick = () => this.fit();
    zoom.append(zout, this.zoomOut, zin, zfit);
    this.stage.append(zoom);
    this.bindPanZoom();

    const stepsBlock = h("section", "side-block");
    stepsBlock.append(h("h2", "", "Pipeline"), this.stepsList);
    const figBlock = h("section", "side-block");
    figBlock.append(h("h2", "", "Figures on this page"), this.figList);
    const help = h(
      "section",
      "side-block",
      `<h2>Explore</h2><p class="body-sm">Drag the parts of a live figure right on the page. Click a figure's <strong>Parameters</strong> to see its values and the worked solution, or <strong>Focus</strong> to study it on its own canvas.</p>`,
    );
    this.side.append(stepsBlock, figBlock, help);
    this.root.append(
      top,
      this.pagesRail,
      this.stage,
      this.side,
      this.lessons.root,
    );
    this.root.hidden = true;
  }

  // ------------------------------------------------------------ open / close
  async open(doc: DocSummary) {
    this.reset();
    this.finishedPages.clear();
    this.doc = doc;
    this.root.hidden = false;
    document.body.style.overflow = "hidden";
    (this.title.querySelector("strong") as HTMLElement).textContent = doc.name;
    (this.title.querySelector("span") as HTMLElement).textContent =
      `${doc.total_pages && doc.total_pages > doc.page_count ? `First ${doc.page_count} of ${doc.total_pages}` : doc.page_count} page${doc.page_count === 1 ? "" : "s"} · ${doc.source === "phone" ? "from your phone" : "uploaded"}`;
    this.pagesRail.replaceChildren(
      ...doc.pages.map((p) => {
        const b = h("button", "thumb");
        b.innerHTML = `<img alt="" loading="lazy" src="${p.thumbnail || p.url}"><span>Page ${p.index + 1}</span>`;
        b.onclick = () => this.loadPage(p.index);
        return b;
      }),
    );
    this.root.classList.toggle("single", doc.page_count === 1);
    await this.loadPage(0);
  }

  close() {
    this.reset();
    this.doc = undefined;
    this.root.hidden = true;
    document.body.style.overflow = "";
    this.onClose();
  }

  private reset() {
    this.generation++;
    this.closeSlot(true);
    for (const s of this.sims) {
      s.cancelFrameWait?.();
      s.frame?.remove();
    }
    this.sims = [];
    this.layer.replaceChildren();
    this.paper.querySelectorAll(".fig,.scan").forEach((e) => e.remove());
    this.figList.replaceChildren();
    this.running = false;
  }

  private async loadPage(index: number) {
    if (!this.doc) return;
    this.reset();
    const generation = this.generation;
    this.foregroundBusy = true;
    this.pageStatus(index, "Preparing");
    this.page = index;
    this.pagesRail
      .querySelectorAll(".thumb")
      .forEach((t, i) => t.setAttribute("aria-current", String(i === index)));
    const info = this.doc.pages[index];
    this.paper.style.width = info.width + "px";
    this.paper.style.height = info.height + "px";
    this.paper.style.setProperty("--paper-h", info.height + "px");
    this.note.hidden = false;
    this.note.textContent = `Opening page ${index + 1}...`;
    this.paperImg.src = info.url;
    try {
      await this.paperImg.decode();
    } catch {
      if (generation !== this.generation) return;
      this.note.textContent = "This page could not be opened. Select it to retry.";
      this.pageStatus(index, "Open to retry");
      this.foregroundBusy = false;
      void this.background();
      return;
    }
    if (generation !== this.generation) return;
    this.fitted = true;
    this.fit();
    for (const [key] of STEPS) this.stepState[key] = { state: "todo" };
    this.step("find", "doing");
    this.note.hidden = true;
    const scan = h("div", "scan");
    this.paper.append(scan);
    let detectionSeconds: number | undefined;
    let figures: Figure[];
    try {
      ({ figures, detectionSeconds } = await findFigures(this.doc.doc_id, index));
    } catch (error) {
      if (generation !== this.generation) return;
      this.foregroundBusy = false;
      this.pageStatus(index, "Open to retry");
      void this.background();
      scan.remove();
      this.step("find", "todo");
      toast(`Figures could not be found: ${(error as Error).message}`, true);
      return;
    }
    if (generation !== this.generation) return;
    scan.remove();
    this.step("find", "done", duration(detectionSeconds));
    if (!figures.length) {
      this.note.hidden = false;
      this.note.textContent = "No supported diagram detected on this page.";
      this.pageStatus(index, "No supported diagram");
      this.finishedPages.add(index);
      this.foregroundBusy = false;
      void this.background();
      return;
    }
    this.step(
      "route",
      "done",
      `${figures.filter((f) => f.domain !== "unknown").length}/${figures.length}`,
    );
    this.sims = figures.map((fig) => this.makeSim(fig));
    this.sims.forEach((s, i) =>
      setTimeout(() => {
        s.box.classList.add("shown");
        s.chip.classList.add("shown");
      }, 120 * i),
    );
    this.layout();
    if (!figures.some((f) => f.domain !== "unknown")) {
      this.note.hidden = false;
      this.note.textContent =
        "No supported physics diagram was recognised. Pick a domain on a figure to try anyway.";
    }
    await this.simulateAll(false);
    if (generation !== this.generation) return;
    this.pageStatus(index, this.sims.some(s => s.state === "live") ? "Ready" : "Needs review");
    this.finishedPages.add(index);
    this.foregroundBusy = false;
    void this.background();
  }

  // ------------------------------------------------------------ figures
  private makeSim(fig: Figure): Sim {
    const [x0, y0, x1, y1] = fig.bbox;
    const box = h("div", "fig");
    Object.assign(box.style, {
      left: x0 + "px",
      top: y0 + "px",
      width: x1 - x0 + "px",
      height: y1 - y0 + "px",
    });
    box.style.setProperty("--d", domainVar(fig.domain));
    this.paper.append(box);

    const chip = h("div", "fig-chip");
    chip.style.setProperty("--d", domainVar(fig.domain));
    const row = h("button", "fig-row");
    row.style.setProperty("--d", domainVar(fig.domain));
    const width = Math.max(520, Math.min(900, x1 - x0));
    const sim: Sim = {
      fig,
      domain: fig.domain,
      state: "idle",
      box,
      chip,
      row,
      frameSize: {
        width,
        height: frameHeight(fig.domain, width, (y1 - y0) / (x1 - x0)),
      },
    };
    row.onclick = () => this.reveal(sim);
    this.layer.append(chip);
    this.figList.append(row);
    this.renderSim(sim);
    return sim;
  }

  private renderSim(sim: Sim) {
    queueMicrotask(() => this.lessons.refreshOffers());
    const d = sim.domain;
    let label = DOMAIN_LABEL[d];
    if (sim.fig.prepare_url && d !== "unknown" && sim.state !== "live") {
      label = sim.state === "failed" ? "Possible " + label.toLowerCase() : "Checking diagram";
    }
    const stateText: Record<SimState, string> = {
      idle: sim.fig.review_reason ? "needs review" : d === "unknown" ? "choose a domain" : "ready",
      queued: "queued",
      analysing: "reading figure",
      live: "live",
      failed: "needs review",
    };
    sim.box.style.setProperty("--d", domainVar(d));
    sim.box.classList.toggle("live", sim.state === "live");
    sim.box.classList.toggle("dim", d === "unknown");
    sim.chip.style.setProperty("--d", domainVar(d));
    sim.row.style.setProperty("--d", domainVar(d));
    const busy = sim.state === "analysing" || sim.state === "queued";
    sim.chip.innerHTML = `<span class="tag">${busy ? '<i class="pulse"></i>' : `<i class="dot"></i>`}${label}<span class="state">${stateText[sim.state]}</span></span>`;
    const select = h("select");
    select.setAttribute("aria-label", "Physics domain for this figure");
    for (const id of ["circuit", "optics", "mechanics"] as DomainId[]) {
      const o = new Option(DOMAIN_LABEL[id], id, false, id === d);
      select.append(o);
    }
    if (d === "unknown")
      select.prepend(new Option("Choose…", "unknown", true, true));
    select.onchange = () => this.switchDomain(sim, select.value as DomainId);
    const action = (ic: string, text: string, run: () => void) => {
      const b = h("button", "btn ghost icon", ic);
      b.setAttribute("aria-label", text);
      b.title = text;
      b.onclick = run;
      sim.chip.append(b);
    };
    if (sim.state === "live" && d === "mechanics") {
      action(
        sim.playing === false ? icon.play : icon.pause,
        sim.playing === false ? "Play the motion" : "Pause the motion",
        () => this.transport(sim, sim.playing === false ? "play" : "pause"),
      );
      action(icon.reset, "Back to the original position", () =>
        this.transport(sim, "reset"),
      );
    }
    if (sim.state === "live") {
      action(icon.sliders, "Parameters and worked solution", () =>
        this.openSlot(sim, "slot"),
      );
      action(icon.focus, "Open on its own focus canvas", () =>
        this.openSlot(sim, "focus"),
      );
      const add = h(
        "button",
        "btn ghost",
        `${icon.plus}<span>Add to lesson</span>`,
      );
      add.title = "Make this figure, as it is now, a page of your lesson";
      add.onclick = () => void this.addToLesson(sim);
      sim.chip.append(add);
    } else if (
      (sim.state === "idle" || sim.state === "failed") &&
      d !== "unknown"
    ) {
      action(
        icon.play,
        sim.state === "failed" ? "Try again" : "Simulate this figure",
        () => {
          this.enqueue(sim);
          void this.run();
        },
      );
    }
    // the domain picker stays out of the way until the chip is hovered or focused
    select.classList.toggle(
      "pinned",
      d === "unknown" || sim.state === "failed",
    );
    sim.chip.append(select);
    if (sim.state === "failed" && sim.message) sim.chip.title = sim.message;
    const objects = Object.entries(sim.fig.objects || {})
      .map(([k, n]) => `${n > 1 ? n + " × " : ""}${k.replace(/_/g, " ")}`)
      .slice(0, 3)
      .join(", ");
    const pct = Math.round((sim.fig.confidence || 0) * 100);
    sim.row.innerHTML = `<i class="dot"></i><div><strong>${sim.fig.id.toUpperCase()} · ${label}</strong><span class="figure-detail"></span><div class="meter" title="Routing confidence ${pct}%"><i style="transform:scaleX(${(sim.fig.confidence || 0).toFixed(3)})"></i></div></div><span class="state ${sim.state}">${stateText[sim.state]}</span>`;
    const elapsed = duration(sim.seconds);
    if (sim.state === "live" && elapsed) {
      const badge = sim.row.querySelector<HTMLElement>(".state")!;
      badge.textContent = elapsed;
      badge.title = "Original figure analysis time";
      badge.setAttribute("aria-label", "Original figure analysis time: " + elapsed);
    }
    sim.row.querySelector(".figure-detail")!.textContent = sim.message || sim.fig.review_reason || (sim.needsValues ? "Check assumed values in Parameters" : objects) || "no core objects found";
    this.updatePipeline();
  }

  private switchDomain(sim: Sim, domain: DomainId) {
    if (domain === sim.domain) return;
    if (this.slot?.sim === sim) this.closeSlot(true);
    sim.cancelFrameWait?.();
    sim.frame?.remove();
    sim.frame = undefined;
    sim.geometry = undefined;
    sim.domain = domain;
    sim.state = "idle";
    const [x0, y0, x1, y1] = sim.fig.bbox;
    sim.frameSize.height = frameHeight(
      domain,
      sim.frameSize.width,
      (y1 - y0) / (x1 - x0),
    );
    this.renderSim(sim);
    if (domain !== "unknown") {
      this.enqueue(sim);
      void this.run();
    }
  }

  private transport(sim: Sim, type: "play" | "pause" | "reset") {
    if (type !== "reset") sim.playing = type === "play";
    sim.frame?.contentWindow?.postMessage(
      { target: "phys-domain", type },
      location.origin,
    );
    this.renderSim(sim);
  }

  // ------------------------------------------------------------ simulation queue
  private enqueue(sim: Sim) {
    if (
      sim.domain === "unknown" ||
      sim.state === "live" ||
      sim.state === "analysing"
    )
      return;
    sim.retry = sim.state === "failed";
    sim.state = "queued";
    this.renderSim(sim);
  }

  async simulateAll(userAsked: boolean) {
    const pending = this.sims.filter(
      (s) => s.domain !== "unknown" && s.state !== "live",
    );
    if (userAsked && !pending.length)
      toast("Every recognised figure on this page is already live.");
    pending.forEach((s) => this.enqueue(s));
    await this.run();
  }

  private async run() {
    if (this.running) return;
    this.running = true;
    const generation = this.generation;
    try {
      for (;;) {
        const next = this.sims.find((s) => s.state === "queued");
        if (!next || generation !== this.generation) break;
        await this.analyse(next);
      }
    } finally {
      if (generation === this.generation) this.running = false;
    }
  }

  private async analyse(sim: Sim): Promise<void> {
    sim.state = "analysing";
    sim.seconds = undefined;
    this.renderSim(sim);
    const prepared = this.preparation(sim.fig, sim.domain);
    const domain = sim.domain;
    if (prepared) {
      let reason: string | undefined;
      try {
        const report = await this.prepare(prepared, sim.retry);
        sim.retry = false;
        if (!this.sims.includes(sim) || sim.domain !== domain) return;
        sim.seconds = report.analysis_seconds;
        sim.needsValues = report.needs_values;
        if (report.state !== "ready") reason = report.reason || "Needs review";
      } catch {
        reason = "Could not prepare this figure. Try again.";
      }
      if (!this.sims.includes(sim) || sim.domain !== domain) return;
      if (reason) {
        sim.state = "failed";
        sim.message = reason;
        this.renderSim(sim);
        return;
      }
    }
    const frame = h("iframe", "sim-frame");
    frame.title = `${DOMAIN_LABEL[sim.domain]} simulation of ${sim.fig.id}`;
    frame.width = String(sim.frameSize.width);
    frame.height = String(sim.frameSize.height);
    frame.style.width = sim.frameSize.width + "px";
    frame.style.height = sim.frameSize.height + "px";
    const source =
      sim.domain === "circuit" && sim.fig.analysis_url
        ? sim.fig.analysis_url
        : sim.fig.crop_url;
    frame.src = domainUrl(sim.domain, source, `${sim.fig.id}.png`) + (prepared ? "&prepared=" + encodeURIComponent(prepared) : "");
    sim.frame = frame;
    this.layer.prepend(frame);
    this.layout();
    return new Promise((resolve) => {
      const timeout = setTimeout(
        () => finish("failed", "The analysis took too long."),
        240_000,
      );
      const finish = (state: SimState, message?: string) => {
        clearTimeout(timeout);
        sim.cancelFrameWait = undefined;
        if (sim.state !== "analysing") return resolve();
        sim.state = state;
        sim.message = message;
        if (state === "failed") {
          frame.remove();
          sim.frame = undefined;
        }
        this.renderSim(sim);
        this.layout();
        resolve();
      };
      sim.cancelFrameWait = () => {
        clearTimeout(timeout);
        sim.cancelFrameWait = undefined;
        resolve();
      };
      (frame as unknown as { finish: typeof finish }).finish = finish;
    });
  }

  private onMessage(event: MessageEvent) {
    if (
      event.origin !== location.origin ||
      event.data?.source !== "phys-domain"
    )
      return;
    const sim = this.sims.find((s) => s.frame?.contentWindow === event.source);
    if (!sim || !sim.frame) return;
    const finish = (
      sim.frame as unknown as { finish?: (s: SimState, m?: string) => void }
    ).finish;
    switch (event.data.type) {
      case "ready":
        sim.seconds ??= event.data.analysis_seconds;
        finish?.("live");
        break;
      case "failed":
        finish?.("failed", event.data.message);
        break;
      case "playback":
        if (sim.playing !== !!event.data.playing) {
          sim.playing = !!event.data.playing;
          this.renderSim(sim);
        }
        break;
      case "geometry":
        sim.geometry = { rect: event.data.rect, frame: event.data.frame };
        this.layout();
        break;
      case "capture":
        this.captures.get(String(event.data.id))?.(event.data.capture ?? null);
        break;
    }
  }

  // ------------------------------------------------------------ pipeline panel
  private step(key: string, state: "todo" | "doing" | "done", t?: string) {
    this.stepState[key] = { state, t };
    this.drawSteps();
  }

  private updatePipeline() {
    const active = this.sims.filter((s) => s.domain !== "unknown");
    if (!active.length) return;
    const live = active.filter((s) => s.state === "live").length;
    const busy = active.some((s) => s.state === "analysing");
    const state =
      live === active.length ? "done" : busy || live ? "doing" : "todo";
    for (const key of ["read", "segment", "simulate"])
      this.stepState[key] = {
        state,
        t: key === "simulate" ? `${live}/${active.length}` : undefined,
      };
    this.drawSteps();
  }

  private drawSteps() {
    this.stepsList.replaceChildren(
      ...STEPS.map(([key, text]) => {
        const s = this.stepState[key] || { state: "todo" };
        const li = h("li", s.state);
        li.innerHTML = `<span class="tick">${s.state === "done" ? "✓" : ""}</span><span>${text}</span><span class="t">${s.t || ""}</span>`;
        return li;
      }),
    );
  }

  // ------------------------------------------------------------ view transform
  private bindPanZoom() {
    let drag: { x: number; y: number; vx: number; vy: number } | null = null;
    this.stage.addEventListener("pointerdown", (e) => {
      if ((e.target as HTMLElement).closest(".fig-chip,.zoom-ctl,iframe"))
        return;
      drag = { x: e.clientX, y: e.clientY, vx: this.view.x, vy: this.view.y };
      this.stage.setPointerCapture(e.pointerId);
      this.stage.classList.add("panning");
    });
    this.stage.addEventListener("pointermove", (e) => {
      if (!drag) return;
      this.fitted = false;
      this.view.x = drag.vx + e.clientX - drag.x;
      this.view.y = drag.vy + e.clientY - drag.y;
      this.layout();
    });
    this.stage.addEventListener("dblclick", (e) => {
      if ((e.target as HTMLElement).closest(".fig-chip,.zoom-ctl,iframe"))
        return;
      this.fit();
    });
    const end = () => {
      drag = null;
      this.stage.classList.remove("panning");
    };
    this.stage.addEventListener("pointerup", end);
    this.stage.addEventListener("pointercancel", end);
    this.stage.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        if (e.ctrlKey || e.metaKey) {
          const r = this.stage.getBoundingClientRect();
          this.zoomBy(
            Math.exp(-e.deltaY * 0.0022),
            e.clientX - r.left,
            e.clientY - r.top,
          );
        } else {
          this.fitted = false;
          this.view.x -= e.deltaX;
          this.view.y -= e.deltaY;
          this.layout();
        }
      },
      { passive: false },
    );
  }

  private zoomBy(factor: number, cx?: number, cy?: number) {
    const r = this.stage.getBoundingClientRect();
    cx ??= r.width / 2;
    cy ??= r.height / 2;
    // From half the fitted size (the whole page with room around it) to 4x.
    const next = Math.min(
      4,
      Math.max(this.fitScale * 0.5, this.view.scale * factor),
    );
    if (next === this.view.scale) return;
    this.fitted = false;
    const k = next / this.view.scale;
    this.view.x = cx - (cx - this.view.x) * k;
    this.view.y = cy - (cy - this.view.y) * k;
    this.view.scale = next;
    this.layout();
  }

  private fit() {
    if (!this.doc) return;
    const info = this.doc.pages[this.page];
    const r = this.stage.getBoundingClientRect();
    if (r.width < 80 || r.height < 80) return; // not laid out yet; the observer refits
    // room for the figure chips above the page and the zoom control below it
    const padX = 32,
      padTop = 56,
      padBottom = 72;
    const scale = Math.min(
      (r.width - padX * 2) / info.width,
      (r.height - padTop - padBottom) / info.height,
    );
    this.fitScale = Math.max(0.05, Math.min(2, scale));
    this.view.scale = this.fitScale;
    this.view.x = (r.width - info.width * this.view.scale) / 2;
    this.view.y =
      padTop +
      Math.max(
        0,
        (r.height - padTop - padBottom - info.height * this.view.scale) / 2,
      );
    this.fitted = true;
    this.layout();
  }

  private reveal(sim: Sim) {
    const r = this.stage.getBoundingClientRect();
    const [x0, y0, x1, y1] = sim.fig.bbox;
    const scale = Math.min(
      2,
      (r.width * 0.7) / (x1 - x0),
      (r.height * 0.7) / (y1 - y0),
    );
    this.view.scale = Math.max(this.view.scale, Math.min(scale, 1.4));
    this.fitted = false;
    this.view.x = r.width / 2 - ((x0 + x1) / 2) * this.view.scale;
    this.view.y = r.height / 2 - ((y0 + y1) / 2) * this.view.scale;
    this.paper.style.transition = "transform 500ms var(--ease)";
    this.layout();
    setTimeout(() => (this.paper.style.transition = ""), 520);
    sim.box.animate(
      [
        { outlineOffset: "12px", opacity: 0.4 },
        { outlineOffset: "2px", opacity: 1 },
      ],
      { duration: 600, easing: "cubic-bezier(0.22, 1, 0.36, 1)" },
    );
  }

  /** Keep at least a third of the page on screen: the canvas is not infinite. */
  private clampView() {
    if (!this.doc) return;
    const info = this.doc.pages[this.page];
    const r = this.stage.getBoundingClientRect();
    if (r.width < 80) return;
    const w = info.width * this.view.scale,
      h = info.height * this.view.scale;
    const keepX = Math.min(w, r.width) / 3,
      keepY = Math.min(h, r.height) / 3;
    this.view.x = Math.min(r.width - keepX, Math.max(keepX - w, this.view.x));
    this.view.y = Math.min(r.height - keepY, Math.max(keepY - h, this.view.y));
  }

  layout() {
    this.clampView();
    const { scale, x, y } = this.view;
    this.paper.style.transform = `translate(${x}px, ${y}px) scale(${scale})`;
    this.zoomOut.textContent = Math.round(scale * 100) + "%";
    // chips sit above their figure; a chip that would collide with an earlier one stacks above it
    const placed: { l: number; t: number; r: number; b: number }[] = [];
    const order = [...this.sims].sort(
      (a, b) => a.fig.bbox[1] - b.fig.bbox[1] || a.fig.bbox[0] - b.fig.bbox[0],
    );
    for (const sim of order) {
      const [x0, y0] = sim.fig.bbox;
      let l = x + x0 * scale,
        t = y + y0 * scale;
      const cw = sim.chip.offsetWidth || 200,
        ch = (sim.chip.offsetHeight || 36) + 6;
      // a chip occupies [t - ch, t] vertically (it is drawn above its anchor point)
      for (let k = 0; k < 6; k++) {
        const hit = placed.find(
          (p) => l < p.r && l + cw > p.l && t - ch < p.b && t > p.t,
        );
        if (!hit) break;
        t = hit.t; // stack directly above the chip it collides with
      }
      placed.push({ l, t: t - ch, r: l + cw, b: t });
      sim.chip.style.left = l + "px";
      sim.chip.style.top = t + "px";
    }
    for (const sim of this.sims) {
      const [x0, y0, x1] = sim.fig.bbox;
      const sx = x + x0 * scale,
        sy = y + y0 * scale;
      const frame = sim.frame;
      if (!frame || this.slot?.sim === sim) continue;
      const g = sim.geometry;
      const visible = !!g && sim.state === "live" && !this.showOriginal;
      frame.classList.toggle("on", visible);
      frame.style.pointerEvents = visible ? "auto" : "none";
      if (!g) {
        frame.style.transform = `translate(${sx}px, ${sy}px) scale(${((x1 - x0) * scale) / sim.frameSize.width})`;
        continue;
      }
      const s = ((x1 - x0) * scale) / g.rect.width;
      frame.style.transform = `translate(${sx - g.rect.x * s}px, ${sy - g.rect.y * s}px) scale(${s})`;
      // Clip to the figure so the page around it stays readable; mechanics keeps a
      // margin (its room for motion is transparent) so a body sliding off the edge
      // of the figure is still seen.
      const m =
        sim.domain === "mechanics"
          ? Math.round(0.12 * Math.max(g.rect.width, g.rect.height))
          : 0;
      const top = Math.max(0, g.rect.y - m),
        left = Math.max(0, g.rect.x - m),
        right = Math.max(0, sim.frameSize.width - g.rect.x - g.rect.width - m),
        bottom = Math.max(
          0,
          sim.frameSize.height - g.rect.y - g.rect.height - m,
        );
      frame.style.clipPath = `inset(${top}px ${right}px ${bottom}px ${left}px)`;
    }
  }

  // ------------------------------------------------------------ lessons
  /** Ask the live figure for its present state and make it a lesson page. */
  async addToLesson(sim: Sim) {
    const frame = sim.frame;
    if (!frame?.contentWindow || sim.state !== "live") return;
    const id = Math.random().toString(36).slice(2);
    const capture = await new Promise<Capture | null>((resolve) => {
      const timer = setTimeout(() => resolve(null), 8000);
      this.captures.set(id, (c) => {
        clearTimeout(timer);
        resolve(c);
      });
      frame.contentWindow!.postMessage(
        { target: "phys-domain", type: "capture", id },
        location.origin,
      );
    });
    this.captures.delete(id);
    if (!capture)
      return toast(
        "That figure could not be captured. Try again once it has finished loading.",
        true,
      );
    this.lessons.add(capture, this.lessonTitle(sim));
  }

  private lessonTitle(sim: Sim) {
    const page =
      this.doc?.pages && this.doc.pages.length > 1
        ? ` · p${this.page + 1}`
        : "";
    return `${DOMAIN_LABEL[sim.domain]} · ${sim.fig.id.toUpperCase()}${page}`;
  }

  // ------------------------------------------------------------ slot and focus
  private slotRect(mode: Mode) {
    if (mode === "focus")
      return { left: 0, top: 0, width: innerWidth, height: innerHeight };
    const width = Math.min(1180, innerWidth - 48);
    const height = Math.min(760, innerHeight - 48);
    return {
      left: (innerWidth - width) / 2,
      top: (innerHeight - height) / 2,
      width,
      height,
    };
  }

  openSlot(sim: Sim, mode: Mode) {
    if (!sim.frame || sim.state !== "live") return;
    if (this.slot && this.slot.sim !== sim) this.closeSlot(true);
    if (this.slot) return this.setSlotMode(mode);
    const frame = sim.frame;
    const from = frame.getBoundingClientRect();
    const scrim = h("div", "scrim");
    scrim.onclick = () => this.closeSlot();
    const card = h("section", "slot");
    card.setAttribute("role", "dialog");
    card.setAttribute(
      "aria-label",
      `${DOMAIN_LABEL[sim.domain]} figure ${sim.fig.id}`,
    );
    const head = h("header", "slot-head");
    const title = h(
      "div",
      "title",
      `<i class="dot" style="--d:${domainVar(sim.domain)}"></i>${DOMAIN_LABEL[sim.domain]} · ${sim.fig.id.toUpperCase()}`,
    );
    const focusBtn = h(
      "button",
      "btn",
      `${icon.focus}<span>Focus canvas</span>`,
    );
    focusBtn.onclick = () =>
      this.setSlotMode(this.slot?.mode === "focus" ? "slot" : "focus");
    const addBtn = h("button", "btn", `${icon.plus}<span>Add to lesson</span>`);
    addBtn.onclick = () => void this.addToLesson(sim);
    const close = h("button", "btn ghost icon", icon.close);
    close.setAttribute("aria-label", "Back to the page");
    close.onclick = () => this.closeSlot();
    head.append(title, addBtn, focusBtn, close);
    const body = h("div", "slot-body");
    card.append(head, body);
    this.root.append(scrim, card);
    this.slot = { sim, card, scrim, mode };
    requestAnimationFrame(() => scrim.classList.add("on"));
    this.placeSlot(mode, from);
    close.focus();
  }

  private placeSlot(mode: Mode, from?: DOMRect) {
    if (!this.slot) return;
    const { card, sim } = this.slot;
    const frame = sim.frame!;
    const rect = this.slotRect(mode);
    Object.assign(card.style, {
      left: rect.left + "px",
      top: rect.top + "px",
      width: rect.width + "px",
      height: rect.height + "px",
      borderRadius: mode === "focus" ? "0" : "",
    });
    // the live iframe moves into the slot body (screen space, fixed position)
    const bodyTop = rect.top + 56;
    const bodyH = rect.height - 56;
    frame.classList.add("on");
    Object.assign(frame.style, {
      position: "fixed",
      zIndex: "61",
      left: rect.left + "px",
      top: bodyTop + "px",
      width: rect.width + "px",
      height: bodyH + "px",
      clipPath: mode === "focus" ? "none" : `inset(0 round 0 0 24px 24px)`,
      pointerEvents: "auto",
      transformOrigin: `0 -56px`,
    });
    frame.width = String(Math.round(rect.width));
    frame.height = String(Math.round(bodyH));
    const figWidth = Math.round(rect.width * (rect.width > 900 ? 0.6 : 0.5));
    frame.contentWindow?.postMessage(
      { target: "phys-domain", type: "mode", mode, figWidth },
      location.origin,
    );
    if (from) {
      // FLIP: start as the figure on the page, grow into the slot
      const sx = from.width / rect.width,
        sy = from.height / rect.height;
      const t = `translate(${from.left - rect.left}px, ${from.top - rect.top}px) scale(${sx}, ${sy})`;
      for (const el of [card, frame]) {
        el.style.transition = "none";
        el.style.transform = t;
      }
      card.style.opacity = "0.4";
      void card.offsetWidth;
      for (const el of [card, frame]) {
        el.style.transition =
          "transform 500ms cubic-bezier(0.22, 1, 0.36, 1), opacity 500ms cubic-bezier(0.22, 1, 0.36, 1)";
        el.style.transform = "none";
      }
      card.style.opacity = "1";
    } else {
      frame.style.transform = "none";
    }
  }

  private setSlotMode(mode: Mode) {
    if (!this.slot) return;
    this.slot.mode = mode;
    const { card, sim } = this.slot;
    const frame = sim.frame!;
    for (const el of [card, frame])
      el.style.transition =
        "left 500ms var(--ease), top 500ms var(--ease), width 500ms var(--ease), height 500ms var(--ease)";
    this.placeSlot(mode);
    const label = card.querySelector(".slot-head .btn span");
    if (label)
      label.textContent = mode === "focus" ? "Back to slot" : "Focus canvas";
  }

  closeSlot(immediate = false) {
    const slot = this.slot;
    if (!slot) return;
    this.slot = undefined;
    const { card, scrim, sim } = slot;
    const frame = sim.frame;
    const restore = () => {
      card.remove();
      scrim.remove();
      if (!frame) return;
      Object.assign(frame.style, {
        position: "",
        zIndex: "",
        left: "0",
        top: "0",
        width: sim.frameSize.width + "px",
        height: sim.frameSize.height + "px",
        transition: "",
        transformOrigin: "0 0",
      });
      frame.width = String(sim.frameSize.width);
      frame.height = String(sim.frameSize.height);
      frame.contentWindow?.postMessage(
        { target: "phys-domain", type: "mode", mode: "overlay" },
        location.origin,
      );
      this.layout();
    };
    if (immediate) return restore();
    scrim.classList.remove("on");
    card.style.transition =
      "opacity 300ms var(--ease), transform 300ms var(--ease)";
    card.style.opacity = "0";
    card.style.transform = "scale(0.98)";
    if (frame) {
      frame.style.transition = "opacity 300ms var(--ease)";
      frame.style.opacity = "0";
    }
    setTimeout(() => {
      restore();
      if (frame) {
        frame.style.opacity = "";
        frame.style.transition = "";
      }
    }, 300);
  }
}
