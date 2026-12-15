// SPDX-License-Identifier: AGPL-3.0-only
// Builds the lesson player as one self-contained bundle (no chunks, no external files),
// which scripts/inline-player.mjs folds into dist/lesson-player.html. The page explorer
// downloads that file with a lesson inside it: one HTML file that works offline.
import { defineConfig } from "vite";
import { resolve } from "node:path";

export default defineConfig({
  build: {
    target: "es2022",
    outDir: "dist-player",
    emptyOutDir: true,
    assetsInlineLimit: 100_000_000,
    cssCodeSplit: false,
    modulePreload: false,
    chunkSizeWarningLimit: 2000,
    rollupOptions: {
      input: resolve(__dirname, "lesson.html"),
      output: { inlineDynamicImports: true },
    },
  },
});
