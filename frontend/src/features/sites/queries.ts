import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import type { SiteCreate } from "../../api/types";
import { invalidateResources, usePaged } from "../common/paging";
import { orgKey } from "../organizations/queries";

export type SiteKind = "demolition_site" | "recovery_facility" | "other";

export function useSites(orgId: string, kind?: SiteKind) {
  return usePaged(orgKey(orgId, "sites", "list", { kind }), (cursor) =>
    unwrap(
      api.GET("/api/v1/orgs/{org_id}/sites", {
        params: {
          path: { org_id: orgId },
          query: { ...(kind ? { kind } : {}), ...(cursor ? { cursor } : {}), limit: 50 },
        },
      }),
    ),
  );
}

/** Every active site, for pickers (the API pages at 200). The backend has no rule tying a site's kind to what it may hold; it only refuses archived sites. */
export function useSiteOptions(orgId: string) {
  return useQuery({
    queryKey: orgKey(orgId, "sites", "options"),
    queryFn: async () => {
      const page = await unwrap(
        api.GET("/api/v1/orgs/{org_id}/sites", {
          params: { path: { org_id: orgId }, query: { limit: 200 } },
        }),
      );
      return page.items.filter((s) => s.archived_at === null);
    },
  });
}

export function useSite(orgId: string, siteId: string) {
  return useQuery({
    queryKey: orgKey(orgId, "sites", "detail", siteId),
    enabled: siteId !== "",
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/sites/{site_id}", {
          params: { path: { org_id: orgId, site_id: siteId } },
        }),
      ),
  });
}

export function useCreateSite(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: SiteCreate) =>
      unwrap(
        api.POST("/api/v1/orgs/{org_id}/sites", { params: { path: { org_id: orgId } }, body }),
      ),
    onSuccess: () => invalidateResources(client, orgId, "sites"),
  });
}
