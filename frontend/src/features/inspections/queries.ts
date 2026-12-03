import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { invalidateResources, usePaged } from "../common/paging";
import { orgKey } from "../organizations/queries";

type Schemas = components["schemas"];
export type InspectionStatus = Schemas["InspectionOut"]["status"];

export interface InspectionFilters {
  surveyId?: string;
  loadId?: string;
  status?: InspectionStatus;
}

export function useInspections(orgId: string, f: InspectionFilters) {
  return usePaged(orgKey(orgId, "inspections", "list", f), (cursor) =>
    unwrap(
      api.GET("/api/v1/orgs/{org_id}/inspections", {
        params: {
          path: { org_id: orgId },
          query: {
            ...(f.surveyId ? { survey_id: f.surveyId } : {}),
            ...(f.loadId ? { load_id: f.loadId } : {}),
            ...(f.status ? { status: f.status } : {}),
            ...(cursor ? { cursor } : {}),
            limit: 50,
          },
        },
      }),
    ),
  );
}

export function useInspection(orgId: string, inspectionId: string) {
  return useQuery({
    queryKey: orgKey(orgId, "inspections", "detail", inspectionId),
    enabled: inspectionId !== "",
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/inspections/{inspection_id}", {
          params: { path: { org_id: orgId, inspection_id: inspectionId } },
        }),
      ),
  });
}

/** An inspection under a survey or a load. The server may move the parent to its next state. */
export function useCreateInspection(
  orgId: string,
  parent: { surveyId: string } | { loadId: string },
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["InspectionCreate"]) =>
      "surveyId" in parent
        ? unwrap(
            api.POST("/api/v1/orgs/{org_id}/surveys/{survey_id}/inspections", {
              params: { path: { org_id: orgId, survey_id: parent.surveyId } },
              body,
            }),
          )
        : unwrap(
            api.POST("/api/v1/orgs/{org_id}/loads/{load_id}/inspections", {
              params: { path: { org_id: orgId, load_id: parent.loadId } },
              body,
            }),
          ),
    onSuccess: () => invalidateResources(client, orgId, "inspections", "surveys", "loads"),
  });
}

export function useSetInspectionStatus(orgId: string, inspectionId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["InspectionStatusUpdate"]) =>
      unwrap(
        api.PATCH("/api/v1/orgs/{org_id}/inspections/{inspection_id}", {
          params: { path: { org_id: orgId, inspection_id: inspectionId } },
          body,
        }),
      ),
    onSuccess: () => invalidateResources(client, orgId, "inspections", "surveys", "loads", "media"),
  });
}
