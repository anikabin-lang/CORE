import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { FakeBackend, ORG_A, ORG_B, membership, modelRun } from "../test/backend";
import { renderApp } from "../test/render";

describe("routing and the shell", () => {
  it("sends a signed-out visitor to the login page and remembers where they were going", async () => {
    const backend = new FakeBackend({ signedIn: false });
    const { router } = renderApp(backend, `/orgs/${ORG_A}/surveys`);
    expect(await screen.findByRole("heading", { name: "Sign in to CORE" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/login");
    // no organisation data was requested without a session
    expect(backend.count("GET", `/api/v1/orgs/${ORG_A}`)).toBe(0);
  });

  it("opens the first organisation's dashboard from /", async () => {
    const backend = new FakeBackend();
    const { router } = renderApp(backend, "/");
    expect(await screen.findByRole("heading", { name: "Alpha" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe(`/orgs/${ORG_A}`);
    expect(await screen.findByText("No model runs yet")).toBeInTheDocument();
  });

  it("renders every navigation entry as a link inside the organisation", async () => {
    renderApp(new FakeBackend(), "/");
    const nav = await screen.findByRole("navigation", { name: "Alpha navigation" });
    const names = within(nav)
      .getAllByRole("link")
      .map((a) => a.textContent);
    expect(names).toEqual([
      "Dashboard",
      "Projects and buildings",
      "Surveys",
      "Incoming loads",
      "Inspections",
      "Media",
      "Inventory",
      "Members",
    ]);
    await userEvent.click(within(nav).getByRole("link", { name: "Surveys" }));
    expect(await screen.findByRole("heading", { name: "Surveys" })).toBeInTheDocument();
    expect(screen.getByText("Not built yet")).toBeInTheDocument();
  });

  it("shows a route error page for an unknown address", async () => {
    renderApp(new FakeBackend(), "/nowhere/at/all");
    expect(await screen.findByText("Page not found")).toBeInTheDocument();
  });

  it("opens and closes the navigation drawer on narrow screens", async () => {
    renderApp(new FakeBackend(), "/");
    const menu = await screen.findByRole("button", { name: "Menu" });
    expect(menu).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(menu);
    expect(menu).toHaveAttribute("aria-expanded", "true");
    await userEvent.click(screen.getByRole("link", { name: "Media" }));
    expect(await screen.findByRole("heading", { name: "Media" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Menu" })).toHaveAttribute("aria-expanded", "false");
  });
});

describe("permission-aware navigation", () => {
  it.each([
    ["org_admin", true],
    ["project_manager", false],
    ["reviewer", false],
    ["operator", false],
    ["viewer", false],
  ] as const)("%s sees Members: %s", async (role, sees) => {
    const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", role)] });
    renderApp(backend, "/");
    const nav = await screen.findByRole("navigation", { name: "Alpha navigation" });
    expect(!!within(nav).queryByRole("link", { name: "Members" })).toBe(sees);
  });

  it("does not open an admin page for a role that cannot use it (typed URL)", async () => {
    const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", "viewer")] });
    renderApp(backend, `/orgs/${ORG_A}/members`);
    expect(await screen.findByText("Not available")).toBeInTheDocument();
  });
});

describe("organisation switching", () => {
  const two = () =>
    new FakeBackend({
      memberships: [membership(ORG_A, "Alpha", "org_admin"), membership(ORG_B, "Beta", "viewer")],
    });

  it("lists memberships, keeps the section and uses the other organisation's role", async () => {
    const backend = two();
    const { router } = renderApp(backend, `/orgs/${ORG_A}/inventory`);
    const select = await screen.findByRole("combobox", { name: "Organisation" });
    expect(
      within(select)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["Alpha", "Beta"]);
    await userEvent.selectOptions(select, ORG_B);
    expect(await screen.findByRole("navigation", { name: "Beta navigation" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe(`/orgs/${ORG_B}/inventory`);
    // Beta is a viewer: no Members link
    expect(screen.queryByRole("link", { name: "Members" })).not.toBeInTheDocument();
  });

  it("drops the previous organisation's cached data when switching", async () => {
    const backend = two();
    backend.runs = [modelRun("mock", "alpha-run")];
    renderApp(backend, `/orgs/${ORG_A}`);
    expect(await screen.findByText("MOCK DATA")).toBeInTheDocument();
    backend.runs = [];
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Organisation" }), ORG_B);
    expect(await screen.findByText("No model runs yet")).toBeInTheDocument();
    expect(screen.queryByText("MOCK DATA")).not.toBeInTheDocument();
  });

  it("refuses an organisation that is not one of the user's memberships, without asking the API", async () => {
    const backend = new FakeBackend();
    renderApp(backend, `/orgs/${ORG_B}`);
    expect(await screen.findByText("No access to this organisation")).toBeInTheDocument();
    expect(backend.count("GET", `/api/v1/orgs/${ORG_B}`)).toBe(0);
    expect(backend.count("GET", `/api/v1/orgs/${ORG_B}/model-runs`)).toBe(0);
    expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
  });

  it("trusts the server over a stale membership list (organisation removed)", async () => {
    const backend = two();
    backend.knownOrgs.delete(ORG_B); // /me still lists it, the server says 404
    renderApp(backend, `/orgs/${ORG_B}`);
    expect(await screen.findByText("No access to this organisation")).toBeInTheDocument();
    expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
  });
});

describe("API errors", () => {
  it("shows a server failure inside the page with a retry, and recovers", async () => {
    const backend = new FakeBackend();
    backend.failRuns = true;
    renderApp(backend, "/");
    expect(await screen.findByRole("alert")).toHaveTextContent("The model-run service failed.");
    backend.failRuns = false;
    backend.runs = [modelRun("live")];
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("table", { name: "Recent model runs" })).toBeInTheDocument();
    expect(screen.queryByText("MOCK DATA")).not.toBeInTheDocument(); // live data is never badged as mock
  });
});

describe("mock data", () => {
  it("marks mock model runs and only those", async () => {
    const backend = new FakeBackend();
    backend.runs = [modelRun("mock", "r1"), modelRun("live", "r2")];
    renderApp(backend, "/");
    const table = await screen.findByRole("table", { name: "Recent model runs" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(within(rows[0]!).getByText("MOCK DATA")).toBeInTheDocument();
    expect(within(rows[1]!).queryByText("MOCK DATA")).not.toBeInTheDocument();
  });
});

describe("waiting for the session", () => {
  it("waits for /me before deciding", async () => {
    const backend = new FakeBackend();
    renderApp(backend, "/");
    await waitFor(() => expect(backend.count("GET", "/api/v1/auth/me")).toBe(1));
    expect(await screen.findByRole("heading", { name: "Alpha" })).toBeInTheDocument();
  });
});
