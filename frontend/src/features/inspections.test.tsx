import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { FakeBackend, membership, ORG_A } from "../test/backend";
import { OpsBackend, type Rec } from "../test/ops";
import { renderApp } from "../test/render";
import { server } from "../test/server";

type Role = "org_admin" | "project_manager" | "reviewer" | "operator" | "viewer";
const A = `/orgs/${ORG_A}`;

function boot(role: Role, status = "open") {
  const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", role)] });
  const ops = new OpsBackend(backend);
  server.use(...ops.handlers());
  const site = ops.add(ORG_A, "sites", { name: "Yard", kind: "recovery_facility" });
  const load = ops.add(ORG_A, "loads", {
    site_id: site.id,
    reference: "L-1",
    status: "inspecting",
    origin: { kind: "unknown", declared_source_activity: "unknown" },
  });
  const inspection: Rec = ops.add(ORG_A, "inspections", {
    context: "incoming_load",
    load_id: load.id,
    survey_id: null,
    status,
    zone_or_room: "Bay 1",
  });
  ops.add(ORG_A, "media", {
    inspection_id: inspection.id,
    load_id: null,
    kind: "image",
    original_filename: "pile.jpg",
    content_type: "image/jpeg",
    byte_size: 2048,
    status: "uploaded",
    processing_status: "succeeded",
    thumbnail_url: null,
    created_at: "2026-12-03T09:00:00Z",
  });
  ops.add(ORG_A, "media", {
    inspection_id: inspection.id,
    load_id: null,
    kind: "image",
    original_filename: "queued.jpg",
    content_type: "image/jpeg",
    byte_size: 2048,
    status: "uploaded",
    processing_status: "queued",
    thumbnail_url: null,
  });
  ops.add(ORG_A, "media", {
    inspection_id: inspection.id,
    load_id: null,
    kind: "image",
    original_filename: "late.jpg",
    content_type: "image/jpeg",
    byte_size: 2048,
    status: "expired",
    processing_status: null,
    thumbnail_url: null,
  });
  ops.add(ORG_A, "media", {
    inspection_id: inspection.id,
    load_id: null,
    kind: "image",
    original_filename: "bad.jpg",
    content_type: "image/jpeg",
    byte_size: 2048,
    status: "rejected",
    rejection_code: "type_mismatch",
    processing_status: null,
    thumbnail_url: null,
  });
  ops.add(ORG_A, "media", {
    inspection_id: inspection.id,
    load_id: null,
    kind: "image",
    original_filename: "wait.jpg",
    content_type: "image/jpeg",
    byte_size: 2048,
    status: "pending",
    processing_status: null,
    thumbnail_url: null,
  });
  renderApp(backend, `${A}/inspections/${inspection.id}`);
  return { ops, inspection, load };
}

describe("inspection detail", () => {
  it("shows the status, the source, and each media file in the state the API reports", async () => {
    const { load } = boot("viewer");
    await screen.findByRole("heading", { name: "Inspection" });
    const crumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(await within(crumbs).findByRole("link", { name: "L-1" })).toHaveAttribute(
      "href",
      `${A}/loads/${load.id}`,
    );
    const gallery = await screen.findByRole("list", { name: "Inspection photos and videos" });
    const row = (name: string) => within(gallery).getByText(name).closest("li") as HTMLElement;
    expect(within(row("pile.jpg")).getByText("Ready")).toBeInTheDocument();
    expect(within(row("queued.jpg")).getByText("Processing")).toBeInTheDocument();
    expect(within(row("late.jpg")).getByText("Expired")).toBeInTheDocument();
    expect(within(row("bad.jpg")).getByText("Failed")).toBeInTheDocument();
    expect(within(row("wait.jpg")).getByText("Pending upload")).toBeInTheDocument();
  });

  it("gives a viewer no lifecycle or upload controls", async () => {
    boot("viewer");
    await screen.findByRole("heading", { name: "Inspection" });
    expect(screen.queryByRole("button", { name: "Complete inspection" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add photos/ })).not.toBeInTheDocument();
  });

  it("completes an inspection, after which it is final and takes no media", async () => {
    boot("operator");
    await userEvent.click(await screen.findByRole("button", { name: "Complete inspection" }));
    expect(await screen.findByText("completed", { selector: "span" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Complete inspection" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add photos/ })).not.toBeInTheDocument();
    expect(screen.getByText("A completed inspection accepts no new media.")).toBeInTheDocument();
  });

  it("voids an inspection with a reason", async () => {
    const { inspection } = boot("operator");
    await userEvent.click(await screen.findByRole("button", { name: "Void inspection" }));
    await userEvent.type(screen.getByLabelText("Reason (optional)"), "Wrong bay");
    await userEvent.click(screen.getByRole("button", { name: "Confirm void" }));
    expect(await screen.findByText("Wrong bay")).toBeInTheDocument();
    expect(inspection["status"]).toBe("void");
  });

  it("shows a conflict when the inspection was already closed elsewhere", async () => {
    const { inspection } = boot("operator");
    await screen.findByRole("button", { name: "Complete inspection" });
    inspection["status"] = "void";
    await userEvent.click(screen.getByRole("button", { name: "Complete inspection" }));
    expect(
      await screen.findByText("A void inspection cannot move to 'completed'."),
    ).toBeInTheDocument();
  });

  it("lists inspections by status", async () => {
    const backend = new FakeBackend();
    const ops = new OpsBackend(backend);
    server.use(...ops.handlers());
    ops.add(ORG_A, "inspections", {
      context: "pre_demolition",
      survey_id: "s",
      load_id: null,
      status: "open",
      level: "L1",
    });
    ops.add(ORG_A, "inspections", {
      context: "pre_demolition",
      survey_id: "s",
      load_id: null,
      status: "completed",
      level: "L2",
    });
    renderApp(backend, `${A}/inspections`);
    expect(await screen.findByRole("link", { name: "L1" })).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Status"), "completed");
    await waitFor(() => expect(screen.queryByRole("link", { name: "L1" })).not.toBeInTheDocument());
    expect(screen.getByRole("link", { name: "L2" })).toBeInTheDocument();
  });
});
