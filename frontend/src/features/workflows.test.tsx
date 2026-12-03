import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";

import { FakeBackend, membership, ORG_A } from "../test/backend";
import { OpsBackend } from "../test/ops";
import type { Rec } from "../test/ops";
import { renderApp } from "../test/render";
import { server } from "../test/server";

type Role = "org_admin" | "project_manager" | "reviewer" | "operator" | "viewer";

/** Build a fake backend, let ``build`` seed it and return the path to open, then render the app. */
function boot(role: Role, build: (ops: OpsBackend) => string = () => "/") {
  const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", role)] });
  const ops = new OpsBackend(backend);
  server.use(...ops.handlers());
  const view = renderApp(backend, build(ops));
  return { backend, ops, ...view };
}
const setup = (role: Role, path: string) => boot(role, () => path.replace("{A}", `/orgs/${ORG_A}`));
const A = `/orgs/${ORG_A}`;

function seedDemolition(ops: OpsBackend, status = "planned") {
  const site = ops.add(ORG_A, "sites", {
    name: "North yard",
    kind: "demolition_site",
    address: null,
    latitude: null,
    longitude: null,
    archived_at: null,
  });
  const project = ops.add(ORG_A, "projects", {
    site_id: site.id,
    name: "Block A",
    status,
    reference: null,
    description: null,
    start_date: null,
    end_date: null,
  });
  const building = ops.add(ORG_A, "buildings", {
    project_id: project.id,
    site_id: site.id,
    name: "Tower 1",
    use_type: "residential",
    storeys: 4,
    year_built: 1980,
    gross_floor_area_m2: null,
    address_or_reference: null,
    notes: null,
    archived_at: null,
  });
  const survey = ops.add(ORG_A, "surveys", {
    building_id: building.id,
    project_id: project.id,
    site_id: site.id,
    status: "draft",
    surveyor_user_id: null,
    surveyor_name: "Sam",
    started_on: null,
    completed_on: null,
    summary: null,
  });
  return { site, project, building, survey };
}
describe("sites", () => {
  it("shows an empty state and creates a site with validation", async () => {
    setup("org_admin", `{A}/sites`);
    expect(await screen.findByText("No sites yet")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "New site" }));
    await userEvent.click(screen.getByRole("button", { name: "Create site" }));
    expect(await screen.findByText("Enter a name")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Name"), "North yard");
    await userEvent.type(screen.getByLabelText("Latitude"), "95");
    await userEvent.click(screen.getByRole("button", { name: "Create site" }));
    expect(await screen.findByText("Latitude must be a number from -90 to 90")).toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText("Latitude"));
    await userEvent.click(screen.getByRole("button", { name: "Create site" }));
    expect(await screen.findByRole("link", { name: "North yard" })).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "New site" })).not.toBeInTheDocument();
  });

  it("hides write controls from a viewer and from an operator", async () => {
    for (const role of ["viewer", "operator"] as const) {
      const { unmount } = setup(role, `{A}/sites`);
      expect(await screen.findByText("No sites yet")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "New site" })).not.toBeInTheDocument();
      unmount();
    }
  });

  it("pages with Load more and filters by kind", async () => {
    const { ops } = setup("org_admin", `{A}/sites`);
    for (let n = 0; n < 53; n++)
      ops.add(ORG_A, "sites", {
        name: `Site ${n}`,
        kind: n % 2 ? "other" : "demolition_site",
        address: null,
        latitude: null,
        longitude: null,
        archived_at: null,
      });
    await screen.findByRole("link", { name: "Site 0" });
    expect(screen.queryByRole("link", { name: "Site 52" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findByRole("link", { name: "Site 52" })).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Kind"), "other");
    await waitFor(() =>
      expect(screen.queryByRole("link", { name: "Site 0" })).not.toBeInTheDocument(),
    );
    expect(screen.getByRole("link", { name: "Site 1" })).toBeInTheDocument();
  });

  it("shows a failure with a retry", async () => {
    setup("org_admin", `{A}/sites`);
    let fail = true;
    server.use(
      http.get("*/api/v1/orgs/:orgId/sites", () =>
        fail
          ? HttpResponse.json(
              {
                title: "x",
                status: 500,
                detail: "The site service failed.",
                code: "internal_error",
              },
              { status: 500, headers: { "content-type": "application/problem+json" } },
            )
          : HttpResponse.json({ items: [], next_cursor: null }),
      ),
    );
    expect(
      await screen.findByText("The site service failed.", {}, { timeout: 4000 }),
    ).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("No sites yet")).toBeInTheDocument();
  });
});

describe("projects, buildings and surveys (pre-demolition)", () => {
  it("creates a project against a demolition site", async () => {
    const { ops } = setup("project_manager", `{A}/projects`);
    ops.add(ORG_A, "sites", {
      name: "North yard",
      kind: "demolition_site",
      address: null,
      latitude: null,
      longitude: null,
      archived_at: null,
    });
    ops.add(ORG_A, "sites", {
      name: "Recovery yard",
      kind: "recovery_facility",
      address: null,
      latitude: null,
      longitude: null,
      archived_at: null,
    });
    await userEvent.click(await screen.findByRole("button", { name: "New project" }));
    await userEvent.click(screen.getByRole("button", { name: "Create project" }));
    expect(await screen.findByText("Choose a site")).toBeInTheDocument();
    const select = screen.getByLabelText("Site");
    await waitFor(() => expect(within(select).getAllByRole("option")).toHaveLength(3)); // active sites of any kind; the archived one is not offered
    await userEvent.selectOptions(select, "North yard (demolition site)");
    await userEvent.type(screen.getByLabelText("Name"), "Block A");
    await userEvent.click(screen.getByRole("button", { name: "Create project" }));
    expect(await screen.findByRole("link", { name: "Block A" })).toBeInTheDocument();
  });

  it("offers only the status moves the lifecycle allows and shows a 409 plainly", async () => {
    let project!: Rec;
    boot("project_manager", (ops) => {
      project = seedDemolition(ops).project;
      return `${A}/projects/${project.id}`;
    });
    // planned: active or archived only
    expect(await screen.findByRole("button", { name: "Mark as active" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mark as archived" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mark as completed" })).not.toBeInTheDocument();
    // the server state moved on meanwhile: the stale move is refused and explained
    project["status"] = "archived";
    await userEvent.click(screen.getByRole("button", { name: "Mark as active" }));
    expect(
      await screen.findByText("A project cannot move from 'archived' to 'active'."),
    ).toBeInTheDocument();
  });

  it("walks Site → Project → Building → Survey with breadcrumbs and creates each level", async () => {
    boot("org_admin", (ops) => {
      const { project } = seedDemolition(ops);
      ops.store(ORG_A).buildings.length = 0;
      ops.store(ORG_A).surveys.length = 0;
      return `${A}/projects/${project.id}`;
    });
    await userEvent.click(await screen.findByRole("button", { name: "New building" }));
    await userEvent.type(screen.getByLabelText("Name"), "Tower 1");
    await userEvent.type(screen.getByLabelText("Storeys"), "x");
    await userEvent.click(screen.getByRole("button", { name: "Create building" }));
    expect(
      await screen.findByText("Storeys must be a whole number from 0 to 300"),
    ).toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText("Storeys"));
    await userEvent.type(screen.getByLabelText("Storeys"), "4");
    await userEvent.click(screen.getByRole("button", { name: "Create building" }));
    await userEvent.click(await screen.findByRole("link", { name: "Tower 1" }));

    expect(await screen.findByRole("heading", { name: "Tower 1" })).toBeInTheDocument();
    const crumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(within(crumbs).getByRole("link", { name: "Projects" })).toBeInTheDocument();
    expect(await within(crumbs).findByRole("link", { name: "Block A" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "New survey" }));
    await userEvent.type(screen.getByLabelText("Surveyor"), "Sam");
    await userEvent.click(screen.getByRole("button", { name: "Create survey" }));
    await userEvent.click(await screen.findByRole("link", { name: "Survey" }));
    expect(
      await screen.findByRole("heading", { name: "Pre-demolition survey" }),
    ).toBeInTheDocument();
  });

  it("creates an inspection under a survey, and the survey moves to in progress", async () => {
    let survey!: Rec;
    boot("operator", (ops) => {
      survey = seedDemolition(ops).survey;
      return `${A}/surveys/${survey.id}`;
    });
    expect(await screen.findByText("draft")).toBeInTheDocument();
    // an operator may inspect but not change survey status
    expect(screen.queryByRole("group", { name: "Status actions" })).not.toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "New inspection" }));
    await userEvent.type(screen.getByLabelText("Level"), "Ground");
    await userEvent.click(screen.getByRole("button", { name: "Create inspection" }));
    expect(await screen.findByRole("heading", { name: "Inspection" })).toBeInTheDocument();
    expect(survey["status"]).toBe("in_progress");
    // back at the survey, the status was refetched
    await userEvent.click(
      within(screen.getByRole("navigation", { name: "Breadcrumb" })).getByRole("link", {
        name: "Survey",
      }),
    );
    expect(await screen.findByText("in progress")).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Ground" })).toBeInTheDocument();
  });

  it("does not offer a new inspection on a completed survey", async () => {
    boot("org_admin", (ops) => {
      const { survey } = seedDemolition(ops);
      survey["status"] = "completed";
      return `${A}/surveys/${survey.id}`;
    });
    expect(
      await screen.findByText("A completed record accepts no new inspections."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New inspection" })).not.toBeInTheDocument();
  });
});
