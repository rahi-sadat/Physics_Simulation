// SPDX-License-Identifier: AGPL-3.0-only
let current: HTMLElement | undefined;
let timer = 0;

export function toast(message: string, error = false) {
  current?.remove();
  clearTimeout(timer);
  const el = document.createElement("div");
  el.className = "toast" + (error ? " error" : "");
  el.setAttribute("role", error ? "alert" : "status");
  el.textContent = message;
  document.body.append(el);
  current = el;
  timer = window.setTimeout(() => el.remove(), 5200);
}
