import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import type { DashboardSummary, Inspection, Load, Project } from "../../api/types";
import { orgKey } from "../organizations/queries";

/**
 * Figures come from one summary request whose counts are exact (D-053); the panels list
 * the DASHBOARD_LIMIT most recent rows of the existing list endpoints.
 */
export const DASHBOARD_LIMIT = 5; // rows a panel lists
export const COUNT_LIMIT = 200; // the API's largest page (a panel never reads more)

interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

/** A count from one page: exact when there is no next cursor, a lower bound when there is. */
export interface Tally {
  n: number;
  more: boolean;
}
export const tally = (page: Page<unknown> | undefined): Tally | undefined =>
  page ? { n: page.items.length, more: page.next_cursor !== null } : undefined;
export const tallyText = (t: Tally | undefined): string =>
  t === undefined ? "—" : t.more ? `${t.n}+` : String(t.n);

export function useRecentModelRuns(orgId: string) {
  return useQuery({
    queryKey: orgKey(orgId, "model-runs", "recent", DASHBOARD_LIMIT),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/model-runs", {
          params: { path: { org_id: orgId }, query: { limit: DASHBOARD_LIMIT } },
        }),
      ),
  });
}

export function useRecentInspections(orgId: string) {
  return useQuery({
    queryKey: orgKey(orgId, "inspections", "recent", DASHBOARD_LIMIT),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/inspections", {
          params: { path: { org_id: orgId }, query: { limit: DASHBOARD_LIMIT } },
        }),
      ),
  });
}

export function useLoadsByStatus(orgId: string, status: Load["status"]) {
  return useQuery({
    queryKey: orgKey(orgId, "loads", "dashboard", "status", status, DASHBOARD_LIMIT),
    staleTime: 30_000,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/loads", {
          params: { path: { org_id: orgId }, query: { status, limit: DASHBOARD_LIMIT } },
        }),
      ),
  });
}

export function useInspectionsByStatus(orgId: string, status: Inspection["status"]) {
  return useQuery({
    queryKey: orgKey(orgId, "inspections", "dashboard", "status", status, DASHBOARD_LIMIT),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/inspections", {
          params: { path: { org_id: orgId }, query: { status, limit: DASHBOARD_LIMIT } },
        }),
      ),
  });
}

export function useProjectsByStatus(orgId: string, status: Project["status"]) {
  return useQuery({
    queryKey: orgKey(orgId, "projects", "dashboard", "status", status, DASHBOARD_LIMIT),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/projects", {
          params: { path: { org_id: orgId }, query: { status, limit: DASHBOARD_LIMIT } },
        }),
      ),
  });
}

export const WEEKS = 12;

/** The viewer's IANA time zone: weeks and parts of the day are counted in it. */
export function viewerTimeZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
}

/** One request for every figure on the dashboard (D-053). */
export function useDashboardSummary(orgId: string) {
  const tz = viewerTimeZone();
  return useQuery({
    queryKey: orgKey(orgId, "dashboard", tz),
    staleTime: 30_000,
    queryFn: (): Promise<DashboardSummary> =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/dashboard", {
          params: { path: { org_id: orgId }, query: { tz } },
        }),
      ),
  });
}

/** An exact count from the summary, or undefined while it loads. */
export const exact = (n: number | undefined): Tally | undefined =>
  n === undefined ? undefined : { n, more: false };

/** The three tile counts the dashboard page shows above the analytics. */
export function headlineTallies(summary: DashboardSummary | undefined) {
  return {
    open: exact(summary?.inspections_by_status.open),
    reviewed: exact(summary?.loads_by_status.reviewed),
    active: exact(summary?.projects_by_status.active),
  };
}
