import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, type RouteObject } from "react-router";
import { RouterProvider } from "react-router/dom";

import { Providers } from "../../app/providers";
import { routes } from "../../app/routes";
import { FakeBackend, membership, modelRun, ORG_A } from "../../test/backend";
import { OpsBackend, type Rec } from "../../test/ops";
import { server } from "../../test/server";

import { InventoryFake } from "./inventory.fake";
import { InventoryItemPage } from "./InventoryItemPage";
import { InventoryPage } from "./InventoryPage";

type Role = "org_admin" | "project_manager" | "reviewer" | "operator" | "viewer";
const A = `/orgs/${ORG_A}`;

/**
 * The app's routes with this feature's pages in place of the "Inventory" placeholder.
 * Once the lead wires ``InventoryPage`` and ``InventoryItemPage`` into ``routes.tsx``
 * this can become ``renderApp``.
 */
function withInventory(list: RouteObject[]): RouteObject[] {
  return list.map((r) => {
    if (r.path === "orgs/:orgId" && r.children) {
      const children = r.children.filter((c) => c.path !== "inventory");
      return {
        ...r,
        children: [
          ...children,
          { path: "inventory", element: <InventoryPage /> },
          { path: "inventory-items/:itemId", element: <InventoryItemPage /> },
        ],
      };
    }
    return r.children ? { ...r, children: withInventory(r.children) } : r;
  });
}

function boot(role: Role, build: (ops: OpsBackend, inv: InventoryFake) => string) {
  const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", role)] });
  const ops = new OpsBackend(backend);
  const inv = new InventoryFake(backend, ops, ORG_A);
  const path = build(ops, inv);
  server.use(...ops.handlers(), ...inv.handlers(), ...backend.handlers());
  const router = createMemoryRouter(withInventory(routes), { initialEntries: [path] });
  render(
    <Providers retryDelay={0}>
      <RouterProvider router={router} />
    </Providers>,
  );
  return { backend, ops, inv, router };
}

function seed(ops: OpsBackend, surveyStatus = "in_progress") {
  const project = ops.add(ORG_A, "projects", {
    site_id: "sit-0",
    name: "Block A",
    status: "active",
    reference: null,
    description: null,
    start_date: null,
    end_date: null,
  });
  const building = ops.add(ORG_A, "buildings", {
    project_id: project.id,
    site_id: "sit-0",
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
    site_id: "sit-0",
    status: surveyStatus,
    surveyor_user_id: null,
    surveyor_name: "Sam",
    started_on: "2026-12-01",
    completed_on: null,
    summary: null,
  });
  return { project, building, survey };
}

const inventorySection = async () =>
  within(await screen.findByRole("region", { name: "Component inventory" }));

describe("survey inventory section", () => {
  it("lists the survey's items with status, basis and evidence count", async () => {
    boot("viewer", (ops, inv) => {
      const { survey } = seed(ops);
      inv.item(survey.id, { category: "steel_beam", quantity: "3.00", evidence_count: 2 });
      inv.item(survey.id, {
        category: "door",
        status: "confirmed",
        category_basis: "ai_reviewed",
      });
      inv.item("other-survey", { category: "radiator" });
      return `${A}/surveys/${survey.id}`;
    });
    const section = await inventorySection();
    const table = await section.findByRole("table", { name: "Inventory items" });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(within(rows[1]!).getByRole("link", { name: "steel beam" })).toHaveAttribute(
      "href",
      expect.stringMatching(/\/inventory-items\/item-\d+$/),
    );
    expect(within(rows[1]!).getByText("draft")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("2")).toBeInTheDocument();
    expect(within(rows[2]!).getByText("confirmed")).toBeInTheDocument();
    expect(within(rows[2]!).getByText("Reviewed detection")).toBeInTheDocument();
    expect(within(table).getAllByText("MOCK TAXONOMY")).toHaveLength(2);
    expect(within(table).queryByText("radiator")).not.toBeInTheDocument();
    // a viewer reads but records nothing
    expect(section.queryByRole("button", { name: "New inventory item" })).not.toBeInTheDocument();
  });

  it("creates a manual item with the API's body and opens it", async () => {
    const { inv, router } = boot("reviewer", (ops) => `${A}/surveys/${seed(ops).survey.id}`);
    const section = await inventorySection();
    await userEvent.click(section.getByRole("button", { name: "New inventory item" }));
    await userEvent.click(section.getByRole("radio", { name: "Manual entry" }));
    await userEvent.click(section.getByRole("button", { name: "Create draft item" }));
    expect(await section.findByText("Choose the component category")).toBeInTheDocument();
    expect(inv.sent).toHaveLength(0);

    await userEvent.selectOptions(section.getByLabelText("Category"), "window");
    await userEvent.clear(section.getByLabelText("Quantity"));
    await userEvent.type(section.getByLabelText("Quantity"), "4");
    await userEvent.type(section.getByLabelText("Zone or room"), "Stair core");
    await userEvent.type(section.getByLabelText("Width (mm)"), "900");
    await userEvent.click(section.getByRole("button", { name: "Create draft item" }));
    expect(await section.findByText("Say how the size was found")).toBeInTheDocument();
    await userEvent.selectOptions(section.getByLabelText("Size basis"), "measured");
    await userEvent.click(section.getByRole("button", { name: "Create draft item" }));

    await waitFor(() => expect(inv.sent).toHaveLength(1));
    expect(inv.sent[0]!.body).toEqual({
      source: "manual",
      category: "window",
      quantity: "4",
      unit: "each",
      condition: "unknown",
      reuse_potential: "undetermined",
      subcategory: null,
      primary_material: null,
      level: null,
      zone_or_room: "Stair core",
      location_note: null,
      description: null,
      width_mm: "900",
      height_mm: null,
      depth_mm: null,
      dimension_basis: "measured",
    });
    expect(await screen.findByRole("heading", { level: 1, name: "window" })).toBeInTheDocument();
    expect(router.state.location.pathname).toMatch(/\/inventory-items\/item-\d+$/);
  });

  it("creates an item from a reviewed detection, offering only eligible ones", async () => {
    const { inv, backend } = boot("reviewer", (ops, inv) => {
      const { survey } = seed(ops);
      const inspection = ops.add(ORG_A, "inspections", {
        survey_id: survey.id,
        context: "pre_demolition",
        status: "open",
        level: "Ground",
      });
      const photo = ops.add(ORG_A, "media", {
        inspection_id: inspection.id,
        kind: "image",
        status: "uploaded",
        original_filename: "hall.jpg",
        thumbnail_url: "https://storage.test/hall-thumb.jpg",
      });
      inv.prediction("run-1", photo.id, {
        label: "door",
        review_status: "corrected",
        current_review: { id: "r1", decision: "corrected", corrected_label: "radiator" },
      });
      inv.prediction("run-1", photo.id, { label: "window", review_status: "unreviewed" });
      inv.prediction("run-1", photo.id, { label: "staircase", review_status: "rejected" });
      return `${A}/surveys/${survey.id}`;
    });
    backend.runs = [{ ...modelRun("mock"), context: "pre_demolition" }];
    const section = await inventorySection();
    await userEvent.click(section.getByRole("button", { name: "New inventory item" }));
    await userEvent.click(section.getByRole("button", { name: "Create draft item" }));
    expect(await section.findByText("Choose a reviewed detection first.")).toBeInTheDocument();

    await userEvent.selectOptions(await section.findByLabelText("Inspection"), "Ground (open)");
    const runSelect = await section.findByLabelText("Model run");
    expect(within(runSelect).getByRole("option", { name: /MOCK DATA/ })).toBeInTheDocument();
    await userEvent.selectOptions(runSelect, "run-1");
    const list = await section.findByRole("list", { name: "Reviewed detections" });
    const choices = within(list).getAllByRole("radio");
    expect(choices).toHaveLength(1);
    // the corrected label is the category, and the mock source is labelled
    expect(within(list).getByText("radiator")).toBeInTheDocument();
    expect(within(list).getByText("MOCK DATA")).toBeInTheDocument();
    expect(
      section.getByText("2 other component detections listed here are unreviewed or rejected", {
        exact: false,
      }),
    ).toBeInTheDocument();
    await userEvent.click(choices[0]!);
    await userEvent.click(section.getByRole("button", { name: "Create draft item" }));

    await waitFor(() => expect(inv.sent).toHaveLength(1));
    const body = inv.sent[0]!.body as Record<string, unknown>;
    expect(body["source"]).toBe("reviewed_detection");
    expect(body["prediction_id"]).toBe(inv.predictions[0]!.id);
    expect(body).not.toHaveProperty("category");
    expect(body).not.toHaveProperty("review_id");
  });

  it("shows a completed survey's inventory as frozen, without controls", async () => {
    boot("org_admin", (ops, inv) => {
      const { survey } = seed(ops, "completed");
      inv.item(survey.id, { status: "confirmed" });
      return `${A}/surveys/${survey.id}`;
    });
    const section = await inventorySection();
    expect(await section.findByText(/its inventory is frozen/)).toBeInTheDocument();
    expect(await section.findByRole("table", { name: "Inventory items" })).toBeInTheDocument();
    expect(section.queryByRole("button", { name: "New inventory item" })).not.toBeInTheDocument();
  });
});

describe("inventory item page", () => {
  function itemPath(ops: OpsBackend, inv: InventoryFake, rec: Record<string, unknown> = {}) {
    const { survey } = seed(ops);
    return { survey, item: inv.item(survey.id, rec) };
  }

  it("confirms a draft after a confirmation step", async () => {
    let item!: Rec;
    const { inv } = boot("reviewer", (ops, fake) => {
      item = itemPath(ops, fake).item;
      return `${A}/inventory-items/${item.id}`;
    });
    expect(await screen.findByRole("heading", { level: 1, name: "door" })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Tower 1" })).toBeInTheDocument();
    expect(screen.getByText("mock-components / mock-0")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Confirm…" }));
    const step = screen.getByRole("group", { name: "Confirm this item?" });
    expect(step).toHaveFocus();
    expect(inv.sent).toHaveLength(0);
    await userEvent.click(within(step).getByRole("button", { name: "Confirm item" }));
    await waitFor(() => expect(inv.sent).toHaveLength(1));
    expect(inv.sent[0]).toMatchObject({
      method: "POST",
      path: `/api/v1/orgs/${ORG_A}/inventory-items/${item.id}/confirm`,
    });
    expect(await screen.findByText("confirmed")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm…" })).not.toBeInTheDocument();
  });

  it("withdraws only with a reason", async () => {
    let item!: Rec;
    const { inv } = boot("project_manager", (ops, fake) => {
      item = itemPath(ops, fake, { status: "confirmed" }).item;
      return `${A}/inventory-items/${item.id}`;
    });
    await userEvent.click(await screen.findByRole("button", { name: "Withdraw…" }));
    const step = screen.getByRole("group", { name: "Withdraw this item?" });
    await userEvent.click(within(step).getByRole("button", { name: "Withdraw item" }));
    expect(
      await within(step).findByText("Give a reason for withdrawing the item"),
    ).toBeInTheDocument();
    expect(inv.sent).toHaveLength(0);
    await userEvent.type(within(step).getByLabelText("Reason"), "  Counted twice  ");
    await userEvent.click(within(step).getByRole("button", { name: "Withdraw item" }));
    await waitFor(() => expect(inv.sent).toHaveLength(1));
    expect(inv.sent[0]).toEqual({
      method: "POST",
      path: `/api/v1/orgs/${ORG_A}/inventory-items/${item.id}/withdraw`,
      body: { reason: "Counted twice" },
    });
    expect(await screen.findByText("Counted twice")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Withdraw…" })).not.toBeInTheDocument();
  });

  it("hides decisions and evidence controls without inventory.write", async () => {
    boot("operator", (ops, inv) => `${A}/inventory-items/${itemPath(ops, inv).item.id}`);
    expect(await screen.findByRole("heading", { level: 1, name: "door" })).toBeInTheDocument();
    await screen.findByRole("link", { name: "Tower 1" });
    expect(screen.queryByRole("button", { name: "Confirm…" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Withdraw…" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add evidence" })).not.toBeInTheDocument();
  });

  it("disables changes when the survey is completed", async () => {
    boot("org_admin", (ops, inv) => {
      const { survey } = seed(ops, "completed");
      return `${A}/inventory-items/${inv.item(survey.id, { status: "confirmed" }).id}`;
    });
    expect(await screen.findByText(/its inventory is frozen/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Withdraw…" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add evidence" })).not.toBeInTheDocument();
  });

  it("shows evidence with its photograph, primary marker and mock provenance", async () => {
    boot("viewer", (ops, inv) => {
      const { survey } = seed(ops);
      const photo = ops.add(ORG_A, "media", {
        inspection_id: "ins-9",
        kind: "image",
        status: "uploaded",
        original_filename: "door.jpg",
        preview_url: "https://storage.test/door-preview.jpg",
      });
      const pred = inv.prediction("run-1", photo.id, { review_status: "accepted" });
      const item = inv.item(survey.id, {
        category_basis: "ai_reviewed",
        evidence_count: 1,
        evidence: [
          {
            id: "ev-1",
            media_asset_id: photo.id,
            prediction_id: pred.id,
            human_review_id: "rev-1",
            role: "primary",
            created_by: "u-2",
            created_at: "2026-12-03T09:00:00Z",
          },
        ],
      });
      return `${A}/inventory-items/${item.id}`;
    });
    const list = await screen.findByRole("list", { name: "Evidence photographs" });
    expect(
      await within(list).findByRole("img", { name: "Evidence photograph door.jpg" }),
    ).toHaveAttribute("src", "https://storage.test/door-preview.jpg");
    expect(within(list).getByText("Primary")).toBeInTheDocument();
    expect(await within(list).findByText("MOCK DATA")).toBeInTheDocument();
    // the header says the item derives from mock output too
    expect(screen.getAllByText("MOCK DATA")).toHaveLength(2);
    expect(within(list).getByRole("link", { name: "Open inspection" })).toHaveAttribute(
      "href",
      `${A}/inspections/ins-9`,
    );
  });
});

describe("inventory hub", () => {
  it("reaches a survey's inventory through project and building, loading on demand", async () => {
    const { ops, router } = boot("viewer", (o) => {
      seed(o);
      return `${A}/inventory`;
    });
    expect(await screen.findByRole("heading", { level: 1, name: "Inventory" })).toBeInTheDocument();
    const projects = await screen.findByRole("list", { name: "Projects" });
    expect(within(projects).getByRole("link", { name: "Block A" })).toBeInTheDocument();
    // nothing below the project list is asked for until a person opens it
    const below = () => ops.calls.filter((c) => /buildings|surveys|inventory-items/.test(c));
    expect(below()).toEqual([]);
    // and no totals are invented
    expect(screen.queryByText(/\d+ items?/)).not.toBeInTheDocument();

    await userEvent.click(
      within(projects).getByRole("button", { name: "Show buildings of Block A" }),
    );
    const buildings = await screen.findByRole("list", { name: "Buildings of Block A" });
    expect(below().some((c) => c.includes("/surveys"))).toBe(false);
    await userEvent.click(
      within(buildings).getByRole("button", { name: "Show surveys of Tower 1" }),
    );
    const surveys = await screen.findByRole("list", { name: "Surveys of Tower 1" });
    expect(below().some((c) => c.includes("inventory-items"))).toBe(false);
    const open = within(surveys).getByRole("link", { name: /Open inventory/ });
    await userEvent.click(open);
    await waitFor(() => expect(router.state.location.pathname).toMatch(/\/surveys\/sur-\d+$/));
    expect(router.state.location.hash).toBe("#inventory");
    expect(await inventorySection()).toBeTruthy();
  });

  it("explains where inventory lives when there are no projects", async () => {
    boot("viewer", () => `${A}/inventory`);
    expect(await screen.findByText("No projects yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to projects" })).toHaveAttribute(
      "href",
      `${A}/projects`,
    );
  });
});
