import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { solve, transient } from "../src/solver/mna";
import type { Netlist } from "../src/types";
import { circuitWorked } from "../src/domains/circuit/formulas";
const dir = new URL("../../fixtures/", import.meta.url);
test("passive resistance uses the selected ports and responds to edits without powering the drawing", () => {
  const net: Netlist = JSON.parse(
    readFileSync(new URL("single_resistor.json", dir), "utf8"),
  ).netlist;
  const r = net.components.find((c) => c.type === "resistor")!;
  r.value.number = 12;
  const second = structuredClone(r);
  second.id = "R2";
  second.value.number = 6;
  net.components = [r, second];
  let solution = solve(net);
  assert.equal(solution.equivalent_resistance, 4);
  assert.equal(solution.total_power_supplied, 0);
  assert.equal(solution.components[r.id].current, 0);
  const work = circuitWorked(net, solution);
  assert.equal(work.note, "resistance.passive");
  assert.ok(work.lines.some((row) => row.key === "math.parallel"));
  assert.ok(work.lines.every((row) => row.key !== "math.current"));
  r.value.number = 6;
  solution = solve(net);
  assert.equal(solution.equivalent_resistance, 3);
  net.meta.resistance_terminals = [r.terminals[0].node, r.terminals[0].node];
  assert.equal(solve(net).equivalent_resistance, null);
});
const close = (a: number, b: number) =>
  assert.ok(
    Math.abs(a - b) <= Math.max(1e-12, Math.abs(b) * 1e-6),
    `${a} != ${b}`,
  );
for (const file of readdirSync(dir).filter((p) => p.endsWith(".json"))) {
  const f = JSON.parse(readFileSync(new URL(file, dir), "utf8"));
  test(f.name, () => {
    const net = f.netlist as Netlist,
      out = solve(net);
    for (const [n, v] of Object.entries(f.expected.node_voltages || {}))
      close(out.node_voltages[n], v as number);
    for (const [c, i] of Object.entries(f.expected.currents || {}))
      close(out.components[c].current, i as number);
    assert.ok(
      out.invariants.max_kcl_error <
        Math.max(
          1e-10,
          Math.max(
            ...Object.values(out.components).map((c) => Math.abs(c.current)),
          ) * 1e-9,
        ),
    );
    assert.ok(out.invariants.relative_power_error < 1e-9);
    if (f.expected.short) assert.ok(out.short_circuit.detected);
    for (const c of f.expected.bypassed || [])
      assert.ok(out.short_circuit.bypassed.includes(c));
    if (f.transient) {
      const t = f.transient;
      close(
        transient(net, t.duration, t.steps).samples.at(-1)!.state[t.component],
        t.final,
      );
    }
  });
}
test("signed wire flow and short decomposition", () => {
  const f = JSON.parse(readFileSync(new URL("source_short.json", dir), "utf8"));
  const out = solve(f.netlist);
  assert.equal(out.short_circuit.short_paths.length, 1);
  assert.deepEqual(out.short_circuit.short_paths[0].components, ["S1"]);
  close(out.short_circuit.short_paths[0].current, 12 / 0.051);
});

test("finite galvanometer coil resistance limits the branch current", () => {
  const net: Netlist = JSON.parse(readFileSync(new URL("single_resistor.json", dir), "utf8")).netlist;
  const meter = net.components.find(part => part.type === "resistor")!;
  meter.type = "galvanometer";
  meter.value.number = 2;
  net.components.find(part => part.type === "dc_source")!.value.number = 12;
  const result = solve(net);
  close(Math.abs(result.components[meter.id].current), 6);
  assert.equal(result.short_circuit.detected, false);
});
