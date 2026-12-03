import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import { orgKey } from "../organizations/queries";

export function useRecentModelRuns(orgId: string) {
  return useQuery({
    queryKey: orgKey(orgId, "model-runs", "recent"),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/model-runs", {
          params: { path: { org_id: orgId }, query: { limit: 5 } },
        }),
      ),
  });
}
