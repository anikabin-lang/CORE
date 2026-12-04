import { defineConfig } from "@playwright/test";

/**
 * Browser journeys (ROADMAP Task 11). They create records, so they run only against a
 * DISPOSABLE backend: one whose database name ends in `_test` (see e2e/README.md).
 * Nothing here starts servers; point E2E_BASE_URL at a frontend that proxies /api to it.
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL,
    channel: process.env.E2E_BROWSER_CHANNEL ?? "chrome",
    viewport: { width: 1440, height: 900 },
    trace: "retain-on-failure",
  },
  projects: [
    // signs in once and saves the sessions (auth.setup.ts)
    { name: "setup", testMatch: /auth\.setup\.ts/ },
    {
      name: "chrome",
      testMatch: /\.spec\.ts/,
      dependencies: ["setup"],
      use: { storageState: "test-results/.auth/admin.json" },
    },
  ],
});
