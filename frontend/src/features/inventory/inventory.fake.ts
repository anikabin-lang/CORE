import { http, HttpResponse, type HttpHandler } from "msw";

import type { FakeBackend } from "../../test/backend";
import type { OpsBackend, Rec } from "../../test/ops";

const now = "2026-12-03T09:00:00Z";
const WRITERS = ["org_admin", "project_manager", "reviewer"];

function problem(status: number, code: string, detail: string) {
  return HttpResponse.json(
    { type: `urn:core:problem:${code}`, title: "Problem", status, detail, code },
    { status, headers: { "content-type": "application/problem+json" } },
  );
}

export interface Sent {
  method: string;
  path: string;
  body: unknown;
}

/**
 * The inventory, prediction and review endpoints for tests, on top of ``OpsBackend``'s
 * surveys, inspections and media. Enforces the rules the UI relies on: ``inventory.write``,
 * a frozen completed survey, draft → confirmed | withdrawn, and a reason to withdraw.
 */
export class InventoryFake {
  items: Rec[] = [];
  predictions: Rec[] = [];
  reviews: Rec[] = [];
  sent: Sent[] = [];
  seq = 0;

  constructor(
    readonly backend: FakeBackend,
    readonly ops: OpsBackend,
    readonly orgId: string,
  ) {}

  item(surveyId: string, rec: Record<string, unknown> = {}): Rec {
    const full: Rec = {
      id: `item-${++this.seq}`,
      survey_id: surveyId,
      status: "draft",
      category: "door",
      category_basis: "manual",
      taxonomy_id: "component-categories",
      taxonomy_version: "1",
      subcategory: null,
      primary_material: null,
      description: null,
      quantity: "1.00",
      unit: "each",
      level: null,
      zone_or_room: null,
      location_note: null,
      condition: "unknown",
      reuse_potential: "undetermined",
      width_mm: null,
      height_mm: null,
      depth_mm: null,
      dimension_basis: null,
      evidence_count: 0,
      evidence: [],
      created_by: "u-1",
      confirmed_by: null,
      confirmed_at: null,
      withdrawn_at: null,
      withdraw_reason: null,
      created_at: now,
      updated_at: now,
      ...rec,
    };
    this.items.push(full);
    return full;
  }

  prediction(runId: string, mediaId: string, rec: Record<string, unknown> = {}): Rec {
    const full: Rec = {
      id: `pred-${++this.seq}`,
      model_run_id: runId,
      media_asset_id: mediaId,
      type: "instance",
      label: "door",
      confidence: 0.91,
      review_status: "unreviewed",
      current_review: null,
      source: "live",
      contract_version: "1.0-draft.1",
      model: { name: "detector", version: "0" },
      taxonomy: { id: "component-categories", version: "1" },
      created_at: now,
      ...rec,
    };
    this.predictions.push(full);
    return full;
  }

  private role() {
    return this.backend.memberships.find((m) => m.organization_id === this.orgId)?.role;
  }

  private frozen(surveyId: unknown) {
    return this.ops.find(this.orgId, "surveys", String(surveyId))?.["status"] === "completed";
  }

  private async write(request: Request, surveyId: unknown): Promise<Response | null> {
    const body: unknown = request.method === "POST" ? await request.json().catch(() => null) : null;
    this.sent.push({ method: request.method, path: new URL(request.url).pathname, body });
    if (!WRITERS.includes(this.role() ?? "")) {
      return problem(403, "forbidden", "Your role does not allow this action.");
    }
    if (this.frozen(surveyId)) {
      return problem(409, "survey_completed", "The survey is completed: its inventory is frozen.");
    }
    return null;
  }

  private find(id: unknown) {
    return this.items.find((i) => i.id === String(id));
  }

  private summary(i: Rec) {
    return { ...i, evidence: null }; // lists carry only the count
  }

  handlers(): HttpHandler[] {
    const O = "*/api/v1/orgs/:orgId";
    return [
      http.get(`${O}/surveys/:id/inventory-items`, ({ request, params }) => {
        this.ops.calls.push(`GET ${new URL(request.url).pathname}`);
        const status = new URL(request.url).searchParams.get("status");
        const items = this.items
          .filter((i) => i.survey_id === params["id"] && (!status || i.status === status))
          .map((i) => this.summary(i));
        return HttpResponse.json({ items, next_cursor: null });
      }),
      http.post(`${O}/surveys/:id/inventory-items`, async ({ request, params }) => {
        const refused = await this.write(request, params["id"]);
        if (refused) return refused;
        const body = this.sent.at(-1)?.body as Record<string, unknown>;
        const fromDetection = body["source"] === "reviewed_detection";
        const pred = this.predictions.find((p) => p.id === body["prediction_id"]);
        const created = this.item(String(params["id"]), {
          category: fromDetection ? (pred?.["label"] ?? "door") : body["category"],
          category_basis: fromDetection ? "ai_reviewed" : "manual",
          quantity: body["quantity"],
          unit: body["unit"],
          evidence: pred
            ? [
                {
                  id: `ev-${++this.seq}`,
                  media_asset_id: pred["media_asset_id"],
                  prediction_id: pred.id,
                  human_review_id: "rev-x",
                  role: "primary",
                  created_by: "u-1",
                  created_at: now,
                },
              ]
            : [],
          evidence_count: pred ? 1 : 0,
        });
        return HttpResponse.json(created, { status: 201 });
      }),
      http.get(`${O}/inventory-items/:id`, ({ request, params }) => {
        this.ops.calls.push(`GET ${new URL(request.url).pathname}`);
        const rec = this.find(params["id"]);
        return rec ? HttpResponse.json(rec) : problem(404, "not_found", "Item not found.");
      }),
      http.post(`${O}/inventory-items/:id/confirm`, async ({ request, params }) => {
        const rec = this.find(params["id"]);
        const refused = await this.write(request, rec?.["survey_id"]);
        if (refused) return refused;
        if (!rec) return problem(404, "not_found", "Item not found.");
        if (rec["status"] !== "draft") {
          return problem(409, "inventory_item_not_draft", "The item is not a draft.");
        }
        Object.assign(rec, { status: "confirmed", confirmed_by: "u-1", confirmed_at: now });
        return HttpResponse.json(rec);
      }),
      http.post(`${O}/inventory-items/:id/withdraw`, async ({ request, params }) => {
        const rec = this.find(params["id"]);
        const refused = await this.write(request, rec?.["survey_id"]);
        if (refused) return refused;
        if (!rec) return problem(404, "not_found", "Item not found.");
        const body = this.sent.at(-1)?.body as { reason?: string } | null;
        if (!body?.reason) return problem(422, "validation_failed", "A reason is required.");
        Object.assign(rec, {
          status: "withdrawn",
          withdrawn_at: now,
          withdraw_reason: body.reason,
        });
        return HttpResponse.json(rec);
      }),
      http.post(`${O}/inventory-items/:id/evidence`, async ({ request, params }) => {
        const rec = this.find(params["id"]);
        const refused = await this.write(request, rec?.["survey_id"]);
        if (refused) return refused;
        return rec ? HttpResponse.json(rec, { status: 201 }) : problem(404, "not_found", "No.");
      }),
      http.get(`${O}/model-runs/:id/predictions`, ({ params, request }) => {
        const type = new URL(request.url).searchParams.get("type");
        const items = this.predictions.filter(
          (p) => p["model_run_id"] === params["id"] && (!type || p["type"] === type),
        );
        return HttpResponse.json({ items, next_cursor: null });
      }),
      http.get(`${O}/predictions/:id`, ({ params }) => {
        const rec = this.predictions.find((p) => p.id === params["id"]);
        return rec ? HttpResponse.json(rec) : problem(404, "not_found", "No prediction.");
      }),
      http.get(`${O}/media/:id/reviews`, ({ params }) =>
        HttpResponse.json({
          items: this.reviews.filter((r) => r["media_asset_id"] === params["id"]),
          next_cursor: null,
        }),
      ),
    ];
  }
}
