import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { FakeBackend, membership, ORG_A, ORG_B } from "../test/backend";
import { OpsBackend, type Rec } from "../test/ops";
import { renderApp } from "../test/render";
import { server } from "../test/server";

type Role = "org_admin" | "project_manager" | "reviewer" | "operator" | "viewer";
const A = `/orgs/${ORG_A}`;

function boot(role: Role, build: (ops: OpsBackend) => string) {
  const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", role)] });
  const ops = new OpsBackend(backend);
  server.use(...ops.handlers());
  return { backend, ops, ...renderApp(backend, build(ops)) };
}

const facility = (ops: OpsBackend) =>
  ops.add(ORG_A, "sites", {
    name: "Recovery yard",
    kind: "recovery_facility",
    address: null,
    latitude: null,
    longitude: null,
    archived_at: null,
  });

function seedLoad(ops: OpsBackend): Rec {
  const site = facility(ops);
  return ops.add(ORG_A, "loads", {
    site_id: site.id,
    reference: "L-100",
    status: "received",
    notes: null,
    received_at: "2026-12-03T08:00:00Z",
    origin: {
      value_basis: "declared",
      kind: "external",
      project_id: null,
      org_name: "Acme Demolition",
      declared_material: "Mixed rubble",
      declared_source_activity: "demolition",
      site_address: null,
      contact: null,
      external_ref: null,
      generator_registration_no: null,
      transport_document_no: null,
      vehicle_registration: null,
      haulier: null,
      declared_by: "Driver",
      recorded_by: null,
      recorded_at: null,
    },
  });
}

describe("incoming loads (post-demolition)", () => {
  it("records a load with a declared origin and a measured weight, shown apart", async () => {
    boot("operator", (ops) => {
      facility(ops);
      return `${A}/loads`;
    });
    expect(await screen.findByText("No incoming loads")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "New load" }));
    await userEvent.click(screen.getByRole("button", { name: "Record load" }));
    expect(await screen.findByText("Choose the receiving site")).toBeInTheDocument();
    expect(screen.getByText("Enter a reference")).toBeInTheDocument();

    await waitFor(() =>
      expect(within(screen.getByLabelText("Receiving site")).getAllByRole("option")).toHaveLength(
        2,
      ),
    );
    await userEvent.selectOptions(
      screen.getByLabelText("Receiving site"),
      "Recovery yard (recovery facility)",
    );
    await userEvent.type(screen.getByLabelText("Load reference"), "L-200");
    await userEvent.selectOptions(screen.getByLabelText("Origin"), "external");
    await userEvent.type(screen.getByLabelText("Declared material"), "Concrete");
    await userEvent.click(screen.getByLabelText(/Record the weighbridge ticket now/));
    await userEvent.type(screen.getByLabelText("Net weight"), "12.5");
    await userEvent.selectOptions(screen.getByLabelText("Unit"), "t");
    await userEvent.type(screen.getByLabelText("Weighed at"), "2026-12-03T09:30");
    await userEvent.click(screen.getByRole("button", { name: "Record load" }));

    expect(await screen.findByRole("heading", { name: "Load L-200" })).toBeInTheDocument();
    const origin = screen.getByRole("region", { name: "Declared origin" });
    expect(within(origin).getByText("Concrete")).toBeInTheDocument();
    expect(within(origin).getByText(/not measured or verified/)).toBeInTheDocument();
    const measured = screen.getByRole("region", { name: "Measured weights (weighbridge)" });
    expect(within(measured).getByText("12500.000")).toBeInTheDocument();
    expect(within(origin).queryByText("12500.000")).not.toBeInTheDocument();
  });

  it("requires a project for an own-project origin and shows a server validation error", async () => {
    boot("operator", (ops) => {
      facility(ops);
      return `${A}/loads`;
    });
    await userEvent.click(await screen.findByRole("button", { name: "New load" }));
    await waitFor(() =>
      expect(within(screen.getByLabelText("Receiving site")).getAllByRole("option")).toHaveLength(
        2,
      ),
    );
    await userEvent.selectOptions(
      screen.getByLabelText("Receiving site"),
      "Recovery yard (recovery facility)",
    );
    await userEvent.type(screen.getByLabelText("Load reference"), "L-300");
    await userEvent.selectOptions(screen.getByLabelText("Origin"), "own_project");
    await userEvent.click(screen.getByRole("button", { name: "Record load" }));
    expect(await screen.findByText("Choose the project")).toBeInTheDocument();
  });

  it("explains a duplicate reference conflict", async () => {
    boot("operator", (ops) => {
      seedLoad(ops);
      return `${A}/loads`;
    });
    await userEvent.click(await screen.findByRole("button", { name: "New load" }));
    await waitFor(() =>
      expect(within(screen.getByLabelText("Receiving site")).getAllByRole("option")).toHaveLength(
        2,
      ),
    );
    await userEvent.selectOptions(
      screen.getByLabelText("Receiving site"),
      "Recovery yard (recovery facility)",
    );
    await userEvent.type(screen.getByLabelText("Load reference"), "L-100");
    await userEvent.click(screen.getByRole("button", { name: "Record load" }));
    expect(
      await screen.findByText("A load with this reference already exists."),
    ).toBeInTheDocument();
  });

  it("checks weighbridge rules before sending (tare below gross)", async () => {
    let load!: Rec;
    boot("operator", (ops) => {
      load = seedLoad(ops);
      return `${A}/loads/${load.id}`;
    });
    await userEvent.click(await screen.findByRole("button", { name: "Add weighbridge record" }));
    await userEvent.selectOptions(screen.getByLabelText("Weights given as"), "gross_tare");
    await userEvent.type(screen.getByLabelText("Gross weight"), "10");
    await userEvent.type(screen.getByLabelText("Tare weight"), "12");
    await userEvent.type(screen.getByLabelText("Weighed at"), "2026-12-03T09:30");
    await userEvent.click(screen.getByRole("button", { name: "Add record" }));
    expect(await screen.findByText("The tare must be below the gross weight")).toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText("Tare weight"));
    await userEvent.type(screen.getByLabelText("Tare weight"), "4");
    await userEvent.click(screen.getByRole("button", { name: "Add record" }));
    expect(await screen.findByText("6.000")).toBeInTheDocument();
  });

  it("corrects a record: the new one is current and the old one stays as history", async () => {
    let load!: Rec;
    boot("operator", (ops) => {
      load = seedLoad(ops);
      ops.add(ORG_A, "weighbridge", {
        load_id: load.id,
        gross_kg: null,
        tare_kg: null,
        net_kg: "9000.000",
        entered_unit: "kg",
        ticket_reference: "T1",
        measured_at: "2026-12-03T08:30:00Z",
        source: "manual",
        supersedes_id: null,
        superseded_by_id: null,
        is_current: true,
        correction_reason: null,
        recorded_by: null,
      });
      return `${A}/loads/${load.id}`;
    });
    await userEvent.click(await screen.findByRole("button", { name: "Correct" }));
    await userEvent.click(screen.getByRole("button", { name: "Record correction" }));
    expect(await screen.findByText("Say why the record is corrected")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Net weight"), "9100");
    await userEvent.type(screen.getByLabelText("Weighed at"), "2026-12-03T10:00");
    await userEvent.type(screen.getByLabelText("Reason for the correction"), "Misread ticket");
    await userEvent.click(screen.getByRole("button", { name: "Record correction" }));
    const history = await screen.findByRole("table", { name: "Superseded weighbridge records" });
    expect(within(history).getByText("9000.000")).toBeInTheDocument();
    expect(within(history).getByText("Misread ticket")).toBeInTheDocument();
    expect(
      within(screen.getByRole("table", { name: "Current weighbridge records" })).getByText(
        "9100.000",
      ),
    ).toBeInTheDocument();
  });

  it("offers only allowed load moves, and none to a viewer", async () => {
    let load!: Rec;
    boot("viewer", (ops) => {
      load = seedLoad(ops);
      return `${A}/loads/${load.id}`;
    });
    await screen.findByRole("heading", { name: "Load L-100" });
    expect(screen.queryByRole("group", { name: "Status actions" })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Add weighbridge record" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New inspection" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add documents" })).not.toBeInTheDocument();
  });

  it("moves a load through its states and shows the server's conflict", async () => {
    let load!: Rec;
    boot("operator", (ops) => {
      load = seedLoad(ops);
      return `${A}/loads/${load.id}`;
    });
    expect(await screen.findByRole("button", { name: "Mark as inspecting" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mark as reviewed" })).not.toBeInTheDocument(); // not from received
    load["status"] = "rejected"; // changed elsewhere
    await userEvent.click(screen.getByRole("button", { name: "Mark as accepted" }));
    expect(
      await screen.findByText("A load cannot move from 'rejected' to 'accepted'."),
    ).toBeInTheDocument();
  });

  it("starts an inspection under a load and links back to it", async () => {
    let load!: Rec;
    boot("operator", (ops) => {
      load = seedLoad(ops);
      return `${A}/loads/${load.id}`;
    });
    await userEvent.click(await screen.findByRole("button", { name: "New inspection" }));
    await userEvent.type(screen.getByLabelText("Zone or room"), "Bay 2");
    await userEvent.click(screen.getByRole("button", { name: "Create inspection" }));
    expect(await screen.findByRole("heading", { name: "Inspection" })).toBeInTheDocument();
    expect(screen.getAllByText("Incoming load").length).toBeGreaterThan(0);
    expect(load["status"]).toBe("inspecting");
    await userEvent.click(
      within(screen.getByRole("navigation", { name: "Breadcrumb" })).getByRole("link", {
        name: "L-100",
      }),
    );
    expect(await screen.findByText("inspecting")).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Bay 2" })).toBeInTheDocument();
  });

  it("keeps each organisation's loads apart when switching", async () => {
    const backend = new FakeBackend({
      memberships: [
        membership(ORG_A, "Alpha", "org_admin"),
        membership(ORG_B, "Beta", "org_admin"),
      ],
    });
    const ops = new OpsBackend(backend);
    server.use(...ops.handlers());
    seedLoad(ops);
    const siteB = ops.add(ORG_B, "sites", {
      name: "Beta yard",
      kind: "recovery_facility",
      address: null,
      latitude: null,
      longitude: null,
      archived_at: null,
    });
    ops.add(ORG_B, "loads", {
      site_id: siteB.id,
      reference: "B-1",
      status: "received",
      notes: null,
      received_at: "2026-12-03T08:00:00Z",
      origin: { kind: "unknown", declared_source_activity: "unknown" },
    });
    const { router } = renderApp(backend, `${A}/loads`);
    expect(await screen.findByRole("link", { name: "L-100" })).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Organisation" }), ORG_B);
    expect(await screen.findByRole("link", { name: "B-1" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "L-100" })).not.toBeInTheDocument();
    expect(router.state.location.pathname).toBe(`/orgs/${ORG_B}/loads`);
    // nothing of Beta was requested with Alpha's records, and vice versa
    expect(
      ops.calls.filter((c) => c.includes(`/orgs/${ORG_B}/`) && c.includes("L-100")),
    ).toHaveLength(0);
  });

  it("drops a record id when switching organisation instead of asking the other one for it", async () => {
    const backend = new FakeBackend({
      memberships: [
        membership(ORG_A, "Alpha", "org_admin"),
        membership(ORG_B, "Beta", "org_admin"),
      ],
    });
    const ops = new OpsBackend(backend);
    server.use(...ops.handlers());
    const load = seedLoad(ops);
    const { router } = renderApp(backend, `${A}/loads/${load.id}`);
    await screen.findByRole("heading", { name: "Load L-100" });
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Organisation" }), ORG_B);
    await waitFor(() => expect(router.state.location.pathname).toBe(`/orgs/${ORG_B}/loads`));
    expect(ops.calls.some((c) => c.includes(`/orgs/${ORG_B}/loads/${load.id}`))).toBe(false);
  });
});
