// SPDX-License-Identifier: AGPL-3.0-only
// The top bar every page shares, and the light/dark choice every page follows.
// Static pages (optics) load this file directly; Vite pages import it.

const KEY = "lp-theme";

export function savedTheme() {
  try {
    const v = localStorage.getItem(KEY);
    if (v === "light" || v === "dark") return v;
  } catch {
    /* storage refused: use the default */
  }
  return "light";
}

export function applyTheme(theme = savedTheme()) {
  document.documentElement.dataset.theme = theme;
}

export function setTheme(theme) {
  applyTheme(theme);
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    /* not remembered */
  }
  document.dispatchEvent(new CustomEvent("lp-theme", { detail: theme }));
}

// Another tab changing the theme changes this one too.
window.addEventListener("storage", (e) => {
  if (e.key === KEY && (e.newValue === "light" || e.newValue === "dark")) applyTheme(e.newValue);
});

export const brandMark = () => `<svg viewBox="0 0 32 32" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round">
  <path d="M5 5.5h22"/><path d="M9 5.5l-2.5-2.5M14 5.5l-2.5-2.5M19 5.5l-2.5-2.5M24 5.5l-2.5-2.5" opacity=".55"/>
  <path d="M16 5.5l7 17" class="lp-rod"/><path d="M16 5.5v20" stroke-dasharray="1.5 2.5" opacity=".5"/>
  <path d="M11.5 22.5a6 6 0 0 0 12 1.5" opacity=".45"/>
  <circle cx="23.6" cy="24.4" r="3.6" fill="var(--lp-accent, #ff4d17)" stroke="none"/>
</svg>`;

const sun = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>`;
const moon = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z"/></svg>`;

const LINKS = [
  ["circuit", "/lab.html", "Circuits", "var(--lp-circuit)"],
  ["optics", "/optics/index.html", "Optics", "var(--lp-optics)"],
  ["mechanics", "/lab.html?domain=mechanics", "Mechanics", "var(--lp-mechanics)"],
  ["lessons", "/#lessons", "Lessons", "var(--lp-accent)"],
];

/** Render the bar into `host` (replacing its content). `active` names the current page. */
export function mountTopbar(host, active = "") {
  host.classList.add("lp-topbar");
  host.setAttribute("aria-label", "Main");
  host.innerHTML = `
    <a class="lp-brand" href="/">${brandMark()}<span>Living <em>Physics</em></span></a>
    <nav class="lp-links">${LINKS.map(
      ([id, href, label, color]) =>
        `<a class="lp-link" href="${href}" style="--d:${color}"${id === active ? ' aria-current="page"' : ""}><i></i><span>${label}</span></a>`,
    ).join("")}</nav>
    <div class="lp-tools"><button type="button" class="lp-icon-btn" data-lp-theme aria-label="Switch notebook or blueprint theme"></button><a class="lp-pill" href="/#upload">Upload a page</a></div>`;
  const toggle = host.querySelector("[data-lp-theme]");
  const paint = () => {
    toggle.innerHTML = document.documentElement.dataset.theme === "light" ? moon : sun;
  };
  paint();
  toggle.onclick = () => {
    setTheme(document.documentElement.dataset.theme === "light" ? "dark" : "light");
    paint();
  };
  document.addEventListener("lp-theme", paint);
  return host;
}

applyTheme();
const auto = document.querySelector("[data-lp-topbar]");
if (auto) mountTopbar(auto, auto.getAttribute("data-lp-topbar") || "");
