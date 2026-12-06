/**
 * The post-demolition workflow against the REAL model (D-046). Opt in with
 * E2E_LIVE_MODEL=yes, an API and worker running with INFERENCE_ADAPTER=http, and the
 * local inference service (ml/serving). Checks wiring and rendering, not accuracy.
 */
import { expect, test } from "@playwright/test";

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
test.skip(process.env.E2E_LIVE_MODEL !== "yes", "needs the real inference service");

test("a photograph is segmented by the real model and shown", async ({ page, request }) => {
  const w = watch(page);
  const { org, post } = await api(request);
  const site = await post<{ id: string }>("/sites", {
    name: `Live facility ${run}`,
    kind: "recovery_facility",
  });
  const load = await post<{ id: string }>("/loads", {
    reference: `LIVE-${run}`,
    site_id: site.id,
    origin: { kind: "unknown", declared_source_activity: "demolition" },
  });

  await openWorkspace(page);
  await page.goto(`/orgs/${org}/loads/${load.id}`);
  await page.getByRole("button", { name: "New inspection" }).click();
  await page.getByRole("button", { name: "Create inspection", exact: true }).click();
  await page.waitForURL("**/inspections/**");
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: /Add photos/ }).click();
  await (await chooser).setFiles(PHOTOS[0]!);
  const open = page.getByRole("button", { name: "Open debris-1.jpg" });
  await expect(open).toBeVisible({ timeout: 60_000 });

  await page.getByRole("button", { name: "Start AI analysis" }).click();
  // The workbench opens automatically once inference finishes; no hunting in technical tables.
  await expect(page.getByText("Estimated visible-area percentage")).toBeVisible({
    timeout: 120_000,
  });
  await expect(page.getByText("Live AI").first()).toBeVisible();
  await expect(page.getByText("MOCK DATA")).toHaveCount(0);
  await expect(page.getByText("core-seg-e2-seed123-repro v1.0").first()).toBeVisible();
  const masks = page.locator("[data-label]");
  await expect(masks.first()).toBeAttached();
  await shot(page, "live-model-overlay", true);
  await page.getByRole("button", { name: "Original" }).click();
  await expect(masks).toHaveCount(0);
  await page.getByRole("button", { name: "AI Highlights" }).click();
  await expect(masks.first()).toBeAttached();
  w.expectClean();
});
