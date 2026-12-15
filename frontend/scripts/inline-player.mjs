// SPDX-License-Identifier: AGPL-3.0-only
// Fold the lesson player's script and stylesheet into one HTML file: dist/lesson-player.html.
// Browsers refuse to load module scripts from file:// pages, so a downloaded lesson must
// carry its code inline to open by double-click.
import { readFileSync, writeFileSync, rmSync } from "node:fs";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const built = resolve(root, "dist-player");
let html = readFileSync(resolve(built, "lesson.html"), "utf8");
const asset = (href) => readFileSync(resolve(built, href.replace(/^\//, "")), "utf8");

let scripts = 0,
  styles = 0;
html = html.replace(/<script type="module" crossorigin src="([^"]+)"><\/script>/g, (_, src) => {
  scripts++;
  // Nothing inside the bundle may close the inline script element.
  return `<script type="module">${asset(src).replace(/<\/script/gi, "<\\/script")}</script>`;
});
html = html.replace(/<link rel="stylesheet" crossorigin href="([^"]+)">/g, (_, href) => {
  styles++;
  return `<style>${asset(href)}</style>`;
});
if (scripts !== 1) throw Error(`expected one player script, found ${scripts}`);
if (/(src|href)="\/assets\//.test(html)) throw Error("the player still links an external asset");
writeFileSync(resolve(root, "dist", "lesson-player.html"), html);
rmSync(built, { recursive: true, force: true });
console.log(`lesson-player.html: ${(html.length / 1024).toFixed(0)} kB, ${styles} stylesheet(s) inlined`);
