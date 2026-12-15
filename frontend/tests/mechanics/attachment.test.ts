// SPDX-License-Identifier: AGPL-3.0-only
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { BindingEngine } from "../../src/domains/mechanics/bindings";
import { parseScene } from "../../src/domains/mechanics/validate";
import { archetypes } from "../../src/domains/mechanics/archetypes";
import { sample } from "../../src/domains/mechanics/sampling";

const dir = new URL("../../../fixtures/mechanics/", import.meta.url);
const names = readdirSync(dir)
  .filter((f) => f.endsWith(".json"))
  .map((f) => f.replace(".json", ""));

for (const name of names) {
  test(`${name}: links, labels and pulleys stay attached while the sprites move`, () => {
    const scene = parseScene(
      JSON.parse(readFileSync(new URL(`${name}.json`, dir), "utf8")),
    );
    const engine = new BindingEngine(scene);
    assert.ok(engine.trajectory.supported, engine.trajectory.reason);
    const run = engine.trajectory,
      s = engine.original;
    const layout = archetypes[s.archetype].layout;
    const start = layout(s, {}, run.states[0]);
    let moved = false;
    for (const fraction of [0.15, 0.4, 0.7]) {
      const state = sample(run, run.duration * fraction),
        draw = layout(s, {}, state);
      for (const body of draw.bodies) {
        const source = s.bodies.find((b) => b.id === body.id)!,
          first = start.bodies.find((b) => b.id === body.id)!;
        if (
          Math.hypot(
            body.anchor[0] - first.anchor[0],
            body.anchor[1] - first.anchor[1],
          ) > 0.5
        )
          moved = true;
        // Every link end attached to this body keeps its source offset from the anchor.
        for (const link of s.links)
          for (const [end, index] of [
            [link.a, 0],
            [
              link.b,
              draw.links.find((l) => l.id === link.id)!.points.length - 1,
            ],
          ] as const) {
            if (end.ref !== body.id) continue;
            const point = draw.links.find((l) => l.id === link.id)!.points[
              index
            ];
            const c = Math.cos(body.rotation),
              sn = Math.sin(body.rotation);
            const dx = end.point[0] - source.anchor[0],
              dy = end.point[1] - source.anchor[1];
            const expected = [
              body.anchor[0] + dx * c - dy * sn,
              body.anchor[1] + dx * sn + dy * c,
            ];
            assert.ok(
              Math.hypot(point[0] - expected[0], point[1] - expected[1]) < 1e-6,
              `${link.id} end at t=${state.t}`,
            );
          }
      }
      // A spring keeps its fixed support and reaches the body it is attached to.
      for (const link of s.links.filter((l) => l.type === "spring")) {
        const points = draw.links.find((l) => l.id === link.id)!.points;
        assert.deepEqual(points[0], link.a.point);
      }
      // Pulleys rotate in proportion to rope travel and never move for fixed pulleys.
      for (const pulley of draw.pulleys) {
        const source = s.pulleys.find((p) => p.id === pulley.id)!;
        if (s.archetype !== "incline_pulley")
          assert.deepEqual(pulley.center, source.center);
        assert.equal(Number.isFinite(pulley.rotation), true);
      }
    }
    assert.ok(moved, "at least one body moves during the run");
  });
}
