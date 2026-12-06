import { useMutation, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { invalidateResources } from "../common/paging";

type Schemas = components["schemas"];
export type GuidedInspectionCreate = Schemas["GuidedInspectionCreate"];
export type GuidedInspectionOut = Schemas["GuidedInspectionOut"];

export function useCreateGuidedInspection(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      body,
      idempotencyKey,
    }: {
      body: GuidedInspectionCreate;
      idempotencyKey: string;
    }) =>
      unwrap(
        api.POST("/api/v1/orgs/{org_id}/guided-inspections", {
          params: {
            path: { org_id: orgId },
            header: { "Idempotency-Key": idempotencyKey },
          },
          body,
        }),
      ),
    onSuccess: () =>
      invalidateResources(client, orgId, "sites", "projects", "loads", "inspections"),
  });
}
