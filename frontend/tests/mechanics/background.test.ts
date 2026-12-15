// SPDX-License-Identifier: AGPL-3.0-only
import test from "node:test";
import assert from "node:assert/strict";
import {
  reconstruct,
  rectRegion,
  reconstructionCheck,
  paperLuminance,
} from "../../src/domains/mechanics/background";

const W = 120,
  H = 90;
function paper(value = 250) {
  const p = new Uint8ClampedArray(W * H * 4);
  for (let i = 0; i < p.length; i += 4) {
    p[i] = p[i + 1] = p[i + 2] = value;
    p[i + 3] = 255;
  }
  return p;
}
function set(p: Uint8ClampedArray, x: number, y: number, v: number) {
  const i = (y * W + x) * 4;
  p[i] = p[i + 1] = p[i + 2] = v;
}
function get(p: Uint8ClampedArray, x: number, y: number) {
  return p[(y * W + x) * 4];
}
function hline(p: Uint8ClampedArray, y: number, v = 30) {
  for (let x = 0; x < W; x++) set(p, x, y, v);
}
function vline(p: Uint8ClampedArray, x: number, v = 30) {
  for (let y = 0; y < H; y++) set(p, x, y, v);
}
function blob(p: Uint8ClampedArray, box: number[], v = 20) {
  for (let y = box[1]; y < box[3]; y++)
    for (let x = box[0]; x < box[2]; x++) set(p, x, y, v);
}

test("plain paper is filled with paper, not a foreign colour", () => {
  const p = paper(247);
  blob(p, [40, 30, 70, 60]);
  reconstruct(p, W, H, rectRegion(40, 30, 30, 30, W, H)!);
  for (let y = 30; y < 60; y++)
    for (let x = 40; x < 70; x++) assert.equal(get(p, x, y), 247);
});

test("ruled and gridded backgrounds continue through the hole", () => {
  const p = paper();
  hline(p, 45);
  vline(p, 55);
  blob(p, [40, 30, 70, 60]);
  reconstruct(p, W, H, rectRegion(40, 30, 30, 30, W, H)!);
  for (let x = 40; x < 70; x++) assert.ok(get(p, x, 45) < 60, `row ${x}`);
  for (let y = 30; y < 60; y++) assert.ok(get(p, 55, y) < 60, `col ${y}`);
  assert.equal(get(p, 45, 35), 250);
});

test("a stroke that only touches one side is not smeared across the hole", () => {
  const p = paper();
  for (let x = 0; x < 40; x++) set(p, x, 45, 30); // ends at the body edge
  blob(p, [40, 30, 70, 60]);
  reconstruct(p, W, H, rectRegion(40, 30, 30, 30, W, H)!);
  for (let x = 41; x < 70; x++) assert.equal(get(p, x, 45), 250);
});

test("a shaded gradient is interpolated smoothly", () => {
  const p = paper();
  for (let y = 0; y < H; y++)
    for (let x = 0; x < W; x++) set(p, x, y, 200 + Math.round(x / 3));
  const before = new Uint8ClampedArray(p);
  blob(p, [40, 30, 70, 60]);
  reconstruct(p, W, H, rectRegion(40, 30, 30, 30, W, H)!);
  let worst = 0;
  for (let y = 30; y < 60; y++)
    for (let x = 40; x < 70; x++)
      worst = Math.max(worst, Math.abs(get(p, x, y) - before[(y * W + x) * 4]));
  assert.ok(worst <= 2, `gradient error ${worst}`);
});

test("the self-check measures nearby paper and flags an unrebuildable texture", () => {
  const p = paper();
  hline(p, 45);
  const clean = reconstructionCheck(p, W, H, [40, 30, 70, 60]);
  assert.ok(clean && clean.error < 1, JSON.stringify(clean));
  let seed = 7;
  const noisy = paper();
  for (let i = 0; i < noisy.length; i += 4) {
    seed = (seed * 48271) % 2147483647;
    const v = 140 + (seed % 110);
    noisy[i] = noisy[i + 1] = noisy[i + 2] = v;
  }
  const rough = reconstructionCheck(noisy, W, H, [40, 30, 70, 60]);
  assert.ok(rough && rough.error > 8, JSON.stringify(rough));
  assert.equal(reconstructionCheck(p, W, H, [2, 2, 118, 88]), null);
  assert.ok(paperLuminance(p, W, H) > 240);
});
