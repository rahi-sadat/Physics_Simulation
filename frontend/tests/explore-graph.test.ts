// SPDX-License-Identifier: AGPL-3.0-only
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  sampleCurve,
  robustRange,
  breaks,
  matchScore,
} from "../public/shared/explore-graph.js";
import { withValue, readSolution, inputRange } from "../src/domains/circuit/ui/explore";
import { solve } from "../src/domains/circuit/solver/mna";
import type { Netlist } from "../src/domains/circuit/types";

// Thin lens, real-is-positive: v = uf / (u - f), with an asymptote at u = f.
const f = 10;
const lens = (u: number) => (u * f) / (u - f);

test("sampling covers the range, linear and logarithmic", () => {
  const lin = sampleCurve((x) => 2 * x, 0, 10, 11);
  assert.deepEqual(lin.xs, [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
  assert.equal(lin.ys[10], 20);
  const log = sampleCurve((x) => x, 1, 100, 3, true);
  assert.ok(Math.abs(log.xs[1] - 10) < 1e-9);
});

test("undefined and throwing points become gaps, not crashes", () => {
  const c = sampleCurve((x) => {
    if (x === 5) throw Error("no image");
    return 1 / (x - 2);
  }, 0, 10, 11);
  assert.ok(Number.isNaN(c.ys[2])); // 1/0 is infinite: no point
  assert.ok(Number.isNaN(c.ys[5]));
});

test("an asymptote does not flatten the rest of the curve", () => {
  const c = sampleCurve(lens, 2, 40, 161);
  const [lo, hi] = robustRange(c.ys);
  // Far from the asymptote v settles near 13 cm (u = 40): that must stay readable.
  assert.ok(hi - lo < 400, `range ${lo}..${hi}`);
  assert.ok(lo < 0 && hi > 13, "both the virtual (negative) and real branches show");
  const br = breaks(c.ys, [lo, hi]);
  const jump = [...br].map((i) => c.xs[i]);
  assert.ok(jump.some((x) => Math.abs(x - f) < 0.5), "the jump at u = f is a break");
});

test("a flat relation still gets a usable range", () => {
  const [lo, hi] = robustRange([3, 3, 3]);
  assert.ok(lo < 3 && hi > 3);
});

test("prediction score: the right curve beats the wrong trend", () => {
  const c = sampleCurve((x) => 12 / x, 1, 10, 101); // I = V / R
  const range = robustRange(c.ys);
  const exact = c.xs.map((x, i) => ({ x, y: c.ys[i] }));
  const rising = c.xs.map((x) => ({ x, y: 1.2 * x }));
  const roughlyRight = c.xs.filter((_, i) => i % 10 === 0).map((x) => ({ x, y: 12 / x + 0.6 }));
  assert.ok(matchScore(exact, c, range) >= 95);
  assert.ok(matchScore(roughlyRight, c, range) >= 75);
  assert.ok(matchScore(rising, c, range) < 35);
  assert.equal(matchScore([{ x: 1, y: 1 }], c, range), 0);
});

test("circuit sweep: series current falls as a resistor grows", () => {
  const net: Netlist = JSON.parse(
    readFileSync(new URL("../../fixtures/series.json", import.meta.url), "utf8"),
  ).netlist;
  const r = net.components.find((c) => c.type === "resistor")!;
  const source = net.components.find((c) => ["dc_source", "battery"].includes(c.type))!;
  const before = readSolution(net, solve(net))[`${source.id}.i`];
  const value = r.value.number!;
  const { min, max } = inputRange(value);
  const at = (x: number) => Math.abs(readSolution(withValue(net, r.id, x), solve(withValue(net, r.id, x)))[`${source.id}.i`]);
  assert.ok(at(min) > at(max), "more resistance, less current");
  // Sweeping never edits the live netlist.
  assert.equal(r.value.number, value);
  assert.equal(readSolution(net, solve(net))[`${source.id}.i`], before);
});
