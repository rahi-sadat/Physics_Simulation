// SPDX-License-Identifier: AGPL-3.0-only
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { archetypes } from "../../src/domains/mechanics/archetypes";
import { BindingEngine } from "../../src/domains/mechanics/bindings";
import { sample } from "../../src/domains/mechanics/sampling";
import type { Point } from "../../src/domains/mechanics/types";
import { parseScene } from "../../src/domains/mechanics/validate";

function scene(name: string) {
  return parseScene(
    JSON.parse(
      readFileSync(
        new URL(`../../../fixtures/mechanics/${name}.json`, import.meta.url),
        "utf8",
      ),
    ),
  );
}

function near(actual: number, expected: number, tolerance = 0.01) {
  assert.ok(
    Math.abs(actual - expected) < tolerance,
    `${actual} vs ${expected}`,
  );
}

for (const [name, sign] of [
  ["projectile_ground", 1],
  ["projectile_mirrored", -1],
] as const) {
  test(`${name} follows measured pixels, preserves SI results and responds to edits`, () => {
    const s = scene(name),
      model = archetypes.projectile;
    const run = model.solve(s, {}),
      [x, y] = s.bodies[0].anchor;
    const points: Point[] = [
      [x, y],
      [x + 65 * sign, y - 130],
      [x + 130 * sign, y],
    ];
    const at = (time: number) =>
      model.layout(s, {}, sample(run, time)).bodies[0].anchor;
    const mathOnly = at(run.duration);
    assert.ok(Math.abs(mathOnly[0] - points[2][0]) > 10);
    s.annotations.push({
      ...s.annotations[0],
      id: "trajectory_printed_curve",
      type: "axis",
      geometry: { ...s.annotations[0].geometry, points },
    });
    // Create a new canonical scene for the updated source geometry.
    const original = structuredClone(s);
    const now = model.solve(original, {});
    assert.deepEqual(now.metrics, run.metrics);
    for (const [index, expected] of points.entries()) {
      const actual = model.layout(
        original,
        {},
        sample(now, (now.duration * index) / 2),
      ).bodies[0].anchor;
      near(actual[0], expected[0]);
      near(actual[1], expected[1]);
    }
    const edits = {
      "params.launch_speed": 0.5 * s.params.launch_speed.number!,
    };
    const slower = model.solve(original, edits);
    near(slower.metrics.range / now.metrics.range, 0.25);
    const landing = model.layout(original, edits, slower.states.at(-1)!)
      .bodies[0].anchor;
    near(landing[0], x + sign * 32.5);
    near(landing[1], y);
  });
}

test("a body slides parallel to the photographed incline when the printed angle differs", () => {
  const s = scene("incline"),
    sf = s.surfaces[0];
  sf.angle_deg!.number = 42;
  const model = archetypes.incline_block,
    run = model.solve(s, {});
  const at = (time: number) =>
    model.layout(s, {}, sample(run, time)).bodies[0].anchor;
  const [x, y] = at(0),
    [mx, my] = at(run.duration / 2);
  const [foot, tip] = sf.polyline;
  near(x, s.bodies[0].anchor[0]);
  near(y, s.bodies[0].anchor[1]);
  assert.ok(Math.abs(mx - x) > 1);
  near((my - y) / (mx - x), (tip[1] - foot[1]) / (tip[0] - foot[0]));
});

test("a pendulum keeps its printed start pose and a drag back to it restores the given angle", () => {
  const s = scene("pendulum");
  s.params.release_angle.number = 36;
  const engine = new BindingEngine(s);
  const first = archetypes.pendulum.layout(s, {}, engine.trajectory.states[0])
    .bodies[0];
  near(first.anchor[0], s.bodies[0].anchor[0]);
  near(first.anchor[1], s.bodies[0].anchor[1]);
  engine.drag("bob", s.bodies[0].anchor);
  near(engine.params["params.release_angle"], 36);
});
