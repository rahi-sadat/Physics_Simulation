// SPDX-License-Identifier: AGPL-3.0-only
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { BindingEngine } from "../../src/domains/mechanics/bindings";
import { parseScene } from "../../src/domains/mechanics/validate";
import {
  physicsHandles,
  releaseVelocity,
} from "../../src/domains/mechanics/interaction";
import { sample } from "../../src/domains/mechanics/sampling";

const dir = new URL("../../../fixtures/mechanics/", import.meta.url);
const names = readdirSync(dir)
  .filter((f) => f.endsWith(".json"))
  .map((f) => f.replace(".json", ""));
const engine = (name: string) =>
  new BindingEngine(
    parseScene(JSON.parse(readFileSync(new URL(`${name}.json`, dir), "utf8"))),
  );
const near = (a: number[], b: number[], tol = 1e-6) =>
  Math.hypot(a[0] - b[0], a[1] - b[1]) <= tol;

for (const name of names) {
  test(`${name}: every physics handle round-trips between drag and fields`, () => {
    const e = engine(name);
    const handles = physicsHandles(e);
    assert.ok(handles.length, "each supported fixture exposes a handle");
    for (const handle of handles) {
      const step = (k: number): [number, number] => [
        handle.point[0] + (handle.axis === "vertical" ? 0 : 14 * k),
        handle.point[1] + (handle.axis === "horizontal" ? 0 : -9 * k),
      ];
      // Drag to A: the bound fields change and the handle follows.
      const before = { ...e.params };
      e.drag(handle.id, step(1));
      assert.ok(e.trajectory.supported, `${handle.id}: ${e.trajectory.reason}`);
      const changed = Object.keys(e.params).filter(
        (k) => e.params[k] !== before[k],
      );
      assert.ok(changed.length, `${handle.id} drag changes a field`);
      const a = { ...e.params },
        pointA = physicsHandles(e).find((h) => h.id === handle.id)!.point;
      // Drag to B, then type A's values into the fields: the handle returns to A.
      e.drag(handle.id, step(3));
      const pointB = physicsHandles(e).find((h) => h.id === handle.id)!.point;
      assert.ok(
        !near(pointA, pointB, 0.5),
        `${handle.id} moves between A and B`,
      );
      const values: Record<string, number> = {};
      for (const path of changed)
        values[e.original.bindings.find((b) => b.path === path)!.id] = a[path];
      e.setMany(values);
      const back = physicsHandles(e).find((h) => h.id === handle.id)!.point;
      assert.ok(near(back, pointA, 1e-3), `${handle.id} returns`);
      // The parameter rows show the same numbers the handle was moved to.
      for (const [id, n] of Object.entries(values))
        assert.equal(e.rows().find((r) => r.id === id)!.value, n);
    }
  });
}

for (const name of [
  "pendulum",
  "incline",
  "spring_horizontal",
  "spring_vertical",
  "atwood",
  "table_pulley",
  "incline_pulley",
  "collision",
]) {
  test(`${name}: grabbing mid-run rebases the run on the grabbed state`, () => {
    const e = engine(name),
      run = e.trajectory,
      mid = sample(run, Math.min(run.duration * 0.35, 1.2));
    const grabbed = physicsHandles(e, mid);
    assert.ok(e.rebase(mid), "archetype supports a mid-run initial state");
    assert.ok(e.trajectory.supported, e.trajectory.reason);
    const start = physicsHandles(e);
    for (const h of grabbed) {
      const now = start.find((v) => v.id === h.id)!;
      assert.ok(near(now.point, h.point, 0.75), `${h.id} stays under pointer`);
    }
    // Released at rest: the new run starts with zero velocity on every body.
    for (const v of Object.values(e.trajectory.states[0].velocities))
      assert.ok(Math.hypot(v.x, v.y) < 1e-9);
    assert.deepEqual(e.original, engine(name).original);
  });
}

test("projectile has no mid-flight initial state and keeps its launch", () => {
  const e = engine("projectile_ground"),
    mid = sample(e.trajectory, e.trajectory.duration / 2),
    before = structuredClone(e.params);
  assert.equal(e.rebase(mid), false);
  assert.deepEqual(e.params, before);
});

test("release velocity becomes clamped user initial velocity for every system", () => {
  const p = engine("pendulum");
  assert.equal(p.flick("bob", [10, 0]), false, "slow release is not a throw");
  assert.ok(p.flick("bob", [400, 0]));
  const omega = p.document.params.angular_speed;
  assert.equal(omega.status, "user");
  assert.equal(omega.source, "user");
  assert.notEqual(omega.number, 0);
  assert.ok(p.trajectory.supported);
  p.flick("bob", [1e9, 0]);
  const [, max] = p.limits(
    p.original.bindings.find((b) => b.path === "params.angular_speed")!,
  );
  assert.ok(p.document.params.angular_speed.number! <= max);
  const q = engine("projectile_ground");
  assert.ok(q.flick("launch", [300, -300]));
  assert.ok(Math.abs(q.document.params.launch_angle.number! - 45) < 1e-6);
  assert.equal(q.document.params.launch_speed.status, "user");
  assert.equal(
    q.flick("launch", [-300, -300]),
    false,
    "backward throws ignored",
  );
  // Every scalar system takes its release speed along its own constraint.
  const atwood = engine("atwood");
  assert.ok(atwood.flick("pulley_1", [0, 400]));
  assert.ok(atwood.document.params.initial_speed.number! > 0);
  assert.equal(atwood.document.params.initial_speed.status, "user");
  assert.ok(atwood.trajectory.supported);
  const cart = engine("collision");
  assert.ok(cart.flick("collision_B2", [-300, 0]));
  assert.ok(cart.document.bodies[1].initial.velocity.x.number! < 0);
});

test("release velocity uses the last 80 ms of pointer samples", () => {
  assert.deepEqual(releaseVelocity([]), [0, 0]);
  const samples = [
    { t: 0, p: [0, 0] as [number, number] },
    { t: 100, p: [5, 0] as [number, number] },
    { t: 180, p: [21, 8] as [number, number] },
  ];
  const [vx, vy] = releaseVelocity(samples);
  assert.ok(Math.abs(vx - 200) < 1e-9 && Math.abs(vy - 100) < 1e-9);
});
