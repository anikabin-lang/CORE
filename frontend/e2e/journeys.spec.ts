import { expect, test, type Page } from "@playwright/test";

import {
  api,
  DISPOSABLE,
  NOT_DISPOSABLE,
  openWorkspace,
  PHOTOS,
  run,
  shot,
  watch,
} from "./support";

test.skip(!DISPOSABLE, NOT_DISPOSABLE);

/** Upload the fixture photographs, run the model, and wait for its predictions. */
async function photographAndRun(page: Page) {
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: /Add photos/ }).click();
  await (await chooser).setFiles(PHOTOS);
  await expect(page.getByText("debris-3.jpg").first()).toBeVisible();
  // every photograph uploaded, verified and processed: its thumbnail opens the viewer
  for (const n of [1, 2, 3]) {
    await expect(page.getByRole("button", { name: `Open debris-${n}.jpg` })).toBeVisible({
      timeout: 60_000,
    });
  }
  await page.getByRole("button", { name: "Start model run" }).click();
  await expect(page.getByText(/^succeeded$/i).first()).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText("3 of 3 succeeded")).toBeVisible();
  // Simulated output is always marked.
  await expect(page.getByText("MOCK DATA").first()).toBeVisible();
  await shot(page, `journey-model-run-${new URL(page.url()).pathname.split("/").pop()}`, true);
}

/** Open photographs until one has a prediction, then accept it. */
async function acceptAPrediction(page: Page) {
  const thumbs = page.locator("button:has(img)");
  for (let i = 0; i < (await thumbs.count()); i++) {
    await thumbs.nth(i).click();
    const accept = page.getByRole("button", { name: /^Accept/ });
    // isVisible() does not wait: wait for the predictions to load, or move on
    const found = await accept
      .first()
      .waitFor({ state: "visible", timeout: 5_000 })
      .then(() => true)
      .catch(() => false);
    if (found) {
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
  const w = watch(page);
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

  await openWorkspace(page);
  await page.goto(`/orgs/${org}/surveys/${survey.id}`);
  await page.getByRole("button", { name: "New inspection" }).click();
  await page.getByRole("button", { name: "Create inspection", exact: true }).click();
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
  await shot(page, "journey-pre-inventory-item-confirmed", true);
  w.expectClean();
});

test("post-demolition: load → inspection → review → accepted", async ({ page, request }) => {
  const w = watch(page);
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

  await openWorkspace(page);
  await page.goto(`/orgs/${org}/loads/${load.id}`);
  await expect(page.getByText("Measured weights", { exact: false }).first()).toBeVisible();
  await page.getByRole("button", { name: "New inspection" }).click();
  await page.getByRole("button", { name: "Create inspection", exact: true }).click();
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
  await shot(page, "journey-post-load-accepted", true);
  w.expectClean();
});
