import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { FakeBackend, ORG_A, membership } from "../../test/backend";
import { OpsBackend } from "../../test/ops";
import { renderApp } from "../../test/render";
import { server } from "../../test/server";

const A = `/orgs/${ORG_A}`;

describe("guided project and inspection creation (UX-2)", () => {
  it("focuses on after-demolition even if type=before_demolition is requested and navigates straight to media upload", async () => {
    const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", "org_admin")] });
    const ops = new OpsBackend(backend);
    server.use(...ops.handlers());

    const { router } = renderApp(backend, `${A}/start?type=before_demolition`);
    expect(
      await screen.findByRole("heading", { name: "Start a new inspection" }),
    ).toBeInTheDocument();

    expect(screen.queryByRole("radio", { name: /Before demolition/ })).not.toBeInTheDocument();
    expect(screen.getByText("Demolition debris")).toBeInTheDocument();
    expect(screen.getByLabelText(/Project name/)).toBeVisible();
    expect(screen.getByLabelText(/Project location/)).toBeVisible();
    // Optional fields stay collapsed until expanded.
    expect(screen.getByLabelText("Vehicle registration")).not.toBeVisible();

    await userEvent.type(screen.getByLabelText(/Project name/), "Sector 18 Tower B");
    await userEvent.type(screen.getByLabelText(/Project location/), "Noida, Uttar Pradesh");
    await userEvent.click(screen.getByRole("button", { name: "Create inspection & add media" }));

    await waitFor(() =>
      expect(router.state.location.pathname).toMatch(new RegExp(`^${A}/inspections/ins-`)),
    );
    expect(
      await screen.findByRole("heading", { name: "Add photos or videos" }),
    ).toBeInTheDocument();
    expect(ops.store(ORG_A).loads).toHaveLength(1);
    expect(ops.store(ORG_A).inspections[0]?.["context"]).toBe("incoming_load");
  });

  it("supports after-demolition creation with optional truck and weighbridge details", async () => {
    const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", "org_admin")] });
    const ops = new OpsBackend(backend);
    server.use(...ops.handlers());

    const { router } = renderApp(backend, `${A}/start?type=after_demolition`);
    expect(await screen.findByText("Demolition debris")).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText(/Project name/), "Okhla Plant Intake");
    await userEvent.type(screen.getByLabelText(/Project location/), "Okhla Phase III, Delhi");
    await userEvent.click(screen.getByText("Optional truck & weighbridge details"));
    await userEvent.type(screen.getByLabelText("Vehicle registration"), "DL-01-AB-4321");
    await userEvent.click(screen.getByLabelText("Record weighbridge weight now"));
    await userEvent.type(screen.getByLabelText("Net weight"), "8200");
    await userEvent.type(screen.getByLabelText("Weighed at"), "2026-12-06T10:30");

    await userEvent.click(screen.getByRole("button", { name: "Create inspection & add media" }));
    await waitFor(() =>
      expect(router.state.location.pathname).toMatch(new RegExp(`^${A}/inspections/ins-`)),
    );
    expect(ops.store(ORG_A).weighbridge).toHaveLength(1);
    expect(ops.store(ORG_A).loads[0]?.["status"]).toBe("inspecting");
  });

  it("can attach a new inspection to an existing project", async () => {
    const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", "org_admin")] });
    const ops = new OpsBackend(backend);
    const site = ops.add(ORG_A, "sites", { name: "Noida Site", kind: "recovery_facility" });
    const proj = ops.add(ORG_A, "projects", {
      site_id: site.id,
      name: "Existing Yard",
      reference: "PRJ-9",
      status: "active",
    });
    server.use(...ops.handlers());

    const { router } = renderApp(backend, `${A}/start?type=after_demolition`);
    await userEvent.click(
      await screen.findByRole("button", { name: "Use an existing project instead" }),
    );
    await userEvent.selectOptions(screen.getByLabelText(/Project/), proj.id);
    await userEvent.click(screen.getByRole("button", { name: "Create inspection & add media" }));

    await waitFor(() =>
      expect(router.state.location.pathname).toMatch(new RegExp(`^${A}/inspections/ins-`)),
    );
    expect(ops.store(ORG_A).projects).toHaveLength(1);
  });

  it("validates missing project name and location before calling the API", async () => {
    const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", "org_admin")] });
    const ops = new OpsBackend(backend);
    server.use(...ops.handlers());

    renderApp(backend, `${A}/start`);
    await userEvent.click(
      await screen.findByRole("button", { name: "Create inspection & add media" }),
    );
    expect(await screen.findByText("Enter a project name")).toBeVisible();
    expect(screen.getByText("Enter the project city or site address")).toBeVisible();
    expect(ops.calls.some((c) => c.includes("guided-inspections"))).toBe(false);
  });

  it("blocks read-only viewers cleanly", async () => {
    const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", "viewer")] });
    const ops = new OpsBackend(backend);
    server.use(...ops.handlers());

    renderApp(backend, `${A}/start`);
    expect(await screen.findByText("Read-only access")).toBeVisible();
  });
});
