// SPDX-License-Identifier: AGPL-3.0-only
// Circuit scene → short plain-text facts for the tutor. Only what the solver knows:
// component values as read or edited, and the solved voltage, current and power.
import type { CircuitSnapshot } from "./lab-bridge";

const UNITS: Record<string, string> = {
  resistor: "Ω",
  bulb: "Ω",
  battery: "V",
  cell: "V",
  voltage_source: "V",
  dc_source: "V",
  ac_source: "V",
  current_source: "A",
  capacitor: "F",
  inductor: "H",
};

function num(value: number | null | undefined, unit = "") {
  if (value == null || !Number.isFinite(value)) return "unknown";
  const a = Math.abs(value);
  const [scale, prefix] =
    a === 0 ? [1, ""] : a < 1e-6 ? [1e9, "n"] : a < 1e-3 ? [1e6, "µ"] : a < 1 ? [1e3, "m"] : a >= 1e6 ? [1e-6, "M"] : a >= 1e3 ? [1e-3, "k"] : [1, ""];
  return `${Number((value * scale).toPrecision(4))} ${prefix}${unit}`.trim();
}

export function circuitFacts(snap: CircuitSnapshot): { title: string; facts: string[] } {
  const facts: string[] = [];
  const net = snap.net;
  if (!net) return { title: snap.title, facts: ["No circuit is loaded yet."] };
  const sol = snap.solution;
  const parts = net.components.filter((part) => !part.virtual);
  if (net.meta?.problem_text) facts.push(`Problem text: ${net.meta.problem_text.slice(0, 400)}`);
  if (net.meta?.provenance === "partial" || net.meta?.degraded)
    facts.push("The figure was only partly read; some values may be guesses the student should check.");
  if (net.meta?.provenance === "demo_fallback") facts.push("This is a built-in example circuit, not the student's figure.");
  facts.push(`${parts.length} components; ${net.nodes.length} nodes.`);
  for (const part of parts) {
    const name = part.label || part.id;
    const unit = part.value?.unit || UNITS[part.type] || "";
    let line = `${name} (${part.type.replace(/_/g, " ")})`;
    if (part.type === "switch") line += part.switch_closed ? ": closed" : ": open";
    else if (part.value?.number != null) line += `: ${num(part.value.number, unit)} [${part.value.status}]`;
    else line += ": value unknown";
    if (part.internal_resistance) line += `, internal resistance ${num(part.internal_resistance, "Ω")}`;
    if (part.disabled) line += ", removed from the circuit";
    line += `; between nodes ${part.terminals.map((t) => t.node).join(" and ")}`;
    const reading = sol?.components?.[part.id];
    if (reading) line += `. Solved: voltage ${num(reading.v_drop, "V")}, current ${num(reading.current, "A")}, power ${num(reading.power, "W")}`;
    facts.push(line);
  }
  if (sol) {
    if (sol.equivalent_resistance != null) facts.push(`Equivalent resistance seen by the source: ${num(sol.equivalent_resistance, "Ω")}.`);
    facts.push(`Power supplied ${num(sol.total_power_supplied, "W")}, power used ${num(sol.total_power_consumed, "W")}.`);
    if (sol.short_circuit?.detected) facts.push(`Short circuit detected across: ${sol.short_circuit.sources.join(", ")}.`);
    const warnings = (sol.warnings ?? []).map((w) => w.code).filter(Boolean);
    if (warnings.length) facts.push(`Solver warnings: ${warnings.slice(0, 6).join(", ")}.`);
  }
  for (const c of (net.constraints ?? []).slice(0, 6))
    facts.push(`Given in the problem: ${c.type} of ${c.target} = ${num(c.value, c.unit)}.`);
  if (snap.mode !== "steady") facts.push(`Time simulation running, t = ${num(snap.time, "s")}.`);
  const chosen = parts.find((p) => p.id === snap.selected);
  if (chosen) facts.push(`The student has selected ${chosen.label || chosen.id}.`);
  return { title: snap.title, facts: facts.slice(0, 80) };
}
