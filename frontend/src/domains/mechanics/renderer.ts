import { inclineOf } from "./archetypes/common";
import { canvasDpr } from "../../shell";
import type {
  Scene,
  Params,
  Drawables,
  Point,
  State,
  Trajectory,
  Body,
} from "./types";
import { archetypes } from "./archetypes";
import { read, RAD } from "./archetypes/common";
import { valueAt } from "./validate";
import { labelQuantity, liveLabelText } from "./labels";
import {
  reconstruct,
  rectRegion,
  clearStrayInk,
  reconstructionCheck,
  paperLuminance,
  type Region,
} from "./background";
import { isAssumedSurface, isAssumedPart } from "./readiness";
import { direction } from "./mirror";

/** Frame-zero anchor tolerance: 1 px, or 0.25% of the page diagonal on large
 * pages (a printed 35° drawn at 35.5° puts a bob ~3 px from its drawn place). */
export const anchorLimit = (s: Scene) =>
  Math.max(
    FRAME0_LIMITS.anchorErrorPx,
    0.0025 * Math.hypot(s.image.width, s.image.height),
  );
/** Acceptable rebuild error for paper with the given grain (see FRAME0_LIMITS).
 * A smooth rebuild of grainy or stained paper (photographed and aged pages)
 * differs from the true paper by about twice its grain; that still reads as paper,
 * while refusing to lift leaves a placeholder moving over the unmoved print. */
export const backgroundLimit = (texture = 0) =>
  Math.max(FRAME0_LIMITS.backgroundError, 2.25 * texture);
export const FRAME0_LIMITS = {
  meanAbsolute: 2,
  fractionOver16: 0.005,
  anchorErrorPx: 1,
  /** Mean absolute channel error when nearby untouched paper is rebuilt. */
  backgroundError: 8,
};
export interface Frame0Report {
  mean_absolute_channel: number | null;
  fraction_over_16: number | null;
  max_anchor_error_px: number | null;
  background_error: number | null;
  passed: boolean;
  /** Where frame zero differs most: [x, y, pixels over 16] per 48 px cell. */
  hotspots?: [number, number, number][];
}
export interface RenderOptions {
  forces: boolean;
  components: boolean;
  trail: boolean;
  original: boolean;
  marker: boolean;
  handles: boolean;
  text?: (key: string) => string;
  number?: (value: number, places: number) => string;
}
interface Sprite {
  canvas: HTMLCanvasElement;
  x: number;
  y: number;
}
function canvas(w: number, h: number) {
  const c = document.createElement("canvas");
  c.width = Math.ceil(w);
  c.height = Math.ceil(h);
  return c;
}
function path(ctx: CanvasRenderingContext2D, points: Point[]) {
  ctx.beginPath();
  points.forEach((p, i) => (i ? ctx.lineTo(...p) : ctx.moveTo(...p)));
}
function line(
  ctx: CanvasRenderingContext2D,
  points: Point[],
  color: string,
  width: number,
) {
  if (points.length < 2) return;
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  path(ctx, points);
  ctx.stroke();
}
function hatched(
  ctx: CanvasRenderingContext2D,
  points: Point[],
  color: string,
  width: number,
) {
  line(ctx, points, color, width);
  const a = points[0],
    b = points.at(-1)!,
    len = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const ux = (b[0] - a[0]) / len,
    uy = (b[1] - a[1]) / len;
  for (let d = 12; d < len; d += 15)
    line(
      ctx,
      [
        [a[0] + ux * d - uy * 3, a[1] + uy * d + ux * 3],
        [a[0] + ux * d - uy * 11 - ux * 7, a[1] + uy * d + ux * 11 - uy * 7],
      ],
      color,
      1,
    );
}
function arrow(
  ctx: CanvasRenderingContext2D,
  a: Point,
  b: Point,
  color: string,
  label?: string,
  dashed = false,
) {
  ctx.setLineDash(dashed ? [5, 3] : []);
  line(ctx, [a, b], color, 2);
  ctx.setLineDash([]);
  const angle = Math.atan2(b[1] - a[1], b[0] - a[0]);
  ctx.fillStyle = color;
  path(ctx, [
    b,
    [b[0] - 10 * Math.cos(angle - 0.45), b[1] - 10 * Math.sin(angle - 0.45)],
    [b[0] - 10 * Math.cos(angle + 0.45), b[1] - 10 * Math.sin(angle + 0.45)],
  ]);
  ctx.closePath();
  ctx.fill();
  if (label) {
    ctx.font = 'bold 14px "Noto Sans Bengali", sans-serif';
    ctx.lineWidth = 4;
    ctx.strokeStyle = "#fffef7";
    ctx.strokeText(label, b[0] + 4, b[1] - 4);
    ctx.fillText(label, b[0] + 4, b[1] - 4);
  }
}
function maskPoints(body: Body): Point[] {
  return body.mask.map((p) => {
    const dx = p[0] - body.anchor[0],
      dy = p[1] - body.anchor[1],
      r = Math.hypot(dx, dy) || 1;
    return [p[0] + (4 * dx) / r, p[1] + (4 * dy) / r];
  });
}
function bounds(
  points: Point[],
  padding = 0,
): [number, number, number, number] {
  return [
    Math.floor(Math.min(...points.map((p) => p[0])) - padding),
    Math.floor(Math.min(...points.map((p) => p[1])) - padding),
    Math.ceil(Math.max(...points.map((p) => p[0])) + padding),
    Math.ceil(Math.max(...points.map((p) => p[1])) + padding),
  ];
}
/** Archetypes whose body carries its printed force arrows along as it moves. */
const MOVES_PRINTED_FORCES = new Set<string>([
  "incline_block",
  "incline_pulley",
  "table_pulley",
  "atwood",
  "collision_1d",
  "spring_mass",
  "pendulum",
]);
/** All lifted layers are cut from source pixels; no model, API, or image synthesis. */
export class MechanicsRenderer {
  background: HTMLCanvasElement;
  frame0: Frame0Report = {
    mean_absolute_channel: null,
    fraction_over_16: null,
    max_anchor_error_px: null,
    background_error: null,
    passed: false,
  };
  /** Measured reconstruction error per body on untouched paper of the same size. */
  backgroundChecks: {
    body: string;
    error: number;
    texture?: number;
    window: number[];
  }[] = [];
  degraded = false;
  warnings: string[] = [];
  confidence = 1;
  padding = { left: 32, top: 32, right: 32, bottom: 32 };
  dpr = canvasDpr(globalThis.devicePixelRatio);
  private bodySprites = new Map<string, Sprite>();
  private labelSprites = new Map<string, Sprite>();
  private pulleySprites = new Map<string, Sprite>();
  private springSprites = new Map<string, HTMLCanvasElement>();
  /** The printed launch arrow, cut from the page: redrawn rotated and stretched. */
  /** The page with every bound label rebuilt as paper: live labels are written on it. */
  private labelPaper: HTMLCanvasElement | null = null;
  private launchSprite: { sprite: Sprite; tail: Point; head: Point } | null =
    null;
  /** Printed force arrows (and their letters) attached to a body: lifted from the
   * page and carried with it, so N, mg and f never stay behind at the start. */
  /** Straight printed ropes and rods, lifted as ink: turned and stretched about
   * their first end, so the printed string itself swings with the bob. */
  private linkSprites = new Map<string, { sprite: Sprite; a: Point; b: Point }>();
  private forceSprites = new Map<
    string,
    { sprite: Sprite; turns: boolean }[]
  >();
  private predictedPaths = new Map<string, Point[]>();
  private source: HTMLCanvasElement;
  private liftRisk = false;
  private maskUnmeasured = false;
  private changedLabelPaths = new Set<string>();
  constructor(
    readonly scene: Scene,
    readonly image: HTMLImageElement,
    recognition: Scene = scene,
  ) {
    for (const binding of scene.bindings) {
      try {
        if (
          valueAt(scene, binding.path).number !==
            valueAt(recognition, binding.path).number ||
          binding.labels.some(
            (id) =>
              scene.annotations.find((a) => a.id === id)?.geometry.text !==
              recognition.annotations.find((a) => a.id === id)?.geometry.text,
          )
        )
          this.changedLabelPaths.add(binding.path);
      } catch {
        /* Newly authored Values have no original printed label. */
      }
    }
    this.source = canvas(scene.image.width, scene.image.height);
    this.source.getContext("2d")!.drawImage(image, 0, 0);
    this.maskUnmeasured = scene.warnings.some((w) =>
      ["mask_unmeasured", "mask_invalid"].includes(w.code),
    );
    this.liftRisk = this.maskUnmeasured;
    // Vacated regions are rebuilt from their surroundings. Measure how well that
    // rebuild reproduces nearby untouched paper of each body's size; a texture
    // the rebuild cannot reproduce keeps every original pixel and uses overlays.
    const pixels = this.source
      .getContext("2d")!
      .getImageData(0, 0, scene.image.width, scene.image.height).data;
    const paper = paperLuminance(pixels, scene.image.width, scene.image.height);
    let worst = 0;
    for (const b of scene.bodies) {
      const check = reconstructionCheck(
        pixels,
        scene.image.width,
        scene.image.height,
        b.bbox,
        paper,
      );
      if (!check) continue;
      this.backgroundChecks.push({ body: b.id, ...check });
      worst = Math.max(worst, check.error);
      // Grainy paper is rebuilt as smooth paper: compare with its own grain.
      if (check.error > backgroundLimit(check.texture)) this.liftRisk = true;
    }
    this.frame0.background_error = this.backgroundChecks.length ? worst : null;
    this.background = canvas(scene.image.width, scene.image.height);
    this.buildLayers();
  }
  static async load(scene: Scene, url: string, recognition: Scene = scene) {
    const img = new Image();
    img.src = url;
    await img.decode();
    if (
      img.naturalWidth !== scene.image.width ||
      img.naturalHeight !== scene.image.height
    )
      throw new Error("Source dimensions differ from scene");
    return new MechanicsRenderer(scene, img, recognition);
  }
  private cut(points: Point[]): Sprite {
    const [x, y, x1, y1] = bounds(points, 2),
      result = canvas(x1 - x, y1 - y),
      ctx = result.getContext("2d")!;
    ctx.translate(-x, -y);
    path(ctx, points);
    ctx.closePath();
    ctx.clip();
    ctx.drawImage(this.source, 0, 0);
    return { canvas: result, x, y };
  }
  /** Rasterise a filled polygon or a stroked polyline into a hole region. */
  private region(points: Point[], stroke = 0): Region | null {
    const [x, y, x1, y1] = bounds(points, stroke / 2 + 2),
      w = this.scene.image.width,
      h = this.scene.image.height;
    const x0 = Math.max(0, x),
      y0 = Math.max(0, y),
      cx = Math.min(w, x1),
      cy = Math.min(h, y1);
    if (cx <= x0 || cy <= y0) return null;
    const c = canvas(cx - x0, cy - y0),
      ctx = c.getContext("2d")!;
    ctx.translate(-x0, -y0);
    ctx.fillStyle = ctx.strokeStyle = "#000";
    if (stroke) {
      ctx.lineWidth = stroke;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      path(ctx, points);
      ctx.stroke();
    } else {
      path(ctx, points);
      ctx.closePath();
      ctx.fill();
    }
    const alpha = ctx.getImageData(0, 0, c.width, c.height).data,
      mask = new Uint8Array(c.width * c.height);
    for (let i = 0; i < mask.length; i++)
      mask[i] = alpha[i * 4 + 3] > 0 ? 1 : 0;
    return { x: x0, y: y0, width: c.width, height: c.height, mask };
  }
  private buildLayers() {
    const s = this.scene,
      ctx = this.background.getContext("2d")!,
      w = s.image.width,
      h = s.image.height;
    ctx.drawImage(this.source, 0, 0);
    const holes: (Region | null)[] = [],
      bodyHoles: (Region | null)[] = [];
    for (const b of s.bodies) {
      if (isAssumedPart(b.id)) continue; // not in the image: drawn, never cut
      const points = maskPoints(b);
      this.bodySprites.set(b.id, this.cut(points));
      const hole = this.region(points);
      holes.push(hole);
      bodyHoles.push(hole);
    }
    for (const b of s.bodies)
      for (const id of b.label_ids) {
        const a = s.annotations.find((a) => a.id === id),
          box = a?.geometry.bbox;
        if (!box) continue;
        // Interior labels already belong to the mask sprite.
        if (
          box[0] >= b.bbox[0] &&
          box[1] >= b.bbox[1] &&
          box[2] <= b.bbox[2] &&
          box[3] <= b.bbox[3]
        )
          continue;
        const [x, y, x1, y1] = box,
          points: Point[] = [
            [x - 2, y - 2],
            [x1 + 2, y - 2],
            [x1 + 2, y1 + 2],
            [x - 2, y1 + 2],
          ];
        this.labelSprites.set(id, this.cut(points));
        holes.push(rectRegion(x - 2, y - 2, x1 - x + 4, y1 - y + 4, w, h));
      }
    for (const link of s.links) {
      if (isAssumedPart(link.id)) continue;
      holes.push(
        this.region(
          link.polyline,
          link.type === "spring" ? 30 : s.frame.stroke_px + 6,
        ),
      );
      if (link.type === "spring") {
        const a = link.a.point,
          b = link.b.point,
          len = Math.hypot(b[0] - a[0], b[1] - a[1]);
        const sprite = canvas(len, 28),
          c = sprite.getContext("2d")!;
        c.translate(0, 14);
        c.rotate(-Math.atan2(b[1] - a[1], b[0] - a[0]));
        c.drawImage(this.source, -a[0], -a[1]);
        this.springSprites.set(link.id, sprite);
      }
    }
    for (const pulley of s.pulleys) {
      if (isAssumedPart(pulley.id)) continue;
      const [x, y] = pulley.center,
        r = pulley.radius_px + 3,
        points: Point[] = Array.from({ length: 128 }, (_, i) => [
          x + r * Math.cos((i * Math.PI) / 64),
          y + r * Math.sin((i * Math.PI) / 64),
        ]);
      this.pulleySprites.set(pulley.id, this.cut(points));
      holes.push(this.region(points));
    }
    for (const a of s.annotations.filter(
      (a) =>
        a.id === "launch" ||
        (s.archetype === "projectile" && a.id.startsWith("velocity")),
    )) {
      const points = a.geometry.points,
        tail = points[0],
        head = points.at(-1)!,
        length = Math.hypot(head[0] - tail[0], head[1] - tail[1]);
      if (points.length >= 2 && length > 8) {
        // A band around the printed arrow: shaft plus arrowhead width.
        const half = Math.max(8, 0.09 * length, 3 * s.frame.stroke_px),
          ux = (head[0] - tail[0]) / length,
          uy = (head[1] - tail[1]) / length,
          nx = -uy * half,
          ny = ux * half,
          lead = 0.5 * half;
        const band: Point[] = [
          [tail[0] - ux * lead + nx, tail[1] - uy * lead + ny],
          [head[0] + ux * lead + nx, head[1] + uy * lead + ny],
          [head[0] + ux * lead - nx, head[1] + uy * lead - ny],
          [tail[0] - ux * lead - nx, tail[1] - uy * lead - ny],
        ];
        this.launchSprite = { sprite: this.cut(band), tail, head };
        holes.push(this.region(band));
        continue;
      }
      const [x, y, x1, y1] = bounds(points, 12);
      holes.push(rectRegion(x, y, x1 - x, y1 - y, w, h));
    }
    const data = ctx.getImageData(0, 0, w, h),
      paper = paperLuminance(data.data, w, h);
    const forces = this.forceBands()
      .map((band) => ({ ...band, region: this.arrowRegion(band.points, data.data, paper) }))
      .filter((f) => f.region);
    for (const f of forces) holes.push(f.region);
    for (const hole of holes)
      if (hole) reconstruct(data.data, w, h, hole, paper);
    // Vacated body and arrow regions keep only the static lines passing beneath.
    const keep = this.staticLineMask();
    for (const hole of [...bodyHoles, ...forces.map((f) => f.region)])
      if (hole) clearStrayInk(data.data, w, h, hole, keep, paper);
    ctx.putImageData(data, 0, 0);
    this.liftForces(forces as { body: string; turns: boolean; region: Region }[]);
    this.liftStraightLinks(data.data, paper);
    this.buildLabelPaper(paper);
    for (const repair of s.repairs)
      for (const segment of repair.segments)
        line(ctx, segment, s.frame.ink_color, s.frame.stroke_px);
    this.continueSupports(ctx);
  }
  /** A support line runs on under the body that stood on it: inside each vacated
   * body outline the slope or floor is redrawn in its own printed colour. */
  private continueSupports(ctx: CanvasRenderingContext2D) {
    const s = this.scene,
      src = this.source.getContext("2d")!,
      W = s.image.width,
      H = s.image.height;
    const bodies = s.bodies.filter((b) => !isAssumedPart(b.id));
    const inside = (x: number, y: number) =>
      bodies.some(
        (b) => x >= b.bbox[0] - 6 && x <= b.bbox[2] + 6 && y >= b.bbox[1] - 6 && y <= b.bbox[3] + 6,
      );
    for (const sf of s.surfaces) {
      if (isAssumedSurface(sf) || sf.polyline.length < 2) continue;
      // the line's colour: darkest samples along it, away from the bodies
      const samples: [number, number, number, number][] = [];
      const a = sf.polyline[0],
        b = sf.polyline[sf.polyline.length - 1],
        n = 80;
      for (let i = 0; i <= n; i++) {
        const x = Math.round(a[0] + ((b[0] - a[0]) * i) / n),
          y = Math.round(a[1] + ((b[1] - a[1]) * i) / n);
        if (x < 2 || y < 2 || x >= W - 2 || y >= H - 2 || inside(x, y)) continue;
        const d = src.getImageData(x - 2, y - 2, 5, 5).data;
        let best = 0;
        for (let k = 4; k < d.length; k += 4)
          if (d[k] + d[k + 1] + d[k + 2] < d[best] + d[best + 1] + d[best + 2]) best = k;
        samples.push([d[best], d[best + 1], d[best + 2], d[best] + d[best + 1] + d[best + 2]]);
      }
      if (samples.length < 4) continue;
      samples.sort((u, v) => u[3] - v[3]);
      const mid = samples[Math.floor(samples.length / 2)];
      const colour = `rgb(${mid[0]},${mid[1]},${mid[2]})`;
      for (const body of bodies) {
        ctx.save();
        path(ctx, maskPoints(body));
        ctx.closePath();
        ctx.clip();
        line(ctx, sf.polyline, colour, Math.max(2, s.frame.stroke_px * 1.2));
        ctx.restore();
      }
    }
  }
  /** Bands around printed force arrows whose tail lies on a moving body, plus the
   * printed letter next to each arrowhead (N, mg, f, T...). */
  private forceBands() {
    const s = this.scene,
      bands: { body: string; points: Point[]; turns: boolean }[] = [];
    if (!MOVES_PRINTED_FORCES.has(s.archetype)) return bands;
    const bound = new Set(s.bindings.flatMap((b) => b.labels));
    const used = new Set<string>();
    for (const force of s.forces) {
      const body = s.bodies.find((b) => b.id === force.body);
      if (!body || isAssumedPart(body.id)) continue;
      const [x0, y0, x1, y1] = body.bbox,
        reach = 0.25 * Math.max(x1 - x0, y1 - y0) + 12,
        [tx, ty] = force.tail;
      if (tx < x0 - reach || tx > x1 + reach || ty < y0 - reach || ty > y1 + reach)
        continue;
      const tail = force.tail,
        head = force.head,
        length = Math.hypot(head[0] - tail[0], head[1] - tail[1]);
      if (length < 10) continue;
      // wide enough for a printed arrowhead; only the arrow's own ink is lifted
      const half = Math.max(10, 0.1 * length, 4 * s.frame.stroke_px),
        ux = (head[0] - tail[0]) / length,
        uy = (head[1] - tail[1]) / length,
        nx = -uy * half,
        ny = ux * half,
        lead = 1.2 * half;
      // A pendulum's tension points along its string and turns with it.
      let turns = false;
      if (s.archetype === "pendulum" && s.links[0]) {
        const pivot = s.links[0].a.point,
          px = pivot[0] - tail[0],
          py = pivot[1] - tail[1],
          pl = Math.hypot(px, py) || 1;
        turns = (px * ux + py * uy) / pl > 0.94;
      }
      bands.push({
        body: body.id,
        turns,
        points: [
          [tail[0] - ux * lead + nx, tail[1] - uy * lead + ny],
          [head[0] + ux * lead + nx, head[1] + uy * lead + ny],
          [head[0] + ux * lead - nx, head[1] + uy * lead - ny],
          [tail[0] - ux * lead - nx, tail[1] - uy * lead - ny],
        ],
      });
      // the printed letter at the arrowhead travels with its arrow
      const near = 0.3 * length + 30;
      let best: { id: string; box: number[]; d: number } | null = null;
      for (const a of s.annotations) {
        const box = a.geometry.bbox;
        if (a.type !== "label" || !box || bound.has(a.id) || used.has(a.id)) continue;
        if (body.label_ids.includes(a.id)) continue;
        const cx = (box[0] + box[2]) / 2,
          cy = (box[1] + box[3]) / 2,
          d = Math.hypot(cx - head[0], cy - head[1]);
        if (d < near && Math.max(box[2] - box[0], box[3] - box[1]) < 0.8 * length + 40 && (!best || d < best.d))
          best = { id: a.id, box, d };
      }
      if (best) {
        used.add(best.id);
        const [a, b, c, d] = best.box;
        bands.push({
          body: body.id,
          turns,
          points: [
            [a - 3, b - 3],
            [c + 3, b - 3],
            [c + 3, d + 3],
            [a - 3, d + 3],
          ],
        });
      }
    }
    return bands;
  }
  /** Image-sized mask of the static support lines (slopes, floors, walls, ceilings). */
  private staticLineMask() {
    const s = this.scene,
      c = canvas(s.image.width, s.image.height),
      ctx = c.getContext("2d")!;
    ctx.strokeStyle = "#000";
    ctx.lineCap = "round";
    ctx.lineWidth = 2 * s.frame.stroke_px + 4;
    for (const sf of s.surfaces) {
      if (sf.polyline.length < 2 || isAssumedSurface(sf)) continue;
      path(ctx, sf.polyline);
      ctx.stroke();
    }
    for (const r of s.repairs)
      for (const seg of r.segments) {
        if (seg.length < 2) continue;
        path(ctx, seg);
        ctx.stroke();
      }
    const a = ctx.getImageData(0, 0, c.width, c.height).data,
      keep = new Uint8Array(c.width * c.height);
    for (let k = 0; k < keep.length; k++) keep[k] = a[k * 4 + 3] > 0 ? 1 : 0;
    return keep;
  }
  /** The printed arrow's own ink inside its band: dark or coloured pixels, minus the
   * slope, floor and rope lines it lies on (those stay printed on the page). */
  private arrowRegion(
    points: Point[],
    pixels: Uint8ClampedArray,
    paper: number,
    guardLines = true,
  ): Region | null {
    const base = this.region(points);
    if (!base) return null;
    const s = this.scene,
      W = s.image.width,
      lines = canvas(base.width, base.height),
      lc = lines.getContext("2d")!;
    lc.translate(-base.x, -base.y);
    lc.strokeStyle = "#000";
    lc.lineCap = "round";
    lc.lineWidth = 2 * s.frame.stroke_px + 4;
    const statics = guardLines
      ? [
          ...s.surfaces.map((v) => v.polyline),
          ...s.links.filter((l) => !isAssumedPart(l.id)).map((l) => l.polyline),
        ]
      : [];
    for (const polyline of statics) {
      if (polyline.length < 2) continue;
      path(lc, polyline);
      lc.stroke();
    }
    const onLine = lc.getImageData(0, 0, base.width, base.height).data;
    const keep = new Uint8Array(base.mask.length);
    for (let y = 0; y < base.height; y++)
      for (let x = 0; x < base.width; x++) {
        const k = y * base.width + x;
        if (!base.mask[k]) continue;
        const i = ((base.y + y) * W + base.x + x) * 4,
          r = pixels[i],
          g = pixels[i + 1],
          b = pixels[i + 2],
          lum = (r * 299 + g * 587 + b * 114) / 1000,
          chroma = Math.max(r, g, b) - Math.min(r, g, b);
        // On a support line only a coloured arrow can be told apart from the line.
        if (onLine[k * 4 + 3] > 0) {
          if (chroma > 60 && lum < paper - 12) keep[k] = 1;
          continue;
        }
        if (lum < paper - (guardLines ? 45 : 20) || (chroma > 60 && lum < paper - 12)) keep[k] = 1;
      }
    // one pixel of anti-aliased edge around the ink
    const mask = new Uint8Array(keep.length);
    let any = false;
    for (let y = 0; y < base.height; y++)
      for (let x = 0; x < base.width; x++) {
        const k = y * base.width + x;
        if (!base.mask[k]) continue;
        if (onLine[k * 4 + 3] > 0 && !keep[k]) continue;
        for (let dy = -1; dy <= 1 && !mask[k]; dy++)
          for (let dx = -1; dx <= 1; dx++) {
            const xx = x + dx,
              yy = y + dy;
            if (xx < 0 || yy < 0 || xx >= base.width || yy >= base.height) continue;
            if (keep[yy * base.width + xx]) {
              mask[k] = 1;
              any = true;
              break;
            }
          }
      }
    return any ? { ...base, mask } : null;
  }
  private liftStraightLinks(_: Uint8ClampedArray, paper: number) {
    this.linkSprites.clear();
    const s = this.scene;
    const pixels = this.source
      .getContext("2d")!
      .getImageData(0, 0, s.image.width, s.image.height).data;
    for (const link of s.links) {
      if (isAssumedPart(link.id) || link.type === "spring") continue;
      const pts = link.polyline;
      if (pts.length < 2) continue;
      const a = pts[0],
        b = pts[pts.length - 1],
        len = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (len < 12) continue;
      const ux = (b[0] - a[0]) / len,
        uy = (b[1] - a[1]) / len;
      // straight only: every vertex within 3 px of the chord
      if (pts.some((p) => Math.abs((p[0] - a[0]) * uy - (p[1] - a[1]) * ux) > 3)) continue;
      const half = s.frame.stroke_px / 2 + 4,
        nx = -uy * half,
        ny = ux * half;
      const band: Point[] = [
        [a[0] + nx, a[1] + ny],
        [b[0] + nx, b[1] + ny],
        [b[0] - nx, b[1] - ny],
        [a[0] - nx, a[1] - ny],
      ];
      const region = this.arrowRegion(band, pixels, paper, false);
      if (!region) continue;
      const c = canvas(region.width, region.height),
        ctx = c.getContext("2d")!;
      ctx.drawImage(this.source, -region.x, -region.y);
      const img = ctx.getImageData(0, 0, region.width, region.height);
      for (let k = 0; k < region.mask.length; k++)
        if (!region.mask[k]) img.data[k * 4 + 3] = 0;
      ctx.putImageData(img, 0, 0);
      this.linkSprites.set(link.id, {
        sprite: { canvas: c, x: region.x, y: region.y },
        a: [a[0], a[1]],
        b: [b[0], b[1]],
      });
    }
  }
  /** Cut the arrow ink from the page as a sprite carried by its body. */
  private liftForces(forces: { body: string; turns: boolean; region: Region }[]) {
    this.forceSprites.clear();
    for (const { body, turns, region } of forces) {
      const c = canvas(region.width, region.height),
        ctx = c.getContext("2d")!;
      ctx.drawImage(this.source, -region.x, -region.y);
      const img = ctx.getImageData(0, 0, region.width, region.height);
      for (let k = 0; k < region.mask.length; k++)
        if (!region.mask[k]) img.data[k * 4 + 3] = 0;
      ctx.putImageData(img, 0, 0);
      const list = this.forceSprites.get(body) ?? [];
      list.push({ sprite: { canvas: c, x: region.x, y: region.y }, turns });
      this.forceSprites.set(body, list);
    }
  }
  private drawForceSprites(ctx: CanvasRenderingContext2D, draw: Drawables) {
    for (const b of draw.bodies) {
      const list = this.forceSprites.get(b.id);
      if (!list) continue;
      const source = this.scene.bodies.find((v) => v.id === b.id);
      if (!source) continue;
      for (const { sprite, turns } of list) {
        ctx.save();
        ctx.translate(...b.anchor);
        if (turns) ctx.rotate(b.rotation);
        ctx.drawImage(
          sprite.canvas,
          sprite.x - source.anchor[0],
          sprite.y - source.anchor[1],
        );
        ctx.restore();
      }
    }
  }
  private buildLabelPaper(paper: number) {
    const s = this.scene,
      w = s.image.width,
      h = s.image.height,
      ids = new Set(s.bindings.flatMap((b) => b.labels));
    if (!ids.size) return;
    const c = canvas(w, h),
      ctx = c.getContext("2d")!;
    ctx.drawImage(this.source, 0, 0);
    const data = ctx.getImageData(0, 0, w, h);
    for (const a of s.annotations) {
      const box = ids.has(a.id) ? a.geometry.bbox : null;
      if (!box) continue;
      const region = rectRegion(
        box[0] - 3,
        box[1] - 3,
        box[2] - box[0] + 6,
        box[3] - box[1] + 6,
        w,
        h,
      );
      if (region) reconstruct(data.data, w, h, region, paper);
    }
    ctx.putImageData(data, 0, 0);
    this.labelPaper = c;
  }
  backgroundHash(params: Params = {}, st?: State) {
    let background = this.background;
    if (st) {
      background = canvas(this.scene.image.width, this.scene.image.height);
      this.staticBackground(
        background.getContext("2d")!,
        params,
        archetypes[this.scene.archetype].layout(this.scene, params, st),
      );
    }
    const data = background
      .getContext("2d")!
      .getImageData(0, 0, background.width, background.height).data;
    let h = 2166136261;
    for (const value of data) h = Math.imul(h ^ value, 16777619);
    return (h >>> 0).toString(16);
  }
  private staticBackground(
    ctx: CanvasRenderingContext2D,
    params: Params,
    draw: Drawables,
  ) {
    const s = this.scene;
    ctx.drawImage(this.background, 0, 0);
    // Only an unlocked geometry change can replace static source strokes.
    const changed = s.bindings.filter(
      (b) =>
        b.class === "geometry" &&
        b.path in params &&
        params[b.path] !== valueAt(s, b.path).number,
    );
    if (!changed.length) return;
    const edited = s.surfaces.filter(
      (surface) =>
        JSON.stringify(surface.polyline) !==
        JSON.stringify(draw.surfaces.find((v) => v.id === surface.id)!.points),
    );
    for (const surface of edited)
      line(ctx, surface.polyline, s.frame.paper_color, 28);
    for (const surface of edited) {
      const target = draw.surfaces.find((v) => v.id === surface.id)!;
      hatched(ctx, target.points, s.frame.ink_color, s.frame.stroke_px);
      // Repair intersections cleared with the old surface, within that affected area.
      const [x, y, x1, y1] = bounds(surface.polyline, 16);
      ctx.save();
      ctx.beginPath();
      ctx.rect(x, y, x1 - x, y1 - y);
      ctx.clip();
      for (const other of draw.surfaces.filter(
        (v) => !edited.some((e) => e.id === v.id),
      ))
        hatched(ctx, other.points, s.frame.ink_color, s.frame.stroke_px);
      ctx.restore();
    }
    for (const a of s.annotations.filter(
      (a) => a.type === "angle_arc" && a.geometry.bbox,
    )) {
      const b = a.geometry.bbox!;
      ctx.fillStyle = s.frame.paper_color;
      ctx.fillRect(b[0] - 3, b[1] - 3, b[2] - b[0] + 6, b[3] - b[1] + 6);
      ctx.save();
      ctx.beginPath();
      ctx.rect(b[0] - 3, b[1] - 3, b[2] - b[0] + 6, b[3] - b[1] + 6);
      ctx.clip();
      for (const surface of draw.surfaces)
        hatched(ctx, surface.points, s.frame.ink_color, s.frame.stroke_px);
      ctx.restore();
      const sf = inclineOf(s);
      if (!sf) continue;
      const rise = read(s, params, `surfaces.${sf.id}.angle_deg`) * RAD,
        mirrored = direction(s) < 0;
      ctx.beginPath();
      // A mirrored slope's angle opens to the left of its foot.
      ctx.arc(
        (b[0] + b[2]) / 2,
        (b[1] + b[3]) / 2,
        (b[2] - b[0]) / 2,
        mirrored ? Math.PI : -rise,
        mirrored ? Math.PI + rise : 0,
      );
      ctx.strokeStyle = s.frame.ink_color;
      ctx.lineWidth = s.frame.stroke_px;
      ctx.stroke();
    }
  }
  private moving(
    ctx: CanvasRenderingContext2D,
    draw: Drawables,
    params: Params,
    numeric?: (value: number, places: number) => string,
  ) {
    ctx.save(); // Live label typography must not leak into overlays or later frames.
    const s = this.scene;
    for (const l of draw.links) {
      if (isAssumedPart(l.id)) continue;
      const source = s.links.find((v) => v.id === l.id)!;
      if (source.type === "spring") {
        const sprite = this.springSprites.get(l.id)!,
          a = l.points[0],
          b = l.points.at(-1)!,
          length = Math.hypot(b[0] - a[0], b[1] - a[1]);
        const lead = 12,
          coil = Math.max(1, sprite.width - 2 * lead),
          target = Math.max(1, length - 2 * lead);
        ctx.save();
        ctx.translate(...a);
        ctx.rotate(Math.atan2(b[1] - a[1], b[0] - a[0]));
        ctx.drawImage(sprite, 0, 0, lead, 28, 0, -14, lead, 28);
        ctx.drawImage(sprite, lead, 0, coil, 28, lead, -14, target, 28);
        ctx.drawImage(
          sprite,
          sprite.width - lead,
          0,
          lead,
          28,
          length - lead,
          -14,
          lead,
          28,
        );
        ctx.restore();
      } else if (this.linkSprites.has(l.id) && l.points.length >= 2) {
        // the printed string, turned and stretched from its source pose
        const { sprite, a, b } = this.linkSprites.get(l.id)!,
          ca = l.points[0],
          cb = l.points[l.points.length - 1],
          ls = Math.hypot(b[0] - a[0], b[1] - a[1]),
          lc = Math.hypot(cb[0] - ca[0], cb[1] - ca[1]),
          ts = Math.atan2(b[1] - a[1], b[0] - a[0]),
          tc = Math.atan2(cb[1] - ca[1], cb[0] - ca[0]);
        ctx.save();
        ctx.translate(ca[0], ca[1]);
        ctx.rotate(tc);
        ctx.scale(lc / ls, 1);
        ctx.rotate(-ts);
        ctx.translate(-a[0], -a[1]);
        ctx.drawImage(sprite.canvas, sprite.x, sprite.y);
        ctx.restore();
      } else line(ctx, l.points, s.frame.ink_color, s.frame.stroke_px);
    }
    for (const pulley of draw.pulleys) {
      if (isAssumedPart(pulley.id)) continue;
      const source = s.pulleys.find((v) => v.id === pulley.id)!,
        sprite = this.pulleySprites.get(pulley.id)!;
      ctx.save();
      ctx.translate(...pulley.center);
      ctx.rotate(pulley.rotation);
      ctx.drawImage(
        sprite.canvas,
        sprite.x - source.center[0],
        sprite.y - source.center[1],
      );
      ctx.restore();
    }
    const launch = s.annotations.find(
      (a) =>
        a.id === "launch" ||
        (s.archetype === "projectile" && a.id.startsWith("velocity")),
    );
    if (launch) {
      const source = s.bodies[0],
        h = read(s, params, "params.launch_height"),
        sourceH = read(s, {}, "params.launch_height"),
        S = s.frame.px_per_m.number!;
      const anchor: Point = [
          source.anchor[0],
          source.anchor[1] - (h - sourceH) * S,
        ],
        a = read(s, params, "params.launch_angle") * RAD,
        v = read(s, params, "params.launch_speed");
      const printed = this.launchSprite,
        v0 = read(s, {}, "params.launch_speed");
      if (printed && v0 > 0) {
        // The printed arrow itself, turned to the live angle and stretched by v/v0.
        const { sprite, tail, head } = printed,
          before = Math.atan2(head[1] - tail[1], head[0] - tail[0]),
          after = Math.atan2(-Math.sin(a), direction(s) * Math.cos(a)),
          turned =
            Math.abs(a - read(s, {}, "params.launch_angle") * RAD) > 1e-9;
        ctx.save();
        ctx.translate(
          tail[0] + anchor[0] - source.anchor[0],
          tail[1] + anchor[1] - source.anchor[1],
        );
        ctx.rotate(turned ? after : before);
        ctx.scale(Math.max(0.05, v / v0), 1);
        ctx.rotate(-before);
        ctx.drawImage(sprite.canvas, sprite.x - tail[0], sprite.y - tail[1]);
        ctx.restore();
      } else
        arrow(
          ctx,
          anchor,
          [
            anchor[0] + direction(s) * 2.5 * v * Math.cos(a),
            anchor[1] - 2.5 * v * Math.sin(a),
          ],
          s.frame.ink_color,
        );
    }
    for (const b of draw.bodies) {
      if (isAssumedPart(b.id)) continue;
      const source = s.bodies.find((v) => v.id === b.id)!,
        sprite = this.bodySprites.get(b.id)!;
      ctx.save();
      ctx.translate(...b.anchor);
      ctx.rotate(b.rotation);
      ctx.drawImage(
        sprite.canvas,
        sprite.x - source.anchor[0],
        sprite.y - source.anchor[1],
      );
      for (const id of source.label_ids) {
        const label = this.labelSprites.get(id);
        if (label)
          ctx.drawImage(
            label.canvas,
            label.x - source.anchor[0],
            label.y - source.anchor[1],
          );
      }
      for (const binding of s.bindings.filter((binding) =>
        binding.labels.some((id) => source.label_ids.includes(id)),
      )) {
        if (
          !this.changedLabelPaths.has(binding.path) &&
          (!(binding.path in params) ||
            params[binding.path] === valueAt(s, binding.path).number)
        )
          continue;
        for (const id of binding.labels) {
          const label = s.annotations.find((a) => a.id === id),
            box = label?.geometry.bbox;
          if (!box) continue;
          const current = labelQuantity(
            s,
            binding.path,
            label.geometry.text ?? "",
            params,
          );
          liveLabel(
            ctx,
            s,
            [
              box[0] - source.anchor[0],
              box[1] - source.anchor[1],
              box[2] - source.anchor[0],
              box[3] - source.anchor[1],
            ],
            label.geometry.text ?? "",
            current,
            numeric,
            this.labelPaper,
            source.anchor,
          );
        }
      }
      ctx.restore();
    }
    this.drawForceSprites(ctx, draw);
    // Bound labels outside body masks follow the same Value overrides.
    for (const binding of s.bindings.filter(
      (b) =>
        this.changedLabelPaths.has(b.path) ||
        (b.path in params && params[b.path] !== valueAt(s, b.path).number),
    ))
      for (const id of binding.labels) {
        if (s.bodies.some((b) => b.label_ids.includes(id))) continue;
        const a = s.annotations.find((a) => a.id === id),
          box = a?.geometry.bbox;
        if (!box) continue;
        const current = labelQuantity(
          s,
          binding.path,
          a.geometry.text ?? "",
          params,
        );
        liveLabel(
          ctx,
          s,
          box as [number, number, number, number],
          a.geometry.text ?? "",
          current,
          numeric,
          this.labelPaper,
        );
      }
    ctx.restore();
  }
  showSource(target: HTMLCanvasElement) {
    const s = this.scene,
      w = s.image.width + 64,
      h = s.image.height + 64;
    target.width = w * this.dpr;
    target.height = h * this.dpr;
    target.style.width = `${w}px`;
    target.style.height = `${h}px`;
    const ctx = target.getContext("2d")!;
    ctx.scale(this.dpr, this.dpr);
    ctx.fillStyle = s.frame.paper_color;
    ctx.fillRect(0, 0, w, h);
    ctx.drawImage(this.source, 32, 32);
  }
  compose(params: Params, st: State) {
    const output = canvas(this.scene.image.width, this.scene.image.height),
      ctx = output.getContext("2d")!;
    const draw = archetypes[this.scene.archetype].layout(
      this.scene,
      params,
      st,
    );
    this.staticBackground(ctx, params, draw);
    this.moving(ctx, draw, params);
    return output;
  }
  renderFrame0Check(st: State): Frame0Report {
    const edits = this.changedLabelPaths;
    this.changedLabelPaths = new Set();
    const composed = this.compose({}, st),
      a = this.source
        .getContext("2d")!
        .getImageData(0, 0, composed.width, composed.height).data;
    const b = composed
      .getContext("2d")!
      .getImageData(0, 0, composed.width, composed.height).data;
    this.changedLabelPaths = edits;
    let total = 0,
      over = 0;
    const CELL = 48,
      cols = Math.ceil(composed.width / CELL),
      cells = new Map<number, number>();
    for (let i = 0; i < a.length; i += 4) {
      let exceeds = false;
      for (let c = 0; c < 3; c++) {
        const diff = Math.abs(a[i + c] - b[i + c]);
        total += diff;
        exceeds ||= diff > 16;
      }
      if (exceeds) {
        over++;
        const px = (i / 4) % composed.width,
          py = Math.floor(i / 4 / composed.width),
          cell = Math.floor(py / CELL) * cols + Math.floor(px / CELL);
        cells.set(cell, (cells.get(cell) ?? 0) + 1);
      }
    }
    const hotspots = [...cells]
      .sort((x, y) => y[1] - x[1])
      .slice(0, 8)
      .map(([cell, n]): [number, number, number] => [
        (cell % cols) * CELL,
        Math.floor(cell / cols) * CELL,
        n,
      ]);
    const mean = total / (3 * composed.width * composed.height),
      fraction = over / (composed.width * composed.height);
    const layout = archetypes[this.scene.archetype].layout(this.scene, {}, st);
    let anchorError = 0;
    for (const body of this.scene.bodies) {
      const target = layout.bodies.find((b) => b.id === body.id);
      anchorError = Math.max(
        anchorError,
        target
          ? Math.hypot(
              target.anchor[0] - body.anchor[0],
              target.anchor[1] - body.anchor[1],
            )
          : Math.hypot(this.scene.image.width, this.scene.image.height),
      );
    }
    this.frame0 = {
      mean_absolute_channel: mean,
      fraction_over_16: fraction,
      max_anchor_error_px: anchorError,
      background_error: this.frame0.background_error,
      hotspots,
      passed:
        mean <= FRAME0_LIMITS.meanAbsolute &&
        fraction <= FRAME0_LIMITS.fractionOver16 &&
        anchorError <= anchorLimit(this.scene),
    };
    this.degraded = !this.frame0.passed || this.liftRisk;
    this.warnings = [
      ...(!this.frame0.passed ? ["render_mismatch"] : []),
      ...(this.liftRisk ? ["source_lift_approximate"] : []),
    ];
    this.confidence = this.degraded ? 0.5 : 1;
    return this.frame0;
  }
  /** Why the untouched source is shown with overlays, with the measured numbers. */
  explain(): { code: string; detail: string }[] {
    const f = this.frame0,
      rows: { code: string; detail: string }[] = [];
    if (f.mean_absolute_channel !== null && !f.passed)
      rows.push({
        code: "render_mismatch",
        detail: `mean ${f.mean_absolute_channel.toFixed(2)}/${FRAME0_LIMITS.meanAbsolute} · >16: ${(f.fraction_over_16! * 100).toFixed(2)}%/${FRAME0_LIMITS.fractionOver16 * 100}% · anchor ${f.max_anchor_error_px!.toFixed(2)}/${anchorLimit(this.scene).toFixed(1)} px`,
      });
    if (this.liftRisk)
      rows.push({
        code: "source_lift_approximate",
        detail: this.maskUnmeasured
          ? "body outline unmeasured"
          : `background rebuild error ${f.background_error?.toFixed(1)}/${FRAME0_LIMITS.backgroundError}`,
      });
    if (this.warnings.includes("trajectory_extent_limit"))
      rows.push({ code: "trajectory_extent_limit", detail: "" });
    return rows;
  }
  fitTrajectory(run: Trajectory, params: Params) {
    let minX = 0,
      minY = 0,
      maxX = this.scene.image.width,
      maxY = this.scene.image.height;
    this.predictedPaths.clear();
    for (let i = 0; i < run.states.length; i += 8) {
      const draw = archetypes[this.scene.archetype].layout(
        this.scene,
        params,
        run.states[i],
      );
      for (const b of draw.bodies) {
        minX = Math.min(minX, b.anchor[0] - 60);
        minY = Math.min(minY, b.anchor[1] - 60);
        maxX = Math.max(maxX, b.anchor[0] + 60);
        maxY = Math.max(maxY, b.anchor[1] + 60);
        const points = this.predictedPaths.get(b.id) ?? [];
        points.push(b.anchor);
        this.predictedPaths.set(b.id, points);
      }
    }
    this.padding = {
      left: Math.ceil(32 - minX),
      top: Math.ceil(32 - minY),
      right: Math.ceil(maxX - this.scene.image.width + 32),
      bottom: Math.ceil(maxY - this.scene.image.height + 32),
    };
    const w = this.scene.image.width + this.padding.left + this.padding.right,
      h = this.scene.image.height + this.padding.top + this.padding.bottom;
    const checked = this.frame0.mean_absolute_channel !== null;
    this.warnings = checked && !this.frame0.passed ? ["render_mismatch"] : [];
    this.degraded = (checked && !this.frame0.passed) || this.liftRisk;
    if (this.liftRisk) this.warnings.push("source_lift_approximate");
    this.confidence = checked ? (this.degraded ? 0.5 : 1) : 0;
    if (
      w * this.dpr > 16000 ||
      h * this.dpr > 16000 ||
      w * h * this.dpr ** 2 > 32000000
    ) {
      this.padding = { left: 32, top: 32, right: 32, bottom: 32 };
      this.warnings.push("trajectory_extent_limit");
      this.degraded = true;
      this.confidence = 0.5;
    }
  }
  render(
    target: HTMLCanvasElement,
    params: Params,
    st: State,
    run: Trajectory,
    options: RenderOptions,
  ) {
    const text = options.text ?? ((key: string) => key);
    const numeric =
      options.number ??
      ((value: number, places: number) => value.toFixed(places));
    const s = this.scene,
      pad = this.padding,
      w = s.image.width + pad.left + pad.right,
      h = s.image.height + pad.top + pad.bottom;
    if (target.width !== w * this.dpr || target.height !== h * this.dpr) {
      target.width = w * this.dpr;
      target.height = h * this.dpr;
      target.style.width = `${w}px`;
      target.style.height = `${h}px`;
    }
    const ctx = target.getContext("2d")!;
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    ctx.textBaseline = "alphabetic";
    ctx.fillStyle = s.frame.paper_color;
    // Laid over the printed page, the room left for motion stays transparent so
    // the page around the figure shows through; only moving parts are drawn there.
    const onPage =
      typeof document !== "undefined" &&
      document.documentElement.dataset.embed === "overlay";
    if (onPage) {
      ctx.clearRect(0, 0, w, h);
      ctx.fillRect(pad.left, pad.top, s.image.width, s.image.height);
    } else ctx.fillRect(0, 0, w, h);
    ctx.translate(pad.left, pad.top);
    const floors = s.surfaces.filter(
      (sf) => sf.type === "floor" && !isAssumedSurface(sf),
    );
    for (const floor of floors.filter(
      (sf) =>
        sf.polyline[0][1] === Math.max(...floors.map((f) => f.polyline[0][1])),
    )) {
      const y = floor.polyline[0][1];
      line(
        ctx,
        [
          [-pad.left, y],
          [0, y],
        ],
        s.frame.ink_color,
        s.frame.stroke_px,
      );
      line(
        ctx,
        [
          [s.image.width, y],
          [w - pad.left, y],
        ],
        s.frame.ink_color,
        s.frame.stroke_px,
      );
    }
    const draw = archetypes[s.archetype].layout(s, params, st);
    if (options.original || this.degraded) {
      ctx.drawImage(this.source, 0, 0);
      if (this.degraded && !options.original) this.approximate(ctx, draw);
    } else {
      this.staticBackground(ctx, params, draw);
      this.moving(ctx, draw, params, options.number);
    }
    if (options.original) return;
    // Assumed parts are not in the image; they are drawn dashed and labelled,
    // after (and never inside) the frame-zero composition.
    this.assumedParts(ctx, draw, text("assumed"));
    if (options.trail) {
      ctx.setLineDash([7, 5]);
      for (const points of this.predictedPaths.values())
        line(ctx, points, "#165f9e", 2);
      ctx.setLineDash([]);
      ctx.font = '14px "Noto Sans Bengali", sans-serif';
      ctx.fillStyle = "#165f9e";
      ctx.fillText(`- - ${text("predicted path")}`, 20, 60);
    }
    if (options.forces)
      for (const force of archetypes[s.archetype].forces(s, params, st)) {
        if (force.component && !options.components) continue;
        const body = draw.bodies.find((b) => b.id === force.body);
        if (!body) continue;
        const mag = Math.hypot(force.vector.x, force.vector.y);
        if (mag < 1e-8) continue;
        const length = Math.min(110, Math.max(22, mag * 2)),
          end: Point = [
            body.anchor[0] + (length * force.vector.x) / mag,
            body.anchor[1] + (length * force.vector.y) / mag,
          ];
        arrow(
          ctx,
          body.anchor,
          end,
          force.component ? "#6b318c" : "#a82e18",
          `${text(force.label)} ${numeric(mag, 1)} N`,
          !!force.component,
        );
      }
    for (const b of draw.bodies) {
      const v = st.velocities[b.id],
        mag = Math.hypot(v.x, v.y);
      if (mag > 1e-6)
        arrow(
          ctx,
          b.anchor,
          [b.anchor[0] + v.x * 15, b.anchor[1] + v.y * 15],
          "#005b42",
          `v ${numeric(mag, 2)} m/s`,
          true,
        );
      if (options.components) {
        if (Math.abs(v.x) > 1e-6)
          arrow(
            ctx,
            b.anchor,
            [b.anchor[0] + v.x * 15, b.anchor[1]],
            "#005b42",
            `vx ${numeric(v.x, 2)}`,
            true,
          );
        if (Math.abs(v.y) > 1e-6)
          arrow(
            ctx,
            b.anchor,
            [b.anchor[0], b.anchor[1] + v.y * 15],
            "#005b42",
            `vy ${numeric(v.y, 2)}`,
            true,
          );
      }
    }
    if (this.degraded && options.marker) {
      ctx.save();
      ctx.strokeStyle = "#003d70";
      ctx.lineWidth = 2;
      ctx.setLineDash([5, 3]);
      for (const b of draw.bodies) {
        ctx.beginPath();
        ctx.arc(...b.anchor, 16, 0, 2 * Math.PI);
        ctx.stroke();
      }
      ctx.restore();
    }
    if (options.marker)
      for (const p of draw.pulleys) {
        ctx.globalAlpha = 0.3;
        line(
          ctx,
          [
            p.center,
            [
              p.center[0] + p.radius * Math.cos(p.rotation),
              p.center[1] + p.radius * Math.sin(p.rotation),
            ],
          ],
          "#005b42",
          4,
        );
        ctx.globalAlpha = 1;
      }
    if (options.handles)
      for (const handle of draw.handles) {
        ctx.fillStyle = "#fff";
        ctx.strokeStyle = "#003d70";
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.rect(handle.point[0] - 7, handle.point[1] - 7, 14, 14);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = "#003d70";
        ctx.font = "14px sans-serif";
        ctx.fillText(
          `drag ${handle.id}`,
          handle.point[0] + 12,
          handle.point[1] - 10,
        );
      }
  }
  private assumedParts(
    ctx: CanvasRenderingContext2D,
    draw: Drawables,
    label: string,
  ) {
    const s = this.scene,
      colour = "#b56500";
    ctx.save();
    ctx.strokeStyle = ctx.fillStyle = colour;
    ctx.lineWidth = Math.max(2, s.frame.stroke_px);
    ctx.setLineDash([7, 5]);
    ctx.font = '13px "Noto Sans Bengali", sans-serif';
    const tag = (p: Point) => {
      ctx.save();
      ctx.setLineDash([]);
      ctx.lineWidth = 3;
      ctx.strokeStyle = "#fffef7";
      ctx.strokeText(label, p[0] + 6, p[1] - 6);
      ctx.fillText(label, p[0] + 6, p[1] - 6);
      ctx.restore();
    };
    for (const sf of draw.surfaces)
      if (isAssumedSurface(sf)) {
        line(ctx, sf.points, colour, ctx.lineWidth);
        tag(sf.points[0]);
      }
    for (const l of draw.links) {
      if (!isAssumedPart(l.id)) continue;
      const source = s.links.find((v) => v.id === l.id)!,
        a = l.points[0],
        b = l.points.at(-1)!;
      if (source.type === "spring") {
        const n = 20,
          len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1,
          ux = (b[0] - a[0]) / len,
          uy = (b[1] - a[1]) / len;
        const zig: Point[] = Array.from({ length: n + 1 }, (_, i) => {
          const off = i === 0 || i === n ? 0 : (i % 2 ? 1 : -1) * 9;
          return [
            a[0] + (ux * len * i) / n - uy * off,
            a[1] + (uy * len * i) / n + ux * off,
          ];
        });
        ctx.setLineDash([]);
        line(ctx, zig, colour, 2);
        ctx.setLineDash([7, 5]);
      } else line(ctx, l.points, colour, ctx.lineWidth);
      ctx.beginPath();
      ctx.arc(a[0], a[1], 4, 0, Math.PI * 2);
      ctx.fill();
      tag(a);
    }
    for (const p of draw.pulleys) {
      if (!isAssumedPart(p.id)) continue;
      ctx.beginPath();
      ctx.arc(...p.center, p.radius, 0, Math.PI * 2);
      ctx.stroke();
      tag([p.center[0] + p.radius, p.center[1] - p.radius]);
    }
    for (const b of draw.bodies) {
      if (!isAssumedPart(b.id)) continue;
      const source = s.bodies.find((v) => v.id === b.id)!;
      ctx.save();
      ctx.translate(...b.anchor);
      ctx.rotate(b.rotation);
      path(
        ctx,
        source.mask.map((p) => [
          p[0] - source.anchor[0],
          p[1] - source.anchor[1],
        ]),
      );
      ctx.closePath();
      ctx.fillStyle = "#ffe6c299";
      ctx.fill();
      ctx.stroke();
      ctx.restore();
      tag([source.bbox[2] - source.anchor[0] + b.anchor[0], b.anchor[1]]);
    }
    ctx.restore();
  }
  private approximate(ctx: CanvasRenderingContext2D, draw: Drawables) {
    ctx.save();
    ctx.setLineDash([5, 3]);
    for (const link of draw.links) line(ctx, link.points, "#00689d", 2);
    for (const body of draw.bodies) {
      const source = this.scene.bodies.find((b) => b.id === body.id)!;
      ctx.save();
      ctx.translate(...body.anchor);
      ctx.rotate(body.rotation);
      path(
        ctx,
        source.mask.map((p) => [
          p[0] - source.anchor[0],
          p[1] - source.anchor[1],
        ]),
      );
      ctx.closePath();
      ctx.fillStyle = "#d8f0ff99";
      ctx.fill();
      ctx.strokeStyle = "#005789";
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.restore();
    }
    ctx.restore();
  }
}

/** Redraw a printed label with its live value, in the printed label's place and
 * size: the printed name is kept ("u = 17 m/s" -> "u = 21.4 m/s"). */
function liveLabel(
  ctx: CanvasRenderingContext2D,
  s: Scene,
  box: [number, number, number, number],
  printed: string,
  current: { number: number | null; unit: string },
  numeric?: (value: number, places: number) => string,
  paper?: HTMLCanvasElement | null,
  offset: Point = [0, 0],
) {
  const [x0, y0, x1, y1] = box,
    w = x1 - x0,
    h = y1 - y0;
  const text = liveLabelText(printed, current.number, current.unit, numeric);
  ctx.save();
  ctx.fillStyle = s.frame.paper_color;
  let size = Math.max(12, Math.min(72, h * 0.8));
  // Textbook labels are serif; Bangla digits need the Bangla face.
  const family = /[০-৯]/.test(text)
    ? '"Noto Sans Bengali", serif'
    : '"Times New Roman", "Cambria", serif';
  ctx.font = `${size}px ${family}`;
  // Never wider than about twice the printed label, so it stays in its place.
  const limit = Math.max(w * 1.8, 40);
  const measured = ctx.measureText(text).width;
  if (measured > limit) size *= limit / measured;
  ctx.font = `${size}px ${family}`;
  const width = Math.max(w, ctx.measureText(text).width);
  if (paper) {
    // Rebuilt paper (grain and ruling continue) under the printed label's place.
    const sx = x0 + offset[0] - 3,
      sy = y0 + offset[1] - 3;
    // A longer live value stretches the label's own rebuilt paper; the page to
    // the right of the label is not rebuilt and may carry other ink.
    ctx.drawImage(
      paper,
      sx,
      sy,
      w + 6,
      h + 6,
      x0 - 3,
      y0 - 3,
      width + 6,
      h + 6,
    );
  } else ctx.fillRect(x0 - 2, y0 - 2, width + 4, h + 4);
  ctx.fillStyle = s.frame.ink_color;
  ctx.textBaseline = "middle";
  ctx.fillText(text, x0, (y0 + y1) / 2);
  ctx.restore();
}
