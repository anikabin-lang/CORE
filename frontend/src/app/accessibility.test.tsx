import { screen } from "@testing-library/react";
import { axe } from "vitest-axe";
import * as axeMatchers from "vitest-axe/matchers";

import { FakeBackend, ORG_A } from "../test/backend";
import { renderApp } from "../test/render";

expect.extend(axeMatchers);

declare module "vitest" {
  // vitest-axe's own typings target an older vitest; this adds the matcher for this one.
  // eslint-disable-next-line @typescript-eslint/no-unused-vars -- generics must match jest-dom's
  interface Assertion<R, T> {
    toHaveNoViolations(): void;
  }
}

// jsdom does no layout and these tests load no CSS, so colour contrast cannot be measured here;
// it is checked in a real browser (see docs/04-development/ACCESSIBILITY.md).
const AXE_OPTIONS = { rules: { "color-contrast": { enabled: false } } };

describe("accessibility (axe-core, WCAG 2.1 A and AA rules)", () => {
  it("the sign-in page has no violations and a labelled form", async () => {
    const { container } = renderApp(new FakeBackend({ signedIn: false }), "/login");
    expect(await screen.findByLabelText("Email")).toBeInTheDocument();
    expect(await axe(container, AXE_OPTIONS)).toHaveNoViolations();
  });

  it("the signed-in inventory page has a skip link, landmarks and no violations", async () => {
    const { container } = renderApp(new FakeBackend(), `/orgs/${ORG_A}/inventory`);
    expect(await screen.findByRole("heading", { name: "Inventory" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /skip to/i })).toHaveAttribute("href", "#main");
    expect(screen.getByRole("main")).toBeInTheDocument();
    expect(await axe(container, AXE_OPTIONS)).toHaveNoViolations();
  });

  it("an unknown page explains itself without violations", async () => {
    const { container } = renderApp(new FakeBackend(), "/this/page/does/not/exist");
    expect(await screen.findByRole("heading")).toBeInTheDocument();
    expect(await axe(container, AXE_OPTIONS)).toHaveNoViolations();
  });
});
