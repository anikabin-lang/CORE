import { expect, test, type Page } from "@playwright/test";

import {
  api,
  DISPOSABLE,
  EMAIL,
  expectNoSidewaysScroll,
  largePhoto,
  NOT_DISPOSABLE,
  openWorkspace,
  PASSWORD,
  run,
  shot,
  SIGNED_OUT,
  VIEWER_EMAIL,
  VIEWER_STATE,
  watch,
} from "./support";

/**
 * The application around the two journeys (journeys.spec.ts): the public pages, signing in
 * and out, every workspace page, organisation switching and isolation, permissions, the
 * empty, loading and error states, a multipart upload, and three viewport sizes. Real
 * browser, real API, real storage; only the AI is the backend's labelled mock.
 */
test.skip(!DISPOSABLE, NOT_DISPOSABLE);

const LOADS_LIST = /\/api\/v1\/orgs\/[^/]+\/loads\?/;
const LOADING = '[role="status"]:not([aria-live])';
const SECTIONS = ["", "sites", "projects", "loads", "inspections", "inventory", "members"];

async function expectPageReady(page: Page) {
  await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
  // loading placeholders (the toast region is a permanent, empty live region)
  await expect(page.locator(LOADING)).toHaveCount(0, { timeout: 15_000 });
  await expect(page.getByText("Page not found")).toHaveCount(0);
  await expect(page.getByText("Something went wrong")).toHaveCount(0);
}

test.describe("public pages", () => {
  test.use({ storageState: SIGNED_OUT });

  test("overview: 3D scene, chapters, scrolling and footer", async ({ page }) => {
    const w = watch(page);
    await page.goto("/overview");
    await expect(page.getByRole("link", { name: "CORE home" })).toBeVisible();
    const canvas = page.locator("canvas").first();
    await expect(canvas).toBeVisible();
    const box = await canvas.boundingBox();
    expect(box?.width ?? 0).toBeGreaterThan(300);
    // the 3D scene is built and rendering (WebGL available), not the fallback
    await expect(page.locator("[data-status]").first()).toHaveAttribute("data-status", "ready", {
      timeout: 30_000,
    });
    await page.waitForTimeout(1_000);
    await shot(page, "overview-01-opening");

    // the chapter rail moves the story; the current chapter is marked
    const rail = page.getByRole("list", { name: "Chapters" });
    const chapters = rail.getByRole("button");
    const count = await chapters.count();
    expect(count).toBeGreaterThan(3);
    await chapters.nth(2).click();
    await expect(rail.locator("li").nth(2)).toHaveAttribute("aria-current", "step", {
      timeout: 10_000,
    });
    await page.waitForTimeout(1_500);
    await shot(page, "overview-02-chapter-3");

    // scroll to the end: the footer and its links
    await page.keyboard.press("End");
    await page.mouse.wheel(0, 200_000);
    const footer = page.locator("footer").last();
    await footer.scrollIntoViewIfNeeded();
    await expect(footer).toBeVisible({ timeout: 15_000 });
    await shot(page, "overview-03-footer");
    const signInLink = footer.getByRole("link", { name: "Sign in" });
    await expect(signInLink).toHaveAttribute("href", "/login");
    await signInLink.click();
    await page.waitForURL("**/login");
    await expect(page.getByRole("heading", { name: "Sign in to CORE" })).toBeVisible();
    w.expectClean();
  });

  test("signed-out visitors see the public overview at / and reach /login from protected routes", async ({
    page,
  }) => {
    const w = watch(page);
    await page.goto("/");
    await expect(page.getByRole("link", { name: "Create account" }).first()).toHaveAttribute(
      "href",
      "/register",
    );
    await expect(page.getByRole("link", { name: "Sign in" }).first()).toHaveAttribute(
      "href",
      "/login",
    );
    await page.goto("/dashboard");
    await page.waitForURL("**/login**");
    await page.goto("/orgs/00000000-0000-0000-0000-000000000000/loads");
    await page.waitForURL("**/login**");
    await page.goto("/no-such-page");
    await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
    await shot(page, "not-found");
    await page.getByRole("link", { name: "The CORE story" }).click();
    await page.waitForURL("**/overview");
    w.expectClean();
  });
});

test.describe("authentication", () => {
  test.use({ storageState: SIGNED_OUT });

  test("wrong password, sign in, sign out, and protected pages", async ({ page }) => {
    const w = watch(page);
    await page.goto("/login");
    await shot(page, "login");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByText(/email/i).first()).toBeVisible(); // validation, no request
    await page.getByLabel("Email").fill(EMAIL);
    await page.getByLabel("Password").fill(`${PASSWORD}-wrong`);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("alert")).toBeVisible();
    await shot(page, "login-failed");

    await page.getByLabel("Password").fill(PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL("**/overview");
    await page.getByRole("link", { name: "Open workspace" }).click();
    await page.waitForURL("**/orgs/**");
    await expectPageReady(page);
    const workspace = page.url();

    await page.getByRole("button", { name: /E2E Admin/ }).click();
    await page.getByRole("button", { name: "Sign out" }).click();
    await page.waitForURL("**/login");
    // the session is gone: the workspace address leads back to the login page
    await page.goto(workspace);
    await page.waitForURL("**/login**");
    expect((await page.request.get("/api/v1/auth/me")).status()).toBe(401);
    w.expectClean();
  });

  test("public self-registration creates an organisation, signs in, signs out via /logout, and signs back in", async ({
    page,
  }) => {
    const w = watch(page);
    const regEmail = `e2e-reg-${run}@example.test`;
    const regPass = `e2e-passphrase-${run}-1234`;
    const orgName = `E2E Yard ${run}`;

    await page.goto("/");
    await page.getByRole("link", { name: "Create account" }).first().click();
    await page.waitForURL("**/register");
    await page.getByLabel("Full name").fill("E2E Self Registered");
    await page.getByLabel("Email").fill(regEmail);
    await page.getByLabel("Password").fill(regPass);
    await page.getByLabel("Organisation name").fill(orgName);
    await page.getByLabel("Organisation type").selectOption("contractor");
    await page.getByRole("button", { name: "Create account" }).click();

    await page.waitForURL("**/orgs/**");
    await expectPageReady(page);
    await expect(page.getByRole("heading", { name: orgName })).toBeVisible();

    await page.goto("/logout");
    await page.waitForURL("**/login");
    await page.getByLabel("Email").fill(regEmail);
    await page.getByLabel("Password").fill(regPass);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL("**/overview");
    await page.getByRole("link", { name: "Open workspace" }).click();
    await page.waitForURL("**/orgs/**");
    await expect(page.getByRole("heading", { name: orgName })).toBeVisible();
    w.expectClean();
  });

  test("the API refuses writes without a CSRF token", async ({ request }) => {
    const { org } = await api(request);
    const r = await request.post(`/api/v1/orgs/${org}/sites`, {
      data: { name: `No CSRF ${run}`, kind: "other" },
    });
    expect(r.status()).toBe(403);
  });
});

test.describe("workspace", () => {
  test("every section opens, and every in-app link on it resolves", async ({ page }) => {
    const w = watch(page);
    await openWorkspace(page);
    const org = page.url().split("/orgs/")[1]!.split("/")[0]!;
    const seen = new Set<string>();
    const links = new Set<string>();
    for (const section of SECTIONS) {
      await page.goto(`/orgs/${org}${section ? `/${section}` : ""}`);
      await expectPageReady(page);
      await shot(page, `page-${section || "dashboard"}`, true);
      seen.add(page.url());
      for (const href of await page
        .locator("main a[href^='/']")
        .evaluateAll((as) => as.map((a) => a.getAttribute("href") ?? ""))) {
        links.add(href.split("#")[0]!);
      }
    }
    // the primary tabs and More menu items lead to the same pages
    const nav = page.getByRole("navigation", { name: /navigation/ });
    for (const name of ["Projects", "Inspections"]) {
      await nav.getByRole("link", { name }).click();
      await expectPageReady(page);
    }
    for (const name of ["Incoming loads", "Sites", "Inventory"]) {
      const more = nav.getByRole("button", { name: /More/ });
      if (await more.isVisible()) {
        await more.click();
        await nav.getByRole("list", { name: "More pages" }).getByRole("link", { name }).click();
      } else {
        await nav.getByRole("link", { name }).click();
      }
      await expectPageReady(page);
    }
    for (const href of links) {
      if (seen.has(new URL(href, page.url()).href)) continue;
      await page.goto(href);
      await expect(page.getByText("Page not found"), href).toHaveCount(0);
      await expect(page.getByText("Something went wrong"), href).toHaveCount(0);
    }
    w.expectClean();
  });

  test("switching organisation changes the data, and other organisations' records stay hidden", async ({
    page,
    request,
  }) => {
    const w = watch(page);
    const a = await api(request, 0);
    const other = a.memberships[1]?.organization_id;
    test.skip(!other, "The admin needs memberships in two organisations.");
    const site = await a.post<{ id: string }>("/sites", {
      name: `Only in A ${run}`,
      kind: "demolition_site",
    });

    await openWorkspace(page);
    await page.goto(`/orgs/${a.org}/sites`);
    await expect(page.getByText(`Only in A ${run}`)).toBeVisible();

    await page.getByLabel("Organisation").first().selectOption(other!);
    await page.waitForURL(`**/orgs/${other}/sites`);
    await expectPageReady(page);
    await expect(page.getByText(`Only in A ${run}`)).toHaveCount(0);
    await shot(page, "org-switched-sites");

    // a record of organisation A, asked for under organisation B, does not exist there
    await page.goto(`/orgs/${other}/sites/${site.id}`);
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.getByText(`Only in A ${run}`)).toHaveCount(0);
    await shot(page, "tenant-isolation-404");

    // an organisation the user does not belong to is not opened
    await page.goto(`/orgs/00000000-0000-7000-8000-000000000000/sites`);
    await expect(page.getByText(`Only in A ${run}`)).toHaveCount(0);
    await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
    await shot(page, "unknown-organisation");
    w.expectClean();
  });

  test("empty, loading and error states", async ({ page, request }) => {
    const w = watch(page);
    const { memberships } = await api(request);
    await openWorkspace(page);
    // an organisation with no loads yet (the fresher of the two may have some from journeys)
    const org = memberships[memberships.length - 1]!.organization_id;
    await page.goto(`/orgs/${org}/inventory`);
    await expectPageReady(page);
    await shot(page, "state-inventory", true);

    // loading: hold the answer back for a moment and watch the placeholder
    await page.route(LOADS_LIST, async (route) => {
      await new Promise((r) => setTimeout(r, 1_500));
      await route.continue();
    });
    await page.goto(`/orgs/${org}/loads`);
    await expect(page.locator(LOADING).first()).toBeVisible();
    await shot(page, "state-loading");
    await expectPageReady(page);
    await page.unroute(LOADS_LIST);

    // error: a load that does not exist
    await page.goto(`/orgs/${org}/loads/00000000-0000-7000-8000-000000000000`);
    await expect(page.getByRole("alert")).toBeVisible();
    await shot(page, "state-error-missing-load");
    w.expectClean();
  });
});

test.describe("permissions", () => {
  test.skip(!VIEWER_EMAIL, "Set E2E_VIEWER_EMAIL to a viewer in the first organisation.");
  test.use({ storageState: VIEWER_STATE });

  test("a viewer reads but cannot write, and the API agrees", async ({ page, request }) => {
    const w = watch(page);
    const me = (await (await request.get("/api/v1/auth/me")).json()) as {
      memberships: { organization_id: string; role: string }[];
    };
    const org = me.memberships.find((m) => m.role === "viewer")!.organization_id;
    const csrf = ((await (await request.get("/api/v1/auth/csrf")).json()) as { csrf_token: string })
      .csrf_token;
    const r = await request.post(`/api/v1/orgs/${org}/sites`, {
      data: { name: `Viewer ${run}`, kind: "other" },
      headers: { "X-CSRF-Token": csrf },
    });
    expect(r.status()).toBe(403);

    await page.goto(`/orgs/${org}/sites`);
    await expectPageReady(page);
    await expect(page.getByRole("button", { name: "New site" })).toHaveCount(0);
    await page.goto(`/orgs/${org}/loads`);
    await expectPageReady(page);
    await expect(page.getByRole("button", { name: "New load" })).toHaveCount(0);
    await expect(
      page.getByRole("navigation", { name: /navigation/ }).getByRole("link", { name: "Members" }),
    ).toHaveCount(0);
    await page.goto(`/orgs/${org}/members`);
    await expect(page.getByText("Your role cannot open this page.")).toBeVisible();
    await shot(page, "viewer-members-denied");
    w.expectClean();
  });
});

test("multipart upload: a large photograph goes straight to storage in parts", async ({
  page,
  request,
}, testInfo) => {
  const w = watch(page);
  const { org, post } = await api(request);
  const facility = await post<{ id: string }>("/sites", {
    name: `E2E multipart ${run}`,
    kind: "recovery_facility",
  });
  const load = await post<{ id: string }>("/loads", {
    reference: `MP-${run}`,
    site_id: facility.id,
    origin: { kind: "unknown", declared_source_activity: "demolition" },
  });
  const inspection = await post<{ id: string }>(`/loads/${load.id}/inspections`, {});

  const parts: string[] = [];
  page.on("request", (r) => {
    if (r.method() === "PUT" && /partNumber=\d+/.test(r.url())) parts.push(r.url());
  });
  await openWorkspace(page);
  await page.goto(`/orgs/${org}/inspections/${inspection.id}`);
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: /Add photos/ }).click();
  await (await chooser).setFiles(largePhoto(testInfo));
  // uploaded and verified, then processed: the rendition's thumbnail opens the viewer
  await expect(page.getByRole("button", { name: "Open large-debris.jpg" })).toBeVisible({
    timeout: 90_000,
  });
  expect(parts.length, "multipart PUTs to storage").toBeGreaterThanOrEqual(2);
  // the bytes went to object storage, not through the API
  expect(parts.every((u) => !u.includes("/api/v1/"))).toBeTruthy();
  await shot(page, "multipart-upload-ready", true);
  w.expectClean();
});

test.describe("layouts", () => {
  const SIZES = [
    { name: "desktop", width: 1440, height: 900 },
    { name: "tablet", width: 820, height: 1180 },
    { name: "mobile", width: 390, height: 844 },
  ];
  for (const size of SIZES) {
    test(`${size.name} ${size.width}×${size.height}`, async ({ page, request }) => {
      const w = watch(page);
      await page.setViewportSize({ width: size.width, height: size.height });
      const { org } = await api(request);
      await openWorkspace(page);
      for (const section of ["", "loads", "inspections", "inventory", "members"]) {
        await page.goto(`/orgs/${org}${section ? `/${section}` : ""}`);
        await expectPageReady(page);
        await expectNoSidewaysScroll(page, section || "dashboard");
        await shot(page, `layout-${size.name}-${section || "dashboard"}`);
        // the end of the page is not hidden behind the tools dock
        await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
        await shot(page, `layout-${size.name}-${section || "dashboard"}-end`);
      }
      // the navigation stays reachable: the current tab is in the bar
      await expect(
        page.getByRole("navigation", { name: /navigation/ }).getByRole("link", { name: "Members" }),
      ).toBeAttached();
      await page.goto("/overview");
      await expect(page.locator("canvas").first()).toBeVisible();
      await expect(page.locator("[data-status]").first()).toHaveAttribute("data-status", "ready", {
        timeout: 30_000,
      });
      await page.waitForTimeout(1_000);
      await expectNoSidewaysScroll(page, "overview");
      await shot(page, `layout-${size.name}-overview`);
      w.expectClean();
    });
  }
});
