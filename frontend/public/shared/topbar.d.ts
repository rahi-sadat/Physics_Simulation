// SPDX-License-Identifier: AGPL-3.0-only
export function savedTheme(): "light" | "dark";
export function applyTheme(theme?: "light" | "dark"): void;
export function setTheme(theme: "light" | "dark"): void;
export function brandMark(): string;
export function mountTopbar(host: HTMLElement, active?: string): HTMLElement;
