// SPDX-License-Identifier: AGPL-3.0-only
/** Local background reconstruction for vacated sprite regions.
 *
 * Every hole pixel is estimated from the nearest non-hole pixels in its row
 * (left/right) and column (up/down). A stroke that enters the hole on both
 * sides of a row or column is continued; a stroke that touches only one side
 * is treated as ink that belongs to the lifted object and is not smeared.
 * Everything else is interpolated, so textured, shaded or ruled paper keeps
 * its appearance. Pure data in, pure data out: no canvas or DOM is required.
 */

export interface Region {
  x: number;
  y: number;
  width: number;
  height: number;
  /** Row-major, width*height, nonzero marks a hole pixel. */
  mask: Uint8Array;
}

const REACH = 48;
/** A stroke is continued across a hole only over a short gap: dark hatching or text
 * on both far sides of a large hole is not one line passing behind the body. */
const STROKE_GAP = 40;
const INK_DELTA = 60;
const CONTINUE_DELTA = 70;

function luminance(p: Uint8ClampedArray, i: number) {
  return (p[i] * 299 + p[i + 1] * 587 + p[i + 2] * 114) / 1000;
}

/** Paper luminance: the dominant brightness of the page. Sampled over the whole image
 * (paper is most of a diagram), not its border: a photographed book's border is the
 * table or the page edge, far darker than the paper the figure is printed on. */
export function paperLuminance(
  p: Uint8ClampedArray,
  width: number,
  height: number,
) {
  const histogram = new Float64Array(256);
  const step = Math.max(1, Math.floor(Math.sqrt((width * height) / 40000)));
  for (let y = 0; y < height; y += step)
    for (let x = 0; x < width; x += step)
      histogram[Math.round(luminance(p, (y * width + x) * 4))]++;
  let best = 255,
    bestCount = -1;
  for (let v = 60; v < 256; v++) {
    let count = 0;
    for (let d = -4; d <= 4; d++) count += histogram[Math.min(255, Math.max(0, v + d))];
    if (count > bestCount) {
      bestCount = count;
      best = v;
    }
  }
  return bestCount > 0 ? best : 255;
}

interface Sample {
  /** Colour just outside the hole: the first pixel, averaged with the next few
   * pixels of the same kind (paper or ink) so paper grain is not smeared. */
  rgb: [number, number, number];
  distance: number;
  ink: boolean;
}
const GRAIN = 4;

function similar(a: Sample, b: Sample) {
  return (
    Math.abs(a.rgb[0] - b.rgb[0]) <= CONTINUE_DELTA &&
    Math.abs(a.rgb[1] - b.rgb[1]) <= CONTINUE_DELTA &&
    Math.abs(a.rgb[2] - b.rgb[2]) <= CONTINUE_DELTA
  );
}

/** Estimate one channel triple from two opposite samples; returns null when neither exists. */
function estimate(
  p: Uint8ClampedArray,
  a: Sample | null,
  b: Sample | null,
): { rgb: [number, number, number]; ink: boolean } | null {
  if (!a && !b) return null;
  if (
    a &&
    b &&
    a.ink &&
    b.ink &&
    similar(a, b) &&
    a.distance + b.distance <= STROKE_GAP
  ) {
    return {
      rgb: [
        (a.rgb[0] + b.rgb[0]) / 2,
        (a.rgb[1] + b.rgb[1]) / 2,
        (a.rgb[2] + b.rgb[2]) / 2,
      ],
      ink: true,
    };
  }
  const left = a && !a.ink ? a : null,
    right = b && !b.ink ? b : null;
  if (left && right) {
    const w = right.distance / (left.distance + right.distance);
    return {
      rgb: [
        left.rgb[0] * w + right.rgb[0] * (1 - w),
        left.rgb[1] * w + right.rgb[1] * (1 - w),
        left.rgb[2] * w + right.rgb[2] * (1 - w),
      ],
      ink: false,
    };
  }
  const only = left ?? right;
  // Ink alone on the sides of a long gap says nothing about the paper inside.
  if (!only) return null;
  return { rgb: [...only.rgb], ink: false };
}

/** Fill pixels no row or column sample reached, from the outside in: each takes the
 * mean of its already-known neighbours (paper preferred over ink). Large holes on
 * shaded or stained paper keep its colour instead of a flat grey. */
function diffuse(
  p: Uint8ClampedArray,
  width: number,
  height: number,
  region: Region,
  output: Float32Array,
  unknown: Uint8Array,
  inkLimit: number,
) {
  const rw = region.width,
    rh = region.height;
  const known = (x: number, y: number) => {
    if (x < 0 || y < 0 || x >= width || y >= height) return null;
    const lx = x - region.x,
      ly = y - region.y;
    const inside = lx >= 0 && ly >= 0 && lx < rw && ly < rh;
    if (inside && region.mask[ly * rw + lx]) {
      if (unknown[ly * rw + lx]) return null;
      const o = (ly * rw + lx) * 3;
      return [output[o], output[o + 1], output[o + 2]];
    }
    const i = (y * width + x) * 4;
    return [p[i], p[i + 1], p[i + 2]];
  };
  let frontier: number[] = [];
  for (let k = 0; k < unknown.length; k++) if (unknown[k]) frontier.push(k);
  while (frontier.length) {
    const next: number[] = [],
      filled: [number, number[]][] = [],
      inkOnly: [number, number[]][] = [];
    for (const k of frontier) {
      const x = region.x + (k % rw),
        y = region.y + Math.floor(k / rw);
      let paper = [0, 0, 0],
        np = 0,
        ink = [0, 0, 0],
        ni = 0;
      for (let dy = -1; dy <= 1; dy++)
        for (let dx = -1; dx <= 1; dx++) {
          if (!dx && !dy) continue;
          const c = known(x + dx, y + dy);
          if (!c) continue;
          const lum = (c[0] * 299 + c[1] * 587 + c[2] * 114) / 1000;
          if (lum < inkLimit) {
            ink = [ink[0] + c[0], ink[1] + c[1], ink[2] + c[2]];
            ni++;
          } else {
            paper = [paper[0] + c[0], paper[1] + c[1], paper[2] + c[2]];
            np++;
          }
        }
      if (np) filled.push([k, paper.map((v) => v / np)]);
      else {
        // Wait for paper to reach this pixel from another side; ink spreads only
        // when nothing else can (a hole enclosed by ink).
        if (ni) inkOnly.push([k, ink.map((v) => v / ni)]);
        next.push(k);
      }
    }
    if (!filled.length && inkOnly.length) {
      const done = new Set(inkOnly.map(([k]) => k));
      filled.push(...inkOnly);
      for (let i = next.length - 1; i >= 0; i--) if (done.has(next[i])) next.splice(i, 1);
    }
    if (!filled.length) {
      // isolated from every known pixel (cannot happen for a bounded hole)
      for (const k of next) {
        unknown[k] = 0;
        output.fill(255, k * 3, k * 3 + 3);
      }
      break;
    }
    for (const [k, rgb] of filled) {
      unknown[k] = 0;
      output[k * 3] = rgb[0];
      output[k * 3 + 1] = rgb[1];
      output[k * 3 + 2] = rgb[2];
    }
    frontier = next;
  }
}

/** Fill the region's hole pixels in place from their surroundings. */
export function reconstruct(
  p: Uint8ClampedArray,
  width: number,
  height: number,
  region: Region,
  paper = paperLuminance(p, width, height),
) {
  const inkLimit = paper - INK_DELTA;
  const hole = (x: number, y: number) =>
    x >= region.x &&
    y >= region.y &&
    x < region.x + region.width &&
    y < region.y + region.height &&
    region.mask[(y - region.y) * region.width + (x - region.x)] !== 0;
  const sample = (
    x: number,
    y: number,
    dx: number,
    dy: number,
  ): Sample | null => {
    for (let d = 1; d <= REACH; d++) {
      const sx = x + dx * d,
        sy = y + dy * d;
      if (sx < 0 || sy < 0 || sx >= width || sy >= height) return null;
      if (!hole(sx, sy)) {
        const index = (sy * width + sx) * 4,
          ink = luminance(p, index) < inkLimit,
          rgb: [number, number, number] = [
            p[index],
            p[index + 1],
            p[index + 2],
          ];
        let n = 1;
        for (let k = 1; k <= GRAIN; k++) {
          const gx = sx + dx * k,
            gy = sy + dy * k;
          if (gx < 0 || gy < 0 || gx >= width || gy >= height || hole(gx, gy))
            break;
          const j = (gy * width + gx) * 4;
          if (luminance(p, j) < inkLimit !== ink) break;
          rgb[0] += p[j];
          rgb[1] += p[j + 1];
          rgb[2] += p[j + 2];
          n++;
        }
        return {
          rgb: [rgb[0] / n, rgb[1] / n, rgb[2] / n],
          distance: d,
          ink,
        };
      }
    }
    return null;
  };
  const output = new Float32Array(region.width * region.height * 3),
    inked = new Uint8Array(region.width * region.height),
    unknown = new Uint8Array(region.width * region.height);
  for (let y = region.y; y < region.y + region.height; y++)
    for (let x = region.x; x < region.x + region.width; x++) {
      if (!hole(x, y)) continue;
      const row = estimate(p, sample(x, y, -1, 0), sample(x, y, 1, 0)),
        column = estimate(p, sample(x, y, 0, -1), sample(x, y, 0, 1));
      let rgb: [number, number, number];
      inked[(y - region.y) * region.width + (x - region.x)] = Number(
        !!(row?.ink || column?.ink),
      );
      if (row && column) {
        if (row.ink !== column.ink) rgb = row.ink ? row.rgb : column.rgb;
        else
          rgb = [
            (row.rgb[0] + column.rgb[0]) / 2,
            (row.rgb[1] + column.rgb[1]) / 2,
            (row.rgb[2] + column.rgb[2]) / 2,
          ];
      } else {
        const one = (row ?? column)?.rgb;
        if (!one) unknown[(y - region.y) * region.width + (x - region.x)] = 1;
        rgb = one ?? [paper, paper, paper];
      }
      const o = ((y - region.y) * region.width + (x - region.x)) * 3;
      output[o] = rgb[0];
      output[o + 1] = rgb[1];
      output[o + 2] = rgb[2];
    }
  diffuse(p, width, height, region, output, unknown, inkLimit);
  smoothPaper(output, inked, region);
  for (let y = region.y; y < region.y + region.height; y++)
    for (let x = region.x; x < region.x + region.width; x++) {
      if (!hole(x, y)) continue;
      const o = ((y - region.y) * region.width + (x - region.x)) * 3,
        i = (y * width + x) * 4;
      p[i] = output[o];
      p[i + 1] = output[o + 1];
      p[i + 2] = output[o + 2];
      p[i + 3] = 255;
    }
}

export function rectRegion(
  x: number,
  y: number,
  width: number,
  height: number,
  imageWidth: number,
  imageHeight: number,
): Region | null {
  const x0 = Math.max(0, Math.floor(x)),
    y0 = Math.max(0, Math.floor(y)),
    x1 = Math.min(imageWidth, Math.ceil(x + width)),
    y1 = Math.min(imageHeight, Math.ceil(y + height));
  if (x1 <= x0 || y1 <= y0) return null;
  return {
    x: x0,
    y: y0,
    width: x1 - x0,
    height: y1 - y0,
    mask: new Uint8Array((x1 - x0) * (y1 - y0)).fill(1),
  };
}

export interface ReconstructionCheck {
  /** Mean absolute channel error where a clean window of the same size was rebuilt. */
  error: number;
  /** The paper's own grain in that window: mean absolute deviation from its mean.
   * A smooth rebuild of grainy (scanned, textured) paper cannot be closer than this. */
  texture: number;
  window: [number, number, number, number];
}

/** Measure how well the reconstruction reproduces nearby untouched paper of the same size.
 * Windows with more than 10% ink are skipped (a ruled line crossing a window is
 * exactly what the rebuild must reproduce); null means no such window fits. */
export function reconstructionCheck(
  p: Uint8ClampedArray,
  width: number,
  height: number,
  box: [number, number, number, number],
  paper = paperLuminance(p, width, height),
): ReconstructionCheck | null {
  const w = Math.ceil(box[2] - box[0]),
    h = Math.ceil(box[3] - box[1]);
  if (w < 4 || h < 4) return null;
  const inkLimit = paper - INK_DELTA;
  const candidates: [number, number][] = [
    [box[0] - w - 12, box[1]],
    [box[2] + 12, box[1]],
    [box[0], box[1] - h - 12],
    [box[0], box[3] + 12],
    [box[0] - w - 12, box[1] - h - 12],
    [box[2] + 12, box[3] + 12],
  ];
  let best: { fraction: number; x: number; y: number } | null = null;
  for (const [cx, cy] of candidates) {
    const x = Math.round(cx),
      y = Math.round(cy);
    if (x < 1 || y < 1 || x + w >= width - 1 || y + h >= height - 1) continue;
    let ink = 0;
    for (let yy = y; yy < y + h; yy++)
      for (let xx = x; xx < x + w; xx++)
        if (luminance(p, (yy * width + xx) * 4) < inkLimit) ink++;
    const fraction = ink / (w * h);
    if (fraction <= 0.1 && (!best || fraction < best.fraction))
      best = { fraction, x, y };
  }
  if (!best) return null;
  const copy = new Uint8ClampedArray(p);
  const region = rectRegion(best.x, best.y, w, h, width, height)!;
  reconstruct(copy, width, height, region, paper);
  // The check measures how well bare *paper* is rebuilt. A few printed marks may
  // fall in the window (a dashed path, a label's edge); the rebuild is not meant to
  // reproduce those, so they and their anti-aliased rims are left out of the score.
  // Otherwise one stray stroke beside a body sends the whole figure into overlay
  // mode, leaving the printed body standing while a proxy moves.
  const faint = paper - 25,
    margin = 2;
  const paperPixel = new Uint8Array(w * h).fill(1);
  for (let yy = best.y; yy < best.y + h; yy++)
    for (let xx = best.x; xx < best.x + w; xx++) {
      if (luminance(p, (yy * width + xx) * 4) >= faint) continue;
      for (let dy = -margin; dy <= margin; dy++)
        for (let dx = -margin; dx <= margin; dx++) {
          const lx = xx - best.x + dx,
            ly = yy - best.y + dy;
          if (lx >= 0 && ly >= 0 && lx < w && ly < h)
            paperPixel[ly * w + lx] = 0;
        }
    }
  let counted = 0;
  for (let k = 0; k < paperPixel.length; k++) counted += paperPixel[k];
  // Too little bare paper to judge: score every pixel as before.
  const all = counted < 0.5 * w * h;
  if (all) counted = w * h;
  let total = 0;
  const mean = [0, 0, 0];
  for (let yy = best.y; yy < best.y + h; yy++)
    for (let xx = best.x; xx < best.x + w; xx++) {
      if (!all && !paperPixel[(yy - best.y) * w + (xx - best.x)]) continue;
      const i = (yy * width + xx) * 4;
      total +=
        Math.abs(copy[i] - p[i]) +
        Math.abs(copy[i + 1] - p[i + 1]) +
        Math.abs(copy[i + 2] - p[i + 2]);
      for (let c = 0; c < 3; c++) mean[c] += p[i + c];
    }
  for (let c = 0; c < 3; c++) mean[c] /= counted;
  let deviation = 0;
  for (let yy = best.y; yy < best.y + h; yy++)
    for (let xx = best.x; xx < best.x + w; xx++) {
      if (!all && !paperPixel[(yy - best.y) * w + (xx - best.x)]) continue;
      const i = (yy * width + xx) * 4;
      for (let c = 0; c < 3; c++) deviation += Math.abs(p[i + c] - mean[c]);
    }
  return {
    error: total / (3 * counted),
    texture: deviation / (3 * counted),
    window: [best.x, best.y, best.x + w, best.y + h],
  };
}

const SMOOTH = 3;
/** Box-average the rebuilt paper (not continued ink) inside the hole: each row and
 * column was filled from its own boundary pixels, so paper grain and faint
 * show-through would otherwise become streaks across a large hole. */
function smoothPaper(output: Float32Array, inked: Uint8Array, region: Region) {
  const { width: w, height: h, mask } = region,
    paper = (i: number) => mask[i] !== 0 && !inked[i];
  for (let pass = 0; pass < 2; pass++) {
    const source = output.slice(),
      horizontal = pass === 0;
    for (let y = 0; y < h; y++)
      for (let x = 0; x < w; x++) {
        const i = y * w + x;
        if (!paper(i)) continue;
        let r = 0,
          g = 0,
          b = 0,
          n = 0;
        for (let k = -SMOOTH; k <= SMOOTH; k++) {
          const xx = horizontal ? x + k : x,
            yy = horizontal ? y : y + k;
          if (xx < 0 || yy < 0 || xx >= w || yy >= h) continue;
          const j = yy * w + xx;
          if (!paper(j)) continue;
          r += source[j * 3];
          g += source[j * 3 + 1];
          b += source[j * 3 + 2];
          n++;
        }
        output[i * 3] = r / n;
        output[i * 3 + 1] = g / n;
        output[i * 3 + 2] = b / n;
      }
  }
}

/** After a lift, the only ink allowed inside a vacated region is a static line passing
 * beneath it (slope, floor, wall: `keep` is nonzero there, image-sized). Any other
 * rebuilt ink (a smeared corner, hatching continued across) becomes paper again. */
export function clearStrayInk(
  p: Uint8ClampedArray,
  width: number,
  height: number,
  region: Region,
  keep: Uint8Array,
  paper = paperLuminance(p, width, height),
) {
  // Anything clearly darker than paper (a smeared half-tone included) is not paper.
  const inkLimit = paper - 20;
  const unknown = new Uint8Array(region.width * region.height);
  let any = false;
  for (let y = 0; y < region.height; y++)
    for (let x = 0; x < region.width; x++) {
      const k = y * region.width + x;
      if (!region.mask[k]) continue;
      const gx = region.x + x,
        gy = region.y + y;
      if (keep[gy * width + gx]) continue;
      if (luminance(p, (gy * width + gx) * 4) < inkLimit) {
        unknown[k] = 1;
        any = true;
      }
    }
  if (!any) return;
  const output = new Float32Array(region.width * region.height * 3);
  for (let k = 0; k < unknown.length; k++) {
    const i = ((region.y + Math.floor(k / region.width)) * width + region.x + (k % region.width)) * 4;
    output[k * 3] = p[i];
    output[k * 3 + 1] = p[i + 1];
    output[k * 3 + 2] = p[i + 2];
  }
  diffuse(p, width, height, region, output, unknown.slice(), inkLimit);
  for (let k = 0; k < unknown.length; k++) {
    if (!unknown[k]) continue;
    const i = ((region.y + Math.floor(k / region.width)) * width + region.x + (k % region.width)) * 4;
    p[i] = output[k * 3];
    p[i + 1] = output[k * 3 + 1];
    p[i + 2] = output[k * 3 + 2];
  }
}

/** Estimate the vacated paper or ramp from pixels at the same normal distance
 * from the measured surface. This preserves the boundary between two different
 * fills. Taking a median rejects text, hatching outliers and force arrows. */
export function restoreAlongSurface(
  target: Uint8ClampedArray, original: Uint8ClampedArray, width: number, height: number,
  hole: Region, polyline: [number,number][],
) {
  const a = polyline[0], b = polyline.at(-1)!;
  const dx = b[0]-a[0], dy = b[1]-a[1], length = Math.hypot(dx,dy);
  if (!length) return;
  const stride = Math.max(4, .26*Math.min(hole.width,hole.height));
  const offsets: [number,number][] = [];
  for (let n=1;n<=7;n++) for (const sign of [-1,1])
    offsets.push([Math.round(sign*n*stride*dx/length),Math.round(sign*n*stride*dy/length)]);
  for (let i=0;i<hole.mask.length;i++) {
    if (!hole.mask[i]) continue;
    const x=hole.x+i%hole.width, y=hole.y+Math.floor(i/hole.width);
    const candidates:number[]=[];
    for (const [ox,oy] of offsets) {
      const sx=x+ox,sy=y+oy;
      if (sx<0||sy<0||sx>=width||sy>=height) continue;
      const lx=sx-hole.x,ly=sy-hole.y;
      if(lx>=0&&ly>=0&&lx<hole.width&&ly<hole.height&&hole.mask[ly*hole.width+lx]) continue;
      candidates.push(4*(sy*width+sx));
    }
    if(candidates.length<3) continue;
    candidates.sort((u,v)=>luminance(original,u)-luminance(original,v));
    const source=candidates[Math.floor(candidates.length/2)], dest=4*(y*width+x);
    for(let c=0;c<3;c++) target[dest+c]=original[source+c];
  }
}
