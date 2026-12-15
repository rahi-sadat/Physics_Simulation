// SPDX-License-Identifier: AGPL-3.0-only
// Explore tab for circuits: any component value against any result, solved across its
// whole range by the same MNA solver the simulation uses. Dragging the point on the
// curve changes the component on the figure.
import {
  mountExploreGraph,
  type ExploreGraph,
  type ExploreInput,
  type ExploreOutput,
} from "../../../../public/shared/explore-graph.js";
import { solve, supported, voltageTypes } from "../solver/mna";
import type { Netlist, Solution } from "../types";
import type { AppState } from "./state";
import { t, format } from "../../../shell/language";

const VALUED = new Set([
  "resistor",
  "rheostat",
  "potentiometer",
  "lamp",
  "dc_source",
  "battery",
  "ac_source",
  "current_source",
]);
const RESISTIVE = new Set(["resistor", "rheostat", "potentiometer", "lamp"]);
const unitText = (unit: string) => (unit === "ohm" ? "Ω" : unit);

/** The slider range of the parameter card, so the graph and the slider agree. */
export function inputRange(value: number) {
  return value > 0 ? { min: value / 10, max: value * 3 } : { min: 0, max: 100 };
}

export function withValue(net: Netlist, id: string, x: number): Netlist {
  return {
    ...net,
    components: net.components.map((c) =>
      c.id === id ? { ...c, value: { ...c.value, number: x } } : c,
    ),
  };
}

export function outputsOf(net: Netlist, solution: Solution | null) {
  const list: ExploreOutput[] = [];
  for (const c of net.components) {
    if (c.disabled || !supported.has(c.type) || c.type === "switch") continue;
    list.push(
      { id: `${c.id}.i`, label: `${t("current")} ${c.id}`, unit: "A" },
      { id: `${c.id}.v`, label: `${t("voltage")} ${c.id}`, unit: "V" },
      { id: `${c.id}.p`, label: `${t("power")} ${c.id}`, unit: "W" },
    );
  }
  list.push({ id: "total.p", label: t("ui.explore_total_power"), unit: "W" });
  if (solution?.equivalent_resistance != null)
    list.push({ id: "eq.r", label: t("equivalent"), unit: "Ω" });
  return list;
}

export function readSolution(net: Netlist, s: Solution) {
  const out: Record<string, number> = {
    "total.p": s.total_power_supplied,
  };
  if (s.equivalent_resistance != null) out["eq.r"] = s.equivalent_resistance;
  for (const c of net.components) {
    const r = s.components[c.id];
    if (!r) continue;
    // A source reads as the current and power it delivers, so the curve is positive.
    const k = voltageTypes.has(c.type) ? -1 : 1;
    out[`${c.id}.i`] = k * r.current;
    out[`${c.id}.v`] = r.v_drop;
    out[`${c.id}.p`] = k * r.power;
  }
  return out;
}

export function mountCircuitExplore(
  host: HTMLElement,
  appState: AppState,
  seek: (id: string, value: number) => void,
): ExploreGraph {
  // Ranges are fixed when a value is first explored, so dragging along the curve does
  // not rescale the very axis under the pointer.
  const ranges = new Map<string, { min: number; max: number }>();
  const valued = () =>
    appState.net
      ? appState.net.components.filter(
          (c) => !c.disabled && VALUED.has(c.type) && Number.isFinite(c.value.number),
        )
      : [];
  return mountExploreGraph(host, {
    inputs(): ExploreInput[] {
      return valued().map((c) => {
        const value = c.value.number || 0;
        let range = ranges.get(c.id);
        if (!range || value < range.min || value > range.max) {
          range = inputRange(value);
          ranges.set(c.id, range);
        }
        return {
          id: c.id,
          label: `${c.id} · ${t("type." + c.type)}`,
          unit: unitText(c.value.unit),
          value,
          log: RESISTIVE.has(c.type) && range.min > 0,
          ...range,
        };
      });
    },
    outputs: () => (appState.net ? outputsOf(appState.net, appState.solution) : []),
    evaluate(id, x) {
      try {
        const net = withValue(appState.net, id, x);
        return readSolution(net, solve(net));
      } catch {
        return undefined;
      }
    },
    seek,
    defaults() {
      const net = appState.net;
      const chosen = valued().find((c) => c.id === appState.selected);
      const source = net?.components.find((c) => voltageTypes.has(c.type) && !c.disabled);
      const firstR = valued().find((c) => RESISTIVE.has(c.type));
      const input = (chosen ?? firstR ?? valued()[0])?.id;
      const watched =
        source && source.id !== input ? source.id : net?.components.find((c) => c.id !== input && supported.has(c.type))?.id;
      return { input, output: watched ? `${watched}.i` : undefined };
    },
    pinLabel() {
      return valued()
        .slice(0, 3)
        .map((c) => `${c.id}=${format(c.value.number || 0, unitText(c.value.unit))}`)
        .join(" · ");
    },
    format: (v, unit) => (Number.isFinite(v) ? format(v, unit) : "—"),
    words: {
      vs: t("ui.explore_vs"),
      pin: t("ui.explore_pin"),
      clear: t("ui.explore_clear"),
      predict: t("ui.explore_predict"),
      reveal: t("ui.explore_reveal"),
      sketch: t("ui.explore_sketch"),
      drag: t("ui.explore_drag"),
      matched: t("ui.explore_matched"),
      none: t("ui.explore_none"),
      undefined: t("ui.explore_undefined"),
    },
  });
}
