// SPDX-License-Identifier: AGPL-3.0-only
// Independent physics checks of the browser solvers against exact results, using
// values printed on the real test diagrams (projectile u = 17 m/s, 48°, h = 3 m;
// incline 30°; pendulum released at 35°). Expected values are derived here from
// first principles, not taken from the solvers.
import test from "node:test";
import assert from "node:assert/strict";
import { archetypes } from "../../src/domains/mechanics/archetypes";
import { parseScene } from "../../src/domains/mechanics/validate";
import type { Params, Scene } from "../../src/domains/mechanics/types";
import { fixture } from "./physics.test";

const g = 9.81,
  RAD = Math.PI / 180;
const near = (actual: number, expected: number, tolerance = 1e-6) =>
  assert.ok(
    Math.abs(actual - expected) <= tolerance * Math.max(1, Math.abs(expected)),
    `${actual} != ${expected}`,
  );
const solve = (s: Scene, p: Params = {}) => {
  const r = archetypes[s.archetype].solve(s, p);
  assert.ok(r.supported, r.reason);
  return r;
};

/** Complete elliptic integral of the first kind by the arithmetic-geometric mean. */
function ellipticK(k: number) {
  let a = 1,
    b = Math.sqrt(1 - k * k);
  for (let i = 0; i < 30; i++) [a, b] = [(a + b) / 2, Math.sqrt(a * b)];
  return Math.PI / (2 * a);
}

function rollingBall(k: number, extra: Record<string, unknown> = {}) {
  const raw = structuredClone(fixture("incline")) as unknown as Record<
    string,
    any
  >;
  raw.bodies[0].type = "ball";
  raw.params.inertia_factor = {
    number: k,
    unit: "1",
    status: "assumed",
    source: "prior",
    confidence: 0,
  };
  Object.assign(raw.params, extra);
  return parseScene(raw);
}

test("pendulum: large-angle period matches the exact elliptic-integral period", () => {
  for (const deg of [10, 35, 60, 80]) {
    const s = fixture("pendulum"),
      L = (solve(s).metrics.small_angle_period ** 2 * g) / (4 * Math.PI ** 2);
    const exact = 4 * Math.sqrt(L / g) * ellipticK(Math.sin((deg * RAD) / 2));
    const r = solve(s, { "params.release_angle": deg });
    near(r.metrics.measured_period, exact, 2e-3);
    // Undamped: total energy is conserved by the RK4 integration.
    const e0 = r.states[0].kinetic + r.states[0].potential;
    for (const st of r.states) near(st.kinetic + st.potential, e0, 1e-6);
    // Tension at the lowest point: T = m g (3 - 2 cos θ0).
    const bottom = r.states.reduce((a, b) =>
      Math.abs(b.scalars.angle_deg) < Math.abs(a.scalars.angle_deg) ? b : a,
    );
    near(bottom.scalars.tension, 1 * g * (3 - 2 * Math.cos(deg * RAD)), 5e-3);
  }
});

test("projectile with the printed u = 17 m/s, 48°, h = 3 m lands where kinematics says", () => {
  const s = fixture("projectile_cliff");
  const p = {
    "params.launch_speed": 17,
    "params.launch_angle": 48,
    "params.launch_height": 3,
  };
  const r = solve(s, p);
  const vx = 17 * Math.cos(48 * RAD),
    vy = 17 * Math.sin(48 * RAD);
  const T = (vy + Math.sqrt(vy * vy + 2 * g * 3)) / g;
  near(r.metrics.flight_time, T);
  near(r.metrics.range, vx * T);
  near(r.metrics.peak_height, 3 + (vy * vy) / (2 * g));
  const last = r.states.at(-1)!.positions[s.bodies[0].id];
  near(last.x, vx * T, 1e-6);
  near(last.y, 0, 1e-9);
  // Mechanical energy is conserved in flight (before the landing event).
  const e0 = r.states[0].kinetic + r.states[0].potential;
  for (const st of r.states.slice(0, -1))
    near(st.kinetic + st.potential, e0, 1e-6);
});

test("incline: a = g(sin θ - μ cos θ) and the mass does not change it", () => {
  const s = fixture("incline");
  for (const [deg, mu] of [
    [30, 0],
    [30, 0.2],
    [35, 0.1],
  ] as const) {
    const p = {
      "surfaces.S1.angle_deg": deg,
      "surfaces.S1.mu_k": mu,
      "surfaces.S1.mu_s": mu,
    };
    const expected = g * (Math.sin(deg * RAD) - mu * Math.cos(deg * RAD));
    near(solve(s, p).metrics.acceleration, expected);
    near(
      solve(s, { ...p, "bodies.B1.mass": 2 }).metrics.acceleration,
      expected,
    );
  }
  // Static friction holds the block when tan θ <= μs.
  const held = solve(s, {
    "surfaces.S1.angle_deg": 20,
    "surfaces.S1.mu_s": 0.5,
    "surfaces.S1.mu_k": 0.4,
  });
  near(held.metrics.acceleration, 0);
});

test("rolling ball and cylinder: a = g sin θ / (1 + k), energy includes rotation", () => {
  for (const k of [0.4, 0.5, 1]) {
    const s = rollingBall(k),
      r = solve(s, { "surfaces.S1.angle_deg": 30, "surfaces.S1.mu_s": 1 });
    near(r.metrics.acceleration, (g * Math.sin(30 * RAD)) / (1 + k));
    const e0 = r.states[0].kinetic + r.states[0].potential;
    for (const st of r.states.slice(0, -1))
      near(st.kinetic + st.potential, e0, 1e-6);
  }
  // k = 0 slides like a block.
  near(
    solve(rollingBall(0), {
      "surfaces.S1.angle_deg": 30,
      "surfaces.S1.mu_k": 0,
      "surfaces.S1.mu_s": 0,
    }).metrics.acceleration,
    g / 2,
  );
});

test("rolling needs μs >= k tan θ / (1 + k); a given smaller friction slides", () => {
  const needed = (0.4 * Math.tan(30 * RAD)) / 1.4; // 0.165
  const rolls = solve(rollingBall(0.4), {
    "surfaces.S1.angle_deg": 30,
    "surfaces.S1.mu_s": needed + 0.01,
    "surfaces.S1.mu_k": 0.05,
  });
  near(rolls.metrics.acceleration, (g * 0.5) / 1.4);
  const slips = solve(rollingBall(0.4), {
    "surfaces.S1.angle_deg": 30,
    "surfaces.S1.mu_s": 0.1,
    "surfaces.S1.mu_k": 0.05,
  });
  near(slips.metrics.acceleration, g * (0.5 - 0.05 * Math.cos(30 * RAD)));
  assert.ok(slips.warnings.includes("rolling_slips"));
});

test("worked solution substitutes the current values and agrees with the solver", async () => {
  const { workedSolution } = await import(
    "../../src/domains/mechanics/formulas"
  );
  const s = fixture("projectile_cliff"),
    p = {
      "params.launch_speed": 17,
      "params.launch_angle": 48,
      "params.launch_height": 3,
    };
  const r = solve(s, p),
    w = workedSolution(s, p, r)!;
  assert.equal(w.key, "mech.worked_projectile");
  const text = w.lines.map((l) => l.text).join("\n");
  assert.match(text, /u = 17 m\/s/);
  assert.match(
    text,
    new RegExp(`= ${Number(r.metrics.flight_time.toFixed(2))} s`),
  );
  assert.match(
    text,
    new RegExp(`R = uₓ t = ${Number(r.metrics.range.toFixed(2))} m`),
  );
  // Pendulum and incline (sliding and rolling) produce their own steps.
  const pend = fixture("pendulum");
  assert.equal(
    workedSolution(pend, {}, solve(pend))!.key,
    "mech.worked_pendulum",
  );
  const inc = fixture("incline"),
    lines = workedSolution(inc, {}, solve(inc))!.lines.map((l) => l.key);
  assert.ok(lines.includes("mech.worked_friction_check"));
  const ball = rollingBall(0.4),
    rp = { "surfaces.S1.angle_deg": 30, "surfaces.S1.mu_s": 1 };
  assert.match(
    workedSolution(ball, rp, solve(ball, rp))!
      .lines.map((l) => l.text)
      .join(" "),
    /1 \+ I\/mr²\) = 3\.5/,
  );
});

test("live labels keep the printed name and the textbook unit", async () => {
  const { liveLabelText } = await import("../../src/domains/mechanics/labels");
  assert.equal(liveLabelText("m = 1.5 kg", 1.875, "kg"), "m = 1.88 kg");
  assert.equal(liveLabelText("θ=24°", 30, "deg"), "θ = 30°");
  assert.equal(liveLabelText("u = 25 m/s", 30, "m/s"), "u = 30 m/s");
  assert.equal(liveLabelText("30°", 37.5, "deg"), "37.5°");
});
