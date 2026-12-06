import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";

import { FakeBackend, membership, modelRun, ORG_A } from "../../test/backend";
import { OpsBackend, type Rec } from "../../test/ops";
import { renderApp } from "../../test/render";
import { server } from "../../test/server";

import { buildDecodedMask, _clearMaskCacheForTest, _seedMaskCacheForTest } from "./maskCache";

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

function boot(
  role: Role,
  status = "open",
  runStatus: string = "succeeded",
  context: "incoming_load" | "pre_demolition" = "incoming_load",
) {
  const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", role)] });
  const ops = new OpsBackend(backend);
  const site = ops.add(ORG_A, "sites", { name: "Site", kind: "demolition_site" });
  const inspection: Rec = ops.add(ORG_A, "inspections", {
    context,
    survey_id: context === "pre_demolition" ? "s-1" : null,
    load_id: context === "incoming_load" ? "loa-1" : null,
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
  const photo2 = ops.add(ORG_A, "media", {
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
      status: runStatus,
      context: "pre_demolition_components",
      tasks: ["instance"],
      progress:
        runStatus === "partially_succeeded"
          ? { succeeded: 1, failed: 1, cancelled: 0, pending: 0, total: 2 }
          : { succeeded: 2, failed: 0, cancelled: 0, pending: 0, total: 2 },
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
    http.get(`${O}/model-runs/:runId/inputs`, () =>
      HttpResponse.json({
        items: [
          {
            id: "inp-1",
            media_asset_id: photo.id,
            status: "succeeded",
            error_code: null,
            error_retryable: null,
            prediction_count: predictions.length,
            rendition: {
              sha256: "aa",
              width: 1600,
              height: 1200,
              preprocessing_version: "core-preview-1",
            },
            finished_at: T,
          },
          {
            id: "inp-2",
            media_asset_id: photo2.id,
            status: runStatus === "partially_succeeded" ? "failed" : "succeeded",
            error_code: runStatus === "partially_succeeded" ? "inference_timeout" : null,
            error_retryable: runStatus === "partially_succeeded",
            prediction_count: 0,
            rendition: {
              sha256: "bb",
              width: 1200,
              height: 1600,
              preprocessing_version: "core-preview-1",
            },
            finished_at: T,
          },
        ],
        next_cursor: null,
      }),
    ),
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
  return { backend, inspection, photo, photo2, seen };
}

afterEach(() => {
  _clearMaskCacheForTest();
});

async function openPhoto(name = "hall.jpg") {
  await userEvent.click(await screen.findByRole("button", { name: `Open ${name}` }));
  return screen.findByRole("region", { name: "Photograph viewer" });
}

const card = (name: string) => screen.findByRole("article", { name });

describe("model runs and automatic workbench opening", () => {
  it("starts a run with an Idempotency-Key, shows honest progress, and opens workbench on completion", async () => {
    const { backend, inspection, seen } = boot("operator");
    const panel = await screen.findByRole("region", { name: "AI analysis" });
    // Existing completed run must NOT steal focus automatically on load.
    expect(
      await within(panel).findByRole("button", { name: "View AI results" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Photograph viewer" })).not.toBeInTheDocument();

    await userEvent.click(within(panel).getByRole("button", { name: "Start AI analysis" }));
    await waitFor(() => expect(seen.runPosts).toHaveLength(1));
    expect(seen.runPosts[0]!.key).toMatch(/^[0-9a-f]{32}$/);
    expect(seen.runPosts[0]!.body).toEqual({ inspection_id: inspection.id });
    expect(await within(panel).findByText(/Analysing photographs/)).toBeInTheDocument();
    expect(within(panel).getByText("MOCK DATA")).toBeInTheDocument();

    // Technical details drawer holds cancel/reconcile/run history.
    const techSummary = screen.getByText(/Technical details & run history/);
    await userEvent.click(techSummary);
    expect(screen.getByRole("button", { name: "Cancel run" })).toBeInTheDocument();

    // Transition the started run to succeeded and confirm workbench opens automatically.
    backend.runs = (backend.runs as ({ id: string } & Record<string, unknown>)[]).map((r) =>
      r.id === "run-2"
        ? {
            ...r,
            status: "succeeded",
            progress: { succeeded: 2, failed: 0, cancelled: 0, pending: 0, total: 2 },
          }
        : r,
    );
    await waitFor(
      () => expect(screen.getByRole("region", { name: "Photograph viewer" })).toBeInTheDocument(),
      { timeout: 5000 },
    );
  });

  it("opens previously completed runs with View AI results", async () => {
    boot("viewer");
    const panel = await screen.findByRole("region", { name: "AI analysis" });
    const viewBtn = await within(panel).findByRole("button", { name: "View AI results" });
    expect(screen.queryByRole("region", { name: "Photograph viewer" })).not.toBeInTheDocument();
    await userEvent.click(viewBtn);
    expect(await screen.findByRole("region", { name: "Photograph viewer" })).toBeInTheDocument();
  });

  it("surfaces partially_succeeded failure details while displaying successful photos", async () => {
    boot("viewer", "open", "partially_succeeded");
    const panel = await screen.findByRole("region", { name: "AI analysis" });
    expect(
      await within(panel).findByText(/Partial completion: 1 photograph analysed, 1 failed/),
    ).toBeInTheDocument();
    await userEvent.click(within(panel).getByRole("button", { name: "View AI results" }));
    const viewer = await screen.findByRole("region", { name: "Photograph viewer" });
    await userEvent.click(within(viewer).getByRole("button", { name: "Next photo" }));
    expect(
      await within(viewer).findByText(/Analysis failed for this photograph/),
    ).toBeInTheDocument();
  });

  it("offers no run start on a closed inspection", async () => {
    boot("operator", "completed");
    const panel = await screen.findByRole("region", { name: "AI analysis" });
    expect(
      await within(panel).findByText("A completed inspection accepts no new analysis runs."),
    ).toBeInTheDocument();
    expect(
      within(panel).queryByRole("button", { name: "Start AI analysis" }),
    ).not.toBeInTheDocument();
  });

  it("preserves historical pre-demolition results without offering Start AI analysis", async () => {
    boot("reviewer", "open", "succeeded", "pre_demolition");
    const panel = await screen.findByRole("region", { name: "AI analysis" });
    expect(
      await within(panel).findByText(
        /AI analysis is currently active only for after-demolition debris loads/,
      ),
    ).toBeInTheDocument();
    expect(
      within(panel).queryByRole("button", { name: "Start AI analysis" }),
    ).not.toBeInTheDocument();
    expect(
      await within(panel).findByRole("button", { name: "View AI results" }),
    ).toBeInTheDocument();
  });
});

describe("photograph viewer and review", () => {
  it("draws predictions and added detections without any confidence text", async () => {
    boot("viewer");
    const viewer = await openPhoto();
    expect(within(viewer).getByRole("heading", { name: "hall.jpg" })).toHaveFocus();
    expect(within(viewer).getByRole("img", { name: "Photograph hall.jpg" })).toHaveAttribute(
      "src",
      "https://storage.test/preview.jpg",
    );
    expect(viewer).not.toHaveTextContent(/\bconfidence\b/i);

    const door = await card("1 door");
    expect(within(door).getByText("AI prediction, not reviewed.")).toBeInTheDocument();
    expect(within(door).getByText("MOCK DATA")).toBeInTheDocument();
    expect(
      within(await card("2 window")).getByText("AI prediction, confirmed by a reviewer."),
    ).toBeInTheDocument();
    expect(
      within(await card("3 radiator")).getByText("AI prediction, rejected by a reviewer."),
    ).toBeInTheDocument();
    const beam = await card("4 timber beam");
    expect(within(beam).getByText("AI prediction, corrected by a reviewer.")).toBeInTheDocument();
    expect(within(beam).getByText(/Object: steel beam/)).toBeInTheDocument();

    const added = within(viewer).getByRole("list", { name: "Detections added by reviewers" });
    expect(within(added).getByText(/Added by a reviewer, not by the model/)).toBeInTheDocument();
    const shapes = (state: string) => viewer.querySelectorAll(`svg [data-state="${state}"]`);
    expect(shapes("unreviewed")).toHaveLength(1);
    expect(shapes("accepted")).toHaveLength(1);
    expect(shapes("rejected")).toHaveLength(1);
    expect(shapes("corrected")).toHaveLength(2);
    expect(viewer.querySelectorAll('svg [data-variant="original"]')).toHaveLength(1);
    expect(shapes("added")).toHaveLength(1);
    expect(within(viewer).getByRole("list", { name: "Overlay key" })).toBeInTheDocument();

    // Original / AI Highlights toggle hides overlays and disables opacity slider.
    await userEvent.click(within(viewer).getByRole("button", { name: "Original" }));
    expect(within(viewer).getByRole("slider", { name: /Overlay opacity/ })).toBeDisabled();
    expect(viewer.querySelectorAll('svg [data-state="unreviewed"]')).toHaveLength(0);
    await userEvent.click(within(viewer).getByRole("button", { name: "AI Highlights" }));
    expect(within(viewer).getByRole("slider", { name: /Overlay opacity/ })).not.toBeDisabled();
  });

  it("hides review controls from a role without review.submit", async () => {
    boot("operator");
    const viewer = await openPhoto();
    await card("1 door");
    expect(within(viewer).queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
    expect(within(viewer).queryByRole("button", { name: "Reject" })).not.toBeInTheDocument();
    expect(
      within(viewer).queryByRole("button", { name: "Mark uncertain" }),
    ).not.toBeInTheDocument();
  });

  it("sends Confirm, Mark uncertain, Reject and Correct as append-only reviews", async () => {
    const { seen } = boot("reviewer");
    await openPhoto();
    const door = await card("1 door");
    await userEvent.click(within(door).getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(seen.reviewPosts).toHaveLength(1));

    await userEvent.click(
      within(await card("1 door")).getByRole("button", { name: "Mark uncertain" }),
    );
    const uncertainForm = screen.getByRole("form", { name: "Mark prediction uncertain" });
    await userEvent.type(
      within(uncertainForm).getByLabelText("Comment (optional)"),
      "dusty surface",
    );
    await userEvent.click(within(uncertainForm).getByRole("button", { name: "Save uncertain" }));
    await waitFor(() => expect(seen.reviewPosts).toHaveLength(2));

    await userEvent.click(within(await card("1 door")).getByRole("button", { name: "Reject" }));
    const rejectForm = screen.getByRole("form", { name: "Reject prediction" });
    await userEvent.click(within(rejectForm).getByRole("button", { name: "Confirm reject" }));
    await waitFor(() => expect(seen.reviewPosts).toHaveLength(3));

    await userEvent.click(within(await card("1 door")).getByRole("button", { name: "Correct" }));
    const form = screen.getByRole("form", { name: "Correct prediction" });
    const label = within(form).getByLabelText("Corrected label");
    await userEvent.clear(label);
    await userEvent.type(label, "window");
    const width = within(form).getByLabelText("Width (w)");
    await userEvent.clear(width);
    await userEvent.type(width, "0.25");
    await userEvent.click(within(form).getByRole("button", { name: "Save correction" }));
    await waitFor(() => expect(seen.reviewPosts).toHaveLength(4));

    expect(seen.reviewPosts[0]!.body).toEqual({ decision: "accepted" });
    expect(seen.reviewPosts[1]!.body).toEqual({ decision: "uncertain", comment: "dusty surface" });
    expect(seen.reviewPosts[2]!.body).toEqual({ decision: "rejected" });
    expect(seen.reviewPosts[3]!.body).toEqual({
      decision: "corrected",
      corrected_label: "window",
      corrected_geometry: { bbox: { x: 0.1, y: 0.2, w: 0.25, h: 0.4 } },
    });
  });

  it("supports direct segmentation mask hit-testing and friendly taxonomy correction", async () => {
    const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", "reviewer")] });
    const ops = new OpsBackend(backend);
    const site = ops.add(ORG_A, "sites", { name: "Site", kind: "demolition_site" });
    const inspection: Rec = ops.add(ORG_A, "inspections", {
      context: "incoming_load",
      survey_id: null,
      load_id: "l-1",
      status: "open",
      site_id: site.id,
    });
    const photo = ops.add(ORG_A, "media", {
      inspection_id: inspection.id,
      load_id: null,
      kind: "image",
      original_filename: "rubble.jpg",
      content_type: "image/jpeg",
      byte_size: 2048,
      status: "uploaded",
      processing_status: "succeeded",
      thumbnail_url: "https://storage.test/rthumb.jpg",
      preview_url: "https://storage.test/rpreview.jpg",
      preview_width: 4,
      preview_height: 2,
    });
    backend.runs = [
      {
        ...modelRun("live"),
        inspection_id: inspection.id,
        context: "incoming_load_materials",
        tasks: ["region", "composition"],
        model: {
          name: "core-seg-e2-seed123-repro",
          version: "v1.0",
          taxonomy_id: "core-materials-cdwseg",
          taxonomy_version: "0.1",
          contract_version: "1.0-draft.2",
        },
        source: "live",
        adapter: "http",
      },
    ];
    const segPreds = [
      {
        id: "seg-concrete",
        model_run_id: "run-1",
        media_asset_id: photo.id,
        type: "region",
        label: "concrete",
        confidence: null,
        bbox: null,
        area_fraction: 0.5,
        polygons: null,
        mask: {
          url: "http://storage.test/c.png",
          format: "png",
          width: 4,
          height: 2,
          pixel_count: 4,
          extent: { x: 0, y: 0, w: 0.5, h: 1 },
        },
        composition: null,
        taxonomy: { id: "core-materials-cdwseg", version: "0.1" },
        model: { name: "core-seg-e2-seed123-repro", version: "v1.0" },
        contract_version: "1.0-draft.2",
        source: "live",
        created_at: T,
        review_status: "unreviewed",
        current_review: null,
      },
      {
        id: "seg-timber",
        model_run_id: "run-1",
        media_asset_id: photo.id,
        type: "region",
        label: "timber",
        confidence: null,
        bbox: null,
        area_fraction: 0.5,
        polygons: null,
        mask: {
          url: "http://storage.test/t.png",
          format: "png",
          width: 4,
          height: 2,
          pixel_count: 4,
          extent: { x: 0.5, y: 0, w: 0.5, h: 1 },
        },
        composition: null,
        taxonomy: { id: "core-materials-cdwseg", version: "0.1" },
        model: { name: "core-seg-e2-seed123-repro", version: "v1.0" },
        contract_version: "1.0-draft.2",
        source: "live",
        created_at: T,
        review_status: "unreviewed",
        current_review: null,
      },
    ];

    // Seed exact 4x2 masks: concrete on left (x 0..1), timber on right (x 2..3).
    const makeRgba = (xStart: number, xEnd: number) => {
      const buf = new Uint8ClampedArray(4 * 2 * 4);
      for (let y = 0; y < 2; y++) {
        for (let x = xStart; x < xEnd; x++) {
          const i = (y * 4 + x) * 4;
          buf[i] = buf[i + 1] = buf[i + 2] = buf[i + 3] = 255;
        }
      }
      return buildDecodedMask(4, 2, buf);
    };
    _seedMaskCacheForTest("seg-concrete:4x2", makeRgba(0, 2));
    _seedMaskCacheForTest("seg-timber:4x2", makeRgba(2, 4));

    const sent: Record<string, unknown>[] = [];
    const addedSent: Record<string, unknown>[] = [];
    server.use(
      ...ops.handlers(),
      http.get(`${O}/model-runs/:runId/predictions`, () =>
        HttpResponse.json({ items: segPreds, next_cursor: null }),
      ),
      http.get(`${O}/predictions/:id/reviews`, () =>
        HttpResponse.json({ items: [], next_cursor: null }),
      ),
      http.post(`${O}/predictions/:id/reviews`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        sent.push(body);
        return HttpResponse.json(review(String(body["decision"]), body), { status: 201 });
      }),
      http.get(`${O}/media/:id/reviews`, () => HttpResponse.json({ items: [], next_cursor: null })),
      http.post(`${O}/media/:id/reviews`, async ({ request, params }) => {
        const body = (await request.json()) as Record<string, unknown>;
        addedSent.push(body);
        return HttpResponse.json(review("added", { media_asset_id: params["id"], ...body }), {
          status: 201,
        });
      }),
    );

    renderApp(backend, `${A}/inspections/${inspection.id}`);
    await userEvent.click(await screen.findByRole("button", { name: "View AI results" }));
    const viewer = await screen.findByRole("region", { name: "Photograph viewer" });
    const img = within(viewer).getByRole("img", { name: "Photograph rubble.jpg" });
    img.getBoundingClientRect = () => ({
      left: 0,
      top: 0,
      width: 400,
      height: 200,
      right: 400,
      bottom: 200,
      x: 0,
      y: 0,
      toJSON: () => ({}),
    });

    // Click left half -> selects Concrete.
    const legend = within(viewer).getByRole("group", { name: "Detected materials" });
    fireEvent.click(img, { clientX: 50, clientY: 100 });
    expect(within(legend).getByRole("button", { name: /Concrete/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(await card("1 Concrete")).toHaveAttribute("data-selected", "true");

    // Click right half -> selects Timber.
    fireEvent.click(img, { clientX: 350, clientY: 100 });
    expect(within(legend).getByRole("button", { name: /Timber/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    // Friendly taxonomy correction requires NO typing of snake_case codes.
    const timberCard = await card("2 Timber");
    await userEvent.click(within(timberCard).getByRole("button", { name: "Correct material" }));
    const correctForm = screen.getByRole("form", { name: "Correct material category" });
    await userEvent.click(within(correctForm).getByRole("radio", { name: /Ferrous metal/ }));
    await userEvent.click(within(correctForm).getByRole("button", { name: "Save correction" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toEqual({ decision: "corrected", corrected_label: "metal_ferrous" });
    expect(viewer).toHaveTextContent("Live AI");
    expect(viewer).not.toHaveTextContent(/\bconfidence\b/i);

    // Add a missed material using friendly taxonomy swatch picker (no raw label typing).
    await userEvent.click(within(viewer).getAllByText("Add a missed material")[0]!);
    const missedForm = within(viewer).getByRole("form", { name: "Add a missed material" });
    await userEvent.click(within(missedForm).getByRole("radio", { name: /Soil and fines/ }));
    await userEvent.click(within(missedForm).getByRole("button", { name: "Save missed material" }));
    await waitFor(() => expect(addedSent).toHaveLength(1));
    expect(addedSent[0]).toMatchObject({ type: "region", label: "soil_fines" });
  });

  it("shows a prediction's review history with the newest as current", async () => {
    boot("viewer");
    await openPhoto();
    const window = await card("2 window");
    await userEvent.click(within(window).getByText("Review history"));
    const list = await within(window).findByRole("list", { name: "Reviews, newest first" });
    expect(within(list).getByText("Confirmed")).toBeInTheDocument();
    expect(within(list).getByText("Current")).toBeInTheDocument();
  });

  it("adds a missed detection typed as numbers", async () => {
    const { seen, photo } = boot("reviewer");
    const viewer = await openPhoto();
    await userEvent.click(within(viewer).getByText("Add a missed material"));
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

  it("moves between photographs with the arrow keys, filmstrip, and closes with Escape", async () => {
    boot("viewer");
    await openPhoto();
    expect(screen.getByText("Photo 1 of 2")).toBeInTheDocument();
    await userEvent.keyboard("{ArrowRight}");
    expect(await screen.findByRole("heading", { name: "stairs.jpg" })).toHaveFocus();
    expect(screen.getByText("Photo 2 of 2")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Photograph viewer" })).not.toBeInTheDocument(),
    );
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Open stairs.jpg" })).toHaveFocus(),
    );
  });

  it("opens a video as extracted timestamped frames with a source player and material predictions", async () => {
    const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", "reviewer")] });
    const ops = new OpsBackend(backend);
    const site = ops.add(ORG_A, "sites", { name: "Site", kind: "demolition_site" });
    const inspection: Rec = ops.add(ORG_A, "inspections", {
      context: "incoming_load",
      survey_id: null,
      load_id: "loa-1",
      status: "open",
      site_id: site.id,
    });
    const vid = ops.add(ORG_A, "media", {
      inspection_id: inspection.id,
      load_id: null,
      kind: "video",
      original_filename: "walkthrough.mp4",
      content_type: "video/mp4",
      byte_size: 4096,
      status: "uploaded",
      processing_status: "succeeded",
      duration_ms: 4500,
      frame_count: 2,
      thumbnail_url: "https://storage.test/vthumb.jpg",
      preview_url: "https://storage.test/video.mp4",
    });
    ops.add(ORG_A, "media", {
      inspection_id: inspection.id,
      load_id: null,
      kind: "image",
      parent_media_id: vid.id,
      frame_index: 0,
      frame_timestamp_ms: 0,
      original_filename: "walkthrough_f01_00m00s.jpg",
      content_type: "image/jpeg",
      byte_size: 1024,
      status: "uploaded",
      processing_status: "succeeded",
      thumbnail_url: "https://storage.test/f0-t.jpg",
      preview_url: "https://storage.test/f0-p.jpg",
      preview_width: 1280,
      preview_height: 720,
    });
    const frame1 = ops.add(ORG_A, "media", {
      inspection_id: inspection.id,
      load_id: null,
      kind: "image",
      parent_media_id: vid.id,
      frame_index: 1,
      frame_timestamp_ms: 2000,
      original_filename: "walkthrough_f02_00m02s.jpg",
      content_type: "image/jpeg",
      byte_size: 1024,
      status: "uploaded",
      processing_status: "succeeded",
      thumbnail_url: "https://storage.test/f1-t.jpg",
      preview_url: "https://storage.test/f1-p.jpg",
      preview_width: 1280,
      preview_height: 720,
    });
    backend.runs = [
      {
        ...modelRun("live"),
        inspection_id: inspection.id,
        status: "succeeded",
        source: "live",
        context: "incoming_load_materials",
        tasks: ["region", "composition"],
        progress: { succeeded: 2, failed: 0, cancelled: 0, pending: 0, total: 2 },
      },
    ];
    const preds = [
      prediction("vf-comp", frame1.id, {
        type: "composition",
        label: null,
        bbox: null,
        composition: { components: [{ label: "concrete", fraction: 0.72 }] },
        taxonomy: { id: "core-materials-cdwseg", version: "0.1" },
        model: { name: "core-seg-e2-seed123-repro", version: "v1.0" },
        contract_version: "1.0-draft.2",
        source: "live",
      }),
      prediction("vf-reg", frame1.id, {
        type: "region",
        label: "concrete",
        bbox: null,
        area_fraction: 0.72,
        taxonomy: { id: "core-materials-cdwseg", version: "0.1" },
        model: { name: "core-seg-e2-seed123-repro", version: "v1.0" },
        contract_version: "1.0-draft.2",
        source: "live",
      }),
    ];
    server.use(
      ...ops.handlers(),
      http.get(`${O}/model-runs/:runId/predictions`, ({ request }) => {
        const mid = new URL(request.url).searchParams.get("media_asset_id");
        return HttpResponse.json({
          items: preds.filter((p) => p.media_asset_id === mid),
          next_cursor: null,
        });
      }),
      http.get(`${O}/predictions/:id/reviews`, () =>
        HttpResponse.json({ items: [], next_cursor: null }),
      ),
      http.get(`${O}/media/:id/reviews`, () => HttpResponse.json({ items: [], next_cursor: null })),
    );

    renderApp(backend, `${A}/inspections/${inspection.id}`);

    // Gallery hides child frame rows and opens the parent video tile.
    expect(screen.queryByRole("button", { name: /walkthrough_f01/ })).not.toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Open walkthrough.mp4" }));

    const viewer = await screen.findByRole("region", { name: "Video frame analysis viewer" });
    expect(within(viewer).getByText("Frame 1 of 2 · 00:00")).toBeInTheDocument();
    expect(within(viewer).getByRole("region", { name: "Source video player" })).toBeInTheDocument();
    expect(within(viewer).getByText(/2 frames extracted every 2s/)).toBeInTheDocument();

    // Jump to frame 2 at 00:02 and inspect real composition + no confidence shown.
    await userEvent.click(within(viewer).getByRole("button", { name: /00:02/ }));
    expect(within(viewer).getByText("Frame 2 of 2 · 00:02")).toBeInTheDocument();
    expect(await card("1 Concrete")).toBeInTheDocument();
    expect(within(viewer).getAllByText("Live AI").length).toBeGreaterThan(0);
    expect(viewer).not.toHaveTextContent(/\bconfidence\b/i);
  });
});
