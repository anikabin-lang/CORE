import { http, HttpResponse, type HttpHandler } from "msw";

import { PROJECT, SURVEY, LOAD, INSPECTION_ACCEPTS } from "./ops-lifecycle";
import type { FakeBackend } from "./backend";

export type Rec = Record<string, unknown> & { id: string };
const now = "2026-12-03T09:00:00Z";

function problem(
  status: number,
  code: string,
  detail: string,
  errors?: { field: string; message: string }[],
) {
  return HttpResponse.json(
    {
      type: `urn:core:problem:${code}`,
      title: "Problem",
      status,
      detail,
      code,
      ...(errors ? { errors } : {}),
    },
    { status, headers: { "content-type": "application/problem+json" } },
  );
}

export interface Store {
  sites: Rec[];
  projects: Rec[];
  buildings: Rec[];
  surveys: Rec[];
  loads: Rec[];
  weighbridge: Rec[];
  inspections: Rec[];
  media: Rec[];
}
const empty = (): Store => ({
  sites: [],
  projects: [],
  buildings: [],
  surveys: [],
  loads: [],
  weighbridge: [],
  inspections: [],
  media: [],
});

const WRITE: Record<string, string[]> = {
  site: ["org_admin", "project_manager"],
  project: ["org_admin", "project_manager"],
  load: ["org_admin", "project_manager", "reviewer", "operator"],
  inspection: ["org_admin", "project_manager", "reviewer", "operator"],
};

/** An in-memory stand-in for the operational API: org-scoped, with the real lifecycle tables. */
export class OpsBackend {
  stores = new Map<string, Store>();
  seq = 0;
  /** Requests that reached the API, "METHOD path". */
  calls: string[] = [];
  intents = new Map<string, { body: string; ids: string[] }>();
  /** Files above this size are offered as multipart, in parts of ``partSize``. */
  multipartAbove = 1_000_000;
  partSize = 4;
  /** Instructions of this media id come back closed (the upload window ended). */
  closedWindow = new Set<string>();
  /** Every instruction comes back closed. */
  closeAll = false;
  completeResult: (media: Rec) => Rec | null = () => null;
  failList = false;

  constructor(readonly backend: FakeBackend) {
    backend.summaryOf = (orgId) => this.dashboard(orgId);
  }

  store(orgId: string): Store {
    let s = this.stores.get(orgId);
    if (!s) this.stores.set(orgId, (s = empty()));
    return s;
  }
  id(prefix: string): string {
    return `${prefix}-${++this.seq}`;
  }
  add<K extends keyof Store>(orgId: string, kind: K, rec: Record<string, unknown>): Rec {
    const full = { id: this.id(kind.slice(0, 3)), created_at: now, updated_at: now, ...rec } as Rec;
    this.store(orgId)[kind].push(full);
    return full;
  }
  find(orgId: string, kind: keyof Store, id: string) {
    return this.store(orgId)[kind].find((r) => r.id === id);
  }

  private role(orgId: string) {
    return this.backend.memberships.find((m) => m.organization_id === orgId)?.role ?? "viewer";
  }
  private gate(request: Request, orgId: string, need?: string): Response | null {
    this.calls.push(`${request.method} ${new URL(request.url).pathname}`);
    if (!this.backend.signedIn) return problem(401, "not_authenticated", "Sign in first.");
    if (need && !WRITE[need]?.includes(this.role(orgId)))
      return problem(403, "forbidden", "Your role does not allow this action.");
    return null;
  }

  private page(request: Request, rows: Rec[], filters: Record<string, string | null> = {}) {
    const url = new URL(request.url);
    const limit = Number(url.searchParams.get("limit") ?? 50);
    const start = Number(url.searchParams.get("cursor") ?? 0);
    const matching = rows.filter((r) =>
      Object.entries(filters).every(([k, v]) => v === null || r[k] === v),
    );
    const items = matching.slice(start, start + limit);
    return HttpResponse.json({
      items,
      next_cursor: start + limit < matching.length ? String(start + limit) : null,
    });
  }
  private q = (request: Request, name: string) => new URL(request.url).searchParams.get(name);

  private inspectionOut(i: Rec) {
    return {
      level: null,
      zone_or_room: null,
      location_note: null,
      completed_at: null,
      voided_at: null,
      void_reason: null,
      created_by: null,
      survey_id: null,
      load_id: null,
      ...i,
    };
  }

  /** What ``GET /dashboard`` answers (D-053), counted from the stored rows in local time. */
  private dashboard(orgId: string) {
    const s = this.store(orgId);
    const by = (rows: Rec[], key: (r: Rec) => unknown, keys: string[]) =>
      Object.fromEntries(keys.map((k) => [k, rows.filter((r) => key(r) === k).length]));
    const DAY = 86_400_000;
    const monday = (d: Date) => {
      const m = new Date(d.getFullYear(), d.getMonth(), d.getDate());
      m.setDate(m.getDate() - ((m.getDay() + 6) % 7));
      return m;
    };
    const iso = (d: Date) =>
      `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    const first = monday(new Date());
    first.setDate(first.getDate() - 7 * 11);
    const weeks = Array.from({ length: 12 }, (_, i) => {
      const start = new Date(first);
      start.setDate(start.getDate() + 7 * i);
      return { start: iso(start), count: 0 };
    });
    const heatmap = Array.from({ length: 4 }, () => Array<number>(7).fill(0));
    let recent = 0;
    for (const l of s.loads) {
      const at = new Date(String(l["received_at"]));
      if (at.getTime() >= Date.now() - 28 * DAY) recent++;
      if (at < first) continue;
      const week = weeks.find((w) => w.start === iso(monday(at)));
      if (week) week.count++;
      heatmap[Math.floor(at.getHours() / 6)]![(at.getDay() + 6) % 7]!++;
    }
    return {
      time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      loads_by_status: by(s.loads, (r) => r["status"], [
        "received",
        "inspecting",
        "reviewed",
        "accepted",
        "rejected",
      ]),
      loads_by_origin: by(s.loads, (r) => (r["origin"] as Rec | undefined)?.["kind"], [
        "own_project",
        "external",
        "unknown",
      ]),
      inspections_by_status: by(s.inspections, (r) => r["status"], ["open", "completed", "void"]),
      projects_by_status: by(s.projects, (r) => r["status"], [
        "planned",
        "active",
        "completed",
        "archived",
      ]),
      weeks,
      heatmap,
      loads_last_28_days: recent,
    };
  }

  handlers(): HttpHandler[] {
    const O = "*/api/v1/orgs/:orgId";
    const org = (p: { orgId?: string | readonly string[] }) => String(p.orgId);
    const move = (
      machine: Record<string, readonly string[]>,
      what: string,
      rec: Rec,
      to: string,
    ) => {
      if (!machine[String(rec["status"])]?.includes(to)) {
        return problem(
          409,
          "conflict",
          `A ${what} cannot move from '${String(rec["status"])}' to '${to}'.`,
        );
      }
      rec["status"] = to;
      return null;
    };
    return [
      // sites
      http.get(
        `${O}/sites`,
        ({ request, params }) =>
          this.gate(request, org(params)) ??
          this.page(request, this.store(org(params)).sites, { kind: this.q(request, "kind") }),
      ),
      http.post(`${O}/sites`, async ({ request, params }) => {
        const denied = this.gate(request, org(params), "site");
        if (denied) return denied;
        const body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json(
          this.add(org(params), "sites", {
            address: null,
            latitude: null,
            longitude: null,
            archived_at: null,
            ...body,
          }),
          { status: 201 },
        );
      }),
      http.get(`${O}/sites/:id`, ({ request, params }) => {
        const denied = this.gate(request, org(params));
        const rec = this.find(org(params), "sites", String(params["id"]));
        return (
          denied ?? (rec ? HttpResponse.json(rec) : problem(404, "not_found", "Site not found."))
        );
      }),
      http.get(
        `${O}/dashboard`,
        ({ request, params }) =>
          this.gate(request, org(params)) ?? HttpResponse.json(this.dashboard(org(params))),
      ),
      // projects
      http.get(
        `${O}/projects`,
        ({ request, params }) =>
          this.gate(request, org(params)) ??
          this.page(request, this.store(org(params)).projects, {
            site_id: this.q(request, "site_id"),
            status: this.q(request, "status"),
          }),
      ),
      http.post(`${O}/projects`, async ({ request, params }) => {
        const denied = this.gate(request, org(params), "project");
        if (denied) return denied;
        const body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json(
          this.add(org(params), "projects", {
            reference: null,
            description: null,
            start_date: null,
            end_date: null,
            status: "planned",
            ...body,
          }),
          { status: 201 },
        );
      }),
      http.get(`${O}/projects/:id`, ({ request, params }) => {
        const denied = this.gate(request, org(params));
        const rec = this.find(org(params), "projects", String(params["id"]));
        return (
          denied ?? (rec ? HttpResponse.json(rec) : problem(404, "not_found", "Project not found."))
        );
      }),
      http.patch(`${O}/projects/:id`, async ({ request, params }) => {
        const denied = this.gate(request, org(params), "project");
        if (denied) return denied;
        const rec = this.find(org(params), "projects", String(params["id"]));
        if (!rec) return problem(404, "not_found", "Project not found.");
        const body = (await request.json()) as { status: string };
        return move(PROJECT, "project", rec, body.status) ?? HttpResponse.json(rec);
      }),
      http.get(
        `${O}/projects/:id/buildings`,
        ({ request, params }) =>
          this.gate(request, org(params)) ??
          this.page(request, this.store(org(params)).buildings, {
            project_id: String(params["id"]),
          }),
      ),
      http.post(`${O}/projects/:id/buildings`, async ({ request, params }) => {
        const denied = this.gate(request, org(params), "project");
        if (denied) return denied;
        const project = this.find(org(params), "projects", String(params["id"]));
        const body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json(
          this.add(org(params), "buildings", {
            project_id: params["id"],
            site_id: project?.["site_id"],
            address_or_reference: null,
            use_type: null,
            storeys: null,
            year_built: null,
            gross_floor_area_m2: null,
            notes: null,
            archived_at: null,
            ...body,
          }),
          { status: 201 },
        );
      }),
      http.get(`${O}/buildings/:id`, ({ request, params }) => {
        const denied = this.gate(request, org(params));
        const rec = this.find(org(params), "buildings", String(params["id"]));
        return (
          denied ??
          (rec ? HttpResponse.json(rec) : problem(404, "not_found", "Building not found."))
        );
      }),
      // surveys
      http.get(
        `${O}/buildings/:id/surveys`,
        ({ request, params }) =>
          this.gate(request, org(params)) ??
          this.page(request, this.store(org(params)).surveys, {
            building_id: String(params["id"]),
          }),
      ),
      http.post(`${O}/buildings/:id/surveys`, ({ request, params }) => {
        const denied = this.gate(request, org(params), "project");
        if (denied) return denied;
        const building = this.find(org(params), "buildings", String(params["id"]));
        if (!building) return problem(404, "not_found", "Building not found.");
        return problem(
          422,
          "validation_error",
          "Pre-demolition surveys are not supported; CORE focuses exclusively on after-demolition workflows.",
        );
      }),
      http.get(`${O}/surveys/:id`, ({ request, params }) => {
        const denied = this.gate(request, org(params));
        const rec = this.find(org(params), "surveys", String(params["id"]));
        return (
          denied ?? (rec ? HttpResponse.json(rec) : problem(404, "not_found", "Survey not found."))
        );
      }),
      http.patch(`${O}/surveys/:id`, async ({ request, params }) => {
        const denied = this.gate(request, org(params), "project");
        if (denied) return denied;
        const rec = this.find(org(params), "surveys", String(params["id"]));
        if (!rec) return problem(404, "not_found", "Survey not found.");
        const body = (await request.json()) as { status: string };
        return move(SURVEY, "survey", rec, body.status) ?? HttpResponse.json(rec);
      }),
      // loads
      http.get(
        `${O}/loads`,
        ({ request, params }) =>
          this.gate(request, org(params)) ??
          this.page(
            request,
            this.store(org(params))
              .loads.map((l) => this.loadOut(org(params), l))
              .filter((l) => {
                const kind = this.q(request, "origin_kind");
                return (
                  !kind || (l["origin"] as Record<string, unknown> | undefined)?.["kind"] === kind
                );
              }),
            { site_id: this.q(request, "site_id"), status: this.q(request, "status") },
          ),
      ),
      http.post(`${O}/loads`, async ({ request, params }) => {
        const denied = this.gate(request, org(params), "load");
        if (denied) return denied;
        const body = (await request.json()) as {
          reference: string;
          origin?: Record<string, unknown>;
          weighbridge?: Record<string, unknown> | null;
          received_at?: string | null;
        } & Record<string, unknown>;
        const o = org(params);
        if (this.store(o).loads.some((l) => l["reference"] === body.reference))
          return problem(409, "conflict", "A load with this reference already exists.");
        if (body.origin?.["kind"] === "own_project" && !body.origin["project_id"]) {
          return problem(422, "validation_error", "Invalid request.", [
            {
              field: "origin.project_id",
              message: "project_id is given exactly when kind is own_project",
            },
          ]);
        }
        const { weighbridge, origin, ...rest } = body;
        const load = this.add(o, "loads", {
          status: "received",
          notes: null,
          received_at: body.received_at ?? now,
          origin: this.originOut(origin ?? {}),
          ...rest,
        });
        if (weighbridge) this.addRecord(o, load.id, weighbridge);
        return HttpResponse.json(this.loadOut(o, load), { status: 201 });
      }),
      http.get(`${O}/loads/:id`, ({ request, params }) => {
        const denied = this.gate(request, org(params));
        const rec = this.find(org(params), "loads", String(params["id"]));
        return (
          denied ??
          (rec
            ? HttpResponse.json(this.loadDetail(org(params), rec))
            : problem(404, "not_found", "Load not found."))
        );
      }),
      http.patch(`${O}/loads/:id`, async ({ request, params }) => {
        const denied = this.gate(request, org(params), "load");
        if (denied) return denied;
        const rec = this.find(org(params), "loads", String(params["id"]));
        if (!rec) return problem(404, "not_found", "Load not found.");
        const body = (await request.json()) as { status: string };
        return (
          move(LOAD, "load", rec, body.status) ?? HttpResponse.json(this.loadOut(org(params), rec))
        );
      }),
      http.post(`${O}/loads/:id/weighbridge-records`, async ({ request, params }) => {
        const denied = this.gate(request, org(params), "load");
        if (denied) return denied;
        const body = (await request.json()) as Record<string, unknown>;
        const rec = this.addRecord(org(params), String(params["id"]), body);
        return HttpResponse.json(rec, { status: 201 });
      }),
      // guided inspections (UX-2)
      http.post(`${O}/guided-inspections`, async ({ request, params }) => {
        const orgId = org(params);
        const denied = this.gate(request, orgId, "inspection");
        if (denied) return denied;
        const body = (await request.json()) as {
          workflow_type: string;
          project_id?: string | null;
          project_name?: string | null;
          location?: string | null;
          load_reference?: string | null;
          vehicle_registration?: string | null;
          level?: string | null;
          zone_or_room?: string | null;
          weighbridge?: Record<string, unknown> | null;
        };
        if (body.workflow_type !== "after_demolition") {
          return problem(
            422,
            "validation_error",
            "Only after_demolition inspections are supported.",
          );
        }
        if (!body.project_id) {
          const deniedProj = this.gate(request, orgId, "project");
          if (deniedProj) return deniedProj;
        }
        let project = body.project_id ? this.find(orgId, "projects", body.project_id) : undefined;
        let siteId = project ? String(project["site_id"]) : "";
        if (!project) {
          const site = this.add(orgId, "sites", {
            name: body.location ?? "Site",
            kind: "recovery_facility",
            address: body.location ?? null,
            latitude: null,
            longitude: null,
            archived_at: null,
          });
          siteId = site.id;
          project = this.add(orgId, "projects", {
            site_id: siteId,
            name: body.project_name ?? "Project",
            reference: null,
            status: "active",
            start_date: null,
            end_date: null,
            description: null,
          });
        }
        const loadRec = this.add(orgId, "loads", {
          site_id: siteId,
          reference: body.load_reference ?? `LOAD-${this.seq}`,
          received_at: now,
          status: "inspecting",
          notes: null,
          origin: this.originOut({
            kind: "own_project",
            project_id: project.id,
            site_address: body.location ?? null,
            vehicle_registration: body.vehicle_registration ?? null,
            declared_source_activity: "demolition",
          }),
        });
        const wb = body.weighbridge ? this.addRecord(orgId, loadRec.id, body.weighbridge) : null;
        const inspection = this.add(orgId, "inspections", {
          context: "incoming_load",
          survey_id: null,
          load_id: loadRec.id,
          level: body.level ?? null,
          zone_or_room: body.zone_or_room ?? null,
          location_note: null,
          status: "open",
          completed_at: null,
          voided_at: null,
          void_reason: null,
          created_by: null,
        });
        return HttpResponse.json(
          {
            inspection_id: inspection.id,
            workflow_type: body.workflow_type,
            context: "incoming_load",
            site_id: siteId,
            project_id: project.id,
            building_id: null,
            survey_id: null,
            load_id: loadRec.id,
            weighbridge_id: wb?.id ?? null,
            inspection: this.inspectionOut(inspection),
          },
          { status: 201 },
        );
      }),
      // inspections
      http.get(
        `${O}/inspections`,
        ({ request, params }) =>
          this.gate(request, org(params)) ??
          this.page(
            request,
            this.store(org(params)).inspections.map((i) => this.inspectionOut(i) as Rec),
            {
              survey_id: this.q(request, "survey_id"),
              load_id: this.q(request, "load_id"),
              status: this.q(request, "status"),
            },
          ),
      ),
      http.get(`${O}/inspections/:id`, ({ request, params }) => {
        const denied = this.gate(request, org(params));
        const rec = this.find(org(params), "inspections", String(params["id"]));
        return (
          denied ??
          (rec
            ? HttpResponse.json(this.inspectionOut(rec))
            : problem(404, "not_found", "Inspection not found."))
        );
      }),
      http.patch(`${O}/inspections/:id`, async ({ request, params }) => {
        const denied = this.gate(request, org(params), "inspection");
        if (denied) return denied;
        const rec = this.find(org(params), "inspections", String(params["id"]));
        if (!rec) return problem(404, "not_found", "Inspection not found.");
        const body = (await request.json()) as {
          status: "completed" | "void";
          void_reason?: string | null;
        };
        if (rec["status"] !== "open")
          return problem(
            409,
            "conflict",
            `A ${String(rec["status"])} inspection cannot move to '${body.status}'.`,
          );
        rec["status"] = body.status;
        if (body.status === "void") rec["void_reason"] = body.void_reason ?? null;
        return HttpResponse.json(this.inspectionOut(rec));
      }),
      http.post(`${O}/surveys/:id/inspections`, ({ request, params }) => {
        const denied = this.gate(request, org(params), "inspection");
        if (denied) return denied;
        const parent = this.find(org(params), "surveys", String(params["id"]));
        if (!parent) return problem(404, "not_found", "Not found.");
        return problem(
          422,
          "validation_error",
          "Before-demolition inspections are not supported; CORE focuses exclusively on after-demolition inspections.",
        );
      }),
      http.post(`${O}/loads/:id/inspections`, async ({ request, params }) => {
        const denied = this.gate(request, org(params), "inspection");
        if (denied) return denied;
        const parent = this.find(org(params), "loads", String(params["id"]));
        if (!parent) return problem(404, "not_found", "Not found.");
        if (!INSPECTION_ACCEPTS.loads.includes(String(parent["status"])))
          return problem(
            409,
            "conflict",
            `A ${String(parent["status"])} load accepts no new inspections.`,
          );
        const body = (await request.json()) as Record<string, unknown>;
        const rec = this.add(org(params), "inspections", {
          context: "incoming_load",
          load_id: parent.id,
          status: "open",
          ...body,
        });
        // the first inspection starts the parent, as the server does
        if (parent["status"] === "received") parent["status"] = "inspecting";
        return HttpResponse.json(this.inspectionOut(rec), { status: 201 });
      }),
      // media
      http.get(`${O}/media`, ({ request, params }) => {
        if (this.failList)
          return (
            this.gate(request, org(params)) ?? problem(500, "internal_error", "Media list failed.")
          );
        return (
          this.gate(request, org(params)) ??
          this.page(request, this.store(org(params)).media, {
            inspection_id: this.q(request, "inspection_id"),
            load_id: this.q(request, "load_id"),
          })
        );
      }),
      http.get(`${O}/media/:id`, ({ request, params }) => {
        const rec = this.find(org(params), "media", String(params["id"]));
        return (
          this.gate(request, org(params)) ??
          (rec ? HttpResponse.json(rec) : problem(404, "not_found", "Media not found."))
        );
      }),
      http.post(`${O}/media/upload-intents`, async ({ request, params }) => {
        const denied = this.gate(request, org(params), "inspection");
        if (denied) return denied;
        const key = request.headers.get("idempotency-key");
        if (!key) return problem(422, "validation_error", "An Idempotency-Key header is required.");
        const raw = await request.text();
        const body = JSON.parse(raw) as {
          inspection_id?: string;
          load_id?: string;
          files: { content_type: string; byte_size: number; filename?: string }[];
        };
        const o = org(params);
        const seen = this.intents.get(`${o}:${key}`);
        if (seen && seen.body !== raw)
          return problem(
            409,
            "idempotency_key_reused",
            "That key was used with a different request.",
          );
        if (body.inspection_id) {
          const insp = this.find(o, "inspections", body.inspection_id);
          if (insp?.["status"] !== "open")
            return problem(
              409,
              "conflict",
              `A ${String(insp?.["status"])} inspection accepts no new media.`,
            );
        }
        const ids =
          seen?.ids ??
          body.files.map(
            (f) =>
              this.add(o, "media", {
                inspection_id: body.inspection_id ?? null,
                load_id: body.load_id ?? null,
                kind: body.load_id
                  ? "document"
                  : f.content_type.startsWith("video/")
                    ? "video"
                    : "image",
                original_filename: f.filename ?? null,
                content_type: f.content_type,
                byte_size: f.byte_size,
                status: "pending",
                sha256: null,
                rejection_code: null,
                upload_expires_at: "2026-12-04T09:00:00Z",
                verified_at: null,
                processing_status: null,
                duration_ms: null,
                parent_media_id: null,
                frame_index: null,
                frame_timestamp_ms: null,
                frame_count: null,
                thumbnail_url: null,
                preview_url: null,
                download_url: null,
              }).id,
          );
        this.intents.set(`${o}:${key}`, { body: raw, ids });
        return HttpResponse.json(
          { items: ids.map((id, i) => this.instruction(o, id, body.files[i]?.byte_size ?? 0)) },
          { status: 201 },
        );
      }),
      http.post(`${O}/media/:id/complete`, ({ request, params }) => {
        const denied = this.gate(request, org(params), "inspection");
        if (denied) return denied;
        const rec = this.find(org(params), "media", String(params["id"]));
        if (!rec) return problem(404, "not_found", "Media not found.");
        const override = this.completeResult(rec);
        if (override) return HttpResponse.json(override);
        if (rec["status"] === "pending")
          Object.assign(rec, {
            status: "uploaded",
            verified_at: now,
            processing_status: rec["kind"] === "document" ? "not_applicable" : "queued",
          });
        return HttpResponse.json(rec);
      }),
      http.post(`${O}/media/:id/abort`, ({ request, params }) => {
        const rec = this.find(org(params), "media", String(params["id"]));
        const denied = this.gate(request, org(params), "inspection");
        if (denied) return denied;
        if (rec?.["status"] === "pending") rec["status"] = "cancelled";
        return HttpResponse.json(rec);
      }),
    ];
  }

  instruction(orgId: string, id: string, size: number) {
    const rec = this.find(orgId, "media", id);
    const base = {
      media_asset_id: id,
      status: rec?.["status"],
      upload_expires_at: "2026-12-04T09:00:00Z",
    };
    if (rec?.["status"] !== "pending") return { ...base, method: null };
    if (this.closeAll || this.closedWindow.has(id)) return { ...base, method: null };
    const expires = new Date(Date.now() + 900_000).toISOString();
    if (size > this.multipartAbove) {
      const count = Math.ceil(size / this.partSize);
      return {
        ...base,
        method: "multipart",
        part_size: this.partSize,
        expires_at: expires,
        parts: Array.from({ length: count }, (_, n) => ({
          part_number: n + 1,
          byte_size: n === count - 1 ? size - this.partSize * n : this.partSize,
          upload_url: `https://storage.test/${id}/part/${n + 1}`,
        })),
      };
    }
    return {
      ...base,
      method: "PUT",
      upload_url: `https://storage.test/${id}`,
      headers: { "Content-Type": String(rec["content_type"]), "If-None-Match": "*" },
      expires_at: expires,
    };
  }

  private originOut(o: Record<string, unknown>) {
    return {
      value_basis: "declared",
      kind: "unknown",
      project_id: null,
      org_name: null,
      site_address: null,
      contact: null,
      external_ref: null,
      generator_registration_no: null,
      transport_document_no: null,
      vehicle_registration: null,
      haulier: null,
      declared_material: null,
      declared_source_activity: "unknown",
      declared_by: null,
      recorded_by: null,
      recorded_at: now,
      ...o,
    };
  }
  private addRecord(orgId: string, loadId: string, body: Record<string, unknown>) {
    const kg = (v: unknown) =>
      body["unit"] === "t" ? (Number(v) * 1000).toFixed(3) : Number(v).toFixed(3);
    const net =
      body["net"] !== undefined
        ? kg(body["net"])
        : (Number(kg(body["gross"])) - Number(kg(body["tare"]))).toFixed(3);
    const prior = body["supersedes_id"]
      ? this.find(orgId, "weighbridge", body["supersedes_id"] as string)
      : undefined;
    if (prior) prior["is_current"] = false;
    return this.add(orgId, "weighbridge", {
      load_id: loadId,
      gross_kg: body["gross"] === undefined ? null : kg(body["gross"]),
      tare_kg: body["tare"] === undefined ? null : kg(body["tare"]),
      net_kg: net,
      entered_unit: body["unit"],
      ticket_reference: body["ticket_reference"] ?? null,
      measured_at: body["measured_at"],
      source: "manual",
      supersedes_id: body["supersedes_id"] ?? null,
      superseded_by_id: null,
      is_current: true,
      correction_reason: body["correction_reason"] ?? null,
      recorded_by: null,
      value_basis: "measured",
    });
  }
  private loadOut(_orgId: string, l: Rec) {
    return l;
  }
  private loadDetail(orgId: string, l: Rec) {
    return {
      ...l,
      weighbridge_records: this.store(orgId).weighbridge.filter((w) => w["load_id"] === l.id),
    };
  }
}
