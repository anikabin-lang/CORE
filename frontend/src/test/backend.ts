import { http, HttpResponse, type HttpHandler } from "msw";

import type { Me } from "../api/types";

const ANON = "anon-csrf";
const SESSION = "session-csrf";

export interface RecordedRequest {
  method: string;
  path: string;
  csrf: string | null;
}

function problem(status: number, code: string, detail: string) {
  return HttpResponse.json(
    { type: `urn:core:problem:${code}`, title: "Problem", status, detail, code },
    { status, headers: { "content-type": "application/problem+json" } },
  );
}

export const ORG_A = "11111111-1111-4111-8111-111111111111";
export const ORG_B = "22222222-2222-4222-8222-222222222222";

export function membership(orgId: string, name: string, role: Me["memberships"][number]["role"]) {
  return {
    membership_id: `m-${orgId}`,
    organization_id: orgId,
    organization_name: name,
    organization_slug: name.toLowerCase(),
    role,
  };
}

/** A small stand-in for the real API contract: sessions, CSRF double submit, problem+json. */
export class FakeBackend {
  /** Set by OpsBackend: the dashboard summary counted from its rows. */
  summaryOf?: (orgId: string) => unknown;
  signedIn: boolean;
  publicRegistrationEnabled: boolean;
  registeredEmails = new Set<string>(["ada@example.org"]);
  currentUser = { id: "u-1", email: "ada@example.org", display_name: "Ada Admin" };
  memberships: Me["memberships"];
  /** Organisations the server knows (a membership alone is not trusted by the client). */
  knownOrgs = new Set<string>();
  runs: unknown[] = [];
  requests: RecordedRequest[] = [];
  csrf = ANON;
  failRuns = false;

  constructor(
    options: {
      signedIn?: boolean;
      memberships?: Me["memberships"];
      publicRegistrationEnabled?: boolean;
    } = {},
  ) {
    this.signedIn = options.signedIn ?? true;
    this.publicRegistrationEnabled = options.publicRegistrationEnabled ?? true;
    this.memberships = options.memberships ?? [membership(ORG_A, "Alpha", "org_admin")];
    this.memberships.forEach((m) => this.knownOrgs.add(m.organization_id));
    if (this.signedIn) this.csrf = SESSION;
  }

  get me(): Me {
    return {
      user: this.currentUser,
      memberships: this.memberships,
    };
  }

  expireSession(): void {
    this.signedIn = false;
    this.csrf = ANON;
  }

  count(method: string, path: string): number {
    return this.requests.filter((r) => r.method === method && r.path === path).length;
  }

  private record(request: Request): void {
    this.requests.push({
      method: request.method,
      path: new URL(request.url).pathname,
      csrf: request.headers.get("x-csrf-token"),
    });
  }

  private csrfOk(request: Request): boolean {
    return request.headers.get("x-csrf-token") === this.csrf;
  }

  handlers(): HttpHandler[] {
    return [
      http.get("*/api/v1/auth/csrf", ({ request }) => {
        this.record(request);
        return HttpResponse.json({ csrf_token: this.csrf });
      }),
      http.get("*/api/v1/auth/options", ({ request }) => {
        this.record(request);
        return HttpResponse.json({
          public_registration_enabled: this.publicRegistrationEnabled,
        });
      }),
      http.post("*/api/v1/auth/register", async ({ request }) => {
        this.record(request);
        if (!this.csrfOk(request)) return problem(403, "csrf_failed", "CSRF check failed.");
        if (!this.publicRegistrationEnabled) {
          return problem(404, "not_found", "Not found.");
        }
        const body = (await request.json()) as {
          full_name: string;
          email: string;
          password: string;
          organization_name: string;
          organization_kind: string;
        };
        const normalized = body.email.trim().toLowerCase();
        if (this.registeredEmails.has(normalized)) {
          return problem(
            409,
            "conflict",
            "Registration could not be completed. If you already have an account, please sign in.",
          );
        }
        this.registeredEmails.add(normalized);
        const newOrgId = "33333333-3333-4333-8333-333333333333";
        this.knownOrgs.add(newOrgId);
        this.currentUser = {
          id: "u-new",
          email: normalized,
          display_name: body.full_name.trim(),
        };
        this.memberships = [membership(newOrgId, body.organization_name.trim(), "org_admin")];
        this.signedIn = true;
        this.csrf = SESSION;
        return HttpResponse.json({ ...this.me, csrf_token: SESSION }, { status: 201 });
      }),
      http.post("*/api/v1/auth/login", async ({ request }) => {
        this.record(request);
        if (!this.csrfOk(request)) return problem(403, "csrf_failed", "CSRF check failed.");
        const body = (await request.json()) as { email: string; password: string };
        if (body.password !== "correct horse") {
          return problem(401, "invalid_credentials", "Email or password is incorrect.");
        }
        this.signedIn = true;
        this.csrf = SESSION;
        return HttpResponse.json({ ...this.me, csrf_token: SESSION });
      }),
      http.post("*/api/v1/auth/logout", ({ request }) => {
        this.record(request);
        if (!this.csrfOk(request)) return problem(403, "csrf_failed", "CSRF check failed.");
        this.expireSession();
        return new HttpResponse(null, { status: 204 });
      }),
      http.get("*/api/v1/auth/session", ({ request }) => {
        this.record(request);
        return HttpResponse.json(this.signedIn ? this.me : null);
      }),
      http.get("*/api/v1/auth/me", ({ request }) => {
        this.record(request);
        return this.signedIn
          ? HttpResponse.json(this.me)
          : problem(401, "not_authenticated", "Sign in first.");
      }),
      http.get("*/api/v1/orgs/:orgId", ({ request, params }) => {
        this.record(request);
        if (!this.signedIn) return problem(401, "not_authenticated", "Sign in first.");
        const id = String(params["orgId"]);
        if (!this.memberships.some((m) => m.organization_id === id) || !this.knownOrgs.has(id)) {
          return problem(404, "not_found", "Organization not found.");
        }
        const m = this.memberships.find((x) => x.organization_id === id);
        return HttpResponse.json({
          id,
          name: m?.organization_name ?? "Unknown",
          slug: m?.organization_slug ?? "unknown",
          kind: "recovery_facility",
          created_at: "2026-12-01T09:00:00Z",
        });
      }),
      // An empty organisation's summary; OpsBackend answers with counts from its rows.
      http.get("*/api/v1/orgs/:orgId/dashboard", ({ request, params }) => {
        this.record(request);
        if (!this.signedIn) return problem(401, "not_authenticated", "Sign in first.");
        const counted = this.summaryOf?.(String(params["orgId"]));
        if (counted) return HttpResponse.json(counted);
        const zero = (keys: string[]) => Object.fromEntries(keys.map((k) => [k, 0]));
        return HttpResponse.json({
          time_zone: "UTC",
          loads_by_status: zero(["received", "inspecting", "reviewed", "accepted", "rejected"]),
          loads_by_origin: zero(["own_project", "external", "unknown"]),
          inspections_by_status: zero(["open", "completed", "void"]),
          projects_by_status: zero(["planned", "active", "completed", "archived"]),
          weeks: [],
          heatmap: [0, 1, 2, 3].map(() => [0, 0, 0, 0, 0, 0, 0]),
          loads_last_28_days: 0,
        });
      }),
      http.get("*/api/v1/orgs/:orgId/model-runs", ({ request }) => {
        this.record(request);
        if (!this.signedIn) return problem(401, "not_authenticated", "Sign in first.");
        if (this.failRuns) return problem(500, "internal_error", "The model-run service failed.");
        return HttpResponse.json({ items: this.runs, next_cursor: null });
      }),
    ];
  }
}

export function modelRun(id = "run-1") {
  return {
    id,
    inspection_id: "insp-1",
    context: "incoming_load",
    status: "succeeded",
    tasks: ["region"],
    source: "live",
    adapter: "http",
    progress: { succeeded: 1, failed: 0, cancelled: 0, pending: 0, total: 1 },
    model: {
      name: "m",
      version: "1",
      taxonomy_id: "t",
      taxonomy_version: "1",
      contract_version: "1.0-draft.1",
    },
    error: null,
    cancel_requested_at: null,
    retry_of_model_run_id: null,
    requested_by: null,
    queued_at: "2026-12-03T09:00:00Z",
    started_at: null,
    finished_at: null,
  };
}
