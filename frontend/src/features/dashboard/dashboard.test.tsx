import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";

import { FakeBackend, membership, modelRun, ORG_A } from "../../test/backend";
import { OpsBackend } from "../../test/ops";
import { renderApp } from "../../test/render";
import { server } from "../../test/server";

type Role = "org_admin" | "project_manager" | "reviewer" | "operator" | "viewer";

const A = `/orgs/${ORG_A}`;

function boot(role: Role, seed: (ops: OpsBackend) => void = () => undefined) {
  const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", role)] });
  const ops = new OpsBackend(backend);
  seed(ops);
  server.use(...ops.handlers());
  const view = renderApp(backend, A);
  return { backend, ops, ...view };
}

const origin = {
  value_basis: "declared",
  kind: "external",
  project_id: null,
  org_name: "Acme Demolition",
  declared_material: null,
  declared_source_activity: "demolition",
  site_address: null,
  contact: null,
  external_ref: null,
  generator_registration_no: null,
  transport_document_no: null,
  vehicle_registration: null,
  haulier: null,
  declared_by: null,
  recorded_by: null,
  recorded_at: null,
};

function load(ops: OpsBackend, reference: string, status: string) {
  return ops.add(ORG_A, "loads", {
    site_id: "sit-x",
    reference,
    status,
    notes: null,
    received_at: "2026-12-03T08:00:00Z",
    origin,
  });
}

function inspection(ops: OpsBackend, status: string, zone: string) {
  return ops.add(ORG_A, "inspections", {
    context: "incoming_load",
    status,
    zone_or_room: zone,
  });
}

const panel = (name: string) => screen.findByRole("region", { name });

afterEach(() => server.events.removeAllListeners());

describe("dashboard", () => {
  it("names the organisation and the user's role", async () => {
    boot("reviewer");
    expect(await screen.findByRole("heading", { level: 1, name: "Alpha" })).toBeInTheDocument();
    expect(screen.getByText("Reviewer")).toBeInTheDocument();
  });

  it("lists only records in the state each panel asks for, from the real endpoints", async () => {
    const { ops } = boot("org_admin", (o) => {
      load(o, "L-REVIEWED", "reviewed");
      load(o, "L-INSPECTING", "inspecting");
      load(o, "L-ACCEPTED", "accepted");
      inspection(o, "open", "Bay 3");
      inspection(o, "completed", "Bay 9");
      o.add(ORG_A, "projects", {
        site_id: "sit-x",
        name: "Block A",
        status: "active",
        reference: "P-1",
        description: null,
        start_date: null,
        end_date: null,
      });
    });

    const decision = await panel("Loads awaiting a decision");
    expect(await within(decision).findByRole("link", { name: "L-REVIEWED" })).toHaveAttribute(
      "href",
      expect.stringMatching(/\/loads\/loa-\d+$/),
    );
    expect(within(decision).queryByText("L-INSPECTING")).not.toBeInTheDocument();

    const inspecting = await panel("Loads under inspection");
    expect(await within(inspecting).findByRole("link", { name: "L-INSPECTING" })).toBeVisible();

    const open = await panel("Open inspections");
    expect(await within(open).findByText(/Bay 3/)).toBeInTheDocument();
    expect(within(open).queryByText(/Bay 9/)).not.toBeInTheDocument();

    const projects = await panel("Active projects");
    expect(await within(projects).findByRole("link", { name: "Block A" })).toBeInTheDocument();

    expect(screen.queryByText("L-ACCEPTED")).not.toBeInTheDocument();
    // a short list says it is complete; it never claims a total of everything
    expect(within(decision).getByText("Showing all 1")).toBeInTheDocument();
    expect(ops.calls).toContain(`GET /api/v1/orgs/${ORG_A}/loads`);
  });

  it("asks for the first page only, filtered, and says when there are more", async () => {
    const urls: string[] = [];
    server.events.on("request:start", ({ request }) => urls.push(request.url));
    boot("viewer", (o) => {
      for (let i = 0; i < 7; i++) inspection(o, "open", `Zone ${i}`);
    });
    const open = await panel("Open inspections");
    await within(open).findByText("Showing the 5 most recent");
    expect(within(open).getAllByRole("listitem")).toHaveLength(5);
    expect(urls.some((u) => u.includes("/inspections?") && u.includes("status=open"))).toBe(true);
    expect(urls.some((u) => u.includes("/loads?") && u.includes("status=reviewed"))).toBe(true);
    // one page per figure, at most 200 rows: counts are never walked to a total
    expect(
      urls.filter((u) => u.includes("/inspections?")).every((u) => u.includes("limit=200")),
    ).toBe(true);
  });

  it("shows an empty state in every panel when there is nothing to do", async () => {
    boot("org_admin");
    expect(await screen.findByText("No reviewed loads are waiting for a decision.")).toBeVisible();
    expect(await screen.findByText("No inspections are open.")).toBeVisible();
    expect(await screen.findByText("No loads are being inspected.")).toBeVisible();
    expect(await screen.findByText("No projects are active.")).toBeVisible();
    expect(await screen.findByText("No model runs yet")).toBeVisible();
  });

  it("keeps a failing panel's error inside that panel", async () => {
    boot("org_admin", (o) => {
      inspection(o, "open", "Bay 3");
    });
    server.use(
      http.get("*/api/v1/orgs/:orgId/loads", () =>
        HttpResponse.json(
          { title: "Problem", status: 500, detail: "Loads are unavailable.", code: "internal" },
          { status: 500, headers: { "content-type": "application/problem+json" } },
        ),
      ),
    );
    const decision = await panel("Loads awaiting a decision");
    expect(await within(decision).findByRole("alert")).toHaveTextContent("Loads are unavailable.");
    const open = await panel("Open inspections");
    expect(await within(open).findByText(/Bay 3/)).toBeInTheDocument();
    expect(within(open).queryByRole("alert")).not.toBeInTheDocument();
  });

  it("labels mock model runs and links each run to its inspection", async () => {
    const backend = new FakeBackend();
    backend.runs = [modelRun("mock", "r1"), modelRun("live", "r2")];
    const ops = new OpsBackend(backend);
    server.use(...ops.handlers());
    renderApp(backend, A);
    const table = await screen.findByRole("table", { name: "Recent model runs" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(within(rows[0]!).getByText("MOCK DATA")).toBeInTheDocument();
    expect(within(rows[1]!).queryByText("MOCK DATA")).not.toBeInTheDocument();
    expect(within(rows[0]!).getByRole("link", { name: "Open" })).toHaveAttribute(
      "href",
      `${A}/inspections/insp-1`,
    );
    expect(screen.getAllByText("MOCK DATA")).toHaveLength(1);
  });
});

describe("dashboard figures", () => {
  const tile = (name: string) => screen.findByRole("article", { name });

  it("counts each figure from the records and marks a count that stopped at 200", async () => {
    boot("viewer", (o) => {
      for (let i = 0; i < 3; i++) load(o, `R-${i}`, "reviewed");
      for (let i = 0; i < 201; i++) inspection(o, "open", `Zone ${i}`);
    });
    const decide = await tile("Loads awaiting a decision");
    // the final figure is always in the page for assistive technology; the count-up is visual
    expect(
      await within(decide).findByText("3", { selector: ".visually-hidden" }),
    ).toBeInTheDocument();
    const open = await tile("Open inspections");
    expect(
      await within(open).findByText("200+", { selector: ".visually-hidden" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/stopped at the first 200/)).toBeInTheDocument();
  });

  it("shows the acceptance rate only from exact counts", async () => {
    boot("viewer", (o) => {
      for (let i = 0; i < 3; i++) load(o, `A-${i}`, "accepted");
      load(o, "X-1", "rejected");
    });
    expect(
      await screen.findByRole("img", { name: "75% of decided loads accepted" }),
    ).toBeInTheDocument();
    expect(screen.getByText("3 accepted and 1 rejected, of 4 decided loads.")).toBeVisible();
  });

  it("says so instead of a rate when nothing has been decided", async () => {
    boot("viewer");
    expect(await screen.findByText("No load has been accepted or rejected yet.")).toBeVisible();
    expect(screen.getByRole("img", { name: "Acceptance rate not shown" })).toBeInTheDocument();
  });

  it("splits loads by declared origin and plots this week's arrivals", async () => {
    boot("viewer", (o) => {
      for (const ref of ["E-1", "E-2"]) {
        o.add(ORG_A, "loads", {
          site_id: "sit-x",
          reference: ref,
          status: "received",
          notes: null,
          received_at: new Date().toISOString(),
          origin,
        });
      }
    });
    const origins = await panel("Where loads come from");
    expect(
      await within(origins).findByRole("button", { name: /External sources\s*2/ }),
    ).toBeInTheDocument();
    expect(within(origins).getByRole("button", { name: /Our own projects\s*0/ })).toBeVisible();
    const weeks = await screen.findByRole("group", { name: /Loads received per week/ });
    const now = within(weeks).getByRole("button", { pressed: true });
    expect(now).toHaveAccessibleName(/: 2 loads$/);
  });
});

describe("the app shell's dashboard error test, with list handlers registered first", () => {
  it("shows one alert for a failing model-run list and recovers on retry", async () => {
    const backend = new FakeBackend();
    backend.failRuns = true;
    server.use(...new OpsBackend(backend).handlers());
    renderApp(backend, "/");
    expect(await screen.findByRole("alert")).toHaveTextContent("The model-run service failed.");
    expect(screen.getAllByRole("button", { name: "Try again" })).toHaveLength(1);
    backend.failRuns = false;
    backend.runs = [modelRun("live")];
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("table", { name: "Recent model runs" })).toBeInTheDocument();
  });
});

describe("quick actions", () => {
  const actions = async () => {
    const region = await panel("Quick actions");
    return within(region)
      .queryAllByRole("link")
      .map((a) => a.getAttribute("href"));
  };

  it("offers only what the role may do", async () => {
    boot("operator");
    await waitFor(async () => expect(await actions()).toEqual([`${A}/loads`, `${A}/inspections`]));
  });

  it("offers everything to an organisation admin", async () => {
    boot("org_admin");
    expect(await actions()).toEqual([
      `${A}/loads`,
      `${A}/inspections`,
      `${A}/sites`,
      `${A}/projects`,
      `${A}/members`,
    ]);
  });

  it("explains that a viewer is read-only", async () => {
    boot("viewer");
    const region = await panel("Quick actions");
    expect(within(region).queryAllByRole("link")).toHaveLength(0);
    expect(within(region).getByText(/Your role is read-only/)).toBeInTheDocument();
  });
});
