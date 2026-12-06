/**
 * Registers a throwaway administrator on a disposable stack through the public registration
 * endpoint and prints `E2E_EMAIL=` / `E2E_PASSWORD=` lines for a CI step to export.
 *
 *   E2E_BASE_URL=http://127.0.0.1:4180 node e2e/register-admin.ts
 *
 * Needs PUBLIC_REGISTRATION_ENABLED=true on the API. It creates a fresh organisation each run.
 */
import { randomBytes } from "node:crypto";

import { request } from "@playwright/test";

const baseURL = process.env.E2E_BASE_URL;
if (!baseURL) throw new Error("E2E_BASE_URL is required");

const api = await request.newContext({ baseURL });
const { csrf_token: csrf } = (await (await api.get("/api/v1/auth/csrf")).json()) as {
  csrf_token: string;
};
const email = `e2e-${randomBytes(4).toString("hex")}@example.invalid`;
const password = randomBytes(18).toString("base64url");
const response = await api.post("/api/v1/auth/register", {
  data: {
    full_name: "E2E Administrator",
    email,
    password,
    organization_name: "E2E Recovery Facility",
  },
  headers: { "X-CSRF-Token": csrf },
});
if (!response.ok()) throw new Error(`registration failed: ${response.status()}`);
await api.dispose();
console.log(`E2E_EMAIL=${email}`);
console.log(`E2E_PASSWORD=${password}`);
