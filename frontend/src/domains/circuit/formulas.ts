// SPDX-License-Identifier: AGPL-3.0-only
﻿import type { Component, Netlist, Solution } from "./types";
import { reduceResistance } from "./solver/explain";
import {
  supported,
  voltageTypes,
  passiveNetwork,
  resistancePorts,
  resistanceMeasurement,
} from "./solver/mna";
import { t } from "../../shell/language";
import { esc } from "../../shell/dom";
import {
  fraction as frac,
  power as sq,
  variable,
  numeric,
  result,
  mathLine as line,
  plainNumber,
  type MathLine,
  type MathWork,
  type NumberText,
} from "../../shared/worked-math";

export function circuitWorked(
  net: Netlist,
  solution: Solution,
  options: {
    time?: number;
    mode?: string;
    selected?: string;
    number?: NumberText;
  } = {},
): MathWork {
  const number = options.number ?? plainNumber,
    q = (x: number) => numeric(x, number, "input", 4),
    r = (x: number, u: string) => result(x, u, number);
  const active = net.components.filter(
    (c) => !c.disabled && supported.has(c.type),
  );
  const name = (c: Component) => variable(c.label || c.id);
  const nodeName = (id: string) =>
    esc(net.nodes.find((n) => n.id === id)?.label || id);
  const source = active.filter((c) => voltageTypes.has(c.type));
  const reduction = reduceResistance(net);
  const lines: MathLine[] = [
    line("math.formula", `I = ${frac("V", "R")},　P = VI,　Σ I = 0`),
    line(
      "mech.worked_given",
      active
        .filter(
          (c) =>
            c.value.number !== null &&
            !["switch", "ammeter", "voltmeter"].includes(c.type),
        )
        .map(
          (c) =>
            `${name(c)} = ${q(c.value.number!)} ${esc(c.value.unit === "ohm" ? "Ω" : c.value.unit)} <span class="math-status">(${esc(t(c.value.status))})</span>`,
        )
        .join(",　"),
    ),
  ];
  const transient = options.mode === "transient";
  const passive = passiveNetwork(net);
  const measurement = passive ? resistanceMeasurement(net) : null;
  if (passive) {
    lines.shift();
    const [a, b] = resistancePorts(net);
    if (!measurement) {
      lines.push(
        line(
          "math.equivalent",
          esc(t(a && b ? "resistance.unresolved" : "resistance.select")),
        ),
      );
      return { key: "math.circuit", note: "resistance.passive", lines };
    }
    if (reduction.complex) {
      for (const c of active) {
        if (c.value.number && c.value.status !== "assumed")
          lines.push(
            line(
              "math.formula",
              `G<sub>${esc(c.label || c.id)}</sub> = ${frac("1", q(c.value.number))} = ${r(1 / c.value.number, "S")}`,
            ),
          );
      }
      lines.push(
        line(
          "math.formula",
          `V<sub>${nodeName(b)}</sub> = 0,　I<sub>${nodeName(a)}</sub> = 1 A`,
        ),
      );
      measurement.nodes.forEach((n, i) => {
        const terms = measurement.g[i].flatMap((g, j) =>
          g ? [`${q(g)} V<sub>${nodeName(measurement.nodes[j])}</sub>`] : [],
        );
        lines.push(
          line(
            "math.formula",
            `${terms.join(" + ")} = ${q(measurement.rhs[i])} A　⇒　V<sub>${nodeName(n)}</sub> = ${r(measurement.volts[i], "V")}`,
          ),
        );
      });
    }
  }
  if (transient && !passive)
    lines.push(
      line(
        "math.current",
        `t = ${numeric(options.time ?? 0, number, "now")} s`,
      ),
    );
  for (const step of reduction.steps)
    lines.push(
      line(
        step.type === "series" ? "math.series" : "math.parallel",
        `R<sub>${step.components.map(esc).join(", ")}</sub> = ${step.type === "series" ? `${q(step.left)} + ${q(step.right)}` : frac(`${q(step.left)} × ${q(step.right)}`, `${q(step.left)} + ${q(step.right)}`)} = ${r(step.resistance, "Ω")}`,
      ),
    );
  if (measurement) {
    const [a, b] = resistancePorts(net);
    const probe = reduction.complex
      ? frac(r(measurement.resistance, "V"), "1 A") + " = "
      : "";
    lines.push(
      line(
        "math.equivalent",
        `R<sub>${nodeName(a)}, ${nodeName(b)}</sub> = ${probe}${r(measurement.resistance, "Ω")}`,
      ),
    );
    return { key: "math.circuit", note: "resistance.passive", lines };
  }
  if (
    reduction.resistance !== null &&
    source.length === 1 &&
    (source[0].internal_resistance ?? 0) === 0
  ) {
    const E = source[0].value.number;
    if (E !== null) {
      const total = Math.abs(solution.components[source[0].id]?.current ?? NaN);
      lines.push(
        line(
          "math.total",
          `|I| = ${frac("|E|", "Rₑq")} = ${frac(q(Math.abs(E)), q(reduction.resistance))} = ${r(total, "A")}`,
        ),
      );
    }
  } else
    lines.push({
      ...line("math.kirchhoff", "Σ I = 0,　Σ ΔV = 0"),
      note: "math.network_note",
    });
  lines.push(
    line(
      "math.power_balance",
      `P<sub>${esc(t("math.supplied"))}</sub> = ${r(solution.total_power_supplied, "W")},　P<sub>${esc(t("math.consumed"))}</sub> = ${r(solution.total_power_consumed, "W")}`,
    ),
  );
  const sections: NonNullable<MathWork["sections"]> = [];
  for (const c of active) {
    const reading = solution.components[c.id];
    if (!reading) continue;
    const a = c.terminals[0].node,
      b = c.terminals[1].node,
      val = c.value.number;
    const rows: MathLine[] = [
      line(
        "math.voltage_drop",
        `ΔV = V<sub>${nodeName(a)}</sub> − V<sub>${nodeName(b)}</sub> = ${q(solution.node_voltages[a])} − (${q(solution.node_voltages[b])}) = ${r(reading.v_drop, "V")}`,
      ),
    ];
    if (
      ["resistor", "rheostat", "potentiometer", "lamp", "fuse"].includes(
        c.type,
      ) &&
      val !== null &&
      val > 0
    )
      rows.push(
        line(
          "math.ohm",
          `I = ${frac("ΔV", "R")} = ${frac(q(reading.v_drop), q(val))} = ${r(reading.current, "A")}`,
        ),
      );
    if (c.type === "capacitor" && val !== null) {
      rows.push(
        {
          ...line(
            "math.capacitor",
            transient ? "I = C dV/dt" : `I = ${r(reading.current, "A")}`,
          ),
          note: transient
            ? "math.capacitor_transient"
            : "math.capacitor_steady",
        },
        line(
          "math.charge",
          `Q = CΔV = ${q(val)} × (${q(reading.v_drop)}) = ${r(val * reading.v_drop, "C")}`,
        ),
        line(
          "math.stored_energy",
          `U = ${frac("C(ΔV)²", "2")} = ${frac(`${q(val)} × ${sq(`(${q(reading.v_drop)})`)}`, "2")} = ${r((val * reading.v_drop ** 2) / 2, "J")}`,
        ),
      );
    }
    if (c.type === "inductor" && val !== null)
      rows.push(
        {
          ...line(
            "math.inductor",
            transient ? "ΔV = L dI/dt" : `ΔV ≈ ${r(reading.v_drop, "V")}`,
          ),
          note: transient ? "math.inductor_transient" : "math.inductor_steady",
        },
        line(
          "math.stored_energy",
          `U = ${frac("LI²", "2")} = ${frac(`${q(val)} × ${sq(`(${q(reading.current)})`)}`, "2")} = ${r((val * reading.current ** 2) / 2, "J")}`,
        ),
      );
    if (c.type === "switch")
      rows.push({
        ...line("math.switch", `I = ${r(reading.current, "A")}`),
        note: c.switch_closed ? "math.switch_closed" : "math.switch_open",
      });
    if (
      voltageTypes.has(c.type) &&
      val !== null &&
      reading.internal_resistance > 0
    )
      rows.push(
        line(
          "math.internal_resistance",
          `E = ${q(val)} V,　r = ${q(reading.internal_resistance)} Ω,　Pᵣ = I²r = ${r(reading.internal_power, "W")}`,
        ),
      );
    if (["ammeter", "voltmeter"].includes(c.type))
      rows.push(
        line(
          c.type === "ammeter" ? "math.ammeter" : "math.voltmeter",
          c.type === "ammeter"
            ? `I = ${r(reading.current, "A")}`
            : `V = ${r(reading.v_drop, "V")}`,
        ),
      );
    rows.push(
      line(
        "math.component_power",
        `P = ΔV × I = (${q(reading.v_drop)}) × (${q(reading.current)}) = ${r(reading.power, "W")}`,
      ),
    );
    sections.push({
      id: c.id,
      title: `${c.label || c.id} · ${t("type." + c.type)}`,
      lines: rows,
      open: options.selected
        ? c.id === options.selected
        : sections.length === 0,
    });
  }
  const nodeRows: MathLine[] = [];
  for (const node of net.nodes) {
    const currents = active
      .filter((c) => c.terminals.some((terminal) => terminal.node === node.id))
      .flatMap((c) => {
        const i = solution.components[c.id]?.current;
        if (!Number.isFinite(i)) return [];
        return c.terminals
          .map((terminal, index) =>
            terminal.node === node.id ? (index === 0 ? i : -i) : null,
          )
          .filter((v): v is number => v !== null);
      });
    if (!currents.length) continue;
    nodeRows.push(
      line(
        "math.node_balance",
        `${nodeName(node.id)}:　Σ I = ${currents.map((i) => `(${q(i)})`).join(" + ")} ≈ ${r(
          currents.reduce((sum, i) => sum + i, 0),
          "A",
        )}`,
      ),
    );
  }
  if (nodeRows.length)
    sections.push({
      id: "node-balance",
      title: t("math.node_checks"),
      lines: nodeRows,
    });
  const unresolved =
    [...net.warnings, ...solution.warnings].some((w) =>
      [
        "not_connected",
        "uncertain_topology",
        "unsupported_component",
        "no_closed_loop",
        "not_solved",
      ].includes(w.code),
    ) || solution.short_circuit.detected;
  return {
    key: "math.circuit",
    note: unresolved ? "math.circuit_warning" : "math.circuit_note",
    lines,
    sections,
  };
}
