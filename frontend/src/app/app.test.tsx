import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { FakeBackend, ORG_A, ORG_B, membership, modelRun } from "../test/backend";
import { OpsBackend } from "../test/ops";
import { renderApp } from "../test/render";
import { server } from "../test/server";

describe("routing and the shell", () => {
  it("sends a signed-out visitor to the login page and remembers where they were going", async () => {
    const backend = new FakeBackend({ signedIn: false });
    const { router } = renderApp(backend, `/orgs/${ORG_A}/inventory`);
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

  it("opens a named section of the first organisation from /?to=, and nothing else", async () => {
    const first = renderApp(new FakeBackend(), "/?to=inventory");
    await waitFor(() =>
      expect(first.router.state.location.pathname).toBe(`/orgs/${ORG_A}/inventory`),
    );
    first.unmount();
    const other = renderApp(new FakeBackend(), "/?to=//evil.example");
    await waitFor(() => expect(other.router.state.location.pathname).toBe(`/orgs/${ORG_A}`));
  });

  it("takes the CORE mark home to the landing page", async () => {
    renderApp(new FakeBackend(), "/");
    await screen.findByRole("navigation", { name: "Alpha navigation" });
    expect(screen.getByRole("link", { name: "CORE home" })).toHaveAttribute("href", "/overview");
    // the dashboard stays one click away, first in the navigation
    expect(screen.getByRole("link", { name: /^Dashboard/ })).toHaveAttribute(
      "href",
      `/orgs/${ORG_A}`,
    );
  });

  it("renders every navigation entry as a link inside the organisation", async () => {
    renderApp(new FakeBackend(), "/");
    const nav = await screen.findByRole("navigation", { name: "Alpha navigation" });
    const links = within(nav).getAllByRole("link");
    // the ink tabs, in order; Members only for admins
    expect(links.map((a) => a.textContent)).toEqual([
      "Dashboard",
      "Sites",
      "Projects",
      "Incoming loads",
      "Inspections",
      "Inventory",
      "Members",
    ]);
    await userEvent.click(within(nav).getByRole("link", { name: "Inventory" }));
    expect(await screen.findByRole("heading", { name: "Inventory" })).toBeInTheDocument();
    expect(await screen.findByText(/one survey at a time/)).toBeInTheDocument(); // no invented totals
  });

  it("shows a route error page for an unknown address", async () => {
    renderApp(new FakeBackend(), "/nowhere/at/all");
    expect(await screen.findByText("Page not found")).toBeInTheDocument();
  });

  it("navigates by the ink tabs and keeps the story in the dock, outside the navigation", async () => {
    renderApp(new FakeBackend(), "/");
    const nav = await screen.findByRole("navigation", { name: "Alpha navigation" });
    expect(within(nav).getByRole("link", { name: "Incoming loads" })).toHaveAttribute(
      "href",
      `/orgs/${ORG_A}/loads`,
    );
    expect(within(nav).getByRole("link", { name: "Dashboard" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    // the story sits in the tools dock, outside the organisation's navigation
    const story = screen.getByRole("link", { name: "The CORE story" });
    expect(nav).not.toContainElement(story);
    expect(story).toHaveAttribute("href", "/overview");
    await userEvent.click(within(nav).getByRole("link", { name: "Inventory" }));
    expect(await screen.findByRole("heading", { name: "Inventory" })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: "Inventory" })).toHaveAttribute(
      "aria-current",
      "page",
    );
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
    // the dashboard's other panels (loads, inspections, projects) need their lists
    server.use(...new OpsBackend(backend).handlers());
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

describe("appearance", () => {
  afterEach(() => window.localStorage.clear());

  it("opens in pastel light, switches theme and palette from the dock, and remembers both", async () => {
    const { unmount } = renderApp(new FakeBackend(), "/");
    await screen.findByRole("navigation", { name: "Alpha navigation" });
    const html = document.documentElement;
    expect(html.dataset.theme).toBe("light");
    expect(html.dataset.palette).toBe("pastel");

    await userEvent.click(screen.getByRole("button", { name: "Switch to dark theme" }));
    expect(html.dataset.theme).toBe("dark");
    await userEvent.click(screen.getByRole("button", { name: "Colour" }));
    const group = screen.getByRole("radiogroup", { name: "Palette" });
    await userEvent.click(within(group).getByRole("radio", { name: "Sage" }));
    expect(html.dataset.palette).toBe("sage");
    expect(within(group).getByRole("radio", { name: "Sage" })).toHaveAttribute(
      "aria-checked",
      "true",
    );

    unmount();
    // leaving the workspace hands <html> back to the landing page's own look
    expect(html.dataset.ws).toBeUndefined();
    renderApp(new FakeBackend(), "/");
    await screen.findByRole("navigation", { name: "Alpha navigation" });
    expect(html.dataset.theme).toBe("dark");
    expect(html.dataset.palette).toBe("sage");
  });
});
