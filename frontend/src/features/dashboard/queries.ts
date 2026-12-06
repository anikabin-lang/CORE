import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import type { Inspection, Load, Project } from "../../api/types";
import { orgKey } from "../organizations/queries";

/**
 * The dashboard reads existing list endpoints only (D-031, D-040). They are cursor-paged
 * without totals, so a figure is the length of one page of at most COUNT_LIMIT rows: when
 * the page has a next cursor the dashboard says "200+", never an invented total.
 */
export const DASHBOARD_LIMIT = 5; // rows a panel lists
export const COUNT_LIMIT = 200; // the API's largest page; a count stops here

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
    queryKey: orgKey(orgId, "loads", "dashboard", "status", status, COUNT_LIMIT),
    staleTime: 30_000,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/loads", {
          params: { path: { org_id: orgId }, query: { status, limit: COUNT_LIMIT } },
        }),
      ),
  });
}

export function useLoadsByOrigin(orgId: string, kind: Load["origin"]["kind"]) {
  return useQuery({
    queryKey: orgKey(orgId, "loads", "dashboard", "origin", kind, COUNT_LIMIT),
    staleTime: 30_000,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/loads", {
          params: { path: { org_id: orgId }, query: { origin_kind: kind, limit: COUNT_LIMIT } },
        }),
      ),
  });
}

export function useInspectionsByStatus(orgId: string, status: Inspection["status"]) {
  return useQuery({
    queryKey: orgKey(orgId, "inspections", "dashboard", "status", status, COUNT_LIMIT),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/inspections", {
          params: { path: { org_id: orgId }, query: { status, limit: COUNT_LIMIT } },
        }),
      ),
  });
}

export function useProjectsByStatus(orgId: string, status: Project["status"]) {
  return useQuery({
    queryKey: orgKey(orgId, "projects", "dashboard", "status", status, COUNT_LIMIT),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/projects", {
          params: { path: { org_id: orgId }, query: { status, limit: COUNT_LIMIT } },
        }),
      ),
  });
}

export const WEEKS = 12;
const TIMELINE_PAGES = 5; // at most 1,000 loads are read for the weekly chart
const DAY = 86_400_000;

/** Monday 00:00 local time of the week `now` falls in. */
export function weekStart(now: Date): Date {
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  return d;
}

export interface Timeline {
  /** Start of the window: Monday of the first of WEEKS weeks. */
  from: Date;
  loads: Load[];
  /**
   * Loads are listed newest-created first. A load received inside the window was created
   * inside it too, so once a page reaches a load created before `from`, nothing is missing.
   * `completeFrom` is the earliest moment the fetched rows cover in full: `from` when the
   * walk finished, otherwise the creation time of the oldest load read (weeks before it are
   * partial).
   */
  completeFrom: Date;
}

/** Walks the load list back through the window, at most TIMELINE_PAGES pages. */
export function useLoadTimeline(orgId: string) {
  return useQuery({
    queryKey: orgKey(orgId, "loads", "dashboard", "timeline", WEEKS, COUNT_LIMIT),
    staleTime: 30_000,
    queryFn: async (): Promise<Timeline> => {
      const from = new Date(weekStart(new Date()).getTime() - (WEEKS - 1) * 7 * DAY);
      const loads: Load[] = [];
      let cursor: string | null = null;
      for (let page = 0; page < TIMELINE_PAGES; page++) {
        const res: Page<Load> = await unwrap(
          api.GET("/api/v1/orgs/{org_id}/loads", {
            params: {
              path: { org_id: orgId },
              query: { limit: COUNT_LIMIT, ...(cursor ? { cursor } : {}) },
            },
          }),
        );
        loads.push(...res.items);
        const last = res.items.at(-1);
        cursor = res.next_cursor;
        if (!cursor || !last || new Date(last.created_at) < from) {
          return { from, loads, completeFrom: from };
        }
      }
      const oldest = loads.at(-1);
      return { from, loads, completeFrom: oldest ? new Date(oldest.created_at) : from };
    },
  });
}
