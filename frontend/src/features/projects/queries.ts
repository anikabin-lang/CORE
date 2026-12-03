import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { invalidateResources, usePaged } from "../common/paging";
import { orgKey } from "../organizations/queries";

type Schemas = components["schemas"];
export type ProjectStatus = Schemas["ProjectOut"]["status"];

export function useProjects(orgId: string, filters: { siteId?: string; status?: ProjectStatus }) {
  return usePaged(orgKey(orgId, "projects", "list", filters), (cursor) =>
    unwrap(
      api.GET("/api/v1/orgs/{org_id}/projects", {
        params: {
          path: { org_id: orgId },
          query: {
            ...(filters.siteId ? { site_id: filters.siteId } : {}),
            ...(filters.status ? { status: filters.status } : {}),
            ...(cursor ? { cursor } : {}),
            limit: 50,
          },
        },
      }),
    ),
  );
}

/** Projects as picker options (e.g. the origin of an incoming load). */
export function useProjectOptions(orgId: string, enabled = true) {
  return useQuery({
    queryKey: orgKey(orgId, "projects", "options"),
    enabled,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/projects", {
          params: { path: { org_id: orgId }, query: { limit: 200 } },
        }),
      ),
  });
}

export function useProject(orgId: string, projectId: string) {
  return useQuery({
    queryKey: orgKey(orgId, "projects", "detail", projectId),
    enabled: projectId !== "",
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/projects/{project_id}", {
          params: { path: { org_id: orgId, project_id: projectId } },
        }),
      ),
  });
}

export function useCreateProject(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["ProjectCreate"]) =>
      unwrap(
        api.POST("/api/v1/orgs/{org_id}/projects", { params: { path: { org_id: orgId } }, body }),
      ),
    onSuccess: () => invalidateResources(client, orgId, "projects"),
  });
}

export function useSetProjectStatus(orgId: string, projectId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (status: ProjectStatus) =>
      unwrap(
        api.PATCH("/api/v1/orgs/{org_id}/projects/{project_id}", {
          params: { path: { org_id: orgId, project_id: projectId } },
          body: { status },
        }),
      ),
    onSuccess: () => invalidateResources(client, orgId, "projects"),
  });
}

export function useBuildings(orgId: string, projectId: string) {
  return usePaged(orgKey(orgId, "buildings", "list", projectId), (cursor) =>
    unwrap(
      api.GET("/api/v1/orgs/{org_id}/projects/{project_id}/buildings", {
        params: {
          path: { org_id: orgId, project_id: projectId },
          query: { ...(cursor ? { cursor } : {}), limit: 50 },
        },
      }),
    ),
  );
}

export function useBuilding(orgId: string, buildingId: string) {
  return useQuery({
    queryKey: orgKey(orgId, "buildings", "detail", buildingId),
    enabled: buildingId !== "",
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/buildings/{building_id}", {
          params: { path: { org_id: orgId, building_id: buildingId } },
        }),
      ),
  });
}

export function useCreateBuilding(orgId: string, projectId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["BuildingCreate"]) =>
      unwrap(
        api.POST("/api/v1/orgs/{org_id}/projects/{project_id}/buildings", {
          params: { path: { org_id: orgId, project_id: projectId } },
          body,
        }),
      ),
    onSuccess: () => invalidateResources(client, orgId, "buildings"),
  });
}
