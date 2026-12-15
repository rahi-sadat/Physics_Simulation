// SPDX-License-Identifier: AGPL-3.0-only
// Ask panel in the lab page (circuit and mechanics share it through the domain switch).
// Loaded by lab.html as its own script.
import { mountAskPanel, type AskSource } from "./ask-panel";
import { circuitSnapshot } from "./lab-bridge";
import { circuitFacts } from "./circuit-context";
import { mechanicsFacts, mechanicsInspection } from "./mechanics-context";

const circuit: AskSource = {
  domain: "circuit",
  ready: () => Boolean(circuitSnapshot()?.net),
  facts: () => circuitFacts(circuitSnapshot()!),
};

const mechanics: AskSource = {
  domain: "mechanics",
  ready: () => Boolean(mechanicsInspection()?.project),
  facts: () => mechanicsFacts(mechanicsInspection()!),
};

function pick(): AskSource | null {
  const selector = document.getElementById("domain") as HTMLSelectElement | null;
  if (selector?.value === "mechanics") return mechanics;
  if (selector && selector.value !== "circuit") return null;
  return circuitSnapshot()?.active === false ? null : circuit;
}

function start() {
  const panel = mountAskPanel(pick);
  if (!panel) return;
  document.addEventListener("change", (event) => {
    if ((event.target as HTMLElement)?.id === "domain") setTimeout(panel.refresh, 0);
  });
  // A new figure or example starts a fresh conversation.
  for (const name of ["workspace:imported", "workspace:example", "workspace:loaded"])
    document.addEventListener(name, panel.reset);
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
else start();
