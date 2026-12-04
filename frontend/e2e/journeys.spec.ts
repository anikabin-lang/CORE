import path from "node:path";
import { fileURLToPath } from "node:url";

import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

const here = path.dirname(fileURLToPath(import.meta.url));
const PHOTOS = [1, 2, 3].map((n) => path.join(here, "fixtures", `debris-${n}.jpg`));
const EMAIL = process.env.E2E_EMAIL ?? "";
const PASSWORD = process.env.E2E_PASSWORD ?? "";
const run = Date.now().toString(36);

test.skip(
  process.env.CORE_E2E_DISPOSABLE !== "yes" || !process.env.E2E_BASE_URL || !EMAIL,
  "Journeys write data: set CORE_E2E_DISPOSABLE=yes, E2E_BASE_URL, E2E_EMAIL and E2E_PASSWORD (see e2e/README.md).",
);

/** A small API session for seeding records the journeys start from. */
async function api(request: APIRequestContext) {
  let csrf = ((await (await request.get("/api/v1/auth/csrf")).json()) as { csrf_token: string })
    .csrf_token;
  const login = await request.post("/api/v1/auth/login", {
    data: { email: EMAIL, password: PASSWORD },
    headers: { "X-CSRF-Token": csrf },
  });
  expect(login.ok()).toBeTruthy();
  csrf = ((await login.json()) as { csrf_token?: string }).csrf_token ?? csrf;
  const me = (await (await request.get("/api/v1/auth/me")).json()) as {
    memberships: { organization_id: string }[];
  };
  const org = me.memberships[0]?.organization_id ?? "";
  const post = async <T>(url: string, data: unknown): Promise<T> => {
    const r = await request.post(`/api/v1/orgs/${org}${url}`, {
      data,
      headers: { "X-CSRF-Token": csrf },
    });
    expect(r.ok(), `${url}: ${r.status()} ${await r.text()}`).toBeTruthy();
    return (await r.json()) as T;
  };
  return { org, post };
}

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/orgs/**");
}

/** Upload the fixture photographs, run the model, and wait for its predictions. */
async function photographAndRun(page: Page) {
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: /Add photos/ }).click();
  await (await chooser).setFiles(PHOTOS);
  await expect(page.getByText("debris-3.jpg").first()).toBeVisible();
  await expect(page.getByText(/ready/i).nth(2)).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Start model run" }).click();
  await expect(page.getByText(/^succeeded$/i).first()).toBeVisible({ timeout: 60_000 });
  // Simulated output is always marked.
  await expect(page.getByText("MOCK DATA").first()).toBeVisible();
}

/** Open photographs until one has a prediction, then accept it. */
async function acceptAPrediction(page: Page) {
  const thumbs = page.locator("button:has(img)");
  for (let i = 0; i < (await thumbs.count()); i++) {
    await thumbs.nth(i).click();
    const accept = page.getByRole("button", { name: /^Accept/ });
    if (
      await accept
        .first()
        .isVisible({ timeout: 3_000 })
        .catch(() => false)
    ) {
      await accept.first().click();
      await expect(
        page.locator("text=/accepted by a reviewer/i >> visible=true").first(),
      ).toBeVisible();
      return;
    }
  }
  throw new Error("No photograph had a prediction to review");
}

test("pre-demolition: survey → inspection → review → inventory", async ({ page, request }) => {
  const { org, post } = await api(request);
  const site = await post<{ id: string }>("/sites", {
    name: `E2E site ${run}`,
    kind: "demolition_site",
  });
  const project = await post<{ id: string }>("/projects", {
    name: `E2E project ${run}`,
    site_id: site.id,
  });
  const building = await post<{ id: string }>(`/projects/${project.id}/buildings`, {
    name: "Block A",
  });
  const survey = await post<{ id: string }>(`/buildings/${building.id}/surveys`, {});

  await signIn(page);
  await page.goto(`/orgs/${org}/surveys/${survey.id}`);
  await page.getByRole("button", { name: "New inspection" }).click();
  await page
    .getByRole("button", { name: /Create inspection|Save|Add/ })
    .first()
    .click();
  await page.getByRole("table").getByRole("link").first().click();
  await page.waitForURL("**/inspections/**");

  await photographAndRun(page);
  await acceptAPrediction(page);

  await page.goto(`/orgs/${org}/surveys/${survey.id}`);
  await page.getByRole("button", { name: "New inventory item" }).click();
  const form = page.locator("form").filter({ hasText: "Recorded from" }).first();
  await form
    .getByLabel(/reviewed detection/i)
    .first()
    .check();
  await form.getByLabel("Inspection", { exact: true }).first().selectOption({ index: 1 });
  await form.getByLabel("Model run", { exact: true }).first().selectOption({ index: 1 });
  await form.getByRole("list", { name: "Reviewed detections" }).getByRole("radio").first().check();
  await form.locator("button[type=submit]").click();
  await page.waitForURL("**/inventory-items/**");
  await expect(page.getByText("MOCK DATA").first()).toBeVisible();

  await page
    .getByRole("button", { name: /^Confirm/ })
    .first()
    .click();
  await page
    .getByRole("button", { name: /^Confirm/ })
    .last()
    .click();
  await expect(
    page
      .locator("header")
      .getByText(/^confirmed$/i)
      .first(),
  ).toBeVisible();
});

test("post-demolition: load → inspection → review → accepted", async ({ page, request }) => {
  const { org, post } = await api(request);
  const facility = await post<{ id: string }>("/sites", {
    name: `E2E facility ${run}`,
    kind: "recovery_facility",
  });
  const load = await post<{ id: string }>("/loads", {
    reference: `E2E-${run}`,
    site_id: facility.id,
    origin: { kind: "unknown", declared_source_activity: "demolition" },
    weighbridge: {
      measured_at: new Date().toISOString(),
      unit: "kg",
      gross: "12000",
      tare: "5000",
    },
  });

  await signIn(page);
  await page.goto(`/orgs/${org}/loads/${load.id}`);
  await expect(page.getByText("Measured weights", { exact: false }).first()).toBeVisible();
  await page.getByRole("button", { name: "New inspection" }).click();
  await page
    .getByRole("button", { name: /Create inspection|Save|Add/ })
    .first()
    .click();
  await page.getByRole("table").getByRole("link").last().click();
  await page.waitForURL("**/inspections/**");

  await photographAndRun(page);
  await acceptAPrediction(page);

  await page.goto(`/orgs/${org}/loads/${load.id}`);
  await page.getByRole("button", { name: "Mark as accepted" }).click();
  await expect(
    page
      .locator("header")
      .getByText(/^accepted$/i)
      .first(),
  ).toBeVisible();
});
