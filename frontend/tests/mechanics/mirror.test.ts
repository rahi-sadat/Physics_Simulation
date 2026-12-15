// SPDX-License-Identifier: AGPL-3.0-only
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { BindingEngine } from "../../src/domains/mechanics/bindings";
import { parseScene } from "../../src/domains/mechanics/validate";
import { archetypes } from "../../src/domains/mechanics/archetypes";
import { physicsHandles } from "../../src/domains/mechanics/interaction";
import { sample } from "../../src/domains/mechanics/sampling";
import { canonical, isMirrored } from "../../src/domains/mechanics/mirror";

const load = (name: string) =>
  new BindingEngine(
    parseScene(
      JSON.parse(
        readFileSync(
          new URL(`../../../fixtures/mechanics/${name}.json`, import.meta.url),
          "utf8",
        ),
      ),
    ),
  );
const pairs: [string, string][] = [
  ["incline_mirrored", "incline"],
  ["projectile_mirrored", "projectile_ground"],
  ["spring_mirrored", "spring_horizontal"],
  ["table_pulley_mirrored", "table_pulley"],
  ["incline_pulley_mirrored", "incline_pulley"],
];
const close = (a: number, b: number, tol = 1e-6) =>
  assert.ok(Math.abs(a - b) <= tol, `${a} vs ${b}`);

for (const [mirroredName, baseName] of pairs) {
  test(`${mirroredName}: same physics as ${baseName}, reflected on screen`, () => {
    const m = load(mirroredName),
      b = load(baseName),
      W = m.original.image.width;
    assert.ok(isMirrored(m.original) && !isMirrored(b.original));
    assert.ok(m.trajectory.supported, m.trajectory.reason);
    assert.equal(m.trajectory.duration, b.trajectory.duration);
    assert.deepEqual(m.trajectory.metrics, b.trajectory.metrics);
    const layout = archetypes[m.original.archetype].layout;
    for (const f of [0, 0.3, 0.7, 1]) {
      const sm = sample(m.trajectory, m.trajectory.duration * f),
        sb = sample(b.trajectory, b.trajectory.duration * f);
      for (const id of Object.keys(sb.positions)) {
        close(sm.positions[id].x, -sb.positions[id].x);
        close(sm.positions[id].y, sb.positions[id].y);
        close(sm.velocities[id].x, -sb.velocities[id].x);
      }
      const dm = layout(m.original, {}, sm),
        db = layout(b.original, {}, sb);
      for (const body of db.bodies) {
        const other = dm.bodies.find((v) => v.id === body.id)!;
        close(other.anchor[0], W - body.anchor[0], 1e-6);
        close(other.anchor[1], body.anchor[1], 1e-6);
        close(other.rotation, -body.rotation, 1e-9);
      }
    }
    // Handles mirror, and a mirrored drag sets the same physical Value.
    const hm = physicsHandles(m),
      hb = physicsHandles(b);
    assert.equal(hm.length, hb.length);
    for (const h of hb) {
      const other = hm.find((v) => v.id === h.id)!;
      close(other.point[0], W - h.point[0], 1e-6);
      close(other.point[1], h.point[1], 1e-6);
      const dx = h.axis === "vertical" ? 0 : 10,
        dy = h.axis === "horizontal" ? 0 : -6;
      b.drag(h.id, [h.point[0] + dx, h.point[1] + dy]);
      m.drag(h.id, [other.point[0] - dx, other.point[1] + dy]);
      assert.deepEqual(
        Object.keys(m.params).sort(),
        Object.keys(b.params).sort(),
      );
      for (const [path, n] of Object.entries(b.params))
        close(m.params[path], n, 1e-6);
    }
    // Limits are the same in the right-facing frame.
    for (const binding of b.original.bindings) {
      const [lo, hi] = b.limits(binding),
        [mlo, mhi] = m.limits(
          m.original.bindings.find((v) => v.id === binding.id)!,
        );
      close(mlo, lo, 1e-6);
      close(mhi, hi, 1e-6);
    }
    // The stored scene is never rewritten; only a cached view is reflected.
    assert.equal(canonical(m.original).image.width, W);
    assert.ok(isMirrored(m.original));
  });
}

test("projectile release velocity mirrors with the scene", () => {
  const m = load("projectile_mirrored");
  assert.ok(m.flick("launch", [-300, -300]));
  close(m.document.params.launch_angle.number!, 45);
  assert.equal(m.flick("launch", [300, -300]), false, "throws backward");
});

test("a parallel incline-like line listed first never defines the slope", () => {
  const base = load("incline_pulley");
  const s = structuredClone(base.original);
  const slope = s.surfaces.find((v) => v.type === "incline")!;
  const ghost = structuredClone(slope);
  ghost.id = "S_ghost";
  ghost.polyline = ghost.polyline.map(([x, y]) => [x + 40, y - 70]);
  s.surfaces.unshift(ghost);
  const e = new BindingEngine(parseScene(s));
  assert.ok(e.trajectory.supported, e.trajectory.reason);
  assert.deepEqual(e.trajectory.metrics, base.trajectory.metrics);
});

test("collision keeps each body's measured height through the run", () => {
  const e = load("collision");
  const s = structuredClone(e.original);
  for (const b of s.bodies) b.initial.position.y.number = b.anchor[1] / 100;
  const moved = new BindingEngine(parseScene(s));
  const layout = archetypes.collision_1d.layout;
  const first = layout(moved.original, {}, moved.trajectory.states[0]);
  for (const b of moved.original.bodies) {
    const drawn = first.bodies.find((v) => v.id === b.id)!;
    close(drawn.anchor[1], b.anchor[1], 1e-6);
  }
});
