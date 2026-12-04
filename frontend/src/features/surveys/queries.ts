import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { invalidateResources, usePaged } from "../common/paging";
import { orgKey } from "../organizations/queries";

type Schemas = components["schemas"];
export type SurveyStatus = Schemas["SurveyOut"]["status"];

export function useSurveys(orgId: string, buildingId: string) {
  return usePaged(orgKey(orgId, "surveys", "list", buildingId), (cursor) =>
    unwrap(
      api.GET("/api/v1/orgs/{org_id}/buildings/{building_id}/surveys", {
        params: {
          path: { org_id: orgId, building_id: buildingId },
          query: { ...(cursor ? { cursor } : {}), limit: 50 },
        },
      }),
    ),
  );
}

export function useSurvey(orgId: string, surveyId: string) {
  return useQuery({
    queryKey: orgKey(orgId, "surveys", "detail", surveyId),
    enabled: surveyId !== "",
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/surveys/{survey_id}", {
          params: { path: { org_id: orgId, survey_id: surveyId } },
        }),
      ),
  });
}

export function useCreateSurvey(orgId: string, buildingId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["SurveyCreate"]) =>
      unwrap(
        api.POST("/api/v1/orgs/{org_id}/buildings/{building_id}/surveys", {
          params: { path: { org_id: orgId, building_id: buildingId } },
          body,
        }),
      ),
    // Completing a survey freezes its inventory, so inventory views refresh too.
    onSuccess: () => invalidateResources(client, orgId, "surveys", "inventory"),
  });
}

export function useSetSurveyStatus(orgId: string, surveyId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["SurveyStatusUpdate"]) =>
      unwrap(
        api.PATCH("/api/v1/orgs/{org_id}/surveys/{survey_id}", {
          params: { path: { org_id: orgId, survey_id: surveyId } },
          body,
        }),
      ),
    // Completing a survey freezes its inventory, so inventory views refresh too.
    onSuccess: () => invalidateResources(client, orgId, "surveys", "inventory"),
  });
}
