import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";

import { FakeBackend, membership, modelRun, ORG_A } from "../../test/backend";
import { OpsBackend, type Rec } from "../../test/ops";
import { renderApp } from "../../test/render";
import { server } from "../../test/server";

type Role = "org_admin" | "project_manager" | "reviewer" | "operator" | "viewer";
const A = `/orgs/${ORG_A}`;
const O = "*/api/v1/orgs/:orgId";
const T = "2026-12-03T10:00:00Z";

function prediction(id: string, mediaId: string, extra: Record<string, unknown>) {
  return {
    id,
    model_run_id: "run-1",
    media_asset_id: mediaId,
    type: "instance",
    label: "door",
    confidence: 0.91,
    bbox: { x: 0.1, y: 0.2, w: 0.3, h: 0.4 },
    area_fraction: null,
    polygons: null,
    mask: null,
    composition: null,
    taxonomy: { id: "mock-components", version: "mock-0" },
    model: { name: "mock-detector", version: "0" },
    contract_version: "1.0-draft.1",
    source: "mock",
    created_at: T,
    review_status: "unreviewed",
    current_review: null,
    ...extra,
  };
}

function review(decision: string, extra: Record<string, unknown> = {}) {
  return {
    id: `rev-${Math.random().toString(16).slice(2)}`,
    prediction_id: null,
    media_asset_id: "",
    decision,
    type: null,
    taxonomy_id: "mock-components",
    taxonomy_version: "mock-0",
    corrected_label: null,
    corrected_payload: null,
    comment: null,
    reviewer_id: "u-1",
    created_at: T,
    ...extra,
  };
}

interface Seen {
  runPosts: { key: string | null; body: unknown }[];
  reviewPosts: { predictionId: string; body: Record<string, unknown> }[];
  addedPosts: { mediaId: string; body: Record<string, unknown> }[];
}

function boot(role: Role, status = "open") {
  const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", role)] });
  const ops = new OpsBackend(backend);
  const site = ops.add(ORG_A, "sites", { name: "Site", kind: "demolition_site" });
  const inspection: Rec = ops.add(ORG_A, "inspections", {
    context: "pre_demolition",
    survey_id: "s-1",
    load_id: null,
    status,
    site_id: site.id,
  });
  const photo = ops.add(ORG_A, "media", {
    inspection_id: inspection.id,
    load_id: null,
    kind: "image",
    original_filename: "hall.jpg",
    content_type: "image/jpeg",
    byte_size: 2048,
    status: "uploaded",
    processing_status: "succeeded",
    thumbnail_url: "https://storage.test/thumb.jpg",
    preview_url: "https://storage.test/preview.jpg",
    preview_width: 1600,
    preview_height: 1200,
  });
  ops.add(ORG_A, "media", {
    inspection_id: inspection.id,
    load_id: null,
    kind: "image",
    original_filename: "stairs.jpg",
    content_type: "image/jpeg",
    byte_size: 2048,
    status: "uploaded",
    processing_status: "succeeded",
    thumbnail_url: "https://storage.test/thumb2.jpg",
    preview_url: "https://storage.test/preview2.jpg",
    preview_width: 1200,
    preview_height: 1600,
  });
  backend.runs = [
    {
      ...modelRun("mock"),
      inspection_id: inspection.id,
      context: "pre_demolition_components",
      tasks: ["instance"],
    },
  ];
  const predictions = [
    prediction("p-door", photo.id, {}),
    prediction("p-window", photo.id, {
      label: "window",
      bbox: { x: 0.5, y: 0.1, w: 0.2, h: 0.2 },
      review_status: "accepted",
      current_review: {
        id: "r1",
        decision: "accepted",
        corrected_label: null,
        corrected_payload: null,
        reviewer_id: "u-1",
        created_at: T,
      },
    }),
    prediction("p-radiator", photo.id, {
      label: "radiator",
      review_status: "rejected",
      current_review: {
        id: "r2",
        decision: "rejected",
        corrected_label: null,
        corrected_payload: null,
        reviewer_id: "u-1",
        created_at: T,
      },
    }),
    prediction("p-beam", photo.id, {
      label: "steel_beam",
      review_status: "corrected",
      current_review: {
        id: "r3",
        decision: "corrected",
        corrected_label: "timber_beam",
        corrected_payload: { bbox: { x: 0.2, y: 0.6, w: 0.5, h: 0.1 } },
        reviewer_id: "u-1",
        created_at: T,
      },
    }),
  ];
  const added = [
    review("added", {
      media_asset_id: photo.id,
      type: "instance",
      corrected_label: "sanitary_ware",
      corrected_payload: { bbox: { x: 0.7, y: 0.7, w: 0.1, h: 0.1 } },
    }),
  ];
  const seen: Seen = { runPosts: [], reviewPosts: [], addedPosts: [] };
  server.use(
    ...ops.handlers(),
    http.post(`${O}/model-runs`, async ({ request }) => {
      const body = await request.json();
      seen.runPosts.push({ key: request.headers.get("idempotency-key"), body });
      const run = {
        ...modelRun("mock", "run-2"),
        inspection_id: inspection.id,
        status: "queued",
        progress: { succeeded: 0, failed: 0, cancelled: 0, pending: 2, total: 2 },
      };
      backend.runs = [run, ...backend.runs];
      return HttpResponse.json(run, { status: 202 });
    }),
    http.get(`${O}/model-runs/:runId/predictions`, ({ request }) => {
      const media = new URL(request.url).searchParams.get("media_asset_id");
      return HttpResponse.json({
        items: predictions.filter((p) => p.media_asset_id === media),
        next_cursor: null,
      });
    }),
    http.get(`${O}/predictions/:id/reviews`, ({ params }) => {
      const p = predictions.find((x) => x.id === params["id"]);
      const current = p?.current_review as { decision: string } | null | undefined;
      return HttpResponse.json({
        items: current ? [review(current.decision)] : [],
        next_cursor: null,
      });
    }),
    http.post(`${O}/predictions/:id/reviews`, async ({ request, params }) => {
      const body = (await request.json()) as Record<string, unknown>;
      seen.reviewPosts.push({ predictionId: String(params["id"]), body });
      return HttpResponse.json(review(String(body["decision"]), body), { status: 201 });
    }),
    http.get(`${O}/media/:id/reviews`, ({ params }) =>
      HttpResponse.json({
        items: added.filter((r) => r.media_asset_id === params["id"]),
        next_cursor: null,
      }),
    ),
    http.post(`${O}/media/:id/reviews`, async ({ request, params }) => {
      const body = (await request.json()) as Record<string, unknown>;
      seen.addedPosts.push({ mediaId: String(params["id"]), body });
      return HttpResponse.json(review("added", { media_asset_id: params["id"] }), { status: 201 });
    }),
  );
  renderApp(backend, `${A}/inspections/${inspection.id}`);
  return { inspection, photo, seen };
}

async function openPhoto(name = "hall.jpg") {
  await userEvent.click(await screen.findByRole("button", { name: `Open ${name}` }));
  return screen.findByRole("region", { name: "Photograph viewer" });
}

const card = (name: string) => screen.findByRole("article", { name });

describe("model runs", () => {
  it("starts a run with an Idempotency-Key and shows it as mock data", async () => {
    const { inspection, seen } = boot("operator");
    const runs = await screen.findByRole("region", { name: "Model runs" });
    expect(await within(runs).findByText("MOCK DATA")).toBeInTheDocument();
    await userEvent.click(within(runs).getByRole("button", { name: "Start model run" }));
    await waitFor(() => expect(seen.runPosts).toHaveLength(1));
    expect(seen.runPosts[0]!.key).toMatch(/^[0-9a-f]{32}$/);
    expect(seen.runPosts[0]!.body).toEqual({ inspection_id: inspection.id });
    expect(await within(runs).findByText("queued")).toBeInTheDocument();
    expect(within(runs).getByRole("button", { name: "Cancel run" })).toBeInTheDocument();
  });

  it("offers no run start on a closed inspection", async () => {
    boot("operator", "completed");
    const runs = await screen.findByRole("region", { name: "Model runs" });
    expect(
      await within(runs).findByText("A completed inspection accepts no new model runs."),
    ).toBeInTheDocument();
    expect(within(runs).queryByRole("button", { name: "Start model run" })).not.toBeInTheDocument();
  });
});

describe("photograph viewer and review", () => {
  it("draws predictions and added detections with their state in words and a mock badge", async () => {
    boot("viewer");
    const viewer = await openPhoto();
    expect(within(viewer).getByRole("heading", { name: "hall.jpg" })).toHaveFocus();
    expect(within(viewer).getByRole("img", { name: "Photograph hall.jpg" })).toHaveAttribute(
      "src",
      "https://storage.test/preview.jpg",
    );
    const door = await card("1 door");
    expect(within(door).getByText("AI prediction, not reviewed.")).toBeInTheDocument();
    expect(within(door).getByText("MOCK DATA")).toBeInTheDocument();
    expect(
      within(await card("2 window")).getByText("AI prediction, accepted by a reviewer."),
    ).toBeInTheDocument();
    expect(
      within(await card("3 radiator")).getByText("AI prediction, rejected by a reviewer."),
    ).toBeInTheDocument();
    const beam = await card("4 timber beam");
    expect(within(beam).getByText("AI prediction, corrected by a reviewer.")).toBeInTheDocument();
    expect(within(beam).getByText(/Object: steel beam/)).toBeInTheDocument();
    const added = within(viewer).getByRole("list", { name: "Detections added by reviewers" });
    expect(within(added).getByText(/Added by a reviewer, not by the model/)).toBeInTheDocument();
    // Every shape on the image carries its state; a corrected one also keeps the original.
    const shapes = (state: string) => viewer.querySelectorAll(`svg [data-state="${state}"]`);
    expect(shapes("unreviewed")).toHaveLength(1);
    expect(shapes("accepted")).toHaveLength(1);
    expect(shapes("rejected")).toHaveLength(1);
    expect(shapes("corrected")).toHaveLength(2);
    expect(viewer.querySelectorAll('svg [data-variant="original"]')).toHaveLength(1);
    expect(shapes("added")).toHaveLength(1);
    expect(within(viewer).getByRole("list", { name: "Overlay key" })).toBeInTheDocument();
  });

  it("hides review controls from a role without review.submit", async () => {
    boot("operator");
    const viewer = await openPhoto();
    await card("1 door");
    expect(within(viewer).queryByRole("button", { name: "Accept" })).not.toBeInTheDocument();
    expect(within(viewer).queryByRole("button", { name: "Reject" })).not.toBeInTheDocument();
    expect(
      within(viewer).queryByRole("form", { name: "Add a missed detection" }),
    ).not.toBeInTheDocument();
  });

  it("sends accept, reject and correct as separate append-only reviews", async () => {
    const { seen } = boot("reviewer");
    await openPhoto();
    const door = await card("1 door");
    await userEvent.click(within(door).getByRole("button", { name: "Accept" }));
    await waitFor(() => expect(seen.reviewPosts).toHaveLength(1));
    await userEvent.click(within(await card("1 door")).getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(seen.reviewPosts).toHaveLength(2));

    await userEvent.click(within(await card("1 door")).getByRole("button", { name: "Correct" }));
    const form = screen.getByRole("form", { name: "Correct prediction" });
    const label = within(form).getByLabelText("Corrected label");
    await userEvent.clear(label);
    await userEvent.type(label, "Not A Code");
    await userEvent.click(within(form).getByRole("button", { name: "Save correction" }));
    expect(within(form).getByRole("alert")).toHaveTextContent(/label code/);
    expect(seen.reviewPosts).toHaveLength(2);

    await userEvent.clear(label);
    await userEvent.type(label, "window");
    const width = within(form).getByLabelText("Width (w)");
    await userEvent.clear(width);
    await userEvent.type(width, "0.25");
    await userEvent.type(within(form).getByLabelText("Comment (optional)"), "  ");
    await userEvent.click(within(form).getByRole("button", { name: "Save correction" }));
    await waitFor(() => expect(seen.reviewPosts).toHaveLength(3));

    expect(seen.reviewPosts.map((r) => r.predictionId)).toEqual(["p-door", "p-door", "p-door"]);
    expect(seen.reviewPosts[0]!.body).toEqual({ decision: "accepted" });
    expect(seen.reviewPosts[1]!.body).toEqual({ decision: "rejected" });
    expect(seen.reviewPosts[2]!.body).toEqual({
      decision: "corrected",
      corrected_label: "window",
      corrected_geometry: { bbox: { x: 0.1, y: 0.2, w: 0.25, h: 0.4 } },
    });
  });

  it("keeps an earlier label correction when only the box is corrected again", async () => {
    const { seen } = boot("reviewer");
    await openPhoto();
    await userEvent.click(
      within(await card("4 timber beam")).getByRole("button", { name: "Correct" }),
    );
    const form = screen.getByRole("form", { name: "Correct prediction" });
    expect(within(form).getByLabelText("Corrected label")).toHaveValue("timber_beam");
    const width = within(form).getByLabelText("Width (w)");
    await userEvent.clear(width);
    await userEvent.type(width, "0.4");
    await userEvent.click(within(form).getByRole("button", { name: "Save correction" }));
    await waitFor(() => expect(seen.reviewPosts).toHaveLength(1));
    expect(seen.reviewPosts[0]).toEqual({
      predictionId: "p-beam",
      body: {
        decision: "corrected",
        corrected_label: "timber_beam",
        corrected_geometry: { bbox: { x: 0.2, y: 0.6, w: 0.4, h: 0.1 } },
      },
    });
  });

  it("shows a prediction's review history with the newest as current", async () => {
    boot("viewer");
    await openPhoto();
    const window = await card("2 window");
    await userEvent.click(within(window).getByText("Review history"));
    const list = await within(window).findByRole("list", { name: "Reviews, newest first" });
    expect(within(list).getByText("Accepted")).toBeInTheDocument();
    expect(within(list).getByText("Current")).toBeInTheDocument();
  });

  it("adds a missed detection typed as numbers", async () => {
    const { seen, photo } = boot("reviewer");
    const viewer = await openPhoto();
    const form = within(viewer).getByRole("form", { name: "Add a missed detection" });
    await userEvent.type(within(form).getByLabelText("Label"), "radiator");
    const x = within(form).getByLabelText("Left (x)");
    await userEvent.clear(x);
    await userEvent.type(x, "0.1");
    await userEvent.click(within(form).getByRole("button", { name: "Add detection" }));
    await waitFor(() => expect(seen.addedPosts).toHaveLength(1));
    expect(seen.addedPosts[0]).toEqual({
      mediaId: photo.id,
      body: {
        type: "instance",
        label: "radiator",
        geometry: { bbox: { x: 0.1, y: 0.25, w: 0.5, h: 0.5 } },
      },
    });
  });

  it("moves between photographs with the arrow keys and closes with Escape", async () => {
    boot("viewer");
    await openPhoto();
    await userEvent.keyboard("{ArrowRight}");
    expect(await screen.findByRole("heading", { name: "stairs.jpg" })).toHaveFocus();
    await userEvent.keyboard("{Escape}");
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Photograph viewer" })).not.toBeInTheDocument(),
    );
    expect(screen.getByRole("button", { name: "Open stairs.jpg" })).toHaveFocus();
  });
});
