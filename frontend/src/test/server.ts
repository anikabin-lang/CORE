import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";

const empty = () => HttpResponse.json({ items: [], next_cursor: null });

/**
 * Lowest-priority defaults: the dashboard's list panels. Any test that seeds these lists
 * (FakeBackend, OpsBackend) registers its own handlers, which take precedence.
 */
export const server = setupServer(
  http.get("/api/v1/orgs/:orgId/loads", empty),
  http.get("/api/v1/orgs/:orgId/inspections", empty),
  http.get("/api/v1/orgs/:orgId/projects", empty),
);
