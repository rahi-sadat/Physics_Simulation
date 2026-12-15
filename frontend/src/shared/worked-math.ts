// SPDX-License-Identifier: AGPL-3.0-only
import { esc } from "../shell/dom";

export type NumberText = (value: number, places?: number) => string;
export interface MathLine {
  key: string;
  text: string;
  html?: string;
  note?: string;
}
export interface MathWork {
  key: string;
  note?: string;
  lines: MathLine[];
  sections?: { id: string; title: string; lines: MathLine[]; open?: boolean }[];
}

export const plainNumber: NumberText = (value, places = 2) => {
  if (!Number.isFinite(value)) return "—";
  const magnitude = Math.abs(value);
  if (magnitude > 0 && (magnitude < 0.001 || magnitude >= 1e6))
    return value.toExponential(3);
  if (magnitude > 0 && magnitude < 1)
    return String(Number(value.toPrecision(4)));
  return String(Number(value.toFixed(places)));
};
export const variable = (name: string) => `<i>${esc(name)}</i>`;
export const fraction = (top: string, bottom: string) =>
  `<span class="math-frac"><span class="math-num">${top}</span><span class="math-den">${bottom}</span></span>`;
export const root = (value: string) =>
  `<span class="math-root">√<span>${value}</span></span>`;
export const unit = (name: string) =>
  `<span class="math-unit">${esc(name)}</span>`;
export const power = (value: string, exponent = "2") =>
  `${value}<sup>${esc(exponent)}</sup>`;
export const numeric = (
  value: number,
  number: NumberText = plainNumber,
  role = "input",
  places = 2,
) => `<span class="math-${role}">${esc(number(value, places))}</span>`;
export const result = (
  value: number,
  units: string,
  number: NumberText = plainNumber,
) => `${numeric(value, number, "result")} ${unit(units)}`;
export function mathLine(key: string, html: string, text?: string): MathLine {
  return {
    key,
    html,
    text:
      text ??
      html
        .replaceAll('</span><span class="math-den">', " / ")
        .replace(/<sup>(.*?)<\/sup>/g, "^($1)")
        .replace(/<[^>]*>/g, "")
        .replaceAll("&lt;", "<")
        .replaceAll("&gt;", ">")
        .replaceAll("&amp;", "&")
        .replaceAll("&#39;", "'")
        .replaceAll("&quot;", '"'),
  };
}

/** Keep row and disclosure nodes in place while their numbers change. */
export function renderWorkedMath(
  host: HTMLElement,
  work: MathWork | null,
  t: (key: string) => string,
) {
  host.hidden = !work;
  if (!work) {
    host.replaceChildren();
    return;
  }
  host.classList.add("worked-math");
  if (!host.querySelector(".math-heading")) {
    host.innerHTML =
      '<header class="math-heading"><h2></h2><span></span></header><p class="math-context"></p><dl class="math-steps"></dl><div class="math-sections"></div>';
  }
  host.querySelector("h2")!.textContent = t("math.title");
  host.querySelector(".math-heading > span")!.textContent = t(work.key);
  const context = host.querySelector<HTMLElement>(".math-context")!;
  context.textContent = work.note ? t(work.note) : "";
  context.hidden = !work.note;
  updateRows(host.querySelector(".math-steps")!, work.lines, t);
  const sections = host.querySelector<HTMLElement>(".math-sections")!;
  const existing = new Map(
    [...sections.querySelectorAll<HTMLDetailsElement>(":scope > details")].map(
      (d) => [d.dataset.mathSection!, d],
    ),
  );
  for (const section of work.sections ?? []) {
    let detail = existing.get(section.id);
    if (!detail) {
      detail = document.createElement("details");
      detail.dataset.mathSection = section.id;
      detail.open = section.open ?? false;
      detail.innerHTML = '<summary></summary><dl class="math-steps"></dl>';
      sections.append(detail);
    }
    detail.querySelector("summary")!.textContent = section.title;
    const requestedOpen = String(section.open ?? false);
    if (detail.dataset.requestedOpen !== requestedOpen && section.open)
      detail.open = true;
    detail.dataset.requestedOpen = requestedOpen;
    updateRows(detail.querySelector("dl")!, section.lines, t);
    existing.delete(section.id);
  }
  for (const detail of existing.values()) detail.remove();
}

function updateRows(
  list: HTMLElement,
  lines: MathLine[],
  t: (key: string) => string,
) {
  for (let index = 0; index < lines.length; index++) {
    const line = lines[index];
    let row = list.children[index] as HTMLElement | undefined;
    if (!row) {
      row = document.createElement("div");
      row.className = "math-row";
      row.innerHTML =
        '<dt></dt><dd><span class="math-equation" role="math"></span><p class="math-row-note"></p></dd>';
      list.append(row);
    }
    row.dataset.mathRow = line.key;
    row.querySelector("dt")!.textContent = t(line.key);
    const equation = row.querySelector<HTMLElement>(".math-equation")!;
    const html = line.html ?? esc(line.text);
    if (equation.innerHTML !== html) equation.innerHTML = html;
    equation.setAttribute("aria-label", line.text);
    const note = row.querySelector<HTMLElement>(".math-row-note")!;
    note.hidden = !line.note;
    note.textContent = line.note ? t(line.note) : "";
  }
  while (list.children.length > lines.length) list.lastElementChild!.remove();
}

/** In the page explorer, the open parameter slot also holds the worked maths. */
export function placeWorkedMath(
  host: HTMLElement,
  home: HTMLElement,
  side: HTMLElement,
) {
  const anchor = document.createComment("worked calculation");
  home.append(anchor, host);
  const place = () => {
    const slot =
      document.documentElement.dataset.embed === "overlay" &&
      document.documentElement.dataset.slot === "open";
    if (slot && host.parentElement !== side) side.append(host);
    if (!slot && host.previousSibling !== anchor) anchor.after(host);
  };
  new MutationObserver(place).observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["data-embed", "data-slot"],
  });
  place();
}
