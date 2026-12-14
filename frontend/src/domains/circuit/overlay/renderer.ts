import type { Netlist, Solution, Component, OCRText } from "../types";
import { drawTextEvidence, textAt } from "./text-evidence";
import { fitView } from "./view";
import { drawFlow, readFlow, smoothReference, flowing } from "./flow";
import {
  drawTraceIssues,
  type TraceIssue,
  type GhostPart,
} from "../ui/trace-issues";
import { format, t } from "../../../shell/language";
import { overlap, placeBadge, placePartBadge, type Rect } from "./labels";
import { supported } from "../solver/mna";
export const imageToCanvas = (
  p: number[],
  width: number,
  imageWidth: number,
): [number, number] => [
  (p[0] * width) / imageWidth,
  (p[1] * width) / imageWidth,
];
export const canvasToImage = (
  p: number[],
  width: number,
  imageWidth: number,
): [number, number] => [
  (p[0] * imageWidth) / width,
  (p[1] * imageWidth) / width,
];
export class Renderer {
  image = new Image();
  imageReady = false;
  flow = readFlow();
  phase = 0;
  last = 0;
  selected = "";
  electron = false;
  paused = false;
  showImage = true;
  edit = false;
  texts: OCRText[] = [];
  showText = false;
  issues: TraceIssue[] = [];
  ghosts: GhostPart[] = [];
  highlightedIssue = "";
  selectedWire = "";
  compareNet?: Netlist;
  preview?: {
    line?: [number, number][];
    box?: [number, number, number, number];
    snap?: [number, number];
  };
  zoom = 1;
  labelMode: "compact" | "full" | "off" = "compact";
  currentReference: number | null = null;
  offsets = new Map<string, number>();
  reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  constructor(public canvas: HTMLCanvasElement) {
    matchMedia("(prefers-reduced-motion: reduce)").addEventListener(
      "change",
      (e) => (this.reduced = e.matches),
    );
  }
  setImage(url: string) {
    this.imageReady = false;
    this.canvas.dataset.imageReady = "false";
    this.currentReference = null;
    this.offsets.clear();
    this.issues = [];
    this.ghosts = [];
    this.highlightedIssue = "";
    this.selectedWire = "";
    this.preview = undefined;
    this.compareNet = undefined;
    this.zoom = 1;
    const shell = this.canvas.parentElement;
    if (shell) shell.style.width = "100%";
    this.image.onload = () => {
      this.imageReady = true;
      this.canvas.dataset.imageReady = "true";
    };
    this.image.onerror = () => {
      this.imageReady = false;
      this.canvas.dataset.imageReady = "false";
    };
    this.image.src = url;
  }
  hit(x: number, y: number, net: Netlist): Component | undefined {
    return [...net.components]
      .reverse()
      .find(
        (c) =>
          x >= c.bbox[0] - 8 &&
          x <= c.bbox[2] + 8 &&
          y >= c.bbox[1] - 15 &&
          y <= c.bbox[3] + 8,
      );
  }
  view(net: Netlist) {
    const mobile = innerWidth < 768;
    // The layout viewport, not innerHeight: on a phone innerHeight grows as the
    // address bar hides while scrolling, which rescaled the circuit mid-scroll.
    const screenHeight = document.documentElement.clientHeight || innerHeight;
    const base = fitView(
      this.canvas.clientWidth / this.zoom,
      net.image.width,
      net.image.height,
      mobile ? 420 : 400,
      Math.max(
        mobile ? 420 : 400,
        Math.min(
          mobile ? 620 : 720,
          screenHeight * (innerWidth < 900 ? 0.68 : 0.76),
        ),
      ),
    );
    return {
      ...base,
      width: base.width * this.zoom,
      height: base.height * this.zoom,
      scale: base.scale * this.zoom,
      x: base.x * this.zoom,
      y: base.y * this.zoom,
    };
  }
  clientToImage(x: number, y: number, net: Netlist): [number, number] {
    const rect = this.canvas.getBoundingClientRect(),
      view = this.view(net);
    return [
      (x - rect.left - view.x) / view.scale,
      (y - rect.top - view.y) / view.scale,
    ];
  }
  imageToScreen(xy: number[], net: Netlist): [number, number] {
    const rect = this.canvas.getBoundingClientRect(),
      view = this.view(net);
    return [
      rect.left + view.x + xy[0] * view.scale,
      rect.top + view.y + xy[1] * view.scale,
    ];
  }
  render(net: Netlist, solution: Solution, now: number) {
    const elapsed = this.last ? Math.min(0.1, (now - this.last) / 1000) : 0;
    if (!this.paused) this.phase += elapsed;
    this.last = now;
    const canvas = this.canvas,
      dpr = Math.min(devicePixelRatio || 1, 2),
      width = canvas.clientWidth,
      view = this.view(net),
      height = view.height;
    if (
      canvas.width !== Math.round(width * dpr) ||
      canvas.height !== Math.round(height * dpr)
    ) {
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      canvas.style.height = height + "px";
    }
    const ctx = canvas.getContext("2d")!,
      scale = view.scale;
    Object.assign(canvas.dataset, {
      viewScale: String(scale),
      viewX: String(view.x),
      viewY: String(view.y),
      viewWidth: String(width),
    });
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.setTransform(
      dpr * scale,
      0,
      0,
      dpr * scale,
      dpr * view.x,
      dpr * view.y,
    );
    if (this.imageReady && this.showImage) {
      ctx.globalAlpha = 0.82;
      ctx.drawImage(this.image, 0, 0, net.image.width, net.image.height);
      ctx.globalAlpha = 1;
    }
    this.currentReference = smoothReference(
      this.currentReference,
      Object.values(solution.segment_currents),
      elapsed,
    );
    const hi = Math.max(1, ...Object.values(solution.node_voltages)),
      lo = Math.min(0, ...Object.values(solution.node_voltages));
    const count = drawFlow(ctx, net, solution, {
      scale,
      zoom: this.zoom,
      elapsed,
      now,
      reference: this.currentReference,
      settings: this.flow,
      offsets: this.offsets,
      paused: this.paused,
      reduced: this.reduced,
      electron: this.electron,
      editing: this.edit,
      dark: document.documentElement.dataset.theme === "dark",
    });
    const hasCurrent = Object.values(solution.segment_currents).some(flowing);
    canvas.dataset.flowParticles = String(count);
    canvas.dataset.flowState = hasCurrent ? "flowing" : "no-current";
    canvas.dataset.flowReference = String(this.currentReference);
    const flowState = document.querySelector<HTMLElement>(
      "[data-testid=flow-state]",
    );
    if (flowState) {
      const key = hasCurrent ? "flow.active" : "flow.zero";
      if (flowState.dataset.i18n !== key || flowState.textContent !== t(key)) {
        flowState.dataset.i18n = key;
        flowState.textContent = t(key);
      }
    }
    ctx.globalAlpha = 1;
    // On a phone the figure is drawn small: a smaller badge keeps the readings
    // from covering the printed values beside them.
    const fontSize = Math.max(10, (width < 520 ? 9 : 11) / scale);
    for (const warning of net.warnings) {
      if (
        warning.code !== "inferred_junction" &&
        warning.ref?.startsWith("xy:")
      ) {
        const [x, y] = warning.ref.slice(3).split(",").map(Number);
        ctx.strokeStyle = "#c15b00";
        ctx.lineWidth = 2 / scale;
        ctx.beginPath();
        ctx.arc(x, y, 9 / scale, 0, Math.PI * 2);
        ctx.stroke();
      }
    }
    ctx.font = `500 ${fontSize}px 'Noto Sans Bengali', sans-serif`;
    const occupied: Rect[] = net.components.map((c) => [
      c.bbox[0] - 3,
      c.bbox[1] - 3,
      c.bbox[2] + 3,
      c.bbox[3] + 3,
    ]);
    occupied.push(...this.texts.map((item) => item.bbox as Rect));
    // Printed values and the badges already drawn: text that must not be covered.
    const writing: Rect[] = this.texts.map((item) => item.bbox as Rect);
    // Printed values in the bundled example have no OCR evidence: protect the
    // usual above-body label zone too, rather than hiding them with readings.
    for (const c of net.components) {
      const [x, y, r, b] = c.bbox;
      const zone: Rect =
        r - x >= b - y ? [x - 8, y - 25, r + 8, y] : [r, y - 5, r + 70, b + 5];
      occupied.push(zone);
      if (!this.texts.length) writing.push(zone);
    }
    for (const s of net.wire_graph.segments)
      for (let k = 1; k < s.polyline.length; k++) {
        const a = s.polyline[k - 1],
          b = s.polyline[k];
        occupied.push([
          Math.min(a[0], b[0]) - 2,
          Math.min(a[1], b[1]) - 2,
          Math.max(a[0], b[0]) + 2,
          Math.max(a[1], b[1]) + 2,
        ]);
      }
    for (const c of net.components) {
      const [x1, y1, x2, y2] = c.bbox,
        reading = solution.components[c.id],
        selected = c.id === this.selected,
        bypass = solution.short_circuit.bypassed.includes(c.id);
      if (bypass || c.disabled) {
        ctx.fillStyle = "#ffffffb0";
        ctx.fillRect(x1 - 3, y1 - 3, x2 - x1 + 6, y2 - y1 + 6);
      }
      const uncertain = c.confidence < 0.65 || c.value.confidence < 0.65;
      if (!supported.has(c.type)) {
        ctx.fillStyle = "#fff1cc";
        ctx.fillRect(x1 - 4, y1 - 4, x2 - x1 + 8, y2 - y1 + 8);
        ctx.save();
        ctx.setLineDash([5, 3]);
        ctx.strokeStyle = "#9b391b";
        ctx.lineWidth = 2 / scale;
        ctx.strokeRect(x1 - 4, y1 - 4, x2 - x1 + 8, y2 - y1 + 8);
        ctx.restore();
        ctx.fillStyle = "#672309";
        ctx.fillText(t("ui.unknown_short"), x1 + 2, (y1 + y2) / 2);
      }
      ctx.save();
      ctx.setLineDash(uncertain ? [4, 4] : []);
      ctx.strokeStyle = selected
        ? "#e15c30"
        : uncertain
          ? "#b48b32"
          : "#7d9e9633";
      ctx.lineWidth = selected ? 2 / scale : 1 / scale;
      ctx.strokeRect(x1 - 3, y1 - 3, x2 - x1 + 6, y2 - y1 + 6);
      ctx.restore();
      if (c.type === "switch") {
        this.drawSwitch(ctx, c, scale);
      } else if (
        supported.has(c.type) &&
        (!this.imageReady || !this.showImage)
      ) {
        this.symbol(ctx, c);
      }
      const internalLabel =
        c.internal_resistance != null
          ? this.texts.find(
              (item) =>
                item.outcome === "assigned" &&
                item.assigned_to === c.id &&
                (item.role === "internal" ||
                  item.parsed?.source_internal_resistance !== undefined),
            )
          : undefined;
      const compound = internalLabel?.parsed?.source_internal_resistance;
      const updatedInternal =
        c.internal_resistance != null &&
        c.internal_resistance !==
          (compound ?? internalLabel?.parsed?.number ?? 0);
      const edits: string[] = [];
      if (
        (c.value.status === "user" ||
          (this.labelMode !== "off" &&
            ["given", "solved"].includes(c.value.status) &&
            !["ammeter", "voltmeter", "galvanometer", "ground"].includes(
              c.type,
            )) ||
          (updatedInternal && compound !== undefined)) &&
        c.value.number !== null &&
        c.type !== "switch" &&
        c.value.unit
      ) {
        const value = format(
          c.value.number,
          c.value.unit === "ohm" ? "Ω" : c.value.unit,
        );
        const label = this.texts.find(
          (item) =>
            item.outcome === "assigned" &&
            item.assigned_to === c.id &&
            ["value", "combined"].includes(item.role ?? "") &&
            (item.parsed?.unit === c.value.unit || item.parsed?.unit == null),
        );
        let text =
          label?.role === "combined" && label.parsed?.label
            ? label.parsed.label + " = " + value
            : value;
        if (compound !== undefined && c.internal_resistance != null)
          text += ", " + format(c.internal_resistance, "Ω");
        if (!this.drawBoundLabel(ctx, label, text, net)) edits.push(text);
      }
      if (
        updatedInternal &&
        compound === undefined &&
        c.internal_resistance != null
      ) {
        const value = "r = " + format(c.internal_resistance, "Ω");
        if (!this.drawBoundLabel(ctx, internalLabel, value, net))
          edits.push(value);
      }
      const edited = edits.join(", ");
      if (this.labelMode !== "off" || edited) {
        const current = !supported.has(c.type)
          ? t("ui.unknown_short")
          : reading
            ? format(reading.current, "A")
            : "—";
        const compact = edited || current;
        const name = (c.label || c.id) + (uncertain && !edited ? " ?" : "");
        let text = [name, edited, current].filter(Boolean).join(" · ");
        if (this.labelMode === "full" && reading)
          text += ` · ${format(reading.v_drop, "V")} · ${format(reading.power, "W")}`;
        const placement = placePartBadge(
          c.bbox,
          [
            [ctx.measureText(text).width + 12, fontSize + 8],
            [ctx.measureText(compact).width + 12, fontSize + 8],
          ],
          occupied,
          net.image.width,
          net.image.height,
        );
        if (placement.compact) text = compact;
        const textWidth = ctx.measureText(text).width + 12,
          placed = placement.rect;
        // No free spot left: leave the reading to the readouts panel rather than
        // print it over another value. The selected part always shows its badge.
        const covers = writing.some((o) => overlap(placed, o));
        if (!covers || selected || edited) {
          occupied.push(placed);
          writing.push(placed);
          const bx = placed[0],
            by = placed[1] + fontSize + 3;
          ctx.fillStyle = selected
            ? "#203e3b"
            : c.value.status === "assumed"
              ? "#fff3d4"
              : c.value.status === "solved"
                ? "#def1e5"
                : "#f0f5f3";
          ctx.beginPath();
          ctx.roundRect(bx, by - fontSize - 3, textWidth, fontSize + 8, 4);
          ctx.fill();
          ctx.fillStyle = selected
            ? "white"
            : c.value.status === "assumed"
              ? "#775f26"
              : "#23433d";
          ctx.fillText(text, bx + 6, by);
        }
      }
      if (c.type === "capacitor" && reading) {
        const ratio = Math.min(
          1,
          Math.abs(reading.v_drop) / Math.max(1, hi - lo),
        );
        ctx.fillStyle = "#318b89";
        ctx.fillRect(x1, y2 + 4, (x2 - x1) * ratio, 3);
      }
      if (this.edit) {
        ctx.fillStyle = "#d45f30";
        for (const terminal of c.terminals) {
          ctx.beginPath();
          ctx.arc(...terminal.xy, 3 / scale, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }
    const shown = new Set<string>();
    for (const p of net.wire_graph.points.filter(
      (p) => p.kind === "junction",
    )) {
      if (this.labelMode === "off") break;
      if (shown.has(p.node)) continue;
      shown.add(p.node);
      ctx.beginPath();
      ctx.arc(...p.xy, 3, 0, Math.PI * 2);
      ctx.fillStyle = "#214c4a";
      ctx.fill();
      const label = `${net.nodes.find((n) => n.id === p.node)?.label || p.node}: ${format(solution.node_voltages[p.node] || 0, "V")}`;
      ctx.fillStyle = "#fff";
      const w = ctx.measureText(label).width;
      let tx = Math.max(2, Math.min(net.image.width - w - 6, p.xy[0] + 5)),
        ty =
          p.xy[1] + fontSize + 10 > net.image.height
            ? p.xy[1] - fontSize - 8
            : p.xy[1] + 4;
      const placed = placeBadge(
        [tx, ty, tx + w + 5, ty + fontSize + 5],
        [1, 0],
        occupied,
        net.image.width,
        net.image.height,
      );
      occupied.push(placed);
      tx = placed[0];
      ty = placed[1];
      ctx.fillRect(tx, ty, w + 5, fontSize + 5);
      ctx.fillStyle = "#425950";
      ctx.fillText(label, tx + 2, ty + fontSize);
    }
    if (this.showText) drawTextEvidence(ctx, net, this.texts, scale);
    // Trace issues (loose wire ends, unattached terminals) are correction hints for
    // the editor. On a live figure in the page or focus view they read as stray red
    // rings on the drawing, so there they appear only while correcting the circuit
    // or when the student opens a specific issue.
    const embedded = Boolean(document.documentElement.dataset.embed);
    if (!embedded || this.edit || this.highlightedIssue)
      drawTraceIssues(
        ctx,
        this.issues,
        scale,
        this.highlightedIssue,
        this.reduced ? 0 : now / 1000,
      );
    if (this.compareNet) {
      ctx.save();
      ctx.globalAlpha = 0.3;
      ctx.strokeStyle = "#763DD5";
      ctx.lineWidth = 3 / scale;
      for (const segment of this.compareNet.wire_graph.segments) {
        ctx.beginPath();
        ctx.moveTo(...segment.polyline[0]);
        for (const p of segment.polyline.slice(1)) ctx.lineTo(...p);
        ctx.stroke();
      }
      for (const c of this.compareNet.components)
        ctx.strokeRect(
          c.bbox[0],
          c.bbox[1],
          c.bbox[2] - c.bbox[0],
          c.bbox[3] - c.bbox[1],
        );
      ctx.restore();
    }
    const selectedWire = net.wire_graph.segments.find(
      (s) => s.id === this.selectedWire,
    );
    ctx.save();
    ctx.strokeStyle = "#00689D";
    ctx.lineWidth = 3 / scale;
    if (selectedWire) {
      ctx.beginPath();
      ctx.moveTo(...selectedWire.polyline[0]);
      for (const p of selectedWire.polyline.slice(1)) ctx.lineTo(...p);
      ctx.stroke();
    }
    if (this.preview) {
      ctx.setLineDash([6 / scale, 4 / scale]);
      if (this.preview.line) {
        ctx.beginPath();
        ctx.moveTo(...this.preview.line[0]);
        for (const p of this.preview.line.slice(1)) ctx.lineTo(...p);
        ctx.stroke();
      }
      if (this.preview.box) {
        const [x, y, right, bottom] = this.preview.box;
        ctx.strokeRect(x, y, right - x, bottom - y);
      }
      if (this.preview.snap) {
        ctx.setLineDash([]);
        ctx.beginPath();
        ctx.arc(...this.preview.snap, 12 / scale, 0, Math.PI * 2);
        ctx.stroke();
      }
    }
    ctx.restore();
  }
  textHit(x: number, y: number) {
    return this.showText ? textAt(this.texts, x, y) : undefined;
  }
  private drawSwitch(
    ctx: CanvasRenderingContext2D,
    c: Component,
    scale: number,
  ) {
    const [x, y, r, b] = c.bbox;
    const [hinge, contact] = c.terminals.map((t) => t.xy);
    const dx = contact[0] - hinge[0],
      dy = contact[1] - hinge[1];
    const angle = c.switch_closed ? 0 : -Math.PI / 7;
    ctx.save();
    ctx.fillStyle = "#fff";
    ctx.fillRect(x, y, r - x, b - y);
    ctx.strokeStyle = "#c74a24";
    ctx.lineWidth = Math.max(1.5, 2 / scale);
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(...hinge);
    ctx.lineTo(
      hinge[0] + dx * Math.cos(angle) - dy * Math.sin(angle),
      hinge[1] + dy * Math.cos(angle) + dx * Math.sin(angle),
    );
    ctx.stroke();
    for (const point of [hinge, contact]) {
      ctx.beginPath();
      ctx.arc(
        ...point,
        Math.max(1.5, Math.min(3, Math.hypot(dx, dy) * 0.08)),
        0,
        2 * Math.PI,
      );
      ctx.fill();
      ctx.stroke();
    }
    ctx.restore();
  }
  private drawBoundLabel(
    ctx: CanvasRenderingContext2D,
    label: OCRText | undefined,
    value: string,
    net: Netlist,
  ) {
    if (
      !label ||
      label.assignments?.some((a) => a.component_id !== label.assigned_to)
    )
      return false;
    let [x, y, r, b] = label.bbox;
    const originalArea = (r - x) * (b - y);
    for (const part of net.components) {
      const [left, top, right, bottom] = part.bbox;
      if (left >= r || right <= x || top >= b || bottom <= y) continue;
      const cuts: Rect[] = [
        [x, y, left, b],
        [right, y, r, b],
        [x, y, r, top],
        [x, bottom, r, b],
      ];
      const area = ([a, t, c, d]: Rect) =>
        Math.max(0, c - a) * Math.max(0, d - t);
      const best = cuts.sort((first, second) => area(second) - area(first))[0];
      if (area(best) < 0.75 * originalArea) return false;
      [x, y, r, b] = best;
    }
    if (r <= x || b <= y) return false;
    ctx.save();
    ctx.fillStyle = "#fff";
    ctx.fillRect(x, y, r - x, b - y);
    ctx.fillStyle = "#174b46";
    ctx.font = `600 ${b - y}px sans-serif`;
    ctx.textBaseline = "middle";
    ctx.fillText(value, x, (y + b) / 2, r - x);
    ctx.restore();
    return true;
  }
  symbol(ctx: CanvasRenderingContext2D, c: Component) {
    const [a, b] = c.terminals.map((t) => t.xy),
      mx = (a[0] + b[0]) / 2,
      my = (a[1] + b[1]) / 2;
    ctx.save();
    ctx.translate(mx, my);
    ctx.rotate(Math.atan2(b[1] - a[1], b[0] - a[0]));
    const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
    ctx.strokeStyle = c.virtual ? "#e15c30" : "#31534f";
    ctx.fillStyle = "#fff";
    ctx.lineWidth = 2;
    ctx.beginPath();
    if (c.type === "capacitor") {
      ctx.moveTo(-length / 2, 0);
      ctx.lineTo(-4, 0);
      ctx.moveTo(-4, -12);
      ctx.lineTo(-4, 12);
      ctx.moveTo(4, -12);
      ctx.lineTo(4, 12);
      ctx.moveTo(4, 0);
      ctx.lineTo(length / 2, 0);
    } else if (
      ["dc_source", "battery", "ac_source", "current_source"].includes(c.type)
    ) {
      ctx.arc(
        0,
        0,
        Math.max(
          3,
          Math.min(length, c.bbox[2] - c.bbox[0], c.bbox[3] - c.bbox[1]) / 2,
        ),
        0,
        Math.PI * 2,
      );
      ctx.fill();
      ctx.fillStyle = "#31534f";
      ctx.fillText("+", -8, 4);
      ctx.fillText("−", 3, 4);
    } else {
      ctx.moveTo(-length / 2, 0);
      for (let i = 1; i < 9; i++)
        ctx.lineTo(-length / 2 + (length * i) / 9, i % 2 ? 7 : -7);
      ctx.lineTo(length / 2, 0);
    }
    ctx.stroke();
    ctx.restore();
  }
  export() {
    const a = document.createElement("a");
    a.download = "circuit-overlay.png";
    a.href = this.canvas.toDataURL("image/png");
    a.click();
  }
}
