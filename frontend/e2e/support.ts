import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { expect, type APIRequestContext, type Page, type TestInfo } from "@playwright/test";

const here = path.dirname(fileURLToPath(import.meta.url));

export const PHOTOS = [1, 2, 3].map((n) => path.join(here, "fixtures", `debris-${n}.jpg`));
export const EMAIL = process.env.E2E_EMAIL ?? "";
export const PASSWORD = process.env.E2E_PASSWORD ?? "";
export const VIEWER_EMAIL = process.env.E2E_VIEWER_EMAIL ?? "";
export const VIEWER_PASSWORD = process.env.E2E_VIEWER_PASSWORD ?? PASSWORD;
export const DISPOSABLE =
  process.env.CORE_E2E_DISPOSABLE === "yes" && !!process.env.E2E_BASE_URL && !!EMAIL;
export const NOT_DISPOSABLE =
  "These tests write data: set CORE_E2E_DISPOSABLE=yes, E2E_BASE_URL, E2E_EMAIL and E2E_PASSWORD (see e2e/README.md).";

/** A unique suffix per run, so records from earlier runs never collide. */
export const run = Date.now().toString(36);

export interface Membership {
  organization_id: string;
  organization_name?: string;
  role: string;
}

/** Saved sessions (auth.setup.ts), so the suite signs in once per run, not once per test. */
export const ADMIN_STATE = path.join(here, "..", "test-results", ".auth", "admin.json");
export const VIEWER_STATE = path.join(here, "..", "test-results", ".auth", "viewer.json");
export const SIGNED_OUT = { cookies: [], origins: [] };

/** Sign in through the API, unless the context already holds a session. */
export async function ensureSession(request: APIRequestContext, email: string, password: string) {
  if ((await request.get("/api/v1/auth/me")).ok()) return;
  const csrf = ((await (await request.get("/api/v1/auth/csrf")).json()) as { csrf_token: string })
    .csrf_token;
  const login = await request.post("/api/v1/auth/login", {
    data: { email, password },
    headers: { "X-CSRF-Token": csrf },
  });
  expect(login.ok(), `login ${email}: ${login.status()}`).toBeTruthy();
}

/**
 * A small API session for seeding records the browser tests start from. It uses the
 * context's saved session; organisations are in a stable order (by id).
 */
export async function api(request: APIRequestContext, orgIndex = 0) {
  await ensureSession(request, EMAIL, PASSWORD);
  const csrf = ((await (await request.get("/api/v1/auth/csrf")).json()) as { csrf_token: string })
    .csrf_token;
  const me = (await (await request.get("/api/v1/auth/me")).json()) as {
    memberships: Membership[];
  };
  const memberships = [...me.memberships].sort((a, b) =>
    a.organization_id.localeCompare(b.organization_id),
  );
  const org = memberships[orgIndex]?.organization_id ?? "";
  const post = async <T>(url: string, data: unknown, orgId = org): Promise<T> => {
    const r = await request.post(`/api/v1/orgs/${orgId}${url}`, {
      data,
      headers: { "X-CSRF-Token": csrf },
    });
    expect(r.ok(), `${url}: ${r.status()} ${await r.text()}`).toBeTruthy();
    return (await r.json()) as T;
  };
  return { org, memberships, csrf, post };
}

/** Through the login form (only the authentication tests need this). */
export async function signIn(page: Page, email = EMAIL, password = PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/overview");
  await page.getByRole("link", { name: "Open workspace" }).click();
  await page.waitForURL("**/orgs/**");
}

/** Open the workspace with the saved session. */
export async function openWorkspace(page: Page) {
  await page.goto("/");
  await page.waitForURL("**/orgs/**");
}

/**
 * Records what goes wrong in the browser while a test runs: console errors, uncaught
 * exceptions, failed requests and server errors. Expected 4xx answers (a signed-out
 * `/auth/me`, a deliberate 403 or 404) are part of the app's normal flow and are ignored.
 */
export function watch(page: Page) {
  const problems: string[] = [];
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    const text = m.text();
    if (/status of 4\d\d/.test(text)) return;
    problems.push(`console: ${text}`);
  });
  page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));
  page.on("requestfailed", (r) => {
    const reason = r.failure()?.errorText ?? "";
    // navigations and unmounts cancel requests on purpose
    if (/ERR_ABORTED|NS_BINDING_ABORTED|cancelled/i.test(reason)) return;
    problems.push(`requestfailed: ${r.method()} ${r.url()} ${reason}`);
  });
  page.on("response", (r) => {
    if (r.status() >= 500) problems.push(`http ${r.status()}: ${r.request().method()} ${r.url()}`);
  });
  return {
    problems,
    expectClean() {
      expect(problems, problems.join("\n")).toEqual([]);
    },
  };
}

/** Screenshots go to one folder (E2E_SCREENSHOT_DIR, default test-results/screens). */
export async function shot(page: Page, name: string, fullPage = false) {
  const dir = process.env.E2E_SCREENSHOT_DIR ?? path.join(here, "..", "test-results", "screens");
  fs.mkdirSync(dir, { recursive: true });
  // finite CSS animations (entrances, the tab pill) are fast-forwarded to their end state
  await page.screenshot({ path: path.join(dir, `${name}.png`), fullPage, animations: "disabled" });
}

/** The page must not scroll sideways: a layout defect on every viewport. */
export async function expectNoSidewaysScroll(page: Page, where: string) {
  const { scroll, width } = await page.evaluate(() => ({
    scroll: document.documentElement.scrollWidth,
    width: window.innerWidth,
  }));
  expect(scroll, `${where} is ${scroll}px wide in a ${width}px viewport`).toBeLessThanOrEqual(
    width + 1,
  );
}

/**
 * A photograph large enough to take the multipart path (over MEDIA_MULTIPART_THRESHOLD_BYTES,
 * 16 MiB by default): a fixture JPEG followed by padding after its end marker. Decoders stop
 * at the marker, so it is still a valid image of the same picture.
 */
export function largePhoto(testInfo: TestInfo, mib = 18): string {
  const file = testInfo.outputPath("large-debris.jpg");
  const jpeg = fs.readFileSync(PHOTOS[0]!);
  fs.writeFileSync(file, Buffer.concat([jpeg, Buffer.alloc(mib * 1024 * 1024 - jpeg.length)]));
  return file;
}
