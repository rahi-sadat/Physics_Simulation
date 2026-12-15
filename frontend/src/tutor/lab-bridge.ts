// SPDX-License-Identifier: AGPL-3.0-only
// Read-only view of a lab's live scene for the Ask panel. A lab registers a getter; the
// panel calls it when the student asks. Kept on globalThis so separately loaded entry
// scripts (main.ts and the panel) share one registry.
import type { Netlist, Solution } from "../domains/circuit/types";

export interface CircuitSnapshot {
  active: boolean;
  net: Netlist | null;
  solution: Solution | null;
  selected: string;
  title: string;
  mode: string;
  time: number;
}

interface Registry {
  circuit?: () => CircuitSnapshot;
}

const registry: Registry = ((globalThis as { __askRegistry?: Registry }).__askRegistry ??= {});

export function registerCircuit(getter: () => CircuitSnapshot) {
  registry.circuit = getter;
}

export function circuitSnapshot(): CircuitSnapshot | undefined {
  return registry.circuit?.();
}
