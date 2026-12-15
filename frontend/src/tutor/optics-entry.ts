// SPDX-License-Identifier: AGPL-3.0-only
// Ask panel in the optics lab. The optics page is static (public/optics), so this entry
// is built to a fixed file name, /assets/tutor-optics.js, that its index.html loads.
import { mountAskPanel, type AskSource } from "./ask-panel";
import { opticsFacts, opticsReady } from "./optics-context";

const optics: AskSource = { domain: "optics", ready: opticsReady, facts: opticsFacts };

function start() {
  const panel = mountAskPanel(() => optics);
  if (!panel) return;
  // A different textbook figure or an upload starts a fresh conversation.
  for (const id of ["figure", "file"])
    document.getElementById(id)?.addEventListener("change", panel.reset);
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
else start();
