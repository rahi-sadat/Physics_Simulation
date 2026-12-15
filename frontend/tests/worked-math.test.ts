// SPDX-License-Identifier: AGPL-3.0-only
﻿import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { circuitWorked } from "../src/domains/circuit/formulas";
import { workedSolution } from "../src/domains/mechanics/formulas";
import { archetypes } from "../src/domains/mechanics/archetypes";
import { plainNumber } from "../src/shared/worked-math";
import type { MathWork } from "../src/shared/worked-math";
import type { Scene } from "../src/domains/mechanics/types";
import type { Netlist } from "../src/domains/circuit/types";
import { solve } from "../src/domains/circuit/solver/mna";

const circuit = (name: string) =>
  JSON.parse(
    readFileSync(
      new URL(`../../fixtures/${name}.json`, import.meta.url),
      "utf8",
    ),
  ).netlist as Netlist;
const scene = (name: string) =>
  JSON.parse(
    readFileSync(
      new URL(`../../fixtures/mechanics/${name}.json`, import.meta.url),
      "utf8",
    ),
  ) as Scene;
const text = (work: MathWork) =>
  [...work.lines, ...(work.sections ?? []).flatMap((s) => s.lines)]
    .map((l) => l.text)
    .join("\n");

test("small physical readings keep nonzero significant digits", () => {
  for (const value of [0.0015, 0.027, -0.000042, 2e-9])
    assert.ok(Number(plainNumber(value)) !== 0);
  assert.equal(plainNumber(0.0015), "0.0015");
  assert.equal(plainNumber(0.027), "0.027");
});

test("circuit worked values follow source, resistor, polarity and disabled-part edits", () => {
  const net = circuit("series");
  const before = circuitWorked(net, solve(net));
  const source = net.components.find((c) => c.type === "dc_source")!;
  source.value.number = 18;
  const resistor = net.components.find((c) => c.type === "resistor")!;
  resistor.value.number = 7;
  const solution = solve(net),
    after = circuitWorked(net, solution);
  assert.notEqual(text(after), text(before));
  assert.match(
    after.lines.find((l) => l.key === "math.total")!.text,
    new RegExp(
      plainNumber(Math.abs(solution.components[source.id].current)).replace(
        ".",
        "\\.",
      ),
    ),
  );
  const branch = after.sections!.find((s) => s.id === resistor.id)!;
  assert.ok(
    branch.lines
      .find((l) => l.key === "math.ohm")!
      .text.includes(plainNumber(solution.components[resistor.id].current)),
  );
  source.polarity = { positive_terminal: source.terminals[1].id };
  const reversed = solve(net);
  assert.ok(
    text(circuitWorked(net, reversed)).includes(
      plainNumber(reversed.components[resistor.id].current),
    ),
  );
  resistor.disabled = true;
  assert.ok(
    !circuitWorked(net, solve(net)).sections!.some((s) => s.id === resistor.id),
  );
});

test("complex networks retain Kirchhoff equations without a false series reduction", () => {
  const net = circuit("unbalanced_bridge"),
    work = circuitWorked(net, solve(net));
  assert.ok(work.lines.some((l) => l.key === "math.kirchhoff"));
  assert.ok(!work.lines.some((l) => l.key === "math.total"));
  assert.ok(work.sections!.some((s) => s.id === "node-balance"));
});

test("capacitor charge and energy follow the present transient voltage", () => {
  const net = circuit("rc_charge"),
    cap = net.components.find((c) => c.type === "capacitor")!;
  const start = solve(net, 0.01, {}),
    later = solve(net, 0.01, start.state);
  const a = circuitWorked(net, start, { time: 0.01, mode: "transient" }),
    b = circuitWorked(net, later, { time: 0.02, mode: "transient" });
  const section = b.sections!.find((s) => s.id === cap.id)!;
  const voltage = later.components[cap.id].v_drop;
  assert.ok(
    section.lines
      .find((l) => l.key === "math.charge")!
      .text.includes(plainNumber(cap.value.number! * voltage)),
  );
  assert.ok(
    section.lines
      .find((l) => l.key === "math.stored_energy")!
      .text.includes(plainNumber((cap.value.number! * voltage ** 2) / 2)),
  );
  assert.notEqual(text(a), text(b));
  assert.equal(
    section.lines.find((l) => l.key === "math.capacitor")!.note,
    "math.capacitor_transient",
  );
});

test("component labels are escaped before entering mathematical markup", () => {
  const net = circuit("series");
  net.components[0].label = '<img src=x onerror="alert(1)">';
  const work = circuitWorked(net, solve(net));
  assert.ok(
    !work.lines
      .map((l) => l.html)
      .join("")
      .includes("<img"),
  );
  assert.ok(
    work.lines
      .map((l) => l.html)
      .join("")
      .includes("&lt;img"),
  );
});

test("all supported mechanics systems produce finite worked calculations", () => {
  for (const name of [
    "projectile_cliff",
    "projectile_mirrored",
    "pendulum",
    "incline",
    "incline_mirrored",
    "spring_horizontal",
    "spring_vertical",
    "atwood",
    "table_pulley",
    "incline_pulley",
    "collision",
  ]) {
    const s = scene(name),
      run = archetypes[s.archetype].solve(s, {});
    assert.ok(run.supported, name);
    const work = workedSolution(s, {}, run)!;
    assert.ok(work?.lines.length, name);
    assert.ok(
      work.lines.some((l) => l.key === "math.formula"),
      name,
    );
    assert.doesNotMatch(text(work), /NaN|Infinity|undefined/, name);
  }
});

test("projectile, damped pendulum and moving incline explanations match their live states", () => {
  const s = scene("projectile_cliff"),
    p = {
      "params.launch_speed": 6,
      "params.launch_angle": 0,
      "params.launch_height": 3.1,
    };
  const run = archetypes.projectile.solve(s, p),
    current = run.states[Math.floor(run.states.length / 2)];
  const work = workedSolution(s, p, run, plainNumber, current)!;
  assert.ok(
    work.lines
      .find((l) => l.key === "mech.worked_flight_time")!
      .text.includes(plainNumber(Math.sqrt((2 * 3.1) / 9.81))),
  );
  assert.ok(
    work.lines
      .find((l) => l.key === "math.position")!
      .text.includes(plainNumber(-current.positions[s.bodies[0].id].y)),
  );
  const pend = scene("pendulum"),
    params = { [`links.${pend.links[0].id}.damping`]: 0.3 };
  const damped = archetypes.pendulum.solve(pend, params),
    swing = damped.states[60];
  const pendWork = workedSolution(pend, params, damped, plainNumber, swing)!;
  assert.ok(!pendWork.lines.some((l) => l.key === "mech.worked_speed_bottom"));
  assert.ok(
    pendWork.lines
      .find((l) => l.key === "math.tension")!
      .text.includes(plainNumber(swing.scalars.tension)),
  );
  const incline = scene("incline"),
    moving = {
      "params.initial_speed": 3,
      "surfaces.S1.mu_s": 1,
      "surfaces.S1.mu_k": 0.2,
    };
  const slide = archetypes.incline_block.solve(incline, moving),
    slideWork = workedSolution(incline, moving, slide)!;
  assert.ok(
    slideWork.lines
      .find((l) => l.key === "mech.worked_acceleration")!
      .text.includes(plainNumber(slide.states[0].scalars.a)),
  );
});
