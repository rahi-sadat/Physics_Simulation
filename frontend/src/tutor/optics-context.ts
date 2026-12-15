// SPDX-License-Identifier: AGPL-3.0-only
// Optics scene → short plain-text facts for the tutor. The optics lab is plain static
// JavaScript, so this reads what it already shows: the element, its sliders, the readout
// table, the convention, and the worked formula, plus its read-only state hook for the
// values it had to assume.
interface OpticsHook {
  state: () => { e?: { kind?: string }; assumed?: string[] } | null;
  options?: { convention?: string };
}

const text = (node: Element | null) => (node?.textContent ?? "").replace(/\s+/g, " ").trim();

export function opticsReady() {
  const hook = (window as unknown as { augmentedOptics?: OpticsHook }).augmentedOptics;
  return Boolean(hook?.state());
}

export function opticsFacts(): { title: string; facts: string[] } {
  const hook = (window as unknown as { augmentedOptics?: OpticsHook }).augmentedOptics;
  const state = hook?.state();
  const facts: string[] = [];
  const element = text(document.getElementById("elementName"));
  if (element) facts.push(`Optical element: ${element}.`);
  const figure = document.getElementById("figure") as HTMLSelectElement | null;
  const chosen = figure?.selectedOptions?.[0];
  if (chosen && chosen.value) facts.push(`Figure: ${text(chosen)}.`);
  if (state?.assumed?.length)
    facts.push(`Not read from the figure, so the lab assumed: ${state.assumed.join(", ")}. The student may need to set these.`);
  for (const slider of document.querySelectorAll("#sliders label")) {
    const line = text(slider);
    if (line) facts.push(`Setting: ${line}.`);
  }
  for (const dt of document.querySelectorAll("#readout dt"))
    facts.push(`${text(dt)}: ${text(dt.nextElementSibling)}.`);
  const convention = text(document.getElementById("conventionNote"));
  if (convention) facts.push(`Sign convention: ${convention}`);
  const steps = text(document.getElementById("steps"));
  if (steps) facts.push(`Worked formula shown in the lab: ${steps.slice(0, 700)}`);
  return { title: element, facts: facts.slice(0, 80) };
}
