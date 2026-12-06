import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { DISPOSABLE, NOT_DISPOSABLE, openWorkspace, SIGNED_OUT } from "./support";

/**
 * Accessibility in a real browser: axe-core (WCAG 2.0 to 2.2 level A and AA, plus its
 * best-practice rules) on every public page and every workspace section, in English and
 * Hindi, and the keyboard paths a person without a mouse depends on. Colour contrast is
 * checked too.
 */
test.skip(!DISPOSABLE, NOT_DISPOSABLE);

const WCAG_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"];
const SECTIONS = ["", "start", "sites", "projects", "loads", "inspections", "inventory", "members"];

/** Let entrance animations finish, so axe never measures a half-faded element. */
async function settleAnimations(page: Page) {
  await page.evaluate(() =>
    Promise.all(
      document
        .getAnimations()
        .filter((a) => Number.isFinite(a.effect?.getComputedTiming().endTime ?? 0))
        .map((a) => a.finished.catch(() => undefined)),
    ),
  );
}

async function expectNoViolations(page: Page, where: string) {
  await settleAnimations(page);
  const { violations } = await new AxeBuilder({ page }).withTags(WCAG_TAGS).analyze();
  const summary = violations.map(
    (v) => `${v.id} (${v.impact}): ${v.nodes.length} node(s), e.g. ${v.nodes[0]?.target.join(" ")}`,
  );
  expect(summary, `${where}\n${summary.join("\n")}`).toEqual([]);
}

async function expectOneHeading(page: Page, where: string) {
  await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
  expect(await page.getByRole("heading", { level: 1 }).count(), `${where}: one h1`).toBe(1);
}

/** The page has loaded its data: no request in flight (loading placeholders are gone). */
async function settled(page: Page) {
  await page.waitForLoadState("networkidle");
}

for (const language of ["en", "hi"] as const) {
  test.describe(`public pages (${language})`, () => {
    test.use({ storageState: SIGNED_OUT });

    test.beforeEach(async ({ page }) => {
      await page.addInitScript((lang) => localStorage.setItem("core.language", lang), language);
    });

    for (const path of ["/login", "/register", "/no-such-page"]) {
      test(`${path} has no violations`, async ({ page }) => {
        await page.goto(path);
        await expect(page.locator("html")).toHaveAttribute("lang", language);
        await expectOneHeading(page, path);
        await expectNoViolations(page, `${path} (${language})`);
      });
    }
  });
}

test.describe("workspace", () => {
  test("every section has no violations and one h1", async ({ page }) => {
    await openWorkspace(page);
    const org = page.url().split("/orgs/")[1]!.split("/")[0]!;
    for (const section of SECTIONS) {
      await page.goto(`/orgs/${org}${section ? `/${section}` : ""}`);
      await expectOneHeading(page, section || "dashboard");
      await settled(page);
      await expectNoViolations(page, `/orgs/…/${section}`);
    }
  });

  test("an unknown organisation shows an accessible error", async ({ page }) => {
    await page.goto("/orgs/00000000-0000-0000-0000-000000000000/loads");
    await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
    await expectNoViolations(page, "unknown organisation");
  });

  test("the skip link is the first stop and moves focus to the content", async ({ page }) => {
    await openWorkspace(page);
    // a fresh load, so keyboard focus starts at the top (navigation moves it to the heading)
    await page.reload();
    const skip = page.getByRole("link", { name: /skip to content|सामग्री पर जाएं/i });
    await expect(skip).toBeAttached();
    await settled(page);
    await page.keyboard.press("Tab");
    await expect(skip).toBeFocused();
    await page.keyboard.press("Enter");
    const target = await page.evaluate(() => document.activeElement?.closest("main") !== null);
    expect(target, "focus is inside <main> after using the skip link").toBe(true);
  });

  test("every control reachable by Tab shows a visible focus indicator", async ({ page }) => {
    await openWorkspace(page);
    await settled(page);
    for (let i = 0; i < 25; i += 1) {
      await page.keyboard.press("Tab");
      const outline = await page.evaluate(() => {
        const el = document.activeElement;
        if (!el || el === document.body) return "body";
        const s = getComputedStyle(el);
        const visible = s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0;
        return visible || s.boxShadow !== "none" ? "ok" : `${el.tagName} ${el.className}`;
      });
      expect(outline, `Tab stop ${i + 1} has no visible focus style`).not.toMatch(/^[A-Z]+ /);
    }
  });

  test("the language toggle changes the page language", async ({ page }) => {
    await openWorkspace(page);
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
    await page
      .getByRole("button", { name: /हिन्दी|Hindi/ })
      .first()
      .click();
    await expect(page.locator("html")).toHaveAttribute("lang", "hi");
  });
});
