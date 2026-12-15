// SPDX-License-Identifier: AGPL-3.0-only
// Run the product BindingEngine on canonical scenes read from stdin (a JSON array)
// and report whether each one simulates and whether a body actually moves.
// Used by backend.tools.mechanics.diagnose_synthetic; no network, no DOM.
import { BindingEngine } from "../src/domains/mechanics/bindings";
import { parseScene } from "../src/domains/mechanics/validate";

const chunks: Buffer[] = [];
process.stdin.on("data", (c) => chunks.push(c));
process.stdin.on("end", () => {
  const scenes = JSON.parse(
    Buffer.concat(chunks).toString("utf8"),
  ) as unknown[];
  const out = scenes.map((input) => {
    try {
      const engine = new BindingEngine(parseScene(input));
      const run = engine.trajectory;
      if (!run.supported)
        return { supported: false, moved: false, reason: run.reason ?? null };
      const first = run.states[0],
        last = run.states.at(-1)!;
      const moved = Object.keys(first.positions).some(
        (id) =>
          Math.hypot(
            last.positions[id].x - first.positions[id].x,
            last.positions[id].y - first.positions[id].y,
          ) > 1e-6,
      );
      return { supported: true, moved, reason: null, duration: run.duration };
    } catch (error) {
      return {
        supported: false,
        moved: false,
        reason: error instanceof Error ? error.message : String(error),
      };
    }
  });
  process.stdout.write(JSON.stringify(out));
});
