import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { invalidateResources, usePaged } from "../common/paging";
import { orgKey } from "../organizations/queries";

type Schemas = components["schemas"];
export type LoadStatus = Schemas["LoadOut"]["status"];
export type OriginKind = NonNullable<Schemas["OriginIn"]["kind"]>;

export interface LoadFilters {
  siteId?: string;
  status?: LoadStatus;
  originKind?: OriginKind;
}

export function useLoads(orgId: string, f: LoadFilters) {
  return usePaged(orgKey(orgId, "loads", "list", f), (cursor) =>
    unwrap(
      api.GET("/api/v1/orgs/{org_id}/loads", {
        params: {
          path: { org_id: orgId },
          query: {
            ...(f.siteId ? { site_id: f.siteId } : {}),
            ...(f.status ? { status: f.status } : {}),
            ...(f.originKind ? { origin_kind: f.originKind } : {}),
            ...(cursor ? { cursor } : {}),
            limit: 50,
          },
        },
      }),
    ),
  );
}

export function useLoad(orgId: string, loadId: string) {
  return useQuery({
    queryKey: orgKey(orgId, "loads", "detail", loadId),
    enabled: loadId !== "",
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/loads/{load_id}", {
          params: { path: { org_id: orgId, load_id: loadId } },
        }),
      ),
  });
}

export function useCreateLoad(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["LoadCreate"]) =>
      unwrap(
        api.POST("/api/v1/orgs/{org_id}/loads", { params: { path: { org_id: orgId } }, body }),
      ),
    onSuccess: () => invalidateResources(client, orgId, "loads"),
  });
}

export function useSetLoadStatus(orgId: string, loadId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (status: LoadStatus) =>
      unwrap(
        api.PATCH("/api/v1/orgs/{org_id}/loads/{load_id}", {
          params: { path: { org_id: orgId, load_id: loadId } },
          body: { status },
        }),
      ),
    onSuccess: () => invalidateResources(client, orgId, "loads"),
  });
}

/** A new weighbridge record or a same-load correction. Records are never edited. */
export function useRecordWeighbridge(orgId: string, loadId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["WeighbridgeCreate"]) =>
      unwrap(
        api.POST("/api/v1/orgs/{org_id}/loads/{load_id}/weighbridge-records", {
          params: { path: { org_id: orgId, load_id: loadId } },
          body,
        }),
      ),
    onSuccess: () => invalidateResources(client, orgId, "loads"),
  });
}
