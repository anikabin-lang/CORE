/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The browser talks to one origin: in development the dev server proxies /api to
// the backend, so the session and CSRF cookies are same-origin and no CORS is needed.
const backend = process.env.VITE_BACKEND_URL ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": { target: backend, changeOrigin: false } } },
  preview: { port: 4173, proxy: { "/api": { target: backend, changeOrigin: false } } },
  build: {
    rolldownOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("node_modules/three/")) return "vendor-three";
          if (id.includes("node_modules/@tanstack/react-query/")) return "vendor-query";
          if (
            id.includes("node_modules/react/") ||
            id.includes("node_modules/react-dom/") ||
            id.includes("node_modules/react-router/")
          ) {
            return "vendor-react";
          }
          return undefined;
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    globals: true,
    testTimeout: 30_000,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      // The overview's WebGL scene cannot render in jsdom; Playwright covers it (e2e/app.spec.ts).
      exclude: [
        "src/**/*.test.{ts,tsx}",
        "src/test/**",
        "src/api/schema.d.ts",
        "src/features/overview/scene/**",
      ],
      reporter: ["text-summary", "json-summary", "html"],
      // A floor a little below the measured figures (78 / 70 / 81 / 80), so coverage can't
      // slip unnoticed. Raise it when the tests grow.
      thresholds: { statements: 75, branches: 66, functions: 78, lines: 77 },
    },
  },
});
