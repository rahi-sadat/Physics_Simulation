import { defineConfig } from "vite";
import { resolve } from "node:path";

// Multi-page: the hub (page explorer), the domain lab (circuit + mechanics) and the
// phone capture page. Optics ships as static files under public/optics.
export default defineConfig({
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
  build: {
    target: "es2022",
    rollupOptions: {
      input: {
        index: resolve(__dirname, "index.html"),
        lab: resolve(__dirname, "lab.html"),
        phone: resolve(__dirname, "phone.html"),
        lesson: resolve(__dirname, "lesson.html"),
        // Ask panel for the static optics page, which loads it by this fixed name.
        "tutor-optics": resolve(__dirname, "src/tutor/optics-entry.ts"),
      },
      output: {
        entryFileNames: (chunk) =>
          chunk.name === "tutor-optics" ? "assets/tutor-optics.js" : "assets/[name]-[hash].js",
      },
    },
  },
});
