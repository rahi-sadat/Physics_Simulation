// SPDX-License-Identifier: AGPL-3.0-only
// Small models often answer with LaTeX (\frac{V}{R}, \text{ A}) and light markdown even
// when told not to. Turn the common pieces into readable HTML; everything else stays
// escaped text, so nothing the model writes can inject markup.
import { esc } from "../shell/dom";
import { fraction, root } from "../shared/worked-math";

const SYMBOLS: Record<string, string> = {
  times: "×", cdot: "·", div: "÷", pm: "±", approx: "≈", neq: "≠", leq: "≤", geq: "≥",
  Omega: "Ω", omega: "ω", mu: "µ", alpha: "α", beta: "β", theta: "θ", lambda: "λ",
  pi: "π", Delta: "Δ", delta: "δ", rho: "ρ", phi: "φ", epsilon: "ε", tau: "τ",
  rightarrow: "→", to: "→", Rightarrow: "⇒", infty: "∞", degree: "°", circ: "°",
};

/** Reads a {...} group starting at s[i] (or one character); returns [content, next index]. */
function group(s: string, i: number): [string, number] {
  while (s[i] === " ") i++;
  if (s[i] !== "{") return [s[i] ?? "", i + 1];
  let depth = 0;
  for (let j = i; j < s.length; j++) {
    if (s[j] === "{") depth++;
    else if (s[j] === "}" && --depth === 0) return [s.slice(i + 1, j), j + 1];
  }
  return [s.slice(i + 1), s.length];
}

/** Converts LaTeX commands in already-escaped text to HTML. */
function latex(s: string): string {
  return convert(s).replace(/ {2,}/g, " ");
}

function convert(s: string): string {
  let out = "";
  let i = 0;
  while (i < s.length) {
    const c = s[i];
    if (c === "\\") {
      const name = /^[A-Za-z]+/.exec(s.slice(i + 1))?.[0] ?? "";
      i += 1 + name.length;
      if (name === "frac" || name === "dfrac" || name === "tfrac") {
        const [top, a] = group(s, i);
        const [bottom, b] = group(s, a);
        out += fraction(latex(top), latex(bottom));
        i = b;
      } else if (name === "sqrt") {
        const [inner, a] = group(s, i);
        out += root(latex(inner));
        i = a;
      } else if (["text", "mathrm", "mathbf", "textbf", "operatorname", "mbox"].includes(name)) {
        const [inner, a] = group(s, i);
        out += latex(inner);
        i = a;
      } else if (["left", "right", "displaystyle", "quad", "qquad"].includes(name)) {
        out += name.endsWith("quad") ? " " : "";
      } else if (name in SYMBOLS) out += SYMBOLS[name];
      else if (!name) {
        // "\," "\;" "\ " are spaces; "\%" etc. keep the character.
        const next = s[i] ?? "";
        out += ",; !".includes(next) ? " " : next;
        i += 1;
      } else out += name;
    } else if (c === "^" || c === "_") {
      const [inner, a] = group(s, i + 1);
      const tag = c === "^" ? "sup" : "sub";
      out += `<${tag}>${latex(inner)}</${tag}>`;
      i = a;
    } else if (c === "{" || c === "}") i++;
    else {
      out += c;
      i++;
    }
  }
  return out;
}

export function formatAnswer(text: string): string {
  let html = esc(text)
    // Math delimiters: \[ \] and $$ $$ become their own line; \( \) and $ $ inline.
    .replace(/\\\[([\s\S]*?)(\\\]|$)/g, (_, m) => `<span class="ask-math-block">${latex(m.trim())}</span>`)
    .replace(/\$\$([\s\S]*?)(\$\$|$)/g, (_, m) => `<span class="ask-math-block">${latex(m.trim())}</span>`)
    .replace(/\\\(([\s\S]*?)(\\\)|$)/g, (_, m) => latex(m.trim()))
    .replace(/\$([^$\n]+)\$/g, (_, m) => latex(m.trim()));
  // Stray commands outside delimiters.
  if (/\\[A-Za-z]/.test(html)) html = latex(html);
  return html
    .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
    .replace(/^#{1,6}\s*/gm, "")
    .replace(/^\s*[-*]\s+/gm, "• ");
}
